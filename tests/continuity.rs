#![allow(clippy::unwrap_used, clippy::expect_used)]

//! Сквозное доказательство непрерывности в миллиметрах (спека раздела 5):
//! один и тот же объект в 100 мм источника обязан занять 379 px на HDMI-0 и
//! 321 px на DP-2, потому что экраны имеют разную плотность. Пиксельная
//! склейка дала бы на обоих экранах одинаковую ширину, то есть разный
//! физический размер.

use std::path::PathBuf;

use image::{Rgba, RgbaImage};
use wallfit::{Render, render_one};

/// 8930 x 3400 = стол 893 x 340 мм ровно по 10 px/мм: cover-окно совпадает
/// с источником, а при `shift_mm = (0, 0)` поле `missing` пусто и достройка
/// поля (Task 11) в этих тестах не нужна. Чёрные полосы шириной 1000 px =
/// ровно 100 мм.
fn stripe_source() -> PathBuf {
    let mut im = RgbaImage::from_pixel(8930, 3400, Rgba([255, 255, 255, 255]));
    for x in 500..1500 {
        for y in 0..3400 {
            im.put_pixel(x, y, Rgba([0, 0, 0, 255]));
        }
    }
    for x in 4000..5000 {
        for y in 0..3400 {
            im.put_pixel(x, y, Rgba([0, 0, 0, 255]));
        }
    }
    // Магента на desk mm 1..3 = source y 10..30 (R45). С полосой в 10 px
    // строго магентами выходили ровно 2 строки холста (8 и 10) — впритык к
    // порогу `>= 2`, без всякого запаса: при вертикальном даунскейле
    // 3400 -> 1280 окно Lanczos3 шире полосы (поддержка 7.97 px источника в
    // обе стороны), и только на двух центрах вклады белого сходятся почти в
    // нуль из-за знакопеременности весов Lanczos3. С 20 px целиком магентных
    // строк уже 5 (4, 6, 7, 8, 10). Полоса остаётся ниже смещения DP-2 в
    // 4 мм, поэтому проверка вертикального сдвига не теряет силы.
    for x in 0..8930 {
        for y in 10..30 {
            im.put_pixel(x, y, Rgba([255, 0, 255, 255]));
        }
    }
    // R46: два теста пишут фикстуру в параллельных процессах nextest, поэтому
    // имя обязано быть уникальным на процесс.
    let p = std::env::temp_dir().join(format!("wallfit-stripe-{}.png", std::process::id()));
    im.save(&p).expect("save");
    p
}

fn dark_columns(img: &RgbaImage, x0: u32, x1: u32, y: u32) -> u32 {
    (x0..x1).filter(|&x| img.get_pixel(x, y).0[0] < 128).count() as u32
}

#[test]
fn same_100mm_object_measures_379_and_321_px_on_the_two_panels() {
    let path = stripe_source();
    let out = render_one(&path, &Render::authors_default()).expect("render");
    std::fs::remove_file(&path).expect("cleanup");

    assert_eq!((out.width(), out.height()), (2944, 1280), "canvas = bbox");

    let hdmi = dark_columns(&out, 0, 1024, 640);
    let dp2 = dark_columns(&out, 1024, 2944, 640);

    assert!((378..=381).contains(&hdmi), "HDMI-0 обязан показать 100 мм как 379 px, вышло {hdmi}");
    assert!((320..=323).contains(&dp2), "DP-2 обязан показать 100 мм как 321 px, вышло {dp2}");
    let ratio = hdmi as f64 / dp2 as f64;
    let want = (1024.0 / 270.0) / (1920.0 / 598.0);
    assert!((ratio - want).abs() / want < 0.01, "пиксельная склейка дала бы 1.0, а надо {want}: {ratio}");
}

#[test]
fn dead_strip_and_vertical_offset() {
    let path = stripe_source();
    let out = render_one(&path, &Render::authors_default()).expect("render");
    std::fs::remove_file(&path).expect("cleanup");

    // магента на desk mm 1..3 видна на HDMI-0: целиком магентны строки
    // холста 4, 6, 7, 8, 10 (замерено), 3 и 11 дают подмесь белого.
    let hdmi_rows = (0..200).filter(|y| (0u32..1024).any(|x| out.get_pixel(x, *y).0 == [255, 0, 255, 255])).count();
    assert!(hdmi_rows >= 2, "ни одна строка не попала в HDMI-0: {hdmi_rows}");
    // над DP-2 (y < 200) и на самом DP-2 этой строки нет: 3 мм < 4 мм смещения панели
    let dp2_magenta = (200..1280).filter(|y| (1024u32..2944).any(|x| out.get_pixel(x, *y).0 == [255, 0, 255, 255])).count();
    assert_eq!(dp2_magenta, 0, "смещение панелей по вертикали потеряно");
    // мёртвая полоса 1920x200 остаётся чёрной
    assert_eq!(out.get_pixel(2000, 100).0, [0, 0, 0, 255]);
}
