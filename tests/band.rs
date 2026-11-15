#![allow(clippy::unwrap_used, clippy::expect_used)]

//! Полоса под иконки и два преобладающих цвета (R165).
//!
//! Правило толщины: 40 мм — это ФИЗИЧЕСКАЯ ширина, значит пикселей в полосе
//! задаёт сама панель, а не масштаб кадра: `floor(mm * dst_h / panel_h_mm)`.
//! Для DP-2 (1080 px / 336 мм = 3.2143 px/мм) это 128 px, для HDMI-0
//! (1280 px / 340 мм = 3.7647 px/мм) — 150 px. Числа обязаны совпадать с тем,
//! что считает браузер по той же формуле, поэтому они проверяются как целые,
//! а не «примерно».
//!
//! Цвета считаются по ВСЕМУ исходному кадру (не по видимому после кроя), по
//! фиксированной сетке отсчётов `k = ceil(w*h / 65536)`: и Rust, и редактор
//! обязаны есть дословно одни и те же пиксели, иначе панель и файл разойдутся
//! hex'ами. Тест `dominant_reads_only_the_sampled_grid` ловит именно это — он
//! различает «сетка» и «все пиксели», потому что при всепиксельном обходе
//! проигравший цвет победил бы по tie-break.

mod common;

use std::path::PathBuf;
use std::sync::atomic::{AtomicU32, Ordering};

use assert_cmd::Command;
use image::{Rgba, RgbaImage};
use rstest::rstest;
use wallfit::band::{dominant, thickness_px, Band};
use wallfit::{render_one, Render};

const W: u32 = 2944;
const H: u32 = 1280;

fn img(w: u32, h: u32, c: [u8; 3]) -> RgbaImage {
    RgbaImage::from_pixel(w, h, Rgba([c[0], c[1], c[2], 255]))
}

/// Кадр, где пара цветов однозначна и при этом стол накрывается целиком:
/// cover-правило даёт 893/2944 = 0.30333 мм/px, значит height_mm 340 требует
/// 1121 строку — 1280 хватает. Полоса при этом обязана лечь поверх реального
/// содержимого, а не поверх отказа rc 8.
fn wide_source() -> RgbaImage {
    let mut im = img(W, H, [10, 20, 30]);
    for x in 2000..2800 {
        for y in 0..H {
            im.put_pixel(x, y, Rgba([200, 10, 10, 255]));
        }
    }
    for x in 2800..W {
        for y in 0..H {
            im.put_pixel(x, y, Rgba([10, 10, 200, 255]));
        }
    }
    im
}

fn render_with(band: Band) -> RgbaImage {
    let fix = common::Fixture::write("band", &wide_source());
    render_one(fix.path(), &Render { band, ..Render::authors_default() }).expect("render")
}

// --- толщина -------------------------------------------------------------

#[test]
fn thickness_px_depends_on_the_panel_not_on_the_frame() {
    // DP-2: 1080 px / 336 мм.
    assert_eq!(thickness_px(40.0, 1080, 336.0), 128, "40 мм на DP-2 = 128 px");
    assert_eq!(thickness_px(2.0, 1080, 336.0), 6, "2 мм на DP-2 = 6 px");
    // HDMI-0: 1280 px / 340 мм — та же физика, другое целое.
    assert_eq!(thickness_px(40.0, 1280, 340.0), 150);
    assert_eq!(thickness_px(2.0, 1280, 340.0), 7);
    // Должно вниз, а не «ближе»: 40 мм на панели 3.2143 px/мм = 128.571.
    assert_eq!(thickness_px(40.0, 1080, 336.0), 128, "округление вниз");
}

