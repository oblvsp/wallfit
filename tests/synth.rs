#![allow(clippy::unwrap_used, clippy::expect_used)]
//! Патч-синтез поля внешним бинарём (спека §6) и фолбэк на crossfade
//! (спека §8, строка rc 0: кода возврата у синтезатора нет намеренно).
//!
//! Все тесты вызывают ТОЛЬКО заглушку `tests/fixtures/stubs/texture-synthesis`
//! (R69): настоящий `texture-synthesis` лежит в `PATH` этой машины, а
//! `synth::discover(None)` ищет именно по `PATH`, поэтому тест без явного
//! переопределения ждал бы 17-95 с и менял пиксели. Общий хелпер
//! `stub_render` по умолчанию ставит заведомо несуществующий путь, а
//! настоящую заглушку подставляют только те тесты, которым нужен сам вызов.

mod common;

use std::collections::BTreeMap;
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::sync::{Mutex, MutexGuard};

use image::{Rgba, RgbaImage};
use wallfit::geom::RectPx;
use wallfit::layout::{Layout, Monitor};
use wallfit::render::{content_rect, field_bbox};
use wallfit::synth::{self, SynthConfig};
use wallfit::{Fill, Render, plan_with_layout, render_one, render_with_layout};

use common::{flat_source, stripe_source};

fn stub_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/stubs")
}

/// R72: `cargo test --test synth` гоняет тесты одного файла потоками в ОДНОМ
/// процессе, а `set_var` — общая на весь процесс переменная окружения, которую
/// читает дочерний процесс-заглушка. `nextest` изолирует процессы и сам по
/// себе, но защитный приём один и тот же: мьютекс держит ЛЮБОЙ тест, который
/// либо трогает `TS_STUB_*`, либо запускает заглушку. Причина не в самом
/// `set_var`, а в наследовании окружения дочерним процессом: вызов заглушки из
/// чужого теста дописывает строку в тот же журнал argv, и разбор аргументов
/// съезжает на чужие размеры (в однопроцессном прогоне это воспроизводилось,
/// пока блокировку не получили все пять тестов с запуском подпроцесса).
/// Порядок проверок внутри тестов от сериализации не меняется.
static ENV_LOCK: Mutex<()> = Mutex::new(());

fn env_guard() -> MutexGuard<'static, ()> {
    ENV_LOCK.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
}

/// Опции рендера с заглушкой в качестве синтезатора.
///
/// R69 по умолчанию — несуществующий путь: тесты, которым вызов синтезатора
/// НЕ нужен, обязаны оставаться зелёными и одинаково быстрыми на машине как с
/// установленным `texture-synthesis`, так и без него.
fn stub_render(fill: Fill, shift_mm: (f64, f64), threads: usize) -> Render {
    Render {
        fill,
        shift_mm,
        threads,
        synthesizer: Some(PathBuf::from("/nonexistent/texture-synthesis")),
        ..Render::authors_default()
    }
}

/// Тот же набор, но с коммитнутой заглушкой: только для тестов на сам вызов.
fn with_stub(mut r: Render) -> Render {
    r.synthesizer = Some(stub_dir().join("texture-synthesis"));
    r
}

#[test]
fn argv_order_is_globals_then_generate_then_example() {
    let args = synth::build_args(
        (796, 1280),
        (228, 1280),
        Path::new("example.png"),
        Path::new("out.png"),
        SynthConfig { seed: 7, threads: 1 },
    );
    assert_eq!(
        args,
        [
            "--out", "out.png",
            "--out-size", "228x1280",
            "--in-size", "796x1280",
            "--seed", "7",
            "--threads", "1",
            "--no-progress",
            "generate",
            "example.png",
        ]
    );
}

#[test]
fn default_config_is_single_threaded_and_seed_zero() {
    assert_eq!(SynthConfig::default(), SynthConfig { seed: 0, threads: 1 });
}

#[test]
fn discover_prefers_the_override_and_refuses_a_non_executable() {
    // Явный `--synthesizer` важнее `PATH`, и берётся только исполняемый файл.
    // Случай «override = None» здесь не проверяется: он читает `PATH`, а он
    // машинно-зависимый (R69), и ловится он тестами выше — ни один тест не
    // доходит до `discover(None)` с вердиктом `Patches`.
    assert_eq!(
        synth::discover(Some(&stub_dir().join("texture-synthesis"))),
        Some(stub_dir().join("texture-synthesis"))
    );
    assert_eq!(synth::discover(Some(&stub_dir())), None, "каталог — не программа");
    assert_eq!(
        synth::discover(Some(Path::new("/nonexistent/texture-synthesis"))),
        None
    );
}

