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
//! в 25 раз. `Built` на каждый сдвиг собирается один раз в `OnceLock`: трёх
//! тестов хватает на два сдвига.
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
fn built(shift_mm: (f64, f64)) -> &'static Built {
    static CLEAN: OnceLock<Built> = OnceLock::new();
    static SHIFTED: OnceLock<Built> = OnceLock::new();
    let slot = if shift_mm.0 < 0.0 { &SHIFTED } else { &CLEAN };
    slot.get_or_init(|| {
        let opts = Render { fill: Fill::Mirror, shift_mm, ..Render::authors_default() };
        let src = source();
        let l = layout();
        let fits = plan_with_layout((src.width(), src.height()), &l, &opts).expect("plan");
        build(&src, &l, &fits, opts.fill.kind_override(), &SynthCtx::none()).expect("build")
    })
}

fn count(im: &RgbaImage, color: [u8; 4]) -> usize {
    (0..im.height())
        .flat_map(|y| (0..im.width()).map(move |x| (x, y)))
        .filter(|(x, y)| im.get_pixel(*x, *y).0 == color)
        .count()
}

#[test]
fn preview_is_the_desk_including_bezels_at_four_pixels_per_mm() {
    let img = preview::desk_preview(built((0.0, 0.0)), 4.0);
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
    let b = built((0.0, 0.0));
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
}

#[test]
fn field_boundary_is_marked_only_when_there_is_a_field() {
    let clean = preview::desk_preview(built((0.0, 0.0)), 4.0);
    assert_eq!(count(&clean, [255, 0, 255, 255]), 0, "без сдвига границы достройки нет");
    let shifted = preview::desk_preview(built((-150.0, 0.0)), 4.0);
    let in_gap_band = (80..1440u32)
        .filter(|y| (676..686u32).any(|x| shifted.get_pixel(x, *y).0 == [255, 0, 255, 255]))
        .count();
    assert!(in_gap_band > 100, "граница поля не найдена у x=680 (=150 мм*4): {in_gap_band}");
    assert!(count(&shifted, [255, 0, 255, 255]) > 0);
}