#[test]
fn thickness_px_guards_zero_and_degenerate_inputs() {
    assert_eq!(thickness_px(0.0, 1080, 336.0), 0, "0 мм = полосы нет");
    assert_eq!(thickness_px(-5.0, 1080, 336.0), 0, "отрицательная ширина не рисует");
    // Долька миллиметра не имеет права схлопнуться в 0 px: линия шириной в
    // ноль пикселей — это молча пропавший цвет 2.
    assert_eq!(thickness_px(0.1, 1080, 336.0), 1, "минимум один пиксель");
    assert_eq!(thickness_px(40.0, 0, 336.0), 0, "пустая панель не рисует");
    assert_eq!(thickness_px(40.0, 1080, 0.0), 0, "нулевая высота мм не делитель");
    assert_eq!(thickness_px(f64::NAN, 1080, 336.0), 0, "NaN не рисует");
}

// --- преобладающие цвета -------------------------------------------------

#[test]
fn dominant_picks_the_two_most_populated_far_apart_bins() {
    let mut im = img(100, 100, [10, 20, 30]);
    for (i, px) in im.pixels_mut().enumerate() {
        if (6000..9000).contains(&i) {
            *px = Rgba([200, 10, 10, 255]);
        }
    }
    let c = dominant(&im).expect("кадр не пустой");
    assert_eq!(c.fill, [10, 20, 30], "первый цвет — самая населённая корзина");
    assert_eq!(c.edge, [200, 10, 10], "второй — самая населённая из дальних");
    assert!(c.distinct, "пара настоящая");
}

#[test]
fn dominant_ties_go_to_the_lower_bin() {
    let mut im = img(200, 100, [16, 16, 16]);
    for x in 100..200 {
        for y in 0..100 {
            im.put_pixel(x, y, Rgba([240, 240, 240, 255]));
        }
    }
    let c = dominant(&im).expect("кадр не пустой");
    assert_eq!(c.fill, [16, 16, 16], "при равных частотах берётся меньшая корзина");
    assert_eq!(c.edge, [240, 240, 240]);
    assert!(c.distinct);
}

#[test]
fn dominant_on_a_flat_frame_has_no_second_color() {
    let im = img(64, 64, [120, 120, 120]);
    let c = dominant(&im).expect("кадр не пустой");
    assert_eq!(c.fill, [120, 120, 120]);
    assert_eq!(c.edge, c.fill, "отличающейся корзины нет — второй цвет = первый");
    assert!(!c.distinct, "отсутствие второго цвета обязано быть сказано, а не спрятано");
    assert_eq!(dominant(&RgbaImage::new(0, 0)), None, "пустой вход — None, не паника");
}

#[test]
fn dominant_reads_only_the_sampled_grid() {
    // 512x512 = 262144 -> k = ceil(262144 / 65536) = 4, то есть берутся
    // индексы 0, 4, 8, ... Красный стоит только на сетке, синий — только вне
    // её, ровно по 20 000 пикселей. На сетке синего нет вовсе, поэтому сетка
    // даёт: база 45 536, красный 20 000, синий 0 — первый цвет базовый,
    // второй красный. Кто обходит ВСЕ пиксели: база 222 144, а красный и синий
    // по 20 000, то есть ничья, и её tie-break возьмёт синеву (индекс корзины
    // синего меньше). Этот тест и ловит разницу между «сетка» и «все».
    let mut im = img(512, 512, [10, 10, 10]);
    let total = 512u64 * 512;
    let mut red = 20_000u64;
    let mut blue = 20_000u64;
    for i in 0..total {
        let (x, y) = ((i % 512) as u32, (i / 512) as u32);
        if i % 4 == 0 {
            if red > 0 {
                im.put_pixel(x, y, Rgba([250, 10, 10, 255]));
                red -= 1;
            }
        } else if blue > 0 {
            im.put_pixel(x, y, Rgba([10, 10, 250, 255]));
            blue -= 1;
        }
    }
    let c = dominant(&im).expect("кадр не пустой");
    assert_eq!(c.fill, [10, 10, 10]);
    assert_eq!(c.edge, [250, 10, 10], "сетка обязана быть именно этой");
}