#[test]
fn find_bin_wants_an_executable_file() {
    let dir = std::env::temp_dir().join("wallfit-find-bin");
    std::fs::create_dir_all(&dir).expect("tmp");
    let real = dir.join("texture-synthesis");
    std::fs::write(&real, b"#!/bin/sh\nexit 0\n").expect("write");
    std::fs::set_permissions(&real, std::fs::Permissions::from_mode(0o755)).expect("chmod");
    let decoy = dir.join("texture-synthesis.txt");
    std::fs::write(&decoy, b"not a program").expect("write");
    // Второй каталог: файл, который НАЗЫВАЕТСЯ программой, но лежит с режимом
    // 0644. Раньше эта ветка `is_executable` была закрыта только probe-ом вне
    // дерева; имя `texture-synthesis` здесь принципиально — обманка
    // `texture-synthesis.txt` её не проверяет, у неё другой отказ (нет файла).
    let plain_dir = std::env::temp_dir().join("wallfit-find-bin-nonexec");
    std::fs::remove_dir_all(&plain_dir).ok();
    std::fs::create_dir_all(&plain_dir).expect("tmp");
    let plain = plain_dir.join("texture-synthesis");
    std::fs::write(&plain, b"#!/bin/sh\nexit 0\n").expect("write");
    std::fs::set_permissions(&plain, std::fs::Permissions::from_mode(0o644)).expect("chmod");
    // Каждый список — массив из уже существующих PathBuf: `find_bin` берёт
    // `&[PathBuf]`, а `clippy::cloned_ref_to_slice_refs` не даёт плодить
    // `&[dir.clone()]` прямо в аргументе.
    let only_real = [dir.clone()];
    assert_eq!(synth::find_bin(&only_real, "texture-synthesis"), Some(real.clone()));
    assert_eq!(synth::find_bin(&only_real, "texture-synthesis.old"), None);
    // Каталог с 0644-файлом стоит ПЕРВЫМ: пропуск ветки `is_executable` виден
    // по тому, что поиск продолжается и находит годный файл дальше по списку.
    let nonexec_first = [plain_dir.clone(), dir.clone()];
    assert_eq!(
        synth::find_bin(&nonexec_first, "texture-synthesis"),
        Some(real.clone()),
        "0644 — не программа, `find_bin` обязан пропустить её и идти по списку"
    );
    let only_nonexec = [plain_dir.clone()];
    assert_eq!(
        synth::find_bin(&only_nonexec, "texture-synthesis"),
        None,
        "из одного не исполняемого файла собирать бинарь нельзя"
    );
    // Тот же отказ на уровне явного `--synthesizer`: override проверяется тем
    // же `is_executable`, и запускаемый текст не должен становиться бинарём.
    assert_eq!(synth::discover(Some(&plain)), None, "override 0644 — не бинарь");
    // /tmp/wallfit-* после прогона оставаться не должен (гейт 8)
    std::fs::remove_dir_all(&dir).expect("cleanup");
    std::fs::remove_dir_all(&plain_dir).expect("cleanup");
}

#[test]
fn empty_path_finds_nothing() {
    assert_eq!(synth::find_bin(&[], "texture-synthesis"), None);
}

#[test]
fn workdir_is_private_and_removed_on_drop() {
    let (mode, left_behind) = {
        let w = synth::WorkDir::new("test").expect("workdir");
        let m = std::fs::metadata(w.path()).expect("meta").permissions().mode();
        assert!(w.path().exists());
        (m & 0o777, w.path().to_path_buf())
    };
    assert_eq!(mode, 0o700, "каталог синтезатора приватный");
    assert!(!left_behind.exists(), "Drop обязан убрать каталог: {left_behind:?}");
}

#[test]
fn field_bbox_covers_every_margin_and_is_none_when_there_is_no_field() {
    let panel = RectPx { x: 0, y: 0, w: 1024, h: 1280 };
    assert_eq!(field_bbox(RectPx { x: 228, y: 0, w: 796, h: 1280 }, panel), Some(RectPx { x: 0, y: 0, w: 228, h: 1280 }));
    assert_eq!(field_bbox(RectPx { x: 228, y: 200, w: 796, h: 1080 }, panel), Some(RectPx { x: 0, y: 0, w: 1024, h: 1280 }));
    assert_eq!(field_bbox(RectPx { x: 0, y: 0, w: 1024, h: 1280 }, panel), None, "полного содержимого достаточно");
}

// --- вставка синтезированных пикселей и оба фолбэка -------------------------

