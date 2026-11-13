#![allow(clippy::unwrap_used, clippy::expect_used)]

//! Сквозное доказательство непрерывности в миллиметрах (спека раздела 5):
//! один и тот же объект в 100 мм источника обязан занять 379 px на HDMI-0 и
//! 321 px на DP-2, потому что экраны имеют разную плотность. Пиксельная
//! склейка дала бы на обоих экранах одинаковую ширину, то есть разный
//! физический размер.

use std::collections::BTreeMap;
use std::path::PathBuf;

use image::{Rgba, RgbaImage};
use wallfit::layout::{Layout, Monitor};
use wallfit::{Render, render_one, render_with_layout};

/// 8930 x 3400 = стол 893 x 340 мм ровно по 10 px/мм: cover-окно совпадает
/// с источником, а при `shift_mm = (0, 0)` поле `missing` пусто и достройка
/// поля (Task 11) в этих тестах не нужна. Чёрные полосы шириной 1000 px =
/// ровно 100 мм.
fn stripe_source(tag: &str) -> PathBuf {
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
    // R46: имя уникально на процесс И на тест. `nextest` изолирует процессы,
    // но `cargo test` гоняет тесты одного файла в потоках одного процесса, и
    // без метки второй тест стирал бы фикстуру первого.
    let pid = std::process::id();
    let p = std::env::temp_dir().join(format!("wallfit-stripe-{pid}-{tag}.png"));
    // Чистка и до записи, и после всех проверок, всегда через `.ok()`:
    // упавший assert не должен навсегда оставлять 8930x3400 в /tmp, а
    // впереди ещё чистка этим же вызовом.
    std::fs::remove_file(&p).ok();
    im.save(&p).expect("save");
    p
}

/// Однотонный белый источник `w x h`: тесту вырожденного кроя важна не
/// картина, а непрозрачные пиксели, которые не должны попасть в холст.
/// Имя файла — с теми же уникальностью и чисткой, что у полосы.
fn flat_source(tag: &str, w: u32, h: u32) -> PathBuf {
    let im = RgbaImage::from_pixel(w, h, Rgba([255, 255, 255, 255]));
    let pid = std::process::id();
    let p = std::env::temp_dir().join(format!("wallfit-flat-{pid}-{tag}.png"));
    std::fs::remove_file(&p).ok();
    im.save(&p).expect("save");
    p
}

fn dark_columns(img: &RgbaImage, x0: u32, x1: u32, y: u32) -> u32 {
    (x0..x1).filter(|&x| img.get_pixel(x, y).0[0] < 128).count() as u32
}

#[test]
fn same_100mm_object_measures_379_and_321_px_on_the_two_panels() {
    let path = stripe_source("mm");
    let out = render_one(&path, &Render::authors_default()).expect("render");

    assert_eq!((out.width(), out.height()), (2944, 1280), "canvas = bbox");

    let hdmi = dark_columns(&out, 0, 1024, 640);
    let dp2 = dark_columns(&out, 1024, 2944, 640);

    assert!((378..=381).contains(&hdmi), "HDMI-0 обязан показать 100 мм как 379 px, вышло {hdmi}");
    assert!((320..=323).contains(&dp2), "DP-2 обязан показать 100 мм как 321 px, вышло {dp2}");
    // Сравнение отношения hdmi/dp2 с допуском 1 % не могло упасть вовсе: весь
    // диапазон 378..=381 против 320..=323 лежит внутри него (378/323 =
    // 1.170279, 381/320 = 1.190625 при цели 1.181234).
    // Держим обе проверки по диапазонам (связь с числами спеки §5) и
    // добавляем физическое равенство: один и тот же объект в 100 мм обязан
    // измеряться на двух панелях с расхождением не больше половины
    // миллиметра. На замеренных 379/321 это 99.9316 мм против 99.9781 мм,
    // разница 0.0465 мм; наивная пиксельная склейка (330 px на обеих
    // панелях) даёт 15.4581 мм и отсекается.
    let hdmi_mm = hdmi as f64 * 270.0 / 1024.0;
    let dp2_mm = dp2 as f64 * 598.0 / 1920.0;
    let diff = (hdmi_mm - dp2_mm).abs();
    assert!(diff < 0.5, "100 мм на HDMI-0 = {hdmi_mm} мм, на DP-2 = {dp2_mm} мм, разница {diff} мм");
    std::fs::remove_file(&path).ok();
}