#[test]
fn dominant_is_the_mean_of_the_bin_not_its_center() {
    // Корзина 4 бита/канал — это квадрат 16x16x16, но показывать пользователю
    // надо средний цвет, иначе swatch был бы грубым по построению.
    let mut im = img(100, 100, [10, 20, 30]);
    for (i, px) in im.pixels_mut().enumerate() {
        if (5000..9000).contains(&i) {
            *px = Rgba([201, 11, 12, 255]);
        } else if i >= 9000 {
            *px = Rgba([202, 13, 14, 255]);
        }
    }
    let c = dominant(&im).expect("кадр не пустой");
    assert_eq!(c.edge, [201, 11, 12], "4000 пикселей (201,11,12) против 1000 (202,13,14)");
}

// --- куда ложится полоса -------------------------------------------------

#[test]
fn band_covers_only_the_top_of_the_widest_panel() {
    let on = render_with(Band::auto());
    let off = render_with(Band::disabled());
    let colors = dominant(&wide_source()).expect("фикстура не плоская");

    // DP-2 — самая широкая по мм панель (598 мм против 270), её верх в
    // канвасе — y 200, ширина 1920.
    let (x0, y0, x1) = (1024u32, 200u32, 2944u32);
    for y in y0..y0 + 128 {
        for x in x0..x1 {
            assert_eq!(on.get_pixel(x, y).0, [colors.fill[0], colors.fill[1], colors.fill[2], 255],
                "строка {y} колонка {x} обязана быть заливкой полосы");
        }
    }
    for y in y0 + 128..y0 + 134 {
        for x in x0..x1 {
            assert_eq!(on.get_pixel(x, y).0, [colors.edge[0], colors.edge[1], colors.edge[2], 255],
                "граница цвета 2 обязана быть ровно под полосой");
        }
    }
    // Ниже линии и вне DP-2 растр обязан совпадать с прогоном без полосы —
    // байт в байт, а не «похоже».
    for y in 0..H {
        for x in 0..W {
            let inside = (y0..y0 + 134).contains(&y) && (x0..x1).contains(&x);
            if !inside {
                assert_eq!(on.get_pixel(x, y), off.get_pixel(x, y),
                    "прогон с полосой меняет пиксель ({x},{y}) вне полосы");
            }
        }
    }
}

/// Раскладка из строки: `render_one` умеет читать её только из файла, поэтому
/// файл живёт в `/tmp` и убирается в `Drop` — красный прогон не мусорит.
/// Имя уникально на процесс и на тест (R46).
struct LayoutFile {
    path: PathBuf,
}

impl LayoutFile {
    fn write(tag: &str, json: &str) -> Self {
        let p =
            std::env::temp_dir().join(format!("wallfit-layout-{}-{tag}.json", std::process::id()));
        std::fs::remove_file(&p).ok();
        std::fs::write(&p, json).expect("layout json записан");
        Self { path: p }
    }
}

impl Drop for LayoutFile {
    fn drop(&mut self) {
        std::fs::remove_file(&self.path).ok();
    }
}

/// Стол, где САМАЯ ШИРОКАЯ панель не примыкает к правому краю канваса.
///
/// Фикстура авторов для этого не годится: у DP-2 правый край канваса
/// (1024 + 1920 = 2944) совпадает с собственным правым краем, поэтому
/// «разлить полосу по канвасу» там невыразимо — такой мутант даёт побитово
/// тот же растр и ни один тест его не заметит. Здесь широкая панель (500 мм
/// против 300) стоит слева и кончается на 1200 px из 2000, так что разлив
/// видно по верхней строке соседней панели.
///
/// Числа сняты прогоном этой же фикстуры: канвас 2000x400, `dst` панелей
/// (0,0,1200,400) и (1200,0,800,400), габарит стола 800x200 мм. Полоса на
/// левой панели — 40 мм при 400 px / 200 мм = 80 px, линия 2 мм = 4 px.
const TWO_PANELS: &str = r#"{"width":2000,"height":400,"monitors":[
  {"name":"LEFT","x":0,"y":0,"w":1200,"h":400,"mm_w":500,"mm_h":200,"bezel_mm":0.0},
  {"name":"RIGHT","x":1200,"y":0,"w":800,"h":400,"mm_w":300,"mm_h":200,"bezel_mm":0.0}],
  "bezels":{}}"#;

