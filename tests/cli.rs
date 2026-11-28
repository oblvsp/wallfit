#![allow(clippy::unwrap_used, clippy::expect_used)]

//! CLI-контракт целиком (спека §7 и §8): каждый код возврата из таблицы
//! достигается ровно одной командой, а не комментарием.
//!
//! Песочница. Каждый тест получает собственный каталог под `/tmp` с меткой
//! процесса И теста: `nextest` изолирует процессы, но `cargo test` гоняет
//! тесты одного файла в потоках одного процесса, и общий каталог стирал бы
//! вывод соседа посреди проверки (R46). Каталог удаляется целиком в `Drop`,
//! поэтому после прогона — зелёного или красного — в `/tmp` не остаётся ни
//! файла, ни самого каталога, а дефолтный `--out wallfit.png`, ежели до него
//! дойдёт, не появляется в дереве исходников.
//!
//! `XDG_CONFIG_HOME` во всех тестах указывает на пустой каталог внутри
//! песочницы: живой `~/.config/wallgen-app/config.json` принадлежит чужому
//! приложению, читается только как фолбэк `--config` и не должен решать
//! исход прогона (решение 7).

use assert_cmd::Command;
use assert_cmd::assert::Assert;
use image::{Rgba, RgbaImage};
use rstest::rstest;
use std::path::{Path, PathBuf};

struct Sandbox(PathBuf);

impl Sandbox {
    fn new(tag: &str) -> Self {
        let dir = std::env::temp_dir().join(format!("wallfit-cli-{}-{}", std::process::id(), tag));
        std::fs::remove_dir_all(&dir).ok();
        std::fs::create_dir_all(&dir).expect("sandbox");
        Sandbox(dir)
    }

    fn path(&self, name: &str) -> PathBuf {
        self.0.join(name)
    }

    /// Пустой `XDG_CONFIG_HOME` внутри песочницы: вместе с ней и убирается.
    fn xdg(&self) -> PathBuf {
        let dir = self.path("xdg");
        std::fs::create_dir_all(&dir).expect("xdg");
        dir
    }
}

impl Drop for Sandbox {
    fn drop(&mut self) {
        std::fs::remove_dir_all(&self.0).ok();
    }
}

fn manifest() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
}

/// Фикстуры — только по абсолютному пути: у новых тестов рабочая директория
/// песочница, где `tests/fixtures/...` нет (решение 7).
fn fixture(name: &str) -> PathBuf {
    manifest().join("tests/fixtures").join(name)
}

/// Каталог заглушки `xrandr` для тестов разрешения раскладки без живого X.
fn stub_bin() -> PathBuf {
    manifest().join("tests/fixtures/stubs")
}

/// Путь как аргумент argv.
fn a(p: &Path) -> &str {
    p.to_str().expect("utf-8 path")
}

/// Хелпер восьми тестов Task 1: `XDG_CONFIG_HOME` изолирован, рабочую
/// директорию НЕ трогаем — они открывают фикстуры относительными путями
/// (решение 7).
fn wallfit(s: &Sandbox) -> Command {
    let mut c = Command::cargo_bin("wallfit").expect("binary builds");
    c.env("XDG_CONFIG_HOME", s.xdg());
    c
}

/// Хелпер новых тестов: рабочая директория — песочница, вывод тоже там.
fn run(s: &Sandbox) -> Command {
    let mut c = wallfit(s);
    c.current_dir(&s.0);
    c
}

/// Белый вход 1786x680 = стол 893x340 мм ровно по 0.5 мм/px. Размер выбран не
/// на глаз: cover-окно совпадает с источником по обеим осям, поэтому на
/// cover-масштабе любой ненулевой `--shift` уже отказ (тесты rc 8), а нужный
/// апскейл 1.896 укладывается в потолок 2.0. Содержимое кадра продукт больше
/// не измеряет, поэтому цвет не решает ничего.
fn white(s: &Sandbox, name: &str) -> PathBuf {
    let p = s.path(name);
    RgbaImage::from_pixel(1786, 680, Rgba([255, 255, 255, 255])).save(&p).expect("save");
    p
}

fn stdout(o: &Assert) -> String {
    String::from_utf8_lossy(&o.get_output().stdout).into_owned()
}

fn stderr(o: &Assert) -> String {
    String::from_utf8_lossy(&o.get_output().stderr).into_owned()
}

/// Размер записанного растра.
fn dims(p: &Path) -> (u32, u32) {
    let im = image::open(p).expect("decode").to_rgba8();
    (im.width(), im.height())
}

// ---------------------------------------------------------------- базовое, Task 1

#[test]
fn version_exits_zero_without_any_io() {
    let s = Sandbox::new("version");
    wallfit(&s).arg("--version").assert().success().code(0);
}

#[test]
fn help_exits_zero() {
    let s = Sandbox::new("help");
    wallfit(&s).arg("--help").assert().code(0);
}

#[test]
fn unknown_flag_is_usage_code_2() {
    let s = Sandbox::new("unknown-flag");
    wallfit(&s).arg("--nonsense").assert().code(2);
}

/// Голый вызов без подкоманды обязан быть usage-ошибкой, а не тихим нулём:
/// `Cli.cmd` делается обязательным (решение 9, закрывает припаркованный
/// пункт Task 12).
#[test]
fn bare_invocation_is_usage_code_2() {
    let s = Sandbox::new("bare");
    wallfit(&s).assert().code(2);
}

#[test]
fn missing_input_is_io_code_6() {
    let s = Sandbox::new("missing-io");
    wallfit(&s)
        .args(["fit", "-i", "/nonexistent/photo.jpg", "--monitors", "tests/fixtures/layout.json"])
        .assert()
        .code(6);
}

#[test]
fn bad_monitors_file_is_config_code_3() {
    let s = Sandbox::new("bad-monitors");
    let got = wallfit(&s)
        .args(["fit", "-i", "tests/fixtures/1x1.png", "--monitors", "tests/fixtures/broken.json"])
        .assert()
        .code(3);
    // rc=3 дают и ConfigInvalid, и BezelOutOfRange: по одному коду не понять,
    // что отвергнут именно битый JSON. Сообщение ConfigInvalid начинается с пути.
    assert!(
        stderr(&got).contains("invalid config tests/fixtures/broken.json"),
        "stderr: {}",
        stderr(&got)
    );
}

// Порядок проверок сцены `fit` (спека §8): раскладка читается раньше входа,
// поэтому битая раскладка даёт rc=3 даже когда `-i` указывает в никуда. Эта
// пара к `missing_input_is_io_code_6` и закрепляет порядок.
#[test]
fn bad_monitors_file_outranks_missing_input() {
    let s = Sandbox::new("order");
    let got = wallfit(&s)
        .args([
            "fit",
            "-i",
            "/nonexistent/photo.jpg",
            "--monitors",
            "tests/fixtures/broken.json",
        ])
        .assert()
        .code(3);
    assert!(
        stderr(&got).contains("invalid config tests/fixtures/broken.json"),
        "stderr: {}",
        stderr(&got)
    );
}

