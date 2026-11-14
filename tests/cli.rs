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

/// Белый: контраст белой подписи к белому 1.00 => нелегальная зона (вердикт,
/// с 14.11 не отказ).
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
// (`SourceTooSmall`), а белый кадр давал отказ по зоне иконок. Менять надо
// источник, не ожидание: нейтральный средне-серый 96 проходил гейт §10.1 без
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

// ------------------------------------------------------------------ зона иконок

/// Решение от 14.11: читаемость оценивает человек, поэтому нелегальный
/// контраст — больше не отказ. Растр обязан быть записан, а вердикт обязан
/// остаться числом в stderr.
#[test]
fn unreadable_zone_is_written_and_warned() {
    let s = Sandbox::new("zone-warn");
    let (src, out, layout) =
        (white(&s, "src.png"), s.path("zone-warn.png"), fixture("layout.json"));
    std::fs::remove_file(&out).ok();
    let got = run(&s)
        .args(["fit", "-i", a(&src), "--monitors", a(&layout), "--out", a(&out)])
        .assert()
        .code(0);
    assert!(out.exists(), "отказа по читаемости нет: холст обязан быть записан");
    let warn = stderr(&got);
    assert!(warn.contains("warning"), "в stderr должно быть предупреждение: {warn}");
    assert!(warn.contains("icon"), "и оно должно быть про зону иконок: {warn}");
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

/// R140: хост зоны объявляется пользователем. Пока зона считалась только по
/// левой панели, `--scrim auto` затемнял не тот экран, а вердикт был
/// «всё легально».
#[test]
fn icon_zone_flag_moves_the_scrim_to_the_declared_panel() {
    let s = Sandbox::new("icon-zone-dp2");
    let (src, out, layout) = (white(&s, "src.png"), s.path("dp2.png"), fixture("layout.json"));
    run(&s)
        .args([
            "fit", "-i", a(&src), "--monitors", a(&layout), "--scrim", "auto", "--icon-zone", "DP-2",
            "--out", a(&out),
        ])
        .assert()
        .code(0);
    let im = image::open(&out).expect("decode").to_rgba8();
    let dark = (200..737u32)
        .flat_map(|y| (1024..2944u32).map(move |x| (x, y)))
        .filter(|(x, y)| im.get_pixel(*x, *y)[0] <= 148)
        .count();
    assert_eq!(dark, 1920 * 537, "зона DP-2 (1024,200)-(2944,737) прижата к потолку 148");
    let touched = (0..537u32)
        .flat_map(|y| (0..1024u32).map(move |x| (x, y)))
        .filter(|(x, y)| im.get_pixel(*x, *y)[0] != 255)
        .count();
    assert_eq!(touched, 0, "левая панель при хосте DP-2 не тронута вовсе");
}

#[test]
fn unknown_icon_zone_host_exits_3_and_names_the_panels() {
    let s = Sandbox::new("icon-zone-bad");
    let (src, out, layout) = (white(&s, "src.png"), s.path("bad.png"), fixture("layout.json"));
    let got = run(&s)
        .args([
            "fit", "-i", a(&src), "--monitors", a(&layout), "--icon-zone", "DP-9", "--out", a(&out),
        ])
        .assert()
        .code(3);
    let err = stderr(&got);
    assert!(err.contains("DP-2") && err.contains("HDMI-0"), "список панелей в stderr: {err}");
    assert!(!out.exists(), "rc 3 обязан не оставить файла");
}

#[test]
fn json_names_the_panel_that_measured_the_icon_zone() {
    let s = Sandbox::new("json-host");
    let (src, out, layout) = (white(&s, "src.png"), s.path("host.png"), fixture("layout.json"));
    let json = |extra: &[&'static str]| -> serde_json::Value {
        let base = [
            "fit", "-i", a(&src), "--monitors", a(&layout), "--scrim", "auto", "--out", a(&out),
            "--json",
        ];
        let mut args = base.to_vec();
        args.extend_from_slice(extra);
        let got = run(&s).args(args).assert().code(0);
        serde_json::from_str(&stdout(&got)).expect("вывод fit --json — json")
    };
    let auto = json(&[]);
    assert_eq!(auto["zone_host"], "HDMI-0", "без флага хост — левая панель (§6)");
    assert_eq!(auto["zone"]["w"], 1024);
    let dp2 = json(&["--icon-zone", "DP-2"]);
    assert_eq!(dp2["zone_host"], "DP-2", "отчёт называет, чем реально считалось");
    assert_eq!((dp2["zone"]["x"].as_u64(), dp2["zone"]["y"].as_u64()), (Some(1024), Some(200)));
    assert_eq!((dp2["zone"]["w"].as_u64(), dp2["zone"]["h"].as_u64()), (Some(1920), Some(537)));
}

/// Флаг снят вместе с отказом. Прежний `--allow-icon-conflict` теперь
/// неизвестный аргумент, и usage-ошибка обязана назвать его самим флагом, а
/// не промолчать и не написать растр.
#[test]
fn allow_icon_conflict_is_no_longer_an_option() {
    let s = Sandbox::new("no-allow-flag");
    let (src, out, layout) =
        (white(&s, "src.png"), s.path("noallow.png"), fixture("layout.json"));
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
        .code(2);
    let msg = stderr(&got);
    assert!(msg.contains("--allow-icon-conflict"), "usage-ошибка обязана назвать флаг: {msg}");
    assert!(!out.exists(), "на usage-ошибке растр не пишется");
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

/// `--mm-per-px`: масштаб из редактора, а не из cover-правила.
///
/// Без флага cover-окно по построению целиком влезает в кадр, поэтому
/// `missing` рождается только плотностью панелей и достройка из argv
/// недостижима — ровно та причина, по которой рецепт HTML-редактора строил
/// полосы сам и подписывал их не тем словом, что CLI.
#[test]
fn explicit_mm_per_px_opens_bands_the_cover_rule_cannot() {
    let s = Sandbox::new("mm-per-px");
    let (src, out, layout) = (white(&s, "src.png"), s.path("mmpp.png"), fixture("layout.json"));
    let fit = |extra: &[&str]| -> String {
        let mut cmd = run(&s);
        cmd.args(["fit", "-i", a(&src), "--monitors", a(&layout), "--out", a(&out), "--json"]);
        cmd.args(extra);
        stdout(&cmd.assert().code(0))
    };
    let plain = fit(&[]);
    // Тот же кадр при cover-масштабе (0.5 мм/px) — вердикт не меняется.
    let same = fit(&["--mm-per-px", "0.5"]);
    assert_eq!(plain, same, "Some(cover) обязан совпасть с None побитово");
    assert_eq!(
        serde_json::from_str::<serde_json::Value>(&plain).expect("json")["panels"][0]["fill"]["kind"],
        "none",
        "на cover-окне провала нет: {plain}"
    );

    let got: serde_json::Value =
        serde_json::from_str(&fit(&["--focus", "0,0", "--mm-per-px", "0.48"])).expect("json");
    // Кадр 1786x680 при 0.48 мм/px покрывает стол не целиком: справа не
    // хватает 893 - 1786*0.48 = 35.72 мм, снизу 340 - 680*0.48 = 13.6 мм.
    assert_eq!(got["canvas"]["w"], 2944, "канвас от масштаба не зависит");
    assert_eq!(got["canvas"]["h"], 1280);
    let (a0, a1) = (&got["panels"][0]["fill"], &got["panels"][1]["fill"]);
    assert!((a0["gap_mm"].as_f64().unwrap() - 13.6).abs() < 1e-9, "{a0:?}");
    assert!((a1["gap_mm"].as_f64().unwrap() - 35.72).abs() < 1e-9, "{a1:?}");
    assert_eq!(a0["kind"], "crossfade", "оба провала под порогом 60 мм");
    assert_eq!(a1["kind"], "crossfade");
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

/// Детерминированный узор 1786x680. Нужен именно узор, а не однотонный
/// кадр: на однотонном входе `mirror`, `edge` и `crossfade` достраивают
/// побайтно одинаковое поле, и проверка «отчёт называет применённую руку»
/// прошла бы даже на врущем отчёте. Размер тот же, что у [`solid`], чтобы
/// cover-окно совпадало с источником и `--shift -60,0` дал `gap_mm` ровно 60.
fn textured(s: &Sandbox, name: &str) -> PathBuf {
    let p = s.path(name);
    let im = RgbaImage::from_fn(1786, 680, |x, y| {
        let v = (((x / 3) + (y / 5)) % 256) as u8;
        Rgba([v, 255 - v, v / 2, 255])
    });
    im.save(&p).expect("save");
    p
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

/// Битое значение структурированного флага — rc 3 с именем флага в
/// сообщении, а не rc 2 от clap (решение 102). Расхождение было
/// систематическим: `--bezels HDMI-0=wide` давал 3, а `--focus a,b` и
/// `--shift 0.5` — 2, потому что первые разбирала наша функция в `run`, а
/// вторые были приставлены к clap как `value_parser`, и clap переписывал наш
/// `ConfigInvalid` в usage-ошибку.
#[test]
fn bad_flag_values_are_config_code_3_not_usage() {
    let s = Sandbox::new("bad-values");
    let (src, layout) = (grey(&s, "src.png"), fixture("layout.json"));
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
    let (src, layout) = (grey(&s, "src.png"), fixture("layout.json"));
    let got = run(&s)
        .args(["fit", "-i", a(&src), "--monitors", a(&layout), "--focus", "-0.5,0.5"])
        .assert()
        .code(3);
    assert!(stderr(&got).contains("must be inside 0..=1"), "stderr: {}", stderr(&got));
    // Законный `--shift -60,0` обязан остаться rc 0: фикс не должен был
    // превратить разбор в отказ от отрицательных величин вообще.
    run(&s)
        .args([
            "fit", "-i", a(&src), "--monitors", a(&layout), "--shift", "-60,0",
            "--out", a(&s.path("shift.png")),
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
    let (src, layout) = (grey(&s, "src.png"), fixture("layout.json"));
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

/// Отчёт обязан называть ту руку достройки, которая реально красила пиксель
/// (решение 103). Растр от `--fill` зависит (проверено: четыре руки дают
/// четыре разных файла), а `Report.fits` до фикса приходил из вердикта
/// `panel_fits` и в таблице, и в `--json` всегда печатал `crossfade`.
#[test]
fn reported_fill_kind_is_the_painted_one() {
    let s = Sandbox::new("fill-kind");
    let (src, layout) = (textured(&s, "src.png"), fixture("layout.json"));
    let base = ["fit", "-i", a(&src), "--monitors", a(&layout), "--shift", "-60,0"];
    let mut bytes = vec![];
    for flag in ["crossfade", "mirror"] {
        let out = s.path(&format!("fill-{flag}.png"));
        let mut args: Vec<String> = base.iter().map(|x| (*x).to_string()).collect();
        args.extend([
            "--fill".to_string(),
            flag.to_string(),
            "--out".to_string(),
            a(&out).to_string(),
            "--json".to_string(),
        ]);
        let got = run(&s).args(&args).assert().code(0);
        let v: serde_json::Value = serde_json::from_str(&stdout(&got)).expect("json");
        assert_eq!(v["panels"][0]["fill"]["kind"], flag, "JSON врёт о применённой руке");
        assert_eq!(v["panels"][0]["fill"]["gap_mm"], 60.0, "проверка стоит только при реальном провале");
        bytes.push(std::fs::read(&out).expect("растр записан"));
    }
    assert_ne!(bytes[0], bytes[1], "на этом входе руки дают один пиксель: тест пустой");
    // Таблица обязана согласиться с JSON: слово то же, из того же `Display`.
    let out = s.path("table.png");
    let got = run(&s)
        .args(["fit", "-i", a(&src), "--monitors", a(&layout), "--shift", "-60,0",
            "--fill", "mirror", "--out", a(&out)])
        .assert()
        .code(0);
    assert!(stdout(&got).contains("fill mirror left 60.0 mm"), "таблица: {}", stdout(&got));
    // Без флага остаётся вердикт порога, а не заглушка: дефолт `auto`
    // обязан и дальше печатать то, что решила геометрия.
    let plain = s.path("plain.png");
    let got = run(&s)
        .args(["fit", "-i", a(&src), "--monitors", a(&layout), "--shift", "-60,0",
            "--out", a(&plain), "--json"])
        .assert()
        .code(0);
    let v: serde_json::Value = serde_json::from_str(&stdout(&got)).expect("json");
    assert_eq!(v["panels"][0]["fill"]["kind"], "crossfade", "auto отдает вердикт порога");
}

/// rc 5 из §8 (`ImageEncode`) до фикса не был закреплён ни одним тестом:
/// §8 различает «нет файла» (rc 6) и «не смог записать» (rc 5), а проверка
/// делалась только на декодировании входа.
#[test]
fn encode_failure_is_image_code_5() {
    let s = Sandbox::new("encode-5");
    let src = grey(&s, "src.png");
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
        (grey(&s, "src.png"), fixture("layout.json"), s.path("no-such-config.json"));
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

/// Порог читаемости обязан жить в одном месте (решение 106): `3:1`
/// интерполируется из `quality::MIN_CONTRAST`. После снятия отказа источник
/// числа остался ровно один — предупреждение в stderr.
#[test]
fn conflict_warning_quotes_the_shared_contrast_threshold() {
    let s = Sandbox::new("threshold");
    let want = format!("below {:.0}:1", wallfit::quality::MIN_CONTRAST);
    let (src, layout) = (white(&s, "src.png"), fixture("layout.json"));
    let warned = run(&s)
        .args([
            "fit",
            "-i",
            a(&src),
            "--monitors",
            a(&layout),
            "--out",
            a(&s.path("warn.png")),
        ])
        .assert()
        .code(0);
    assert!(
        stderr(&warned).contains(&want),
        "в предупреждении нет {want:?}: {}",
        stderr(&warned)
    );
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
