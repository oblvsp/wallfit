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

/// Каталог заглушек `xrandr` и `texture-synthesis` для тестов кодов возврата.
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

/// Однотонный вход 1786x680 = стол 893x340 мм ровно по 0.5 px/мм. Размер
/// выбран не на глаз: cover-окно совпадает с источником по обеим осям,
/// поэтому `--shift -60,0` даёт `gap_mm` ровно 60.0 без ulp-хвоста, а нужный
/// апскейл 1.896 укладывается в потолок 2.0. Тот же рассуждение, что в
/// Task 13 (F3): на приёмку зоны иконок размер входа не влияет, влияет
/// только её содержимое.
fn solid(s: &Sandbox, name: &str, px: [u8; 4]) -> PathBuf {
    let p = s.path(name);
    RgbaImage::from_pixel(1786, 680, Rgba(px)).save(&p).expect("save");
    p
}

/// Белый: контраст белой подписи к белому 1.00 => нелегальная зона => rc 9.
fn white(s: &Sandbox, name: &str) -> PathBuf {
    solid(s, name, [255, 255, 255, 255])
}

/// Средне-серый 96: контраст 6.30:1, гейт §10.1 проходит без `--scrim`.
fn grey(s: &Sandbox, name: &str) -> PathBuf {
    solid(s, name, [96, 96, 96, 255])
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
// (`SourceTooSmall`), а белый кадр — rc 9 (`IconConflict`). Менять надо
// источник, не ожидание: нейтральный средне-серый 96 проходит гейт §10.1 без
// лечебных флагов, поэтому rc 0 остаётся нулём и без `--scrim`.
#[test]
fn valid_monitors_and_existing_input_exit_zero() {
    let s = Sandbox::new("positive-control");
    let src = grey(&s, "control.png");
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
        let mut args =
            vec!["fit", "-i", src, "--monitors", layout, "--scrim", "auto", "--out", out];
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
        "--scrim",
        "auto",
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

// ------------------------------------------------------------------ rc 9, зона

#[test]
fn unreadable_zone_writes_nothing_and_exits_9() {
    let s = Sandbox::new("rc9");
    let (src, out, layout) = (white(&s, "src.png"), s.path("rc9.png"), fixture("layout.json"));
    std::fs::remove_file(&out).ok();
    let got = run(&s)
        .args(["fit", "-i", a(&src), "--monitors", a(&layout), "--out", a(&out)])
        .assert()
        .code(9);
    assert!(!out.exists(), "rc 9 обязан не оставить файла (§8)");
    // Совет в сообщении — часть контракта §8: пользователь должен увидеть,
    // каким флагом прогон становится легальным.
    assert!(stderr(&got).contains("--scrim auto"), "stderr: {}", stderr(&got));
}

#[test]
fn scrim_auto_legibilizes_and_writes_the_canvas() {
    let s = Sandbox::new("scrim-auto");
    let (src, out, layout) = (white(&s, "src.png"), s.path("auto.png"), fixture("layout.json"));
    run(&s)
        .args([
            "fit", "-i", a(&src), "--monitors", a(&layout), "--scrim", "auto", "--out", a(&out),
        ])
        .assert()
        .code(0);
    assert_eq!(dims(&out), (2944, 1280));
    let im = image::open(&out).expect("decode").to_rgba8();
    let dark = (0..537u32)
        .flat_map(|y| (0..1024u32).map(move |x| (x, y)))
        .filter(|(x, y)| im.get_pixel(*x, *y)[0] <= 148)
        .count();
    assert_eq!(dark, 1024 * 537, "вся зона иконок прижата к потолку 148");
}

/// `--allow-icon-conflict` не отменяет замер, а понижает rc 9 до
/// предупреждения в stderr при rc 0 (спека §7).
#[test]
fn allow_icon_conflict_keeps_rc_zero_but_warns_in_the_exit_message() {
    let s = Sandbox::new("allow-conflict");
    let (src, out, layout) = (white(&s, "src.png"), s.path("allow.png"), fixture("layout.json"));
    let got = run(&s)
        .args([
            "fit",
            "-i",
            a(&src),
            "--monitors",
            a(&layout),
            "--allow-icon-conflict",
            "--out",
            a(&out),
        ])
        .assert()
        .code(0);
    assert!(out.exists(), "конфликт разрешён явным флагом: файл записан");
    let warn = stderr(&got);
    assert!(warn.contains("warning"), "в stderr должно быть предупреждение: {warn}");
    assert!(warn.contains("icon"), "и оно должно быть про зону иконок: {warn}");
}

// ------------------------------------------------------------------ вывод

#[test]
fn json_reports_the_zone_and_the_two_source_rects() {
    let s = Sandbox::new("json");
    let (src, out, layout) = (white(&s, "src.png"), s.path("json.png"), fixture("layout.json"));
    let got = run(&s)
        .args([
            "fit", "-i", a(&src), "--monitors", a(&layout), "--scrim", "auto", "--shift", "-60,0",
            "--out", a(&out), "--json",
        ])
        .assert()
        .code(0);
    let text = stdout(&got);
    let v: serde_json::Value = serde_json::from_str(&text).expect("json");
    assert_eq!(v["canvas"]["w"], 2944, "канвас — объект {{w, h}} (решение 4)");
    assert_eq!(v["canvas"]["h"], 1280);
    assert_eq!(v["zone"]["w"], 1024, "зона иконок = левый монитор");
    assert_eq!(v["zone"]["h"], 537, "int(1280 * 0.42)");
    assert_eq!(v["desk"]["width_mm"], 893.0);
    assert_eq!(v["panels"][0]["name"], "HDMI-0");
    assert_eq!(v["panels"][0]["dst"]["w"], 1024);
    assert_eq!(v["panels"][0]["fill"]["gap_mm"], 60.0, "--shift -60,0 = 60 мм провала");
    assert_eq!(v["panels"][0]["fill"]["kind"], "crossfade");
    assert_eq!(v["quality"]["conflicts"], 0);
    // Два прямоугольника источника: inv = 1/0.5 = 2 ровно, поэтому числа
    // бит-в-бит, а не «примерно».
    assert_eq!(v["panels"][0]["src"]["x"], -120.0);
    assert_eq!(v["panels"][0]["src"]["w"], 540.0);
    assert_eq!(v["panels"][1]["src"]["x"], 470.0);
    assert_eq!(v["panels"][1]["src"]["y"], 8.0);
    // Решение 10: деления guard'ятся, но на законном входе обязаны быть
    // числами, а не null.
    assert!(v["panels"][0]["px_per_mm"][0].as_f64().unwrap() > 3.79);
    assert!(v["panels"][0]["px_per_mm"][0].as_f64().unwrap() < 3.80);
    assert_eq!(v["out"], a(&out));
    assert!(!text.contains("icon_zone"), "при --json таблица в stdout не печатается");
}

#[test]
fn table_lists_both_monitors_and_the_zone() {
    let s = Sandbox::new("table");
    let (src, out, layout) = (white(&s, "src.png"), s.path("table.png"), fixture("layout.json"));
    let got = run(&s)
        .args([
            "fit", "-i", a(&src), "--monitors", a(&layout), "--scrim", "auto", "--out", a(&out),
        ])
        .assert()
        .code(0);
    let text = stdout(&got);
    for want in ["HDMI-0", "DP-2", "2944x1280", "icon_zone"] {
        assert!(text.contains(want), "в таблице нет {want:?}: {text}");
    }
    // Имена стратегии достройки печатаются через тот же `Display`, что и
    // `--json`: расойтись физически не могут (вход без провала -> none).
    assert!(text.contains("fill none"), "без сдвига достройки нет: {text}");
}

#[test]
fn preview_flag_writes_the_desk_frame() {
    let s = Sandbox::new("preview");
    let (src, out, layout) = (white(&s, "src.png"), s.path("p.png"), fixture("layout.json"));
    let sheet = s.path("p-preview.png");
    run(&s)
        .args([
            "fit", "-i", a(&src), "--monitors", a(&layout), "--scrim", "auto", "--out", a(&out),
            "--preview", a(&sheet),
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
            "fit", "-i", a(&src), "--monitors", a(&file), "--scrim", "auto", "--out", a(&out),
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
