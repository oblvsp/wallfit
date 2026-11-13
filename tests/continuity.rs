#![allow(clippy::unwrap_used, clippy::expect_used)]

//! Сквозное доказательство непрерывности в миллиметрах (спека раздела 5):
//! один и тот же объект в 100 мм источника обязан занять 379 px на HDMI-0 и
//! 321 px на DP-2, потому что экраны имеют разную плотность. Пиксельная
//! склейка дала бы на обоих экранах одинаковую ширину, то есть разный
//! физический размер.

use std::collections::BTreeMap;
use std::path::PathBuf;

use image::{Rgba, RgbaImage};
use wallfit::fit::{FillKind, Side};
use wallfit::layout::{Layout, Monitor};
use wallfit::render::content_rect;
use wallfit::geom::RectPx;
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
/// С Task 11 промах одной панели больше не убивает рендер (спека §5 шаг 3):
/// при 10.0 мм `present` панели RIGHT пуст и достраивать её нечем, но LEFT
/// остаётся с содержимым, поэтому обе итерации дают rc 0, непрозрачно чёрную
/// RIGHT и нормальный LEFT. `GeometryUnavailable` (rc 4, спека §8 строка 4)
/// остаётся только за случаем «ни одна панель не получила содержимого».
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
    // размера даёт ноль колонок. 10.0 мм: `present` пуст целиком. Границы
    // кончаются одинаково: чёрная RIGHT и живой LEFT, потому что содержимое
    // на столе есть (R63).
    for shift_mm in [9.6, 10.0] {
        let opts = Render { shift_mm: (shift_mm, 0.0), ..Render::authors_default() };
        let out = render_with_layout(&path, &layout, &opts)
            .expect("промах одной панели не обязан убивать весь рендер");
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
    // Два сдвига, а не один:
    // * -60 мм: поле 228 px КОРОЧЕ содержимого (796 px), все k < len, и
    //   треугольный `fold` совпадает с любой пилой `i.rem_euclid(len)` —
    //   этот случай мутацию «fold = rem_euclid» убивать не может по геометрии;
    // * -200 мм: поле 759 px шире содержимого 265 px (замерено: content =
    //   RectPx { x: 759, y: 0, w: 265, h: 1280 } при present.w = 700 px), k
    //   перешагивает через len несколько раз, и только здесь зеркало обязано
    //   свернуться обратно. Именно этот случай валится на пиле (мутация е).
    //
    // Minor 4: ожидание считается своей двухстрочной формулой, а НЕ вызовом
    // `wallfit::fill::fold`. Иначе тест круговой: мутация подменяет и
    // ожидание, и код, и проверка остаётся зелёной. `fold` теперь тестируется
    // своим юнитом `fold_table` и независимо — здесь.
    for (shift_mm, tag, expect_wrap) in [(-60.0, "mirror-field", false), (-200.0, "mirror-field-wrap", true)] {
        let o = opts(Fill::Mirror, (shift_mm, 0.0));
        let path = stripe_source(tag);
        let out = render_one(&path, &o).expect("render");
        let c = content_rect(&plan((8930, 3400), &o).expect("plan")[0]).expect("content");
        let w = i64::from(c.w);
        let wraps = i64::from(c.x) >= w;
        for x in 0..c.x {
            let k = i64::from(c.x - 1 - x);
            let m = k.rem_euclid(2 * w);
            let mirrored = if m >= w { 2 * w - 1 - m } else { m };
            let from = c.x + u32::try_from(mirrored).expect("зеркальный индекс внутри поля");
            assert_eq!(out.get_pixel(x, 640), out.get_pixel(from, 640), "поле на x={x} не зеркало при {shift_mm} мм");
        }
        let filled = (0..c.x).filter(|x| out.get_pixel(*x, 640).0 != [0, 0, 0, 255]).count();
        assert!(filled > 100, "поле почти целиком чёрное при {shift_mm} мм: заполнено {filled} из {}", c.x);
        // проверка не выродилась: второй случай обязан именно заворачивать,
        // иначе он геометрически совпадает с первым и мутацию е не убьёт
        assert_eq!(wraps, expect_wrap, "случай {shift_mm} мм: поле c.x={} против содержимого w={}", c.x, c.w);
        std::fs::remove_file(&path).ok();
    }
}