// Позитивный контроль к rc-тестам сцены `fit`: валидная раскладка и
// существующий вход обязаны дать 0, иначе rc=3 и rc=6 зелёные на том, что
// `fit` вообще ничего не читает.
//
// Решение 6: с настоящим рендером прежний вход `1x1.png` дал бы rc 8
// (`SourceTooSmall`), поэтому контроль берёт кадр размера стола. Цвет был
// важен, пока в продукте жил гейт читаемости; после 15.11 (R156) он не решает
// ничего, и rc 0 остаётся нулём без всяких лечебных флагов.
#[test]
fn valid_monitors_and_existing_input_exit_zero() {
    let s = Sandbox::new("positive-control");
    let src = white(&s, "control.png");
    let out = s.path("control-out.png");
    wallfit(&s)
        .args([
            "fit",
            "-i",
            a(&src),
            "--monitors",
            "tests/fixtures/layout.json",
            "--out",
            a(&out),
        ])
        .assert()
        .code(0);
    assert!(out.exists(), "rc 0 обязан оставить холст");
    assert_eq!(dims(&out), (2944, 1280), "канвас = bounding box раскладки");
}

#[test]
fn xrandr_missing_without_monitors_exits_7() {
    let s = Sandbox::new("no-xrandr");
    let empty = s.path("empty-bin");
    std::fs::create_dir_all(&empty).expect("empty bin dir");
    wallfit(&s).arg("probe").env("PATH", &empty).assert().code(7);
}

// ------------------------------------------------------------------ rc 2, usage

/// `--focus` и `--gravity` взаимоисключающие (спека §7). Контроль «каждый
/// флаг по отдельности рендерит» обязателен: без него тест проходил бы и на
/// «неизвестный флаг» — clap тоже отдаёт 2.
#[test]
fn focus_and_gravity_are_mutually_exclusive() {
    let s = Sandbox::new("focus-gravity");
    let (src, out, layout) = (white(&s, "src.png"), s.path("out.png"), fixture("layout.json"));
    let (src, out, layout) = (a(&src), a(&out), a(&layout));
    for solo in [&["--focus", "0.5,0.5"][..], &["--gravity", "center"][..]] {
        let mut args = vec!["fit", "-i", src, "--monitors", layout, "--out", out];
        args.extend_from_slice(solo);
        run(&s).args(&args).assert().code(0);
    }
    run(&s)
        .args([
            "fit", "-i", src, "--monitors", layout, "--out", out, "--focus", "0.5,0.5",
            "--gravity", "center",
        ])
        .assert()
        .code(2);
}

// ------------------------------------------------------------------ rc 3, конфиг

#[test]
fn bad_bezels_value_is_config_error() {
    let s = Sandbox::new("bezel-wide");
    let src = white(&s, "src.png");
    let got = run(&s)
        .args([
            "fit",
            "-i",
            a(&src),
            "--monitors",
            a(&fixture("layout.json")),
            "--bezels",
            "HDMI-0=wide",
        ])
        .assert()
        .code(3);
    assert!(stderr(&got).contains("HDMI-0=wide"), "stderr: {}", stderr(&got));
}

/// Решение 3: `--bezels` на пути `--monitors` обязан заново проходить
/// валидацию рамки 0..=40 мм. Иначе `HDMI-0=45` дал бы rc 0, потому что
/// файл-раскладка уже проверен, а карта рамок сама по себе геометрию не
/// определяет.
#[test]
fn bezel_above_forty_is_out_of_range() {
    let s = Sandbox::new("bezel-45");
    let src = white(&s, "src.png");
    run(&s)
        .args([
            "fit",
            "-i",
            a(&src),
            "--monitors",
            a(&fixture("layout.json")),
            "--bezels",
            "HDMI-0=45",
        ])
        .assert()
        .code(3);
    assert!(!s.path("wallfit.png").exists(), "при rc 3 файла на диске нет");
}

/// `--focus u,v` обязан лежать в [0,1] (спека §7); вне отрезка это ошибка
/// конфигурации, а не «молча большой сдвиг».
#[test]
fn focus_outside_the_unit_interval_is_config_error() {
    let s = Sandbox::new("focus-range");
    let src = white(&s, "src.png");
    run(&s)
        .args([
            "fit",
            "-i",
            a(&src),
            "--monitors",
            a(&fixture("layout.json")),
            "--focus",
            "2,0",
        ])
        .assert()
        .code(3);
}

/// Численное доказательство решения 3: на пути `--monitors` флаг обязан
/// писать в `Monitor.bezel_mm`, а не только в карту `layout.bezels`. Лист
/// `--preview` (Task 14) читает рамку из поля монитора, поэтому его размер и
/// есть наблюдаемое свидетельство того, что флаг не проигнорирован.
#[test]
fn bezels_flag_overrides_the_monitor_field_on_the_monitors_path() {
    let s = Sandbox::new("bezel-override");
    let src = white(&s, "src.png");
    let (out, sheet, layout) = (s.path("out.png"), s.path("preview.png"), fixture("layout.json"));
    let base = [
        "fit",
        "-i",
        a(&src),
        "--monitors",
        a(&layout),
        "--out",
        a(&out),
        "--preview",
        a(&sheet),
    ];
    // Стол 893x340 мм, рамки 20 и 5 мм, максимум 20: лист (893 + 2*20)*4 =
    // 3732 на (340 + 2*20)*4 = 1520.
    run(&s).args(base).assert().code(0);
    assert_eq!(dims(&sheet), (3732, 1520), "без флага рамки берутся из файла");
    std::fs::remove_file(&sheet).expect("лист стёрт перед вторым прогоном");
    // С `--bezels HDMI-0=0` курсор сдвигается: стол становится 873x340 мм,
    // максимальная рамка 5 мм, лист (873 + 10)*4 = 3532 на (340 + 10)*4 = 1400.
    let mut args = base.to_vec();
    args.extend_from_slice(&["--bezels", "HDMI-0=0"]);
    run(&s).args(&args).assert().code(0);
    assert_eq!(
        dims(&sheet),
        (3532, 1400),
        "`--bezels` обязан перезаписать поле монитора, а не карту"
    );
}

// ------------------------------------------------------------------ rc 4, геометрия

/// Белый вход 4465x1700 = ровно в 2.5 раза больше `white` по обеим осям.
/// Размер не на глаз: на столе из трёх панелей (1281.3x355.0 мм) вход
/// `white` даёт отказ двери апскейла «need 2.72x», а тесты двери холста
/// обязаны доходить до неё, а не спотыкаться о размер кадра. С 2.5-кратным
/// запасом апскейл выходит 1.09x — под потолком 2.00, но не впритык.
fn white_wide(s: &Sandbox, name: &str) -> PathBuf {
    let p = s.path(name);
    RgbaImage::from_pixel(4465, 1700, Rgba([255, 255, 255, 255])).save(&p).expect("save");
    p
}