#[test]
fn dead_strip_and_vertical_offset() {
    let path = stripe_source("strip");
    let out = render_one(&path, &Render::authors_default()).expect("render");

    // магента на desk mm 1..3 видна на HDMI-0: целиком магентны строки
    // холста 4, 6, 7, 8, 10 (замерено), 3 и 11 дают подмесь белого.
    let hdmi_rows = (0..200).filter(|y| (0u32..1024).any(|x| out.get_pixel(x, *y).0 == [255, 0, 255, 255])).count();
    assert!(hdmi_rows >= 2, "ни одна строка не попала в HDMI-0: {hdmi_rows}");
    // над DP-2 (y < 200) и на самом DP-2 этой строки нет: 3 мм < 4 мм смещения панели
    let dp2_magenta = (200..1280).filter(|y| (1024u32..2944).any(|x| out.get_pixel(x, *y).0 == [255, 0, 255, 255])).count();
    assert_eq!(dp2_magenta, 0, "смещение панелей по вертикали потеряно");
    // мёртвая полоса 1920x200 остаётся чёрной
    assert_eq!(out.get_pixel(2000, 100).0, [0, 0, 0, 255]);
    std::fs::remove_file(&path).ok();
}

/// Вырожденный `present`. Правая панель стола, у которой окно
/// выходит за правый край источника меньше чем на полпикселя (0.4 px) либо
/// целиком за него, не имеет ни одной колонки содержимого. Такая панель
/// обязана остаться цветом холста — `[0, 0, 0, 255]`, — а не колонкой
/// источника, растянутой на всю её ширину, и не прозрачными `[0, 0, 0, 0]`.
///
/// Раскладка собрана вручную и крошечная (два монитора 10x10 px по 10x10 мм,
/// стол 20x10 мм, источник 20x10 px): при `mm_per_px` ровно 1.0 смещение окна
/// в миллиметрах переводится в пиксели источника без округлений, и долю
/// `present` можно задать одним числом.
#[test]
fn degenerate_present_leaves_the_panel_opaque_black() {
    let layout = Layout {
        width: 20,
        height: 10,
        monitors: vec![
            Monitor { name: "LEFT".into(), x: 0, y: 0, w: 10, h: 10, mm_w: 10.0, mm_h: 10.0, bezel_mm: 0.0 },
            Monitor { name: "RIGHT".into(), x: 10, y: 0, w: 10, h: 10, mm_w: 10.0, mm_h: 10.0, bezel_mm: 0.0 },
        ],
        bezels: BTreeMap::new(),
    };
    let path = flat_source("degenerate", 20, 10);
    // 9.6 мм: правый край RIGHT уходит за источник на 0.4 px — округление
    // размера даёт ноль колонок. 10.0 мм: `present` пуст целиком.
    for shift_mm in [9.6, 10.0] {
        let opts = Render { shift_mm: (shift_mm, 0.0), ..Render::authors_default() };
        let out = render_with_layout(&path, &layout, &opts).expect("render");
        assert_eq!((out.width(), out.height()), (20, 10), "canvas = bbox при {shift_mm} мм");
        for x in 10..20 {
            for y in 0..10 {
                assert_eq!(
                    out.get_pixel(x, y).0,
                    [0, 0, 0, 255],
                    "панель RIGHT обязана быть чёрной при сдвиге {shift_mm} мм"
                );
            }
        }
        assert!(
            out.pixels().all(|p| p.0[3] == 255),
            "в холсте завелись прозрачные пиксели при сдвиге {shift_mm} мм"
        );
        // левая панель обязана показать содержимое, иначе обе проверки выше
        // проходили бы и на полностью чёрном холсте
        assert!(
            (0..10).any(|x| (0..10).any(|y| out.get_pixel(x, y).0[0] > 128)),
            "панель LEFT без содержимого при {shift_mm} мм: тест вырожден"
        );
    }
    std::fs::remove_file(&path).ok();
}
