#![allow(clippy::unwrap_used, clippy::expect_used)]
//! `--preview`: мм-полотно стола, мёртвая полоса и граница достройки
//! (спека §7, Task 14).
//!
//! Тесты вызывают `render::build` напрямую, минуя `fit_file`: лист описывает
//! геометрию, а не вердикт приёмки, и привязка к `--scrim` только замедлила бы
//! проверку. Вход — 1786x680 px при том же столе 893x340 мм, то есть 2 px/мм
//! вместо 10 (R86): `content_rect` в пикселях панели от масштаба не зависит
//! (300/540 = 1500/2700 -> те же 569 px и 455 px), поэтому все мм-ожидания
//! ниже остаются в силе, а декод и единственная интерполяция дешевле примерно
//! в 25 раз. `Built` собирается один раз на сдвиг и живёт в именованном
//! `OnceLock` (M5): кэш привязан к конкретному раскладу, а не к знаку сдвига,
//! поэтому три теста делят два билда и ни один не получает чужой растр.
//!
//! Файлов на диск тест не пишет вовсе: `build` принимает растр (R85), поэтому
//! гигиена `/tmp` (R46) соблюдается по построению.

use std::path::PathBuf;
use std::sync::OnceLock;

use image::{Rgba, RgbaImage};
use wallfit::render::{build, Built, SynthCtx};
use wallfit::{preview, Fill, Render, plan_with_layout};

fn layout() -> wallfit::layout::Layout {
    wallfit::config::read_monitors(
        &PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/layout.json"),
    )
    .expect("layout")
}

/// Белое поле 1786x680 = 893x340 мм при 2 px/мм с чёрной полосой 100 px =
/// 50 мм. Пиксели содержимого эти тесты не читают, но однотонный вход не
/// отличал бы реальное содержимое панели от достройки поля.
fn source() -> RgbaImage {
    let mut im = RgbaImage::from_pixel(1786, 680, Rgba([255, 255, 255, 255]));
    for x in 100..300 {
        for y in 0..680 {
            im.put_pixel(x, y, Rgba([0, 0, 0, 255]));
        }
    }
    im
}

/// Один `Built` на сдвиг (R86): план и одна интерполяция на панель недешевы,
/// а читают из него здесь только геометрию. `SynthCtx::none()` (R69) — ни
/// один тест этого файла не зависит от внешнего бинаря.
fn build_at(shift_mm: (f64, f64)) -> Built {
    let opts = Render { fill: Fill::Mirror, shift_mm, ..Render::authors_default() };
    let src = source();
    let l = layout();
    let fits = plan_with_layout((src.width(), src.height()), &l, &opts).expect("plan");
    build(&src, &l, &fits, opts.fill.kind_override(), &SynthCtx::none()).expect("build")
}

/// Расклад без сдвига: поле достройки пустое, границы поля на листе нет.
/// Кэш именованный (M5): ветка по знаку сдвига молча отдала бы кому-нибудь
/// с `-300` растр, собранный для `-150`.
fn built_clean() -> &'static Built {
    static CLEAN: OnceLock<Built> = OnceLock::new();
    CLEAN.get_or_init(|| build_at((0.0, 0.0)))
}

/// Тот же расклад, сдвинутый на -150 мм по x: у HDMI-0 появляется поле.
fn built_shifted() -> &'static Built {
    static SHIFTED: OnceLock<Built> = OnceLock::new();
    SHIFTED.get_or_init(|| build_at((-150.0, 0.0)))
}

fn count(im: &RgbaImage, color: [u8; 4]) -> usize {
    (0..im.height())
        .flat_map(|y| (0..im.width()).map(move |x| (x, y)))
        .filter(|(x, y)| im.get_pixel(*x, *y).0 == color)
        .count()
}