/// Разбор журнала заглушки ПО ЗАПИСЯМ: строка = один вызов, поля разделены
/// `\x1e`. Раньше тест брал голову первой записи и хвост последней; при
/// фикстуре с двумя панелями с полем такая схема молча проверяла бы разные
/// вызовы, поэтому утверждения идут по каждой записи отдельно.
fn stub_calls(log: &str) -> Vec<Vec<&str>> {
    log.lines().map(|record| record.split('\x1e').collect()).collect()
}

#[test]
fn patches_take_only_the_field_and_ask_for_the_field_size() {
    let _guard = env_guard();
    let argv = std::env::temp_dir().join("wallfit-synth-argv");
    let _ = std::fs::remove_file(&argv);
    std::env::set_var("TS_STUB_ARGV", &argv);
    std::env::set_var("TS_STUB_COLOR", "10,200,30");
    let source = stripe_source("patches-field");
    let out = render_one(&source, &with_stub(stub_render(Fill::Patches, (-150.0, 0.0), 1))).expect("render");
    std::env::remove_var("TS_STUB_ARGV");
    std::env::remove_var("TS_STUB_COLOR");

    let log = std::fs::read_to_string(&argv).expect("stub was called");
    let calls = stub_calls(&log);
    assert_eq!(calls.len(), 1, "у этой раскладки одна панель с полем — один вызов");
    for (n, args) in calls.iter().enumerate() {
        assert_eq!(args[0], "--out", "вызов {n}: глобальные опции до подкоманды");
        assert_eq!(args[1], "out.png", "вызов {n}: путь относительный, cwd — рабочий каталог");
        assert_eq!(args[2], "--out-size", "вызов {n}");
        assert_eq!(args[4], "--in-size", "вызов {n}");
        assert_eq!(args[6], "--seed", "вызов {n}");
        assert_eq!(args[8], "--threads", "вызов {n}");
        assert_eq!(
            &args[args.len() - 3..],
            ["--no-progress", "generate", "example.png"],
            "вызов {n}: пример позиционный после generate"
        );
    }
    assert_eq!(calls[0][3], "569x1280", "просим ровно полосу поля, а не всю панель");
    assert_eq!(calls[0][5], "455x1280", "пример = реальное содержимое панели");

    for x in 0..569 {
        assert_eq!(out.get_pixel(x, 640).0, [10, 200, 30, 255], "поле должно быть синтезировано");
    }
    let baseline = render_one(&source, &stub_render(Fill::Crossfade, (-150.0, 0.0), 1)).expect("cf");
    for x in 569..1024 {
        assert_eq!(out.get_pixel(x, 640), baseline.get_pixel(x, 640), "содержимое трогать нельзя");
    }
    std::fs::remove_file(&argv).ok();
    std::fs::remove_file(&source).ok();
}

#[test]
fn synthesizer_failure_falls_back_to_crossfade_without_failing_the_run() {
    let _guard = env_guard();
    let source = stripe_source("patches-fail");
    std::env::set_var("TS_STUB_FAIL", "1");
    let patches = render_one(&source, &with_stub(stub_render(Fill::Patches, (-150.0, 0.0), 1))).expect("rc 0");
    std::env::remove_var("TS_STUB_FAIL");
    let crossfade = render_one(&source, &stub_render(Fill::Crossfade, (-150.0, 0.0), 1)).expect("cf");
    assert_eq!(patches.as_raw(), crossfade.as_raw(), "сбой синтезатора = каркас crossfade");
    std::fs::remove_file(&source).ok();
}

#[test]
fn missing_binary_keeps_crossfade_and_says_so() {
    let source = stripe_source("patches-missing");
    let o = Render {
        fill: Fill::Patches,
        shift_mm: (-150.0, 0.0),
        synthesizer: Some(PathBuf::from("/nonexistent/texture-synthesis")),
        ..Render::authors_default()
    };
    let with_bad_path = render_one(&source, &o).expect("rc 0");
    let crossfade = render_one(&source, &Render { fill: Fill::Crossfade, ..o }).expect("cf");
    assert_eq!(with_bad_path.as_raw(), crossfade.as_raw());
    std::fs::remove_file(&source).ok();
}

#[test]
fn zero_shift_never_calls_the_synthesizer() {
    let _guard = env_guard();
    let argv = std::env::temp_dir().join("wallfit-synth-argv-none");
    let _ = std::fs::remove_file(&argv);
    std::env::set_var("TS_STUB_ARGV", &argv);
    let source = stripe_source("patches-zero-shift");
    let out = render_one(&source, &with_stub(stub_render(Fill::Patches, (0.0, 0.0), 1)));
    std::env::remove_var("TS_STUB_ARGV");
    assert!(out.is_ok());
    assert!(!argv.exists(), "при пустом поле синтезатор вызывать не за чем");
    std::fs::remove_file(&argv).ok();
    std::fs::remove_file(&source).ok();
}