/// Раскладка стола с добавленным справа LG Flatron L1933S: 1280x1024 в
/// (2944, 197), рамка 7 мм. `y = 197` — не круглое число, а ближайшее целое,
/// дающее 50 мм ниже DP-2 (плотность эталона 1280/338 px/mm).
fn three_monitors(s: &Sandbox, width: u32) -> PathBuf {
    let text = std::fs::read_to_string(fixture("three-monitors-l1933s.json")).expect("читается");
    let from = "\"width\": 4224";
    assert!(text.contains(from), "фикстура изменилась, тест надо переписать");
    let file = s.path(&format!("three-{width}.json"));
    std::fs::write(&file, text.replace(from, &format!("\"width\": {width}"))).expect("save");
    file
}

/// Панель вылезает за заявленный холст — это отказ, а не молчаливый обрез.
/// До двери `--monitors` с `width: 3000` писал PNG 3000x1280, в котором из
/// третьего монитора оставалось 56 пикселей из 1280, и rc был 0.
#[test]
fn monitors_file_clipping_a_panel_exits_4_and_writes_no_file() {
    let s = Sandbox::new("clip-4");
    let src = white_wide(&s, "src.png");
    let layout = three_monitors(&s, 3000);
    let out = s.path("out.png");
    let o = run(&s)
        .args(["fit", "-i", a(&src), "--monitors", a(&layout), "--out", a(&out)])
        .assert()
        .code(4);
    assert!(!out.exists(), "при rc 4 обрезанного файла быть не должно");
    assert!(stderr(&o).contains("4224"), "в отказе обязан быть нужный холст: {}", stderr(&o));
}

/// Позитивный контроль к двери выше: та же раскладка с честным холстом
/// обязана отдавать картинку размером с объединение панелей.
#[test]
fn three_monitor_layout_renders_the_whole_union() {
    let s = Sandbox::new("three-ok");
    let src = white_wide(&s, "src.png");
    let layout = three_monitors(&s, 4224);
    let out = s.path("out.png");
    run(&s)
        .args(["fit", "-i", a(&src), "--monitors", a(&layout), "--out", a(&out)])
        .assert()
        .code(0);
    assert_eq!(dims(&out), (4224, 1280));
}

/// Стол стал шире на 388 мм, и прежний вход перестаёт его покрыть: тот же
/// `white` (1786x680, под стол 893 мм) на трёх панелях обязан отказываться
/// дверью апскейла с числом 2.72, а не тихо растягивать кадр.
#[test]
fn three_monitor_desk_refuses_the_two_monitor_source_by_upscale() {
    let s = Sandbox::new("three-ups");
    let src = white(&s, "src.png");
    let layout = three_monitors(&s, 4224);
    let out = s.path("out.png");
    let o = run(&s)
        .args(["fit", "-i", a(&src), "--monitors", a(&layout), "--out", a(&out)])
        .assert()
        .code(8);
    assert!(stderr(&o).contains("2.72"), "число апскейла обязано быть в отказе: {}", stderr(&o));
    assert!(
        stderr(&o).contains("upscale limited by "),
        "отказ обязан называть, что связало масштаб: {}",
        stderr(&o)
    );
    assert!(!out.exists(), "при rc 8 файла быть не должно");
}

// ------------------------------------------------------------------ rc 5, декод

/// Битый растр — это `ImageDecode` (rc 5), а не «нет файла» (rc 6): коды
/// §8 обязан различать и вызывающий скрипт.
#[test]
fn corrupt_input_is_decode_code_5() {
    let s = Sandbox::new("corrupt");
    let src = s.path("corrupt.png");
    // PNG-магик есть, формата нет: декодер падает на первом же чанке.
    std::fs::write(&src, b"\x89PNG\r\n\x1a\ntruncated-by-test").expect("save");
    run(&s)
        .args(["fit", "-i", a(&src), "--monitors", a(&fixture("layout.json"))])
        .assert()
        .code(5);
}

#[test]
fn missing_input_is_io_error() {
    let s = Sandbox::new("io6");
    run(&s)
        .args([
            "fit",
            "-i",
            "/nonexistent/photo.png",
            "--monitors",
            a(&fixture("layout.json")),
            "--out",
            a(&s.path("unused.png")),
        ])
        .assert()
        .code(6);
    assert!(!s.path("unused.png").exists());
    assert!(!s.path("wallfit.png").exists(), "дефолтный out не пишется вовсе");
}

// ------------------------------------------------------------------ rc 7, xrandr

#[test]
fn probe_without_xrandr_and_without_monitors_exits_7() {
    let s = Sandbox::new("no-xrandr-7");
    let empty = s.path("empty-bin");
    std::fs::create_dir_all(&empty).expect("каталог без бинарей");
    run(&s).args(["probe"]).env("PATH", &empty).assert().code(7);
    // Та же строка §8 для сцены `fit`: раскладка разрешается раньше входа,
    // поэтому отсутствующий `xrandr` виден даже при существующем `-i`.
    run(&s)
        .args(["fit", "-i", a(&fixture("1x1.png"))])
        .env("PATH", &empty)
        .assert()
        .code(7);
}

// ------------------------------------------------------------------ rc 8, вход мал

#[test]
fn one_pixel_source_is_too_small() {
    let s = Sandbox::new("1x1");
    run(&s)
        .args(["fit", "-i", a(&fixture("1x1.png")), "--monitors", a(&fixture("layout.json"))])
        .assert()
        .code(8);
    assert!(!s.path("wallfit.png").exists(), "при rc 8 файла на диске нет");
}

// ------------------------------------------------- rc 8: кадр не накрывает стол

/// Кадрирование из редактора (`--mm-per-px` крупнее cover-правила) больше не
/// рисует полосы: стол вне фото — отказ, и текст обязан назвать минимальный
/// масштаб, при котором кадр ещё накрывает стол целиком.
#[test]
fn framing_smaller_than_the_desk_exits_8_and_names_the_minimum_scale() {
    let s = Sandbox::new("not-covered");
    let (src, out, layout) = (white(&s, "src.png"), s.path("nocover.png"), fixture("layout.json"));
    std::fs::remove_file(&out).ok();
    let got = run(&s)
        .args([
            "fit", "-i", a(&src), "--monitors", a(&layout), "--out", a(&out), "--focus", "0,0",
            "--mm-per-px", "0.48",
        ])
        .assert()
        .code(8);
    let err = stderr(&got);
    // 893 - 1786*0.48 = 35.72 мм справа.
    assert!(err.contains("35.7 mm"), "провал в мм в тексте: {err}");
    assert!(err.contains("--mm-per-px >= 0.500"), "минимум масштаба в тексте: {err}");
    assert!(!out.exists(), "при rc 8 файла на диске нет");
}