#[test]
fn preview_is_the_desk_including_bezels_at_four_pixels_per_mm() {
    let img = preview::desk_preview(built_clean(), 4.0);
    assert_eq!((img.width(), img.height()), (3732, 1520), "(893+40) x (340+40) мм при 4 px/мм");
    // Корпус рисуется НАРУЖУ от прямоугольника панели: у HDMI-0 рамка 20 мм,
    // pad = round(20 x 4) = 80 px, поэтому кольцо занимает x 0..1160,
    // y 0..1440 и закрывает угол листа. Фон остаётся только за внешним краем
    // кольца DP-2: 1260 + 2392 + round(5 x 4) = 3672.
    assert_eq!(img.get_pixel(0, 0).0, [96, 96, 96, 255], "угол листа — корпус HDMI-0, не фон");
    assert_eq!(img.get_pixel(3731, 0).0, [24, 24, 24, 255], "правее внешнего края — фон");
}

#[test]
fn dead_gap_is_hatched_and_counts_exactly() {
    let b = built_clean();
    let rects = preview::dead_rects(&b.desk, 4.0, 80);
    let gap = rects.iter().find(|r| r.w == 100).expect("25 мм зазора = 100 px");
    assert_eq!(gap.h, 1360, "зазор на всю высоту стола");
    assert_eq!(gap.x, 1160, "x = pad 80 + 270 мм*4");
    let img = preview::desk_preview(b, 4.0);
    let hatched = (80..1440u32)
        .flat_map(|y| (1160..1260u32).map(move |x| (x, y)))
        .filter(|(x, y)| img.get_pixel(*x, *y).0 == [200, 200, 200, 255])
        .count();
    assert_eq!(hatched, 17_000, "100x1360 px при шаге 8 = ровно 1/8 площади");
    // M9: полоса вертикального смещения DP-2 (замер из находок ревью:
    // 1260, 80, 2392, 16 = y-сдвиг 4 мм при 4 px/мм) — второй мёртвый
    // прямоугольник,
    // и он обязан штриховаться так же ровно: 2392 делится на 8 без остатка,
    // поэтому 299 штрих-пикселей на строку и 16 строк.
    let band = rects
        .iter()
        .find(|r| (r.x, r.y, r.w, r.h) == (1260, 80, 2392, 16))
        .expect("полоса вертикального смещения DP-2 = 16 px");
    assert_eq!(band.w, 2392, "полоса на всю ширину панели DP-2");
    let banded = (80..96u32)
        .flat_map(|y| (1260..3652u32).map(move |x| (x, y)))
        .filter(|(x, y)| img.get_pixel(*x, *y).0 == [200, 200, 200, 255])
        .count();
    assert_eq!(banded, 4_784, "2392x16 px при шаге 8 = ровно 1/8 площади");
}

/// F3: рамка на листе берётся ОТТОВА, откуда и геометрия стола, — из
/// `Monitor::bezel_mm`. Карта `bezels` в файле `--monitors` опциональна
/// (`#[serde(default)]`, `src/config.rs:40`), и лист, который читает только
/// её, при законном входном файле тихо теряет отступ: вместо 3732x1520
/// выходит 3572x1360, кольца сжимаются до `.max(1)`, корпуса обрезаются по
/// краю листа, а миллиметровые зазоры остаются настоящими.
///
/// Рендер здесь не нужен: лист считается по столу и раскладке, поэтому
/// `Built` собирается вручную (все поля `pub`), а пиксельная часть остаётся
/// на трёх тестах выше (R86).
#[test]
fn sheet_reads_the_bezel_from_monitors_not_from_the_bezels_map() {
    let json = r#"{
        "width": 2944,
        "height": 1280,
        "monitors": [
            { "name": "HDMI-0", "x": 0, "y": 0, "w": 1024, "h": 1280,
              "mm_w": 270, "mm_h": 340, "bezel_mm": 20.0 },
            { "name": "DP-2", "x": 1024, "y": 200, "w": 1920, "h": 1080,
              "mm_w": 598, "mm_h": 336, "bezel_mm": 5.0 }
        ]
    }"#;
    let l = wallfit::config::read_monitors_from_str(json, "memory").expect("layout");
    assert!(l.bezels.is_empty(), "карты рамок в файле нет — это законный вход");
    let built = wallfit::render::Built {
        canvas: RgbaImage::new(0, 0),
        patches: vec![],
        fits: vec![],
        desk: wallfit::desk::desk_geometry(&l).expect("desk"),
        layout: l,
        content: vec![],
    };
    let img = preview::desk_preview(&built, 4.0);
    assert_eq!(
        (img.width(), img.height()),
        (3732, 1520),
        "893+2x20 мм на 340+2x20 мм при 4 px/мм; 3572x1360 = лист без отступа под корпуса"
    );
    assert_eq!(img.get_pixel(0, 0).0, [96, 96, 96, 255], "угол занят кольцом HDMI-0");
    let hatched = (80..1440u32)
        .flat_map(|y| (1160..1260u32).map(move |x| (x, y)))
        .filter(|(x, y)| img.get_pixel(*x, *y).0 == [200, 200, 200, 255])
        .count();
    assert_eq!(hatched, 17_000, "зазор стоит на x=1160 даже без карты рамок");
}