/// Ручная проверка того, что `patches_arm` не рисует поле там, где панель
/// ушла целиком за источник: такой тайл остаётся чёрным, и рука к нему не
/// вызывается вовсе (R68). Отдельный тест, а не оговорка в комментарии:
/// мутация «вызывать синтезатор и на пустом крое» должна быть поймана.
#[test]
fn a_panel_without_content_stays_black_and_untouched() {
    let _guard = env_guard();
    let source = stripe_source("patches-dead-panel");
    let o = with_stub(stub_render(Fill::Patches, (-300.0, 0.0), 1));
    let out = render_one(&source, &o).expect("rc 0");
    let dead: RgbaImage = image::imageops::crop_imm(&out, 0, 0, 1024, 1280).to_image();
    assert!(
        dead.pixels().all(|p| p.0 == [0, 0, 0, 255]),
        "мёртвая панель при руке Patches обязана остаться непрозрачно чёрной"
    );
    std::fs::remove_file(&source).ok();
}

/// Поле с ДВУХ сторон (слева и сверху) — единственный случай, где охват поля
/// перекрывается с содержимым, и поэтому именно здесь проверяется вырезание
/// вставки по `content`, а не по `bbox` (спека §6: «из ответа берутся только
/// пиксели вне содержимого»).
///
/// Раскладка крошечная и собрана вручную (один монитор 10x10 px при 10x10 мм,
/// источник 20x20 px), потому что проверка чисто геометрическая: `mm_per_px`
/// ровно 0.5, сдвиг (-1, -1) мм даёт окно `[-2, 18)` px по обеим осям,
/// `present` = 18 px и содержимое панели — квадрат (1,1,9,9). Охват поля при
/// этом — вся панель 10x10, то есть мутация «вставлять весь bbox» закрасила бы
/// и содержимое.
#[test]
fn a_two_axis_field_inserts_only_outside_the_content_rect() {
    let _guard = env_guard();
    let layout = Layout {
        width: 10,
        height: 10,
        monitors: vec![Monitor {
            name: "ONE".into(),
            x: 0,
            y: 0,
            w: 10,
            h: 10,
            mm_w: 10.0,
            mm_h: 10.0,
            bezel_mm: 0.0,
        }],
        bezels: BTreeMap::new(),
    };
    let source = flat_source("two-axis-patches", 20, 20);
    let o = with_stub(stub_render(Fill::Patches, (-1.0, -1.0), 1));
    let fits = plan_with_layout((20, 20), &layout, &o).expect("план");
    let content = content_rect(&fits[0]).expect("содержимое");
    assert_eq!(content, RectPx { x: 1, y: 1, w: 9, h: 9 }, "окно [-2,18) по обеим осям");
    assert_eq!(
        field_bbox(content, RectPx { x: 0, y: 0, w: 10, h: 10 }),
        Some(RectPx { x: 0, y: 0, w: 10, h: 10 }),
        "поле слева и сверху: охват — вся панель, поэтому вставка обязана резаться по содержимому"
    );
    let out = render_with_layout(&source, &layout, &o).expect("rc 0");
    // Синтезатор обязан получить охват целиком, а не полосу.
    for (x, y) in [(0u32, 5u32), (5, 0), (0, 0), (9, 0), (0, 9)] {
        assert_eq!(out.get_pixel(x, y).0, [10, 200, 30, 255], "поле на ({x},{y}) не синтезировано");
    }
    // Полоса сверху над колонками содержимого (R57) и полоса слева — это поле;
    // всё, что внутри содержимого, обязано остаться реальными пикселями
    // источника (белый 20x20), а не ответом синтезатора.
    for x in 1..10 {
        for y in 1..10 {
            assert_eq!(
                out.get_pixel(x, y).0,
                [255, 255, 255, 255],
                "содержимое на ({x},{y}) затёрто синтезом: вставка идёт по bbox, а не по полю"
            );
        }
    }
    std::fs::remove_file(&source).ok();
}

// --- устаревший ответ синтезатора ------------------------------------------