/// `--shift` наружу из кадра — тот же отказ: при cover-окне равном кадру сдвиг
/// на 60 мм оставляет 60 мм стола без фото.
#[test]
fn a_shift_beyond_the_photo_exits_8() {
    let s = Sandbox::new("shift-out");
    let (src, out, layout) = (white(&s, "src.png"), s.path("shift.png"), fixture("layout.json"));
    std::fs::remove_file(&out).ok();
    let got = run(&s)
        .args([
            "fit", "-i", a(&src), "--monitors", a(&layout), "--out", a(&out), "--shift", "-60,0",
        ])
        .assert()
        .code(8);
    let err = stderr(&got);
    assert!(err.contains("60.0 mm"), "провал = сам сдвиг: {err}");
    // (0.5*893 + 60) / (0.5*1786) = 0.5671 мм/px
    assert!(err.contains("--mm-per-px >= 0.5671"), "минимум масштаба в тексте: {err}");
    assert!(!out.exists(), "при rc 8 файла на диске нет");
}

// ------------------------------------------------------------- мёртвые флаги

/// Достройка поля снята совсем, поэтому её рычаги — неизвестные аргументы:
/// usage-ошибка rc 2, а не rc 3 и не тихий rc 0 с прежним смыслом.
#[rstest]
#[case("--fill")]
#[case("--threshold-mm")]
#[case("--synthesizer")]
#[case("--seed")]
#[case("--threads")]
#[case("--scrim")]
#[case("--icon-zone")]
#[case("--allow-icon-conflict")]
fn removed_field_filling_flags_are_usage_errors(#[case] flag: &str) {
    let s = Sandbox::new(&format!("removed{flag}"));
    let (src, out, layout) = (white(&s, "src.png"), s.path("removed.png"), fixture("layout.json"));
    std::fs::remove_file(&out).ok();
    let got = run(&s)
        .args(["fit", "-i", a(&src), "--monitors", a(&layout), "--out", a(&out), flag, "0"])
        .assert()
        .code(2);
    let err = stderr(&got);
    // Не «invalid value», а именно неизвестный аргумент: флаг снят, а не
    // сменил допустимые значения.
    assert!(err.contains("unexpected argument"), "usage-ошибка про сам флаг: {err}");
    assert!(err.contains(flag), "usage-ошибка обязана назвать флаг: {err}");
    assert!(!out.exists(), "на usage-ошибке растр не пишется");
}

/// Отчёт больше ничего не измеряет в зоне иконок: ни строки `quality`, ни
/// `zone`/`quality`/`fill` в `--json`.
#[test]
fn the_report_has_no_icon_zone_and_no_fill_verdict() {
    let s = Sandbox::new("no-zone");
    let (src, out, layout) = (white(&s, "src.png"), s.path("nozone.png"), fixture("layout.json"));
    std::fs::remove_file(&out).ok();
    let got = run(&s)
        .args(["fit", "-i", a(&src), "--monitors", a(&layout), "--out", a(&out)])
        .assert()
        .code(0);
    let text = stdout(&got);
    assert!(text.contains("canvas"), "таблица остаётся таблицей: {text}");
    assert!(!text.contains("quality"), "строки замера больше нет: {text}");
    assert!(!text.contains("icon"), "про зону иконок не пишут: {text}");
    assert!(!text.contains("fill"), "вердикта достройки больше нет: {text}");
    assert_eq!(stderr(&got), "", "нелегальный контраст больше не предупреждает: {}", stderr(&got));

    let got = run(&s)
        .args(["fit", "-i", a(&src), "--monitors", a(&layout), "--out", a(&out), "--json"])
        .assert()
        .code(0);
    let v: serde_json::Value = serde_json::from_str(&stdout(&got)).expect("json");
    for key in ["zone", "zone_host", "quality"] {
        assert!(v.get(key).is_none(), "в верхнем уровне `--json` нет поля `{key}`: {v}");
    }
    assert!(v["panels"][0].get("fill").is_none(), "у панели нет поля `fill`: {}", v["panels"][0]);
    assert_eq!(v["panels"][0]["name"], "HDMI-0", "панели остаются панелями");
}

// ------------------------------------------------------------------ вывод

#[test]
fn json_reports_the_desk_and_the_two_source_rects() {
    let s = Sandbox::new("json");
    let (src, out, layout) = (white(&s, "src.png"), s.path("json.png"), fixture("layout.json"));
    let got = run(&s)
        .args([
            "fit", "-i", a(&src), "--monitors", a(&layout), "--focus", "0,0", "--mm-per-px", "0.5",
            "--out", a(&out), "--json",
        ])
        .assert()
        .code(0);
    let text = stdout(&got);
    let v: serde_json::Value = serde_json::from_str(&text).expect("json");
    assert_eq!(v["canvas"]["w"], 2944, "канвас — объект {{w, h}} (решение 4)");
    assert_eq!(v["canvas"]["h"], 1280);
    assert_eq!(v["desk"]["width_mm"], 893.0);
    assert_eq!(v["desk"]["height_mm"], 340.0);
    assert_eq!(v["panels"][0]["name"], "HDMI-0");
    assert_eq!(v["panels"][0]["dst"]["w"], 1024);
    // Два прямоугольника источника: inv = 1/0.5 = 2 px/мм ровно, поэтому
    // числа бит-в-бит, а не «примерно»: 270x340 мм и 598x336 мм плюс 295 мм
    // до DP-2 (270 мм экрана и 25 мм мёртвой полосы) и 4 мм вертикального
    // смещения низкой панели.
    assert_eq!(v["panels"][0]["src"]["x"], 0.0);
    assert_eq!(v["panels"][0]["src"]["y"], 0.0);
    assert_eq!(v["panels"][0]["src"]["w"], 540.0);
    assert_eq!(v["panels"][0]["src"]["h"], 680.0);
    assert_eq!(v["panels"][1]["src"]["x"], 590.0);
    assert_eq!(v["panels"][1]["src"]["y"], 8.0);
    assert_eq!(v["panels"][1]["src"]["w"], 1196.0);
    assert_eq!(v["panels"][1]["src"]["h"], 672.0);
    // Решение 10: деления guard'ятся, но на законном входе обязаны быть
    // числами, а не null.
    assert!(v["panels"][0]["px_per_mm"][0].as_f64().unwrap() > 3.79);
    assert!(v["panels"][0]["px_per_mm"][0].as_f64().unwrap() < 3.80);
    assert_eq!(v["out"], a(&out));
    assert!(!text.contains("icon"), "при --json таблица в stdout не печатается");
}

