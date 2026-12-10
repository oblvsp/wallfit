// Минимальный CDP-клиент. Свой, а не ali-br/cdp.js: тот держит открытый таймер на 150 с
// и не завершается, из-за чего прогон висел в фоне (замер 10.12).
const BASE = process.env.GIGA_CDP || 'http://127.0.0.1:9333';

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export async function attach(filter = 'giga.chat') {
  const pages = (await (await fetch(`${BASE}/json/list`)).json()).filter((t) => t.type === 'page');
  const page = pages.find((t) => decodeURIComponent(t.url).includes(filter)
    || (t.title || '').includes(filter));
  if (!page) {
    throw new Error(`нет вкладки «${filter}»; открыто: ${pages.map((p) => p.url.slice(0, 60)).join(' | ') || 'ничего'}`);
  }
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((ok, err) => { ws.onopen = ok; ws.onerror = () => err(new Error('CDP ws не открылся')); });
  const pending = new Map();
  let seq = 0;
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); }
  };
  const send = (method, params = {}) => new Promise((ok, rej) => {
    const id = ++seq;
    pending.set(id, (msg) => (msg.error
      ? rej(new Error(`${method}: ${JSON.stringify(msg.error).slice(0, 200)}`))
      : ok(msg.result)));
    ws.send(JSON.stringify({ id, method, params }));
    setTimeout(() => { if (pending.has(id)) { pending.delete(id); rej(new Error(`${method} без ответа 60 с`)); } }, 60000);
  });
  await send('Runtime.enable');
  await send('DOM.enable');
  const evaluate = async (expression) => {
    const r = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails) {
      throw new Error(String(r.exceptionDetails.exception?.description || r.exceptionDetails).slice(0, 300));
    }
    return r.result.value;
  };
  return { page, send, evaluate, close: () => ws.close() };
}