#[test]
fn band_stops_at_the_right_edge_of_its_panel() {
    let layout = LayoutFile::write("spill", TWO_PANELS);
    let src = common::Fixture::write("spill", &img(2400, 600, [30, 40, 50]));
    let render = |band: Band| {
        render_one(
            src.path(),
            &Render { monitors: layout.path.clone(), band, ..Render::authors_default() },
        )
        .expect("стол 800x200 мм кадром 2400x600 накрывается")
    };
    let fill = [1, 2, 3];
    let edge = [4, 5, 6];
    let on = render(Band { fill: Some(fill), edge: Some(edge), ..Band::auto() });
    let off = render(Band::disabled());

    for y in 0..80 {
        for x in 0..1200 {
            assert_eq!(on.get_pixel(x, y).0, [fill[0], fill[1], fill[2], 255],
                "строка {y} колонка {x}: полоса обязана лежать на левой панели");
        }
    }
    for y in 80..84 {
        for x in 0..1200 {
            assert_eq!(on.get_pixel(x, y).0, [edge[0], edge[1], edge[2], 255],
                "граница цвета 2 обязана быть ровно под полосой");
        }
    }
    // Весь остальной растр — байт в байт как без полосы. Правая панель
    // попадает сюда целиком, включая свои верхние строки: это и есть та
    // граница, до которой полоса не доезжает.
    for y in 0..400 {
        for x in 0..2000 {
            if (y < 84) && x < 1200 {
                continue;
            }
            assert_eq!(on.get_pixel(x, y), off.get_pixel(x, y),
                "прогон с полосой меняет пиксель ({x},{y}) вне полосы");
        }
    }
    // Отрицательный контроль: без него «правая панель не тронута» была бы
    // проверкой совпадения двух одинаковых чисел, если бы цвет полосы случайно
    // совпал с содержимым кадра.
    assert_ne!(off.get_pixel(1500, 10).0, [fill[0], fill[1], fill[2], 255]);
    assert_ne!(off.get_pixel(1500, 10).0, [edge[0], edge[1], edge[2], 255]);
}

#[test]
fn explicit_colors_replace_the_dominant_pair() {
    let band = Band { fill: Some([1, 2, 3]), edge: Some([250, 250, 250]), ..Band::auto() };
    let out = render_with(band);
    assert_eq!(out.get_pixel(2000, 250).0, [1, 2, 3, 255]);
    assert_eq!(out.get_pixel(2000, 330).0, [250, 250, 250, 255]);
}