/// `--mm-per-px`: масштаб из редактора, а не из cover-правила.
///
/// Крупнее cover-числа — кадрирование: окно меньше кадра, стол накрывается
/// целиком, и прямоугольники источника уезжают вместе с `--focus`. Мельче —
/// отказ rc 8, его закрепляет
/// `framing_smaller_than_the_desk_exits_8_and_names_the_minimum_scale`,
/// поэтому здесь только две легальные ветки: паритет с cover и обрезка.
#[test]
fn explicit_mm_per_px_crops_a_smaller_window_out_of_the_frame() {
    let s = Sandbox::new("mm-per-px");
    let (src, out, layout) = (white(&s, "src.png"), s.path("mmpp.png"), fixture("layout.json"));
    let fit = |extra: &[&str]| -> serde_json::Value {
        let mut cmd = run(&s);
        cmd.args(["fit", "-i", a(&src), "--monitors", a(&layout), "--out", a(&out), "--json"]);
        cmd.args(extra);
        serde_json::from_str(&stdout(&cmd.assert().code(0))).expect("json")
    };
    // Ровно cover-число кадра (893/1786 = 0.5) обязано дать тот же отчёт, что
    // и `None`: явный масштаб не должен двигать окно относительно кадра.
    assert_eq!(fit(&[]), fit(&["--mm-per-px", "0.5"]), "Some(cover) разошёлся с None");
    let crop = fit(&["--focus", "0,0", "--mm-per-px", "1.0", "--allow-upscale", "4"]);
    // 1.0 мм/px: окно 893x340 px, то есть половина кадра в его левом верхнем
    // углу. Потолок 4 поднят, потому что 1.0 мм/px растягивает источник
    // сильнее штатных 2.0.
    assert_eq!(crop["canvas"]["w"], 2944, "канвас от масштаба не зависит");
    assert_eq!(crop["canvas"]["h"], 1280);
    for (panel, want) in [(0, [0.0, 0.0, 270.0, 340.0]), (1, [295.0, 4.0, 598.0, 336.0])] {
        for (key, w) in ["x", "y", "w", "h"].iter().zip(want) {
            assert_eq!(crop["panels"][panel]["src"][key], w, "панель {panel}, src.{key}");
        }
    }
}

#[rstest]
#[case("0")]
#[case("-1")]
#[case("nan")]
fn explicit_mm_per_px_refuses_a_dead_scale(#[case] value: &str) {
    // Тег в имени каталога: rstest гоняет кейсы в параллель, а `Sandbox::new`
    // сносит чужой каталог с тем же тегом — соседство давало rc 5/6 вместо
    // проверяемого rc 3.
    let s = Sandbox::new(&format!("mm-per-px-bad-{value}"));
    let (src, out, layout) = (white(&s, "src.png"), s.path("bad.png"), fixture("layout.json"));
    let got = run(&s)
        .args([
            "fit", "-i", a(&src), "--monitors", a(&layout), "--out", a(&out), "--mm-per-px", value,
        ])
        .assert()
        .code(3);
    assert!(stderr(&got).contains("--mm-per-px"), "отказ обязан назвать флаг: {}", stderr(&got));
    assert!(!out.exists(), "на rc 3 растр не пишется");
}

#[test]
fn table_lists_both_monitors_and_their_source_rects() {
    let s = Sandbox::new("table");
    let (src, out, layout) = (white(&s, "src.png"), s.path("table.png"), fixture("layout.json"));
    let got = run(&s)
        .args(["fit", "-i", a(&src), "--monitors", a(&layout), "--out", a(&out)])
        .assert()
        .code(0);
    let text = stdout(&got);
    // Кадр ровно по cover-правилу (0.5 мм/px): строки панели обязаны совпасть
    // с `--json` побитово, потому что печатаются из одного `Report`.
    for want in [
        "canvas   2944x1280   desk 893.0x340.0 mm",
        "HDMI-0   canvas 1024x1280 at 0,0   src 0.0,0.0 540.0x680.0",
        "DP-2     canvas 1920x1080 at 1024,200   src 590.0,8.0 1196.0x672.0",
    ] {
        assert!(text.contains(want), "в таблице нет строки {want:?}: {text}");
    }
    assert!(text.contains("out      "), "путь записи последней строкой: {text}");
}

#[test]
fn preview_flag_writes_the_desk_frame() {
    let s = Sandbox::new("preview");
    let (src, out, layout) = (white(&s, "src.png"), s.path("p.png"), fixture("layout.json"));
    let sheet = s.path("p-preview.png");
    run(&s)
        .args([
            "fit", "-i", a(&src), "--monitors", a(&layout), "--out", a(&out), "--preview", a(&sheet),
        ])
        .assert()
        .code(0);
    assert_eq!(dims(&sheet), (3732, 1520), "лист = стол плюс корпуса при 4 px/мм");
}

#[test]
fn probe_with_stub_xrandr_prints_the_layout_and_writes_monitors() {
    let s = Sandbox::new("probe-stub");
    let file = s.path("probed.json");
    let (src, out) = (white(&s, "src.png"), s.path("round.png"));
    std::fs::remove_file(&file).ok();
    let got = run(&s)
        .args(["probe", "-o", a(&file)])
        .env("PATH", stub_bin())
        .env("XRANDR_STUB", "list")
        .assert()
        .code(0);
    let text = stdout(&got);
    // Решение 5: числа сверены с фактическим разбором заглушки. Строка
    // `1024/270x1280/340` даёт mm_w 270, mm_h 340, и panel_mm их не меняет
    // (direct = 1.0075 внутри допуска 0.03), поэтому лист печатает
    // «270.0x340.0»; DP-2 — свои 598.0x336.0.
    for want in [
        "HDMI-0",
        "270.0x340.0",
        "598.0x336.0",
        "2944x1280",
        "bezel 0.0 mm",
    ] {
        assert!(text.contains(want), "в выводе пробы нет {want:?}: {text}");
    }
    assert!(file.exists(), "`-o` обязан записать раскладку");
    // Round-trip: записанное читается тем же инструментом без ручных правок.
    let round = run(&s)
        .args([
            "fit", "-i", a(&src), "--monitors", a(&file), "--out", a(&out),
        ])
        .assert()
        .code(0);
    assert!(stdout(&round).contains("HDMI-0"), "таблица обязана назвать монитор");
}