/// Рабочий каталог один на весь рендер, а `out.png` перед запуском не
/// удалялся. Синтезатор, который вышел 0 и файл не перезаписал, оставлял в
/// каталоге картинку ПРЕДЫДУЩЕЙ панели; у двух одинаковых мониторов размер
/// полосы совпадает по построению, поэтому проверка размера этого не ловит, и
/// чужие пиксели вставлялись молча.
///
/// Проверка на уровне публичной [`synth::synthesize`] — два вызова в один
/// [`synth::WorkDir`]: короче и честнее синтетической двухпанельной раскладки.
#[test]
fn a_second_call_never_reads_the_previous_panels_out_png() {
    let _guard = env_guard();
    let bin = stub_dir().join("texture-synthesis");
    let work = synth::WorkDir::new("stale").expect("workdir");
    let log = std::env::temp_dir().join(format!("wallfit-synth-stale-{}.argv", std::process::id()));
    let _ = std::fs::remove_file(&log);
    std::env::set_var("TS_STUB_ARGV", &log);
    // Заглушка пишет PNG только в первый вызов, дальше выходит 0 без файла.
    std::env::set_var("TS_STUB_STALE", "1");
    let example: RgbaImage = RgbaImage::from_pixel(4, 4, Rgba([7, 7, 7, 255]));

    std::env::set_var("TS_STUB_COLOR", "1,2,3");
    let first = synth::synthesize(&bin, &example, (4, 3), SynthConfig::default(), work.path());
    std::env::set_var("TS_STUB_COLOR", "9,8,7");
    let second = synth::synthesize(&bin, &example, (4, 3), SynthConfig::default(), work.path());
    std::env::remove_var("TS_STUB_ARGV");
    std::env::remove_var("TS_STUB_STALE");
    std::env::remove_var("TS_STUB_COLOR");

    let first = first.expect("первый вызов обязан вернуть картинку");
    assert_eq!(first.get_pixel(0, 0).0, [1, 2, 3, 255], "первый ответ — цвет первого вызова");
    // Второй вызов обязан упасть на недостающем файле: промах синтезатора —
    // это Err (спека §8), а не чужой растр.
    let stale_pixels: Option<[u8; 4]> = match &second {
        Ok(im) => Some(im.get_pixel(0, 0).0),
        Err(reason) => {
            assert!(reason.contains("не прочитан out.png"), "чужая причина отказа: {reason}");
            None
        }
    };
    assert_eq!(
        stale_pixels, None,
        "второй вызов вернул Ok с пикселями ПЕРВОГО цвета — прочитан out.png предыдущей панели"
    );
    std::fs::remove_file(&log).ok();
}

// --- ответ чужого размера --------------------------------------------------

/// Проверка размера ответа — единственное, что отделяет «предупреждение и
/// rc 0» (спека §8) от паники `get_pixel` в цикле вставки поля: `patches_arm`
/// обходит bbox, а читает из ответа синтезатора.
///
/// Knob `TS_STUB_SIZE` даёт PNG заведомо чужого размера независимо от
/// запрошенного `--out-size`, поэтому заглушка перестаёт слушать просьбу —
/// ровно то, что раньше делали только настоящие сбои версии.
#[test]
fn a_wrong_sized_answer_is_refused_and_the_field_stays_crossfade() {
    let _guard = env_guard();
    let bin = stub_dir().join("texture-synthesis");
    let work = synth::WorkDir::new("wrong-size").expect("workdir");
    std::env::set_var("TS_STUB_SIZE", "12x8");
    std::env::set_var("TS_STUB_COLOR", "10,200,30");

    // Первый кусок собираем до проверок: под мутацией «убрать защиту по
    // размеру» падает именно сквозной прогон, и падает шумно.
    let example: RgbaImage = RgbaImage::from_pixel(4, 4, Rgba([7, 7, 7, 255]));
    let refused = synth::synthesize(&bin, &example, (10, 8), SynthConfig::default(), work.path());
    let source = stripe_source("patches-wrong-size");
    let patches =
        render_one(&source, &with_stub(stub_render(Fill::Patches, (-150.0, 0.0), 1))).expect("rc 0");
    std::env::remove_var("TS_STUB_SIZE");
    std::env::remove_var("TS_STUB_COLOR");
    let crossfade = render_one(&source, &stub_render(Fill::Crossfade, (-150.0, 0.0), 1)).expect("cf");

    let reason = match &refused {
        Err(r) => r.clone(),
        Ok(im) => panic!(
            "ответ 12x8 на запрос 10x8 принят, а не отклонён: {}x{}",
            im.width(),
            im.height()
        ),
    };
    assert!(
        reason.contains("размер выхода 12x8, а просили 10x8"),
        "чужая причина отказа: {reason}"
    );
    assert_eq!(
        patches.as_raw(),
        crossfade.as_raw(),
        "ответ чужого размера = каркас crossfade, а не паника и не чужие пиксели"
    );
    std::fs::remove_file(&source).ok();
}