/// Третья панель обязана менять только список кандидатов: самая широкая по мм
/// остаётся DP-2 (598 мм против 376.32 у LG и 270 у HDMI-0).
///
/// Числа сняты прогоном этой же фикстуры: канвас 4224x1280, верх DP-2 — y 200,
/// полоса 40 мм при 3.2107 px/мм = 128 px, линия 2 мм = 6 px. Мутант «полоса по
/// последней панели» дал бы на LG 136 px и правый край 4224, а «полоса по
/// канвасу» залил бы верхнюю строку LG — обе ловятся побайтовой сверкой с
/// прогоном без полосы.
#[test]
fn band_target_stays_the_widest_panel_when_a_third_one_is_added() {
    let layout = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("tests/fixtures/three-monitors-l1933s.json");
    let src = common::Fixture::write("band3", &img(2600, 800, [30, 40, 50]));
    let render = |band: Band| {
        render_one(
            src.path(),
            &Render { monitors: layout.clone(), band, ..Render::authors_default() },
        )
        .expect("кадр 2600x800 накрывает стол 1281.3x355 мм")
    };
    let on = render(Band { fill: Some([1, 2, 3]), edge: Some([4, 5, 6]), ..Band::auto() });
    let off = render(Band::disabled());
    assert_eq!((on.width(), on.height()), (4224, 1280), "канвас = bbox трёх панелей");

    for y in 200..328 {
        for x in 1024..2944 {
            assert_eq!(on.get_pixel(x, y).0, [1, 2, 3, 255], "заливка съехала ({x},{y})");
        }
    }
    for y in 328..334 {
        for x in 1024..2944 {
            assert_eq!(on.get_pixel(x, y).0, [4, 5, 6, 255], "линия цвета 2 съехала ({x},{y})");
        }
    }
    for y in 0..1280 {
        for x in 0..4224 {
            if (200..334).contains(&y) && (1024..2944).contains(&x) {
                continue;
            }
            assert_eq!(on.get_pixel(x, y), off.get_pixel(x, y),
                "полоса тронула пиксель ({x},{y}) вне своей панели");
        }
    }
    // Отрицательный контроль по верхней строке LG: без неё «не тронута» была
    // бы сверкой двух одинаковых чисел, если бы цвет полосы случайно совпал с
    // содержимым кадра.
    assert_ne!(off.get_pixel(3000, 210).0, [1, 2, 3, 255]);
    assert_ne!(off.get_pixel(3000, 210).0, [4, 5, 6, 255]);
}

#[test]
fn zero_band_mm_changes_nothing() {
    let fix = common::Fixture::write("bandzero", &wide_source());
    let plain = render_one(fix.path(), &Render::authors_default()).expect("render");
    let zero = render_one(
        fix.path(),
        &Render { band: Band { width_mm: 0.0, edge_mm: 2.0, fill: None, edge: None },
            ..Render::authors_default() },
    )
    .expect("render");
    assert_eq!(plain, zero, "--band-mm 0 обязан дать ровно тот же растр");
}

// --- CLI-контракт --------------------------------------------------------

/// Каталог под CLI-прогон: уникальное имя и чистка в `Drop`.
///
/// Номер вместо тега решает проклятие параллели: `rstest` гоняет кейсы одного
/// `#[test]` в потоках одного процесса, а старый код сначала сносил каталог
/// целиком — восемь кейсов на одном теге «bad» уничтожали `src.png` друг друга
/// (`source saved: NotFound`), и тот же механизм стирал фикстуру у двух тестов,
/// зовущих `render_with`.
///
/// `Drop`, а не вызов в конце тела: у `band_flags_reach_the_written_raster` чистка
/// была последним оператором, и красный или прерванный прогон оставлял в `/tmp` пару
/// мегабайт — `/tmp/wallfit-band-93145-ok` с `src.png` и `out.png` есть его след.
struct Sandbox(PathBuf);

static SANDBOX_SEQ: AtomicU32 = AtomicU32::new(0);

impl Sandbox {
    fn new(tag: &str) -> Self {
        let seq = SANDBOX_SEQ.fetch_add(1, Ordering::Relaxed);
        let dir = std::env::temp_dir().join(format!(
            "wallfit-band-{}-{tag}-{seq}",
            std::process::id()
        ));
        std::fs::remove_dir_all(&dir).ok();
        std::fs::create_dir_all(&dir).expect("sandbox");
        Sandbox(dir)
    }

    fn path(&self, name: &str) -> PathBuf {
        self.0.join(name)
    }
}

impl Drop for Sandbox {
    fn drop(&mut self) {
        std::fs::remove_dir_all(&self.0).ok();
    }
}