/// §7 обещает `probe --json`, и он обязан печатать ту же
/// геометрию, что и таблица: числа взяты из фактического
/// вывода заглушки (решение 5), а не пересчитаны вручную.
/// Стол 868 мм при рамках 0 против 893 мм у фикстуры с рамками
/// 20+5 — пара, которая доказывает, что рамка входит в стол,
/// а не только печатается справа.
#[test]
fn probe_json_prints_the_same_geometry_as_the_table() {
    let s = Sandbox::new("probe-json");
    let got = run(&s)
        .args(["probe", "--json"])
        .env("PATH", stub_bin())
        .env("XRANDR_STUB", "list")
        .assert()
        .code(0);
    let text = stdout(&got);
    let v: serde_json::Value = serde_json::from_str(&text).expect("вывод пробы — json");
    assert_eq!(v["canvas"]["w"], 2944);
    assert_eq!(v["canvas"]["h"], 1280);
    assert_eq!(v["desk"]["width_mm"], 868.0, "стол без рамок = 270 + 598");
    assert_eq!(v["desk"]["height_mm"], 340.0);
    assert_eq!(v["monitors"][0]["name"], "HDMI-0");
    assert_eq!(v["monitors"][0]["mm"][0], 270.0);
    assert_eq!(v["monitors"][0]["mm"][1], 340.0);
    assert_eq!(v["monitors"][0]["bezel_mm"], 0.0);
    assert_eq!(v["monitors"][1]["mm"][0], 598.0);
    assert_eq!(v["monitors"][1]["mm"][1], 336.0);
    assert_eq!(v["monitors"][1]["x"], 1024);
    assert_eq!(v["monitors"][1]["y"], 200);
    // Плотность — та же формула, что у `desk::px_per_mm`.
    assert_eq!(v["monitors"][0]["px_per_mm"][0].as_f64(), Some(1024.0 / 270.0));
    assert_eq!(v["monitors"][1]["px_per_mm"][1].as_f64(), Some(1080.0 / 336.0));
    assert!(!text.contains("bezel 0.0 mm"), "при --json таблица не печатается: {text}");
}

/// Редактор раскладки (`tools/wallfit-desk.html`) рисует стойку по мм, но
/// `probe --json` до этого отдавал только размеры панелей в мм и их канвас в
/// пикселях — положение (`left_mm`/`top_mm`) оставалось внутри
/// `desk::desk_geometry`. Пересчитывать его в JS означало бы второй источник
/// правды про безели и вертикальное выравнивание, поэтому числа приходят от
/// CLI. Порядок здесь — канвас `(x, y)`, как у `desk.panels`, а не как у
/// `monitors[]`: это геометрия стола, а не вывод xrandr.
#[test]
fn probe_json_reports_panel_mm_rects_in_desk_space() {
    let s = Sandbox::new("probe-mm-rect");
    let got = run(&s)
        .args(["probe", "--json", "--monitors", a(&fixture("layout.json"))])
        .assert()
        .code(0);
    let text = stdout(&got);
    let v: serde_json::Value = serde_json::from_str(&text).expect("вывод пробы — json");
    let p = &v["desk"]["panels"];
    assert_eq!(p.as_array().map(Vec::len), Some(2), "панели стола: {text}");
    assert_eq!(p[0]["name"], "HDMI-0", "первая панель — по канвасу (0,0)");
    assert_eq!(
        p[0]["mm_rect"].as_array().map(|r| r.iter().map(serde_json::Value::as_f64).collect::<Vec<_>>()),
        Some(vec![Some(20.0), Some(0.0), Some(270.0), Some(340.0)]),
        "корпус слева даёт отступ = рамка 20 мм"
    );
    assert_eq!(p[0]["canvas"]["w"], 1024);
    assert_eq!(
        p[1]["mm_rect"].as_array().map(|r| r.iter().map(serde_json::Value::as_f64).collect::<Vec<_>>()),
        Some(vec![Some(315.0), Some(4.0), Some(598.0), Some(336.0)]),
        "зазор между картинками = 20 + 5 = 25 мм, верх выровнен по нижнему краю канваса"
    );
    assert_eq!(p[1]["canvas"]["x"], 1024);
    assert_eq!(p[1]["canvas"]["y"], 200);
    // Инвариант, на который опирается редактор: из прямоугольников панелей
    // обязан сойтись габарит стола, а не только напечататься сверху.
    let left = p[0]["mm_rect"][0].as_f64().unwrap() + p[0]["mm_rect"][2].as_f64().unwrap();
    assert_eq!(v["desk"]["width_mm"], 893.0);
    assert_eq!(left - p[0]["mm_rect"][0].as_f64().unwrap(), 270.0);
    assert_eq!(p[1]["mm_rect"][0].as_f64().unwrap() - left, 25.0, "щель между экранами");
}

/// Рамка вне 0..=40 мм обязана отвергаться и на живом `xrandr`, а не только
/// на пути `--monitors` (решение 101). До фикса `layout::detect` применял
/// значение из карты без проверки, поэтому `probe` возвращал rc 0 и по `-o`
/// писал файл, который его собственный читатель `--monitors` отвергает как
/// rc 3 — инструмент порождал конфиг, который сам же не умеет читать.
#[test]
fn bezel_above_forty_is_out_of_range_on_the_live_xrandr_path() {
    let s = Sandbox::new("bezel-live");
    let src = white(&s, "src.png");
    let probe = |args: &[&str], code: i32| {
        run(&s)
            .args(args)
            .env("PATH", stub_bin())
            .env("XRANDR_STUB", "list")
            .assert()
            .code(code);
    };
    probe(&["probe", "--bezels", "HDMI-0=45"], 3);
    probe(&["probe", "--bezels", "HDMI-0=-5"], 3);
    probe(&["fit", "-i", a(&src), "--bezels", "DP-2=45"], 3);
    // rc 3 обязан наступить до записи: файла, который сам себе rc 3, нет.
    let file = s.path("never.json");
    probe(&["probe", "--bezels", "HDMI-0=45", "-o", a(&file)], 3);
    assert!(!file.exists(), "при rc 3 раскладка не записана");
    // Контроль для позитивного прохода: законная рамка тем же путём проходит
    // и записанное читается обратно без ручных правок.
    let ok = s.path("ok.json");
    probe(&["probe", "--bezels", "HDMI-0=20", "-o", a(&ok)], 0);
    let text = std::fs::read_to_string(&ok).expect("раскладка записана");
    let v: serde_json::Value = serde_json::from_str(&text).expect("читается");
    assert_eq!(
        v["monitors"][0]["bezel_mm"], 20.0,
        "`-o` обязан записать рамку из флага, а не ноль живого xrandr: {text}"
    );
    run(&s).args(["probe", "--monitors", a(&ok)]).assert().code(0);
    // Тот же флаг на пути `--monitors` обязан дойти до поля `Monitor`, а не
    // остаться в карте (решение 92): стол и `-o` считают рамку из поля, а
    // `bezel_for` в печати читает карту — и на одной только печати фикс
    // «поле не пишется» не ловится (проверено мутацией).
    let (want_with, want_without) = (873.0, 893.0);
    let base = ["probe", "--monitors"];
    let desk = |extra: &[&str]| -> f64 {
        let mut args: Vec<String> = base.iter().map(|x| (*x).to_string()).collect();
        args.push(a(&fixture("layout.json")).to_string());
        args.extend(extra.iter().map(|x| x.to_string()));
        args.push("--json".to_string());
        let got = run(&s).args(&args).assert().code(0);
        serde_json::from_str::<serde_json::Value>(&stdout(&got)).expect("probe json")
            ["desk"]["width_mm"]
            .as_f64()
            .expect("мм ширины")
    };
    assert_eq!(desk(&[]), want_without, "фикстура без флага");
    assert_eq!(
        desk(&["--bezels", "HDMI-0=0"]) ,
        want_with,
        "`--bezels HDMI-0=0` не пересчитал стол: поле Monitor не обновлено"
    );
    let overridden = s.path("overridden.json");
    let layout = fixture("layout.json");
    run(&s)
        .args(["probe", "--monitors", a(&layout), "--bezels", "HDMI-0=0", "-o", a(&overridden)])
        .assert()
        .code(0);
    let text = std::fs::read_to_string(&overridden).expect("записано");
    let w: serde_json::Value = serde_json::from_str(&text).expect("читается");
    assert_eq!(w["monitors"][0]["bezel_mm"], 0.0, "в файл легла рамка из карты: {text}");
}

