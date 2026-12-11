#!/usr/bin/env node
// Прогон jobs.jsonl через открытый чат giga.chat: один job = один вызов, один кадр = одна строка манифеста.
// Сеть и браузер живут здесь; Python-ядро WallGen их не видит вовсе.
import fs from 'node:fs';
import path from 'node:path';
import { attach, sleep } from './giga-lib.mjs';

// Отказ содержимого приходит не одной строкой (замер 10.12, живой прогон live3): чат пишет
// «Запрос отклонён фильтром» и «Генерация изображения отменена», а «Не удалось сгенерировать
// изображение» — формулировка зонда 10.12 утром. Счёт вхождений, а не факт наличия: текст
// прежнего отказа остаётся в DOM и на следующем job'е дал бы ложный отказ сразу.
const REFUSALS = ['Не удалось сгенерировать изображение', 'Генерация изображения отменена',
  'Запрос отклонён фильтром',
  // замер 11.12 07:36, ретрай f01L-ref: третья формулировка модерации, прежний список её не ловил
  // и попытка ждала кадр все 254 с вместо отказа за 5 с
  'ограничения системы проверки содержимого',
  // замер 11.12 09:22, f10C-ref: модерация отвечает ПРОЗОЙ, а не плашкой — 14 job'ов за три раунда
  // ждали кадра по 250 с каждый вместо быстрого отказа
  'автоматическая проверка отклоняет запрос'];
const argv = process.argv.slice(2);
const flag = (name, def = null) => {
  const i = argv.indexOf(`--${name}`);
  return i >= 0 ? argv[i + 1] : def;
};

function selfAndAncestors() {
  const chain = new Set();
  let pid = process.pid;
  for (let i = 0; i < 16 && pid > 1; i += 1) {
    chain.add(pid);
    let st = '';
    try { st = fs.readFileSync(`/proc/${pid}/status`, 'utf8'); } catch { break; }
    const m = st.match(/^PPid:\s+(\d+)/m);
    pid = m ? Number(m[1]) : 0;
  }
  return chain;
}

function otherSweeps() {
  // pgrep -f по имени скрипта ловит и шелл, который эту команду запустил: сопоставляем
  // argv[0]=node с путём к свипу и исключаем себя со всеми предками.
  const mine = selfAndAncestors();
  const out = [];
  for (const name of fs.readdirSync('/proc')) {
    if (!/^\d+$/.test(name)) continue;
    const pid = Number(name);
    if (mine.has(pid)) continue;
    let argv;
    try { argv = fs.readFileSync(`/proc/${name}/cmdline`, 'utf8').split('\0').filter(Boolean); }
    catch { continue; }
    if (!argv.length || !path.basename(argv[0]).startsWith('node')) continue;
    if (argv.some((a) => a.endsWith('scripts/giga_sweep.mjs'))) out.push(pid);
  }
  return out;
}

function guardSingleRun() {
  // Два прогона на одной вкладке рассинхронивают счётчик кадров: проверка, а не привычка.
  const others = otherSweeps();
  if (others.length) {
    console.error(`уже идёт другой свип (pid ${others.join(', ')}) — одна вкладка, один процесс`);
    process.exit(3);
  }
}

const sha256 = async (buf) => {
  const digest = await crypto.subtle.digest('SHA-256', buf);
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('');
};

const dims = (buf) => {                      // SOF0/SOF2 из JPEG: PIL приложению не нужен
  if (buf[0] !== 0xff || buf[1] !== 0xd8) return [0, 0];
  for (let i = 2; i + 9 < buf.length;) {
    if (buf[i] !== 0xff) { i += 1; continue; }
    const marker = buf[i + 1];
    if (marker >= 0xc0 && marker <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(marker)) {
      return [buf.readUInt16BE(i + 7), buf.readUInt16BE(i + 5)];
    }
    i += 2 + buf.readUInt16BE(i + 2);
  }
  return [0, 0];
};

async function waitIdle(browser, pollMs, limitMs) {
  // Тишина = нет «Остановить» и текст перестал расти (замер 10.12: len 8891 → 9107 → плоско).
  let last = -1, same = 0;
  const stop = Date.now() + limitMs;
  while (Date.now() < stop) {
    const st = await browser.evaluate(`(() => ({
      busy: [...document.querySelectorAll('button,[role="button"]')]
        .some((b) => /Остановить/i.test((b.getAttribute('aria-label') || '') + (b.textContent || ''))),
      len: (document.body.innerText || '').length,
    }))()`);
    same = (!st.busy && st.len === last) ? same + 1 : 0;
    last = st.len;
    if (!st.busy && same >= 2) return true;
    await sleep(pollMs);
  }
  return false;
}