fn cli(tag: &str, extra: &[&str]) -> (Sandbox, assert_cmd::assert::Assert) {
    let dir = Sandbox::new(tag);
    let src = dir.path("src.png");
    wide_source().save(&src).expect("source saved");
    let out = dir.path("out.png");
    let layout = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/layout.json");
    let mut c = Command::cargo_bin("wallfit").expect("binary builds");
    let mut args = vec!["fit", "-i", src.to_str().unwrap(), "-o", out.to_str().unwrap(),
        "--monitors", layout.to_str().unwrap()];
    args.extend_from_slice(extra);
    let a = c.args(&args).assert();
    (dir, a)
}

#[rstest]
#[case::empty("--band-color", "")]
#[case::short("--band-color", "abc")]
#[case::long("--band-color", "aabbccd")]
#[case::junk("--band-color", "#zzzzzz")]
#[case::inner_space("--band-color", "#aa bb cc")]
#[case::negative_mm("--band-mm", "-1")]
#[case::not_a_number("--band-mm", "abc")]
#[case::edge_color("--band-edge-color", "#12")]
fn bad_band_flag_gives_rc_3(#[case] flag: &str, #[case] value: &str) {
    // Каталог ищется по флагу, а уникальность даёт счётчик в `Sandbox::new`:
    // восемь кейсов этого `rstest` живут в потоках одного процесса и до счётчика
    // сносили `src.png` друг друга (`source saved: NotFound`).
    let (_dir, a) = cli(flag, &[flag, value]);
    a.code(3);
}

#[test]
fn preview_sheet_shows_the_band_too() {
    // Лист `--preview` собирается из ТАЙЛОВ (R84), а не из холста: если полоса
    // легла только на canvas, предпросмотр показал бы другое изображение, чем
    // записанный файл, а по самому холсту этого проверить нельзя.
    // Цвет выбран такой, какого в фикстуре нет ни в одном канале (b = 0x56),
    // поэтому «0 пикселей без полосы» и «много с полосой» — про лист, а не про
    // совпадение с содержимым кадра.
    let dir = Sandbox::new("sheet");
    let src = dir.path("src.png");
    wide_source().save(&src).expect("source saved");
    let out = dir.path("out.png");
    let sheet = dir.path("sheet.png");
    let layout = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/layout.json");
    let fill = [0x12u8, 0x34, 0x56, 255];
    let count = |extra: &[&str]| -> usize {
        std::fs::remove_file(&sheet).ok();
        let mut args = vec![
            "fit", "-i", src.to_str().unwrap(), "-o", out.to_str().unwrap(),
            "--monitors", layout.to_str().unwrap(), "--preview", sheet.to_str().unwrap(),
        ];
        args.extend_from_slice(extra);
        Command::cargo_bin("wallfit").expect("binary builds").args(&args).assert().code(0);
        image::open(&sheet).expect("sheet").to_rgba8().pixels().filter(|p| p.0 == fill).count()
    };
    assert_eq!(count(&[]), 0, "без полосы такого цвета на листе быть не должно");
    let with = count(&["--band-color", "#123456"]);
    assert!(with > 0, "полоса обязана быть видна на листе, а не только в файле");
}

#[test]
fn band_flags_reach_the_written_raster() {
    let dir = Sandbox::new("ok");
    let src = dir.path("src.png");
    wide_source().save(&src).expect("source saved");
    let out = dir.path("out.png");
    let layout = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/layout.json");
    Command::cargo_bin("wallfit")
        .expect("binary builds")
        .args([
            "fit", "-i", src.to_str().unwrap(), "-o", out.to_str().unwrap(),
            "--monitors", layout.to_str().unwrap(),
            "--band-color", "#0a141e", "--band-edge-color", "#ffffff",
        ])
        .assert()
        .code(0);
    let written = image::open(&out).expect("written").to_rgba8();
    assert_eq!(written.get_pixel(2000, 250).0, [0x0a, 0x14, 0x1e, 255]);
    assert_eq!(written.get_pixel(2000, 330).0, [0xff, 0xff, 0xff, 255]);
}