/// Живой путь обязан дополнять `config.json`, а не менять его целиком на флаг.
/// Замерено 16.11 на настоящем трёхпанельном столе: `probe --bezels DP-5=7`
/// отдавал `HDMI-0 bezel 0.0` и `DP-2 bezel 0.0`, потому что явная карта
/// подставлялась вместо конфигурации целиком. Молчаливая потеря 20 мм и 5 мм
/// сдвигает весь стол, а пользователю неоткуда об этом узнать — он видел
/// совет «рамку давать только по имени».
#[test]
fn bezel_flag_on_the_live_path_adds_to_config_instead_of_replacing_it() {
    let s = Sandbox::new("bezel-live-merge");
    let dir = s.xdg().join("wallgen-app");
    std::fs::create_dir_all(&dir).expect("wallgen-app");
    std::fs::write(
        dir.join("config.json"),
        r#"{"bezels":{"HDMI-0":20.0,"DP-2":5.0}}"#,
    )
    .expect("config записан");
    let probe = |extra: &[&str]| -> serde_json::Value {
        let mut args: Vec<&str> = vec!["probe", "--json"];
        args.extend(extra);
        let got = run(&s)
            .args(&args)
            .env("PATH", stub_bin())
            .env("XRANDR_STUB", "list")
            .assert()
            .code(0);
        serde_json::from_str::<serde_json::Value>(&stdout(&got)).expect("probe json")
    };
    // Заглушка даёт HDMI-0 270 мм и DP-2 598 мм при рамках 20 и 5: стол
    // 20 + 270 + 5 + 598 = 893 мм — та же пара чисел, что в тесте выше.
    assert_eq!(probe(&[])["desk"]["width_mm"], 893.0, "конфиг без флага");
    let got = probe(&["--bezels", "DP-2=7"]);
    assert_eq!(
        got["monitors"][0]["bezel_mm"], 20.0,
        "рамка HDMI-0 обязана остаться из config.json: {got}"
    );
    assert_eq!(
        got["monitors"][1]["bezel_mm"], 7.0,
        "именованный монитор обязан взяться из флага: {got}"
    );
    assert_eq!(
        got["desk"]["width_mm"], 895.0,
        "стол обязан сдвинуться на 2 мм, а не на 18: {got}"
    );
}