#[test]
fn field_boundary_is_marked_only_when_there_is_a_field() {
    let clean = preview::desk_preview(built_clean(), 4.0);
    assert_eq!(count(&clean, [255, 0, 255, 255]), 0, "без сдвига границы достройки нет");
    let shifted = preview::desk_preview(built_shifted(), 4.0);
    let in_gap_band = (80..1440u32)
        .filter(|y| (676..686u32).any(|x| shifted.get_pixel(x, *y).0 == [255, 0, 255, 255]))
        .count();
    assert!(in_gap_band > 100, "граница поля не найдена у x=680 (=150 мм*4): {in_gap_band}");
    assert!(count(&shifted, [255, 0, 255, 255]) > 0);
}

/// F2: путь вставки тайлов. Ни одна предыдущая проверка не смотрела ВНУТРЬ
/// прямоугольника панели: `(0, 0)` — кольцо корпуса, `(3731, 0)` — фон,
/// `1160..1260` — зазор, `676..686` — пурпур. Без этого теста удалённый цикл
/// nearest-neighbour оставлял на листе одни корпуса — внутренность панели
/// при этом фон (24, 24, 24), а весь набор — зелёным. То есть заглавное
/// поведение задачи («рамки панелей» = что реально видит экран) переставало
/// существовать, и ни одна проверка этого не замечала.
///
/// Замер листа на чистом сборе (сдвиг 0), вход 1786x680 с чёрной полосой
/// 100..300 px, то есть 50..150 мм стола:
/// * HDMI-0, ряд `y = 700`: `80..276` белый, `281..681` чёрный (полоса
///   источника, 100 мм = 400 px при 4 px/мм), `685..1160` белый;
/// * DP-2, ряд `y = 800`: `1260..3652` белый целиком;
/// * чёрных пикселей на всём листе 535 840 при потолке 400 x 1360 = 544 000
///   (кромка полосы мягкая после `resize`, поэтому чуть меньше).
#[test]
fn panel_bodies_show_the_patched_tiles() {
    let b = built_clean();
    assert_eq!(b.patches.len(), b.fits.len(), "тайль есть у каждой панели плана");
    let img = preview::desk_preview(b, 4.0);
    assert_eq!(
        img.get_pixel(400, 700).0,
        [0, 0, 0, 255],
        "чёрная полоса источника (50..150 мм) лежит ВНУТРИ корпуса HDMI-0, а не под ним"
    );
    assert_eq!(img.get_pixel(800, 700).0, [255, 255, 255, 255], "правее полосы — белое поле того же тайля");
    assert_eq!(img.get_pixel(2000, 800).0, [255, 255, 255, 255], "тайль DP-2 тоже доехал до листа");
    let black = count(&img, [0, 0, 0, 255]);
    assert!(
        black > 500_000 && black <= 544_000,
        "полоса 100 x 340 мм = 400 x 1360 px при 4 px/мм, всего чёрных {black}"
    );
    assert!(count(&img, [96, 96, 96, 255]) > 0, "корпуса никуда не делись");
}