/// Minor 5: вертикальная полоса поля сквозным тестом. Все остальные
/// интеграционные случаи Task 11 имеют `content.y = 0, h = dst.h`, поэтому
/// починка R57 (пропуск пикселя только при попадании внутрь по обеим осям)
/// держала ровно одним юнитом `corner_uses_both_axes`. Здесь `shift_mm =
/// (0.0, -60.0)` кладёт на HDMI-0 верхнюю полосу, и пиксель внутри
/// горизонтального разброса содержимого обязан (а) не быть чёрным и (б)
/// совпасть с зеркальным чтением по вертикали — по независимой формуле
/// треугольника, как в тесте горизонтального поля.
#[test]
fn vertical_field_band_is_mirrored_rows_of_the_content() {
    let o = opts(Fill::Mirror, (0.0, -60.0));
    let path = stripe_source("vertical-band");
    let fits = plan((8930, 3400), &o).expect("plan");
    let c = content_rect(&fits[0]).expect("content");
    let out = render_one(&path, &o).expect("render");
    // Замерено этим прогоном: src HDMI-0 = RectF64 { x: 0.0, y: -600.0,
    // w: 2700.0, h: 3400.0 }, present = RectF64 { x: 0.0, y: 0.0, w: 2700.0,
    // h: 2800.0 }, содержимое панели — строки 226..1280, то есть полоса поля
    // высотой ровно 226 px холста.
    assert_eq!(c, RectPx { x: 0, y: 226, w: 1024, h: 1054 }, "верхняя полоса обязана съесть ровно 226 строк");
    let h = i64::from(c.h);
    // x внутри горизонтального разброса содержимого: 100 px холста =
    // ~264 px источника, то есть белое поле между магентами и чёрной полосой
    let x = c.x + 100;
    let mut checked = 0u32;
    let mut non_black = 0u32;
    for y in 0..c.y {
        let k = i64::from(c.y - 1 - y);
        let m = k.rem_euclid(2 * h);
        let mirrored = if m >= h { 2 * h - 1 - m } else { m };
        let from_y = c.y + u32::try_from(mirrored).expect("зеркальная строка внутри содержимого");
        let px = out.get_pixel(x, y).0;
        if px != [0, 0, 0, 255] {
            non_black += 1;
        }
        assert_eq!(px, out.get_pixel(x, from_y).0, "верхняя полоса на y={y} не зеркало (y={from_y})");
        checked += 1;
    }
    assert_eq!(checked, c.y, "полоса обязана покрыть все строки выше содержимого");
    assert_eq!(non_black, checked, "вертикальная полоса поля осталась чёрной: {non_black} из {checked}");
    // Точка, против которой сверяется зеркало (замерено): при x = 100 строка
    // y = 0 читается из y = 451 (k = 225), обе дают [255, 255, 255, 255].
    assert_eq!(out.get_pixel(x, 0), out.get_pixel(x, 451), "зеркальное чтение верхней полосы: y=0 -> y=451");
    // Замерено: в полосе лежат 5 целиком магентных строк — 215, 217, 218,
    // 219, 221, то есть зеркальный отпечаток магенты содержимого, а не белый
    // шум: полоса строится именно по вертикали.
    let magenta: Vec<u32> = (0..c.y).filter(|&y| out.get_pixel(x, y).0 == [255, 0, 255, 255]).collect();
    assert!(magenta.len() >= 2, "верхняя полоса не несёт зеркального отпечатка содержимого: {magenta:?}");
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

/// Critical 1 (R63): панель, у которой окно целиком вне источника, обязана
/// остаться непрозрачно чёрной, а не утащить за собой весь рендер. Спека §5
/// шаг 1 не зажимает окно в границы источника (сдвиг интереса наружу легален
/// и порождает `FillPlan`), §5 шаг 3 отдаёт области вне источника
/// fill-стратегии, а §8 строка 4 резервирует rc 4 за отказом физической
/// геометрии («`xrandr` отдал 0x0 мм»), а не за пользовательским `--shift`.
///
/// Стол автора и портрет 4592x6888: отношение сторон уже стола 893x340 мм,
/// поэтому окно по ширине = весь источник и `s = 893 / 4592 = 0.194469`
/// мм/px. При `dx = -300` мм левая панель (HDMI-0, 0..270 мм стола) лежит
/// целиком за левым краем, а правая (DP-2, 295..893 мм) всё ещё видит
/// источник. Тот же интервал `-893 < dx <= -270` из находок измерен прогоном
/// `plan` + рендера по границам — в фикс-раунде 2 заново, уже на предикате
/// с проверкой кроя: при `dx = -269.8` живы обе панели; при `-269.9` у
/// HDMI-0 остаётся `0.514` px источника, но ноль колонок содержимого
/// (`round(0.514 * 0.7375) = 0`, перелом у `dx ≈ -269.87`), и рендер всё
/// равно `Ok`, потому что жив DP-2; при `-270.0` у HDMI-0 `src.right() =
/// 0.000`. На дальнем краю жив ещё `dx = -892.844` (`present.w = 0.8022` px
/// и ровно одна колонка после округления), а с `-892.85` (`present.w =
/// 0.7713`, у DP-2 `sx = 1920 / 3075.0459 = 0.624381`,
/// `round(0.7713 * sx) = 0`) содержимого нет уже ни у кого и приходит rc 4.
/// Перелом живого/мёртвого — при `dx = -892.8443`, то есть щель
/// `893 - 892.8443 = 0.1557` мм (меньше 0.16 мм), а не «~0.18 мм»: 0.18 —
/// это шаг выборки в замере раунда 1, а не размер щели. Живым поэтому
/// является интервал `(-892.8443, -270]`, а не весь `(-893, -270]`: его
/// часть у дальней границы, `(-893, -892.8443]`, законно отдаёт rc 4.
/// Внутри живого интервала рисуется половина стола, а не чёрный холст.
#[test]
fn one_panel_off_source_stays_black_and_the_other_renders() {
    let path = flat_source("left-off-source", 4592, 6888);
    let o = opts(Fill::Auto, (-300.0, 0.0));
    let fits = plan((4592, 6888), &o).expect("plan");
    assert_eq!(fits.len(), 2);
    let (left, right) = (&fits[0], &fits[1]);
    assert!(left.fill.present.is_empty(), "левая панель обязана быть целиком вне источника: {:?}", left.fill.present);
    assert!(content_rect(left).is_none(), "у мёртвой панели содержимого нет");
    assert!(!right.fill.present.is_empty(), "правая панель обязана видеть источник: {:?}", right.fill.present);
    // Замерено этим прогоном (числа — из вывода, не из арифметики):
    // mm_per_px = 0.19446864111498258, окно x_px = -1542.6651735722285,
    // w_px = 4592 (вся ширина портрета), h_px = 1748.353863381859;
    // HDMI-0 src.x = -1542.6651735722285, src.w = 1388.3986562150055,
    // src.right() = -154.26651735722294, present.w = 0;
    // DP-2 src.x = -25.71108622620386, src.right() = 3049.3348264277715,
    // present.x = 0.0, present.w = 3049.3348264277715.
    assert!(left.src.right() < 0.0, "левая панель обязана лежать целиком за левым краем источника: {:?}", left.src);
    assert!(right.src.x < 0.0 && right.src.right() > 0.0, "правая панель обязана видеть источник частично: {:?}", right.src);
    assert_eq!(
        content_rect(right),
        Some(RectPx { x: 16, y: 0, w: 1904, h: 1080 }),
        "правая панель обязана сохранить содержимое целиком, кроме 16 px поля: {:?}",
        content_rect(right)
    );
    // rc 0, а не 4: паника здесь и есть регресс Critical 1.
    let out = render_one(&path, &o).expect("правая панель рисуется, поэтому rc 0, а не 4");
    // Замерено: non-black в мёртвой панели 0 из 1024*1280 = 1310720 пикселей.
    let nonblack = (left.dst.y..left.dst.y + left.dst.h)
        .flat_map(|y| (left.dst.x..left.dst.x + left.dst.w).map(move |x| (x, y)))
        .filter(|&(x, y)| out.get_pixel(x, y).0 != [0, 0, 0, 255])
        .count();
    let white = (right.dst.y..right.dst.y + right.dst.h)
        .flat_map(|y| (right.dst.x..right.dst.x + right.dst.w).map(move |x| (x, y)))
        .filter(|&(x, y)| out.get_pixel(x, y).0 == [255, 255, 255, 255])
        .count();
    // Замерено: белых пикселей источника в правой панели 2073600 из
    // 1920*1080 = 2073600, то есть вся панель.
    assert_eq!(nonblack, 0, "мёртвая панель обязана быть целиком [0, 0, 0, 255]");
    assert!(white > 0, "правая панель обязана показать хотя бы один пиксель источника");
    assert!(out.pixels().all(|p| p.0[3] == 255), "в холсте завелись прозрачные пиксели");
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

/// Defect 1 (fix-раунд 2): молчаливый чёрный холст всё ещё возможен, когда
/// `has_content` смотрит только на `content_rect`, а `panel_patch` красит
/// панель целиком чёрной из-за пустого КРОЯ (round `present.w` = 0 колонок).
/// Арифметика подбора сдвига (спека §5 шаг 1: окно не зажимается):
/// * раскладка — один монитор 10x10 px при 10x10 мм, источник 20x8 px
///   (шире панели, то есть `sx > 1`);
/// * `s = max(10/20, 10/8) = 1.25` мм/px, окно `10 / 1.25 = 8` px,
///   `sx = dst.w / src.w = 10 / 8 = 1.25`;
/// * `dx = 24.4375` мм даёт `x_px = 24.4375 / 1.25 = 19.55` px, окно
///   `[19.55, 27.55)` при ширине источника 20, значит `present.w = 0.45` px;
/// * крой: `floor(19.55) = 19`, `round(0.45) = 0` колонок — `panel_patch`
///   обязан вернуть полностью чёрный тайл;
/// * содержимое: `round(0.45 * 1.25) = round(0.5625) = 1` колонка —
///   `content_rect` НЕ пуст.
///
/// Дробная доля пикселя лежит в `[0.5 / sx, 0.5) = [0.4, 0.5)` — ровно то
/// окно, которое существует только при `sx > 1`. Старый предикат
/// (`content_rect(...).is_some_and(|c| !c.is_empty())`) считает такую панель
/// получившей содержимое, `compose` отдаёт чёрный холст с rc 0 и без
/// сообщения. По правилу rc 4 (спека §8 строка 4) здесь обязан приходить
/// `GeometryUnavailable`: ни одной колонки содержимого на столе нет.
#[test]
fn empty_source_crop_with_nonempty_content_rect_is_rc4_not_black_canvas() {
    let layout = Layout {
        width: 10,
        height: 10,
        monitors: vec![Monitor { name: "ONE".into(), x: 0, y: 0, w: 10, h: 10, mm_w: 10.0, mm_h: 10.0, bezel_mm: 0.0 }],
        bezels: BTreeMap::new(),
    };
    let path = flat_source("subpixel-crop-rc4", 20, 8);
    let o = Render { shift_mm: (24.4375, 0.0), ..Render::authors_default() };
    let fits = plan_with_layout((20, 8), &layout, &o).expect("plan");
    let p = &fits[0];
    assert!(!p.fill.present.is_empty(), "present обязан быть непустым (0.45 px): {:?}", p.fill.present);
    assert!(
        p.fill.present.w > 0.4 && p.fill.present.w < 0.5,
        "доля пикселя обязана лежать в [0.4, 0.5): present.w = {}",
        p.fill.present.w
    );
    assert_eq!(
        content_rect(p),
        Some(RectPx { x: 0, y: 0, w: 1, h: 10 }),
        "content_rect не пуст именно из-за sx = 1.25 — он и обманывал старый предикат"
    );
    match render_with_layout(&path, &layout, &o) {
        Err(e) => assert_eq!(
            e.rc(),
            4,
            "нулевой крой при непустом content_rect — отказ геометрии, не другая ошибка: {e}"
        ),
        Ok(out) => {
            let black = out.pixels().all(|px| px.0 == [0, 0, 0, 255]);
            panic!(
                "молчаливый чёрный холст при rc 0: panel_patch нарисовал только подложку \
                 (весь холст чёрный = {black}); ожидался GeometryUnavailable (rc 4)"
            );
        }
    }
    std::fs::remove_file(&path).ok();
}