/// Живой путь за `top_mm`: стол обязан собираться из измеренных верхов
/// `config.json`, а не из совпадения нижних краёв канваса. Заглушка даёт HDMI-0
/// 340 мм и DP-2 336 мм при `y = 200`; нижние края канваса совпадают, поэтому
/// без измерения стол ровно 340 мм, а с `DP-2: 20.0` — 356 мм. Третья проверка —
/// частичная карта: один измеренный верх на живом пути обязан быть rc 4 с
/// именем панели без замера.
#[test]
fn measured_tops_from_config_reach_the_desk_on_the_live_path() {
    let s = Sandbox::new("tops-live");
    let dir = s.xdg().join("wallgen-app");
    std::fs::create_dir_all(&dir).expect("wallgen-app");
    let probe = |config: &str| -> serde_json::Value {
        std::fs::write(dir.join("config.json"), config).expect("config записан");
        let got = run(&s)
            .args(["probe", "--json"])
            .env("PATH", stub_bin())
            .env("XRANDR_STUB", "list")
            .assert()
            .code(0);
        serde_json::from_str::<serde_json::Value>(&stdout(&got)).expect("probe json")
    };
    let no_tops = probe(r#"{"bezels":{"HDMI-0":0.0,"DP-2":0.0}}"#);
    assert_eq!(
        no_tops["desk"]["height_mm"], 340.0,
        "без `top_mm` стол считается из строк канваса: {no_tops}"
    );
    let measured = probe(r#"{"bezels":{"HDMI-0":0.0,"DP-2":0.0},"top_mm":{"HDMI-0":0.0,"DP-2":20.0}}"#);
    assert_eq!(
        measured["desk"]["height_mm"], 356.0,
        "стол обязан взять измеренный верх DP-2: {measured}"
    );
    assert_eq!(measured["monitors"][1]["top_mm"], 20.0, "верх обязан печататься: {measured}");
    std::fs::write(dir.join("config.json"), r#"{"top_mm":{"HDMI-0":0.0}}"#).expect("config");
    let got = run(&s)
        .args(["probe", "--json"])
        .env("PATH", stub_bin())
        .env("XRANDR_STUB", "list")
        .assert()
        .code(4);
    assert!(stderr(&got).contains("DP-2"), "отказ называет панель без верха: {}", stderr(&got));
}

/// Парный контроль к тесту выше: `*` остаётся заявлением про весь стол и
/// перекрывает именованные рамки конфигурации. Без него слияние из R179
/// молча обесценило бы общий ключ — README именно так его и описывает.
#[test]
fn wildcard_bezel_on_the_live_path_overrides_the_whole_config() {
    let s = Sandbox::new("bezel-live-star");
    let dir = s.xdg().join("wallgen-app");
    std::fs::create_dir_all(&dir).expect("wallgen-app");
    std::fs::write(dir.join("config.json"), r#"{"bezels":{"HDMI-0":20.0,"DP-2":5.0}}"#)
        .expect("config записан");
    let got = run(&s)
        .args(["probe", "--json", "--bezels", "*=7"])
        .env("PATH", stub_bin())
        .env("XRANDR_STUB", "list")
        .assert()
        .code(0);
    let v: serde_json::Value = serde_json::from_str(&stdout(&got)).expect("probe json");
    assert_eq!(v["monitors"][0]["bezel_mm"], 7.0, "общий ключ обязан снять 20 мм: {v}");
    assert_eq!(v["monitors"][1]["bezel_mm"], 7.0, "общий ключ обязан снять 5 мм: {v}");
    assert_eq!(v["desk"]["width_mm"], 882.0, "7 + 270 + 7 + 598 = 882 мм: {v}");
}

/// Битое значение структурированного флага — rc 3 с именем флага в
/// сообщении, а не rc 2 от clap (решение 102). Расхождение было
/// систематическим: `--bezels HDMI-0=wide` давал 3, а `--focus a,b` и
/// `--shift 0.5` — 2, потому что первые разбирала наша функция в `run`, а
/// вторые были приставлены к clap как `value_parser`, и clap переписывал наш
/// `ConfigInvalid` в usage-ошибку.
#[test]
fn bad_flag_values_are_config_code_3_not_usage() {
    let s = Sandbox::new("bad-values");
    let (src, layout) = (white(&s, "src.png"), fixture("layout.json"));
    for flag in ["--focus", "--shift"] {
        for junk in ["a,b", "0.5", "1,2,3", "nan,0", "inf,0"] {
            let got = run(&s)
                .args(["fit", "-i", a(&src), "--monitors", a(&layout), flag, junk])
                .assert()
                .code(3);
            let text = stderr(&got);
            let want = format!("invalid config {flag}");
            assert!(text.contains(&want), "нет {want:?} в stderr: {text}");
            assert!(!text.contains("invalid config :"), "пустое имя флага в сообщении: {text}");
        }
    }
}

/// Отрицательная доля `--focus` — рабочий случай (`--gravity top` и есть
/// `Focus(0.5, 0)` с нуля), но до фикса флаг не имел `allow_hyphen_values`
/// и clap читал `-0.5,0.5` как неизвестный флаг: rc 2 вместо rc 3.
#[test]
fn negative_focus_is_a_value_not_a_flag() {
    let s = Sandbox::new("neg-focus");
    let (src, layout) = (white(&s, "src.png"), fixture("layout.json"));
    let got = run(&s)
        .args(["fit", "-i", a(&src), "--monitors", a(&layout), "--focus", "-0.5,0.5"])
        .assert()
        .code(3);
    assert!(stderr(&got).contains("must be inside 0..=1"), "stderr: {}", stderr(&got));
    // Законный `--shift -60,0` обязан остаться rc 0: фикс не должен был
    // превратить разбор в отказ от отрицательных величин вообще. Масштаб
    // 0.6 мм/px оставляет кадру запас 178 мм по ширине, поэтому сдвиг на 60 мм
    // стол всё ещё накрывает; на cover-числе тот же сдвиг — уже rc 8.
    run(&s)
        .args([
            "fit", "-i", a(&src), "--monitors", a(&layout), "--shift", "-60,0",
            "--mm-per-px", "0.6", "--allow-upscale", "4", "--out", a(&s.path("shift.png")),
        ])
        .assert()
        .code(0);
}

/// Имя флага в сообщении (решение 105): `ConfigInvalid.path` до фикса
/// заполнялся пустым `PathBuf`, и stderr читался `invalid config : ...` —
/// непонятно, какой флаг отвергнут. Позитивный контроль к той же паре:
/// `--gravity nonsense` отсекает clap, и это ровно rc 2 по §8.
#[test]
fn error_messages_name_the_flag_they_complain_about() {
    let s = Sandbox::new("flag-name");
    let (src, layout) = (white(&s, "src.png"), fixture("layout.json"));
    let got = run(&s)
        .args(["fit", "-i", a(&src), "--monitors", a(&layout), "--bezels", "HDMI-0=wide"])
        .assert()
        .code(3);
    assert!(stderr(&got).contains("invalid config --bezels"), "stderr: {}", stderr(&got));
    run(&s)
        .args(["fit", "-i", a(&src), "--monitors", a(&layout), "--gravity", "nonsense"])
        .assert()
        .code(2);
}

/// rc 5 из §8 (`ImageEncode`) до фикса не был закреплён ни одним тестом:
/// §8 различает «нет файла» (rc 6) и «не смог записать» (rc 5), а проверка
/// делалась только на декодировании входа.
#[test]
fn encode_failure_is_image_code_5() {
    let s = Sandbox::new("encode-5");
    let src = white(&s, "src.png");
    let out = s.path("no-such-dir/out.png");
    let got = run(&s)
        .args(["fit", "-i", a(&src), "--monitors", a(&fixture("layout.json")), "--out", a(&out)])
        .assert()
        .code(5);
    assert!(stderr(&got).contains("cannot encode"), "stderr: {}", stderr(&got));
    assert!(!out.exists(), "каталог для вывода не создаётся задним числом");
}

/// Явный `--config`, которого нет, — rc 6 (§8 прямо называет «нет файла
/// конфига»), а не молчаливое «рамзок нет». Молчание до фикса нарушало
/// правило «принятый флаг не игнорируется»: `probe --config /nonexistent`
/// возвращал rc 0, ничего не сказав. Путь из `default_config_path`
/// отсутствовать вправе — пользователь приложение не ставил, и это норма
/// (решение 109).
#[test]
fn explicit_missing_config_is_io_code_6() {
    let s = Sandbox::new("config-6");
    let (src, layout, missing) =
        (white(&s, "src.png"), fixture("layout.json"), s.path("no-such-config.json"));
    let got = run(&s)
        .args(["probe", "--config", a(&missing)])
        .env("PATH", stub_bin())
        .env("XRANDR_STUB", "list")
        .assert()
        .code(6);
    assert!(stderr(&got).contains("no config"), "stderr: {}", stderr(&got));
    // На пути `--monitors` содержимое конфига приоритетом §7 не читается, но
    // файл, на который пользователь указал явно, обязан существовать.
    run(&s)
        .args(["fit", "-i", a(&src), "--monitors", a(&layout), "--config", a(&missing)])
        .assert()
        .code(6);
    // Тот же прогон без `--config` при пустом `XDG_CONFIG_HOME` проходит:
    // отсутствие конфига по умолчанию не есть ошибка.
    run(&s)
        .args(["probe"])
        .env("PATH", stub_bin())
        .env("XRANDR_STUB", "list")
        .assert()
        .code(0);
}

/// rc 4 из §8: `xrandr` без физических размеров (0x0 мм). Перевод в
/// пиксельную модель запрещён, поэтому пробы без мм быть не должно.
#[test]
fn probe_without_physical_size_is_geometry_error() {
    let s = Sandbox::new("probe-nomm");
    run(&s)
        .args(["probe"])
        .env("PATH", stub_bin())
        .env("XRANDR_STUB", "nomm")
        .assert()
        .code(4);
    assert!(!s.path("wallfit.png").exists());
}

/// Порядок §8 для сцены `probe` тоже обязан быть «раскладка раньше записи»:
/// при rc 4 файл `-o` не появляется.
#[test]
fn probe_does_not_write_a_layout_it_cannot_use() {
    let s = Sandbox::new("probe-no-write");
    let file = s.path("never.json");
    run(&s)
        .args(["probe", "-o", a(&file)])
        .env("PATH", stub_bin())
        .env("XRANDR_STUB", "nomm")
        .assert()
        .code(4);
    assert!(!file.exists(), "при rc 4 раскладка не записана");
}