async function main() {
  const dir = path.resolve(flag('dir') || '');
  if (!dir || !fs.existsSync(path.join(dir, 'jobs.jsonl'))) {
    console.error('нужен --dir <папка пакета> с jobs.jsonl (см. wallgenctl ai path ai <batch>)');
    return 2;
  }
  guardSingleRun();
  const rawDir = path.join(dir, 'raw');
  const manifest = path.join(dir, 'manifest.jsonl');
  fs.mkdirSync(rawDir, { recursive: true });
  const timeoutMs = Number(flag('timeout', '240000'));
  const pollMs = Number(flag('poll', '5000'));
  const maxAttempts = Number(flag('attempts', '3'));
  const limit = Number(flag('limit', '0'));
  const jobs = fs.readFileSync(path.join(dir, 'jobs.jsonl'), 'utf8')
    .split('\n').filter(Boolean).map((l) => JSON.parse(l)).slice(0, limit || Infinity);

  const frames = () => {
    const out = new Map();
    if (!fs.existsSync(manifest)) return out;
    for (const line of fs.readFileSync(manifest, 'utf8').split('\n')) {
      if (line.trim()) { const r = JSON.parse(line); out.set(r.job, r); }
    }
    return out;
  };
  const append = (row) => fs.appendFileSync(manifest, JSON.stringify(row) + '\n', 'utf8');
  const done = async (job, had) => {
    const f = had.get(job.job);
    if (!f || f.status !== 'ok' || !f.src.includes('gc.cdn.giga.chat')) return false;
    const file = path.join(rawDir, `${job.job}.jpg`);
    return fs.existsSync(file) && (await sha256(fs.readFileSync(file))) === f.sha256;
  };

  const browser = await attach(flag('tab', 'giga.chat'));
  let failures = 0, ran = 0;
  for (const job of jobs) {
    const had = frames();
    if (await done(job, had)) { console.log(JSON.stringify({ job: job.job, status: 'skip' })); continue; }
    ran += 1;
    for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
      const t0 = Date.now();
      const prompt = attempt >= 3 ? job.prompt_alt : job.prompt;
      const before = await browser.evaluate(
        `(() => [...document.querySelectorAll('img')].filter(i => i.src.includes('gc.cdn')).length)()`);
      if (job.attach) {
        const file = path.resolve(dir, job.attach);
        if (!fs.existsSync(file)) {
          // Замер 11.12: ref без base-кадра — не авария, а очередь. Шесть таких строк подряд
          // давали две «аварии» и обрыв раунда раньше времени.
          append({ job: job.job, status: 'skipped', reason: 'no-attach', attempt,
                   src: '', sha256: '', w: 0, h: 0, bytes: 0, ts: Math.floor(Date.now() / 1000),
                   ms: Date.now() - t0 });
          console.log(JSON.stringify({ job: job.job, status: 'skipped', reason: 'no-attach' }));
          break;
        }
        await browser.evaluate(`(() => {
          const t = [...document.querySelectorAll('input[type=file]')]
            .find((i) => /image\\/jpeg/i.test(i.getAttribute('accept') || ''));
          if (!t) return 'none';
          t.setAttribute('data-sweep', 'imgin');
          return 'ok';
        })()`);
        const doc = await browser.send('DOM.getDocument', { depth: -1 });
        const found = await browser.send('DOM.querySelector',
          { nodeId: doc.root.nodeId, selector: 'input[data-sweep="imgin"]' });
        if (!found.nodeId) throw new Error('поле загрузки файла не найдено на странице');
        await browser.send('DOM.setFileInputFiles', { files: [file], nodeId: found.nodeId });
        await sleep(2500);
      }
      const base = { src: '', sha256: '', w: 0, h: 0, bytes: 0, ms: 0, reason: '', attempt };
      // Композер глушит Enter, пока предыдущий ход ещё пишется (замер 10.12: текст остался в
      // textarea, кнопки «Отправить» нет), а React чистит value асинхронно после отправки.
      // Значит: сначала тишина, потом отправка, потом ожидание, пока поле опустеет.
      await waitIdle(browser, pollMs, 90000);
      const sent = await browser.evaluate(`(() => {
        const ta = document.querySelector('textarea');
        if (!ta) return 'no-textarea';
        ta.focus();
        Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(ta, ${JSON.stringify(prompt)});
        ta.dispatchEvent(new Event('input', { bubbles: true }));
        ta.dispatchEvent(new KeyboardEvent('keydown',
          { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
        return 'typed';
      })()`);
      let cleared = 'not-sent';
      for (let w = 0; w < 10 && cleared !== 'sent'; w += 1) {
        await sleep(1000);
        cleared = await browser.evaluate(
          `(() => (document.querySelector('textarea') || {}).value === '' ? 'sent' : 'not-sent')()`);
      }
      if (sent !== 'typed' || cleared !== 'sent') {
        append({ ...base, job: job.job, status: 'failed', reason: 'not-sent',
                 ts: Math.floor(Date.now() / 1000), ms: Date.now() - t0 });
        console.log(JSON.stringify({ job: job.job, status: 'failed', reason: 'not-sent', attempt }));
        if (attempt === maxAttempts) failures += 1;
        continue;
      }
      let frame = null, refused = false, textOnly = false;
      const tally = async () => Number(await browser.evaluate(`(() => {
        const t = document.body.innerText || '';
        return ${JSON.stringify(REFUSALS)}.reduce((n, r) => n + t.split(r).length - 1, 0);
      })()`));
      const refBefore = await tally();
      const deadline = Date.now() + timeoutMs;
      // Замер 11.12 09:47: сайт иногда отвечает ТЕКСТОМ вместо картинки («Готово: вертикальный
      // минималистичный фон 9:16…» без вложения) — 18 job'ов ждали кадр все 250 с. Ход закрывается
      // тишиной: после грейса (сайт не заводит генерацию мгновенно) poll разов нет роста текста
      // и нет «Остановить» — ответа не будет, лучше признать провал и уйти на следующую попытку.
      const grace = Date.now() + 40000;
      let lastLen = -1, quiet = 0;
      while (Date.now() < deadline) {
        await sleep(pollMs);
        const state = await browser.evaluate(`(() => ({
          busy: [...document.querySelectorAll('button,[role="button"]')]
            .some((b) => /Остановить/i.test((b.getAttribute('aria-label') || '') + (b.textContent || ''))),
          src: [...document.querySelectorAll('img')].map((i) => i.src).filter((s) => s.includes('gc.cdn')),
          len: (document.body.innerText || '').length,
        }))()`);
        if ((await tally()) > refBefore) { refused = true; break; }
        if (state.src.length > before && !state.busy) { frame = state.src[state.src.length - 1]; break; }
        if (Date.now() > grace) {
          quiet = (!state.busy && state.len === lastLen) ? quiet + 1 : 0;
          if (quiet >= 7) { textOnly = true; break; }
        }
        lastLen = state.len;
      }
      const ms = Date.now() - t0;
      if (refused) {
        // Отказ содержимого — не авария: та же строка может пройти со второй попытки (зонд 10.12),
        // поэтому с attempt >= 3 уходят prompt_alt, а манифест помнит обе правды.
        const why = await browser.evaluate(`(() => {
          const t = document.body.innerText || '';
          return ${JSON.stringify(REFUSALS)}.find((r) => t.includes(r)) || '';
        })()`);
        append({ ...base, job: job.job, status: 'refused', reason: `moderation: ${why}`,
                 ts: Math.floor(Date.now() / 1000), ms });
        console.log(JSON.stringify({ job: job.job, status: 'refused', attempt, ms }));
        if (attempt === maxAttempts) failures += 1;
        continue;
      }
      if (textOnly) {
        // Ход закрылся текстом без вложения: пишем хвост ответа в манифест, чтобы формулировку
        // можно было разобрать позже, и уходим на следующую попытку (с attempt 3 уйдёт prompt_alt).
        const tail = await browser.evaluate(
          `(() => (document.body.innerText || '').slice(-500))()`);
        append({ ...base, job: job.job, status: 'failed',
                 reason: `no-image: ${String(tail).slice(-170)}`,
                 ts: Math.floor(Date.now() / 1000), ms });
        console.log(JSON.stringify({ job: job.job, status: 'failed', reason: 'no-image',
                                     attempt, ms }));
        if (attempt === maxAttempts) failures += 1;
        continue;
      }
      if (!frame) {
        append({ ...base, job: job.job, status: 'failed', reason: 'timeout',
                 ts: Math.floor(Date.now() / 1000), ms });
        console.log(JSON.stringify({ job: job.job, status: 'failed', reason: 'timeout', ms }));
        failures += 1;
        break;
      }
      const res = await fetch(frame);
      if (!res.ok) {
        append({ ...base, job: job.job, status: 'failed', src: frame, reason: 'http',
                 ts: Math.floor(Date.now() / 1000), ms });
        failures += 1;
        break;
      }
      const buf = Buffer.from(await res.arrayBuffer());
      const [w, h] = dims(buf);
      const file = path.join(rawDir, `${job.job}.jpg`);
      fs.writeFileSync(file, buf);
      append({ job: job.job, status: 'ok', src: frame, sha256: await sha256(buf), w, h,
               bytes: buf.length, ts: Math.floor(Date.now() / 1000), ms, reason: '', attempt });
      console.log(JSON.stringify({ job: job.job, status: 'ok', ms, w, h, bytes: buf.length }));
      failures = 0;
      break;
    }
    if (failures >= 2) {
      console.error('стоп: две аварии подряд — канал или дневной лимит, прогон продолжат не раньше сверки');
      break;
    }
  }
  browser.close();
  console.error(`прогнано кадров: ${ran}`);
  return 0;
}

main().then((rc) => process.exit(rc)).catch((err) => { console.error(`свип встал: ${err.message}`); process.exit(1); });
