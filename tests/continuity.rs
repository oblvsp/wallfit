#![allow(clippy::unwrap_used, clippy::expect_used)]

//! Сквозное доказательство непрерывности в миллиметрах (спека раздела 5):
//! один и тот же объект в 100 мм источника обязан занять 379 px на HDMI-0 и
//! 321 px на DP-2, потому что экраны имеют разную плотность. Пиксельная
//! склейка дала бы на обоих экранах одинаковую ширину, то есть разный
//! физический размер.

use std::collections::BTreeMap;
use std::path::PathBuf;

use image::{Rgba, RgbaImage};
use wallfit::fill::fold;
use wallfit::fit::{FillKind, Side};
use wallfit::layout::{Layout, Monitor};
use wallfit::render::content_rect;
use wallfit::{Fill, Render, plan, plan_with_layout, render_one, render_with_layout};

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

/// Опции рендера с конкретной рукой достройки и сдвигом в мм: остальное —
/// авторская раскладка из фикстуры (`threshold_mm = 60`).
fn opts(fill: Fill, shift_mm: (f64, f64)) -> Render {
    Render { fill, shift_mm, ..Render::authors_default() }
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
/// выходит за правый край источника меньше чем на полпикселя (0.4 px), не
/// имеет ни одной колонки содержимого. Такая панель обязана остаться цветом
/// холста — `[0, 0, 0, 255]`, — а не колонкой источника, растянутой на всю её
/// ширину, и не прозрачными `[0, 0, 0, 0]`.
///
/// С Task 11 у случая «окно целиком за источником» (10.0 мм) другой контракт:
/// `present` пуст, содержимым и полем достраивать нечего, и это
/// `GeometryUnavailable` (rc 4) вместо чёрной панели. Здесь зафиксирован и
/// он, чтобы ни одна из двух границ не осталась без теста.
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
    // размера даёт ноль колонок. 10.0 мм: `present` пуст целиком, и это уже
    // не чёрная панель, а rc 4.
    for shift_mm in [9.6, 10.0] {
        let opts = Render { shift_mm: (shift_mm, 0.0), ..Render::authors_default() };
        let out = match render_with_layout(&path, &layout, &opts) {
            Ok(out) => out,
            Err(err) => {
                assert_eq!(err.rc(), 4, "окно RIGHT целиком вне источника при {shift_mm} мм: {err}");
                assert!(shift_mm > 9.9, "при 9.6 мм кроя хватает на чёрную панель: rc 4 здесь — регресс");
                continue;
            }
        };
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

// --- Task 11: достройка поля в пикселях панели -------------------------------

#[test]
fn sixty_mm_shift_leaves_228_canvas_px_of_field_on_hdmi0() {
    let hdmi = &plan((8930, 3400), &opts(Fill::Auto, (-60.0, 0.0))).expect("plan")[0];
    assert_eq!(
        hdmi.gap_px(Side::Left),
        Some(228),
        "gap_px обязан считать от мм панели: 60 мм * 1024/270 = 227.6 -> 228, а не от пикселей источника (Task 8 уже закрепляет это своим тестом)"
    );
    let c = content_rect(hdmi).expect("content");
    assert_eq!((c.x, c.w), (228, 796), "остались 210 мм = 796 px, поле 60 мм = 228 px");
    assert_eq!(c.x + c.w, hdmi.dst.w, "справа поля нет");
    assert!(hdmi.gap_px(Side::Right).is_none());
    assert_eq!(hdmi.gap_px(Side::Top), None);
}

#[test]
fn mirror_field_is_an_exact_copy_of_the_resized_content() {
    let o = opts(Fill::Mirror, (-60.0, 0.0));
    let path = stripe_source("mirror-field");
    let out = render_one(&path, &o).expect("render");
    let c = content_rect(&plan((8930, 3400), &o).expect("plan")[0]).expect("content");
    for x in 0..c.x {
        let from = c.x + fold((c.x - 1 - x) as i64, c.w as i64) as u32;
        assert_eq!(out.get_pixel(x, 640), out.get_pixel(from, 640), "поле на x={x} не зеркало");
    }
    let filled = (0..c.x).filter(|x| out.get_pixel(*x, 640).0 != [0, 0, 0, 255]).count();
    assert!(filled > 100, "поле почти целиком чёрное: заполнено {filled} из {}", c.x);
    std::fs::remove_file(&path).ok();
}

#[test]
fn crossfade_is_continuous_with_the_seam() {
    let o = opts(Fill::Auto, (-60.0, 0.0));
    let path = stripe_source("crossfade-seam");
    let out = render_one(&path, &o).expect("render");
    let fits = plan((8930, 3400), &o).expect("plan");
    let c = content_rect(&fits[0]).expect("content");
    assert_eq!(
        out.get_pixel(c.x - 1, 640),
        out.get_pixel(c.x, 640),
        "шов: первый пиксель поля обязан совпасть с последним пикселем содержимого"
    );
    // R59: сравнение `o.fill == Fill::Auto` было бы тривиально истинным — этот
    // тест сам такие опции и собрал. Настоящее утверждение: порог 60 мм при
    // 60 мм провала выбирает crossfade, и именно его отдаёт `plan`.
    assert_eq!(
        fits[0].fill.kind,
        FillKind::Crossfade,
        "при 60 мм авто обязан выбрать crossfade, а не патчи: {:?}",
        fits[0].fill
    );
    std::fs::remove_file(&path).ok();
}

#[test]
fn big_field_without_synthesizer_renders_crossfade() {
    let path = stripe_source("big-field");
    let auto = render_one(&path, &opts(Fill::Auto, (-150.0, 0.0))).expect("auto -150");
    let cf = render_one(&path, &opts(Fill::Crossfade, (-150.0, 0.0))).expect("cf -150");
    assert!(matches!(
        plan((8930, 3400), &opts(Fill::Auto, (-150.0, 0.0))).expect("plan")[0].fill.kind,
        FillKind::Patches
    ));
    assert_eq!(auto.as_raw(), cf.as_raw(), "до Task 12 большая рука = crossfade");
    let c = content_rect(&plan((8930, 3400), &opts(Fill::Auto, (-150.0, 0.0))).expect("plan")[0]).expect("content");
    assert_eq!((c.x, c.w), (569, 455), "150 мм = 1500 px источника = 569 px холста");
    std::fs::remove_file(&path).ok();
}

#[test]
fn field_larger_than_the_source_is_an_error_not_a_black_canvas() {
    let path = stripe_source("field-larger");
    let err = render_one(&path, &opts(Fill::Auto, (-9000.0, 0.0))).expect_err("must fail");
    assert_eq!(err.rc(), 4, "окно целиком вне источника -> GeometryUnavailable, а не panic: {err}");
    std::fs::remove_file(&path).ok();
}

/// R55: вырожденный крой не обязан превращаться в фантомную колонку
/// содержимого. `content_rect` округляет размер сам, и `.max(1.0)` раздул бы
/// нулевую ширину до одной колонки: `panel_patch` вызвал бы `resize` на пустом
/// крое (image 0.25.10 `sample.rs:974-982` + `buffer.rs:1249` возвращают
/// прозрачный буфер вместо panic), а `extend` начал бы зеркалировать именно
/// эту выдуманную колонку. Здесь правая панель стола при сдвиге 9.6 мм имеет
/// непустой `present` (0.4 px) и пустой крой — панель обязана остаться
/// непрозрачно чёрной, а её содержимое — нулевой ширины.
#[test]
fn degenerate_crop_has_no_phantom_content_column() {
    let layout = Layout {
        width: 20,
        height: 10,
        monitors: vec![
            Monitor { name: "LEFT".into(), x: 0, y: 0, w: 10, h: 10, mm_w: 10.0, mm_h: 10.0, bezel_mm: 0.0 },
            Monitor { name: "RIGHT".into(), x: 10, y: 0, w: 10, h: 10, mm_w: 10.0, mm_h: 10.0, bezel_mm: 0.0 },
        ],
        bezels: BTreeMap::new(),
    };
    let path = flat_source("phantom-column", 20, 10);
    let o = Render { shift_mm: (9.6, 0.0), ..Render::authors_default() };
    let fits = plan_with_layout((20, 10), &layout, &o).expect("plan");
    let right = &fits[1];
    assert!(!right.fill.present.is_empty(), "present правой панели обязан быть непустым: {:?}", right.fill.present);
    let c = content_rect(right).expect("content_rect при непустом present");
    assert_eq!((c.w, c.h), (0, 10), "вырожденный крой не обязан давать фантомную колонку содержимого: {c:?}");
    let out = render_with_layout(&path, &layout, &o).expect("render");
    assert!(
        out.pixels().all(|p| p.0[3] == 255),
        "в холсте завелись прозрачные пиксели при вырожденном крое"
    );
    for x in 10..20 {
        for y in 0..10 {
            assert_eq!(out.get_pixel(x, y).0, [0, 0, 0, 255], "панель RIGHT при вырожденном крое");
        }
    }
    assert!(
        (0..10).any(|x| (0..10).any(|y| out.get_pixel(x, y).0[0] > 128)),
        "панель LEFT без содержимого: тест вырожден"
    );
    std::fs::remove_file(&path).ok();
}
