//! Каркас предпросмотра: где физически стоят панели, что не показывается
//! ни на одном экране и где начинается достройка. Никаких шрифтов (§7).
//!
//! Полотно строится в мм-пространстве стола, а НЕ на холсте: в холсте
//! bounding box зазор между панелями физически есть (25 мм), а пиксельно его
//! нет (правый край HDMI-0 = 1024 = левый край DP-2). Ни корпус, ни мёртвая
//! полоса туда не помещаются, поэтому 1 мм = фиксированное число пикселей и
//! отдельный лист (спека §7: по умолчанию 4 px/мм, стол 893x340 мм ->
//! 3572x1360 px картинки плюс корпуса).
//!
//! Лист рисуется по тайлам панелей ДО `--scrim`: затемнение трогает пиксели
//! холста, а геометрию не меняет, и задача листа — показать раскладку, а не
//! вердикт приёмки. Подписей на картинке нет намеренно (§7): ни одного
//! шрифтового ассета в проекте, а TTF ради слова «HDMI-0» — лишний ассет и
//! лицензия. Имена и прямоугольники уходят таблицей в stdout (Task 15).

use image::{Rgba, RgbaImage};

use crate::desk::{Desk, DeskPanel};
use crate::geom::RectPx;
use crate::render::Built;

/// Фон листа: всё, что левее или правее внешнего корпуса, то есть за столом.
pub const BACKGROUND: Rgba<u8> = Rgba([24, 24, 24, 255]);
/// Корпус панели: кольцо толщиной в собственную рамку наружу от картинки.
pub const BODY: Rgba<u8> = Rgba([96, 96, 96, 255]);
/// Мёртвая полоса: штриховка по столу, которая не видна ни на одном экране.
pub const DEAD: Rgba<u8> = Rgba([200, 200, 200, 255]);
/// Граница области, ушедшей в достройку.
pub const FIELD: Rgba<u8> = Rgba([255, 0, 255, 255]);
/// Толщина контура границы поля, px.
pub const STROKE_PX: u32 = 2;
/// Шаг диагональной штриховки: ровно 1/step площади.
pub const HATCH_STEP: u32 = 8;

/// Контур толщиной `width` внутрь `r`.
///
/// `r` усекается кадром на входе примитива (F1). Начало и размер панели
/// считаются отдельными `round` и на законном входе расходятся до пикселя
/// каждая, а нулевые рамки (`bezel_mm = 0.0` код возврата 3 пропускает) дают
/// лист ровно без отступа, куда этот пиксель и вылезает. Усечение здесь, а не
/// у производителя, потому что примитивов три (`stroke`, `hatch`, `band`) и
/// каждый обязан быть безопасным сам по себе: по §8 спеки ошибка пользователя
/// не имеет права ронять инструмент паникой.
pub fn stroke(img: &mut RgbaImage, r: RectPx, width: u32, color: Rgba<u8>) {
    let r = r.clamped_into(RectPx { x: 0, y: 0, w: img.width(), h: img.height() });
    for y in r.y..r.bottom() {
        for x in r.x..r.right() {
            let edge = (x - r.x) < width
                || (r.right() - 1 - x) < width
                || (y - r.y) < width
                || (r.bottom() - 1 - y) < width;
            if edge {
                img.put_pixel(x, y, color);
            }
        }
    }
}

/// Кольцо толщиной `thickness` **снаружи** `inner`, с усечением по картинке.
///
/// Усечение — по тому же праву, что у `stroke` и `hatch` (F1): примитив сам
/// знает про границы кадра, а `thickness.saturating_mul(2)` (M7) не оставляет
/// переполнения на огромной рамке, пока `clamped_into` режет её по кадру.
///
/// Усечение обязательное, а не страховка: у HDMI-0 рамка 20 мм, и кольцо
/// уезжает влево за нуль ровно там, где начинается лист.
pub fn band(img: &mut RgbaImage, inner: RectPx, thickness: u32, color: Rgba<u8>) {
    let outer = RectPx {
        x: inner.x.saturating_sub(thickness),
        y: inner.y.saturating_sub(thickness),
        w: inner.w.saturating_add(thickness.saturating_mul(2)),
        h: inner.h.saturating_add(thickness.saturating_mul(2)),
    }
    .clamped_into(RectPx { x: 0, y: 0, w: img.width(), h: img.height() });
    for y in outer.y..outer.bottom() {
        for x in outer.x..outer.right() {
            let inside = x >= inner.x && x < inner.right() && y >= inner.y && y < inner.bottom();
            if !inside {
                img.put_pixel(x, y, color);
            }
        }
    }
}

/// Диагональная штриховка: `(x + y) % step == 0`, ровно 1/step площади.
///
/// Доля точная, а не «примерно»: шаг делит и ширину, и высоту полосы без
/// остатка на авторской раскладке (100x1360 при шаге 8), поэтому зазор
/// показывает ровно 17 000 штрих-пикселей.
pub fn hatch(img: &mut RgbaImage, r: RectPx, step: u32, color: Rgba<u8>) {
    // Полосы `dead_rects` строятся из тех же `r.x`/`r.w`, что и блит, а
    // `desk_rect` внутри них = pad + round(габарита) может на пиксель пережить
    // лист (F1), поэтому усечение кадру стоит здесь, а не в производителе.
    let r = r.clamped_into(RectPx { x: 0, y: 0, w: img.width(), h: img.height() });
    let step = step.max(1);
    for y in r.y..r.bottom() {
        for x in r.x..r.right() {
            if (x + y) % step == 0 {
                img.put_pixel(x, y, color);
            }
        }
    }
}

/// мм -> пиксели листа. Начала отсчёта параметром нет: смещение стола задаёт
/// вызывающий через `pad_px`, а `to_px(.., origin)` из брифа никогда не
/// вызывался с ненулевым origin, то есть был мёртвым кодом.
fn mm_px(mm: f64, ppm: f64) -> u32 {
    (mm * ppm).round().max(0.0) as u32
}

/// Размер листа: габарит стола плюс рамка с каждой стороны.
pub fn canvas_size(desk: &Desk, max_bezel_mm: f64, px_per_mm: f64) -> (u32, u32) {
    let w = (desk.width_mm + 2.0 * max_bezel_mm) * px_per_mm;
    let h = (desk.height_mm + 2.0 * max_bezel_mm) * px_per_mm;
    (w.round() as u32, h.round() as u32)
}

/// Прямоугольники стола, которые не попадают ни на один экран: зазор между
/// панелями и полосы вертикального смещения.
///
/// Горизонталь идёт одним свипом по отсортированным панелям: между правым
/// краем предыдущей и левым краем следующей — мёртвая полоса на всю высоту
/// стола (это и есть 25 мм зазора + полосы вертикального смещения), а сверху
/// и снизу каждой панели добавляется полоса её собственного смещения.
///
/// Возвращает прямоугольники стола, а не кадра: на пиксель за лист они могут
/// выйти вслед за `panel_rect` (F1), и усечение делает примитив `hatch`, а не
/// этот производитель — иначе геометрия зазора зависела бы от размера кадра.
pub fn dead_rects(desk: &Desk, px_per_mm: f64, pad_px: u32) -> Vec<RectPx> {
    let mut taken: Vec<RectPx> =
        desk.panels.iter().map(|p| panel_rect(desk, p, px_per_mm, pad_px)).collect();
    taken.sort_unstable_by_key(|r| (r.x, r.y, r.w, r.h));
    let desk_rect = RectPx {
        x: pad_px,
        y: pad_px,
        w: mm_px(desk.width_mm, px_per_mm),
        h: mm_px(desk.height_mm, px_per_mm),
    };
    let mut dead = Vec::new();
    let mut cursor = desk_rect.x;
    for r in &taken {
        if r.x > cursor {
            dead.push(RectPx { x: cursor, y: desk_rect.y, w: r.x - cursor, h: desk_rect.h });
        }
        cursor = cursor.max(r.right());
    }
    if cursor < desk_rect.right() {
        dead.push(RectPx { x: cursor, y: desk_rect.y, w: desk_rect.right() - cursor, h: desk_rect.h });
    }
    // вертикальные полосы там, где панель не начинается с верхнего края стола
    for r in &taken {
        if r.y > desk_rect.y {
            dead.push(RectPx { x: r.x, y: desk_rect.y, w: r.w, h: r.y - desk_rect.y });
        }
        if r.bottom() < desk_rect.bottom() {
            dead.push(RectPx { x: r.x, y: r.bottom(), w: r.w, h: desk_rect.bottom() - r.bottom() });
        }
    }
    dead.retain(|r| r.w > 0 && r.h > 0);
    dead
}

/// Панель стола в пикселях листа с отступом `pad_px` под самую широкую рамку.
fn panel_rect(desk: &Desk, p: &DeskPanel, px_per_mm: f64, pad_px: u32) -> RectPx {
    RectPx {
        x: mm_px(p.left_mm - desk.left_mm, px_per_mm) + pad_px,
        y: mm_px(p.top_mm - desk.top_mm, px_per_mm) + pad_px,
        w: mm_px(p.width_mm, px_per_mm),
        h: mm_px(p.height_mm, px_per_mm),
    }
}

/// Полотно предпросмотра: стол в мм-масштабе, корпуса, мёртвые полосы,
/// реальное содержимое панелей и граница поля.
///
/// Рамка берётся ОТТОВА, откуда и геометрия стола, — из `Monitor::bezel_mm`
/// (`built.layout.monitors`, поиск по имени панели): `desk_geometry` считает
/// `left_mm` и `width_mm` именно по нему (`src/desk.rs:130`), а карта
/// `layout.bezels` в файле `--monitors` опциональна (`#[serde(default)]`,
/// `src/config.rs:40`). Два источника дали бы лист, который молча рисует
/// неверную физику: без карты отступ исчезал, кольца сжимались до единицы, а
/// миллиметровые зазоры оставались настоящими (F3). `DeskPanel` поля `bezel_mm`
/// не имеет намеренно — Task 6 не переписываем.
///
/// Порядок слоёв: корпуса -> мёртвые полосы -> граница поля. Штриховка зазора
/// поэтому перекрывает правое кольцо HDMI-0 (зазор 1160..1260 попадает в
/// наружное кольцо до 1240), и это осознанно: в 25 мм зазора нет ни одного
/// пикселя, который показывает хоть один экран, так что «мёртвая» раскраска
/// главнее корпуса (M6).
pub fn desk_preview(built: &Built, px_per_mm: f64) -> RgbaImage {
    let max_bezel = built
        .layout
        .monitors
        .iter()
        .map(|m| m.bezel_mm)
        .fold(0.0f64, f64::max);
    let (w, h) = canvas_size(&built.desk, max_bezel, px_per_mm);
    let pad_px = ((max_bezel * px_per_mm).round() as u32).min(w / 2).min(h / 2);
    let frame = RectPx { x: 0, y: 0, w, h };
    let mut img = RgbaImage::from_pixel(w, h, BACKGROUND);

    for (i, p) in built.desk.panels.iter().enumerate() {
        let r = panel_rect(&built.desk, p, px_per_mm, pad_px);
        let bezel_mm = built
            .layout
            .monitors
            .iter()
            .find(|m| m.name == p.name)
            .map_or(0.0, |m| m.bezel_mm);
        let bezel = ((bezel_mm * px_per_mm).round() as u32).max(1);
        band(&mut img, r, bezel, BODY);
        let Some(patch) = built.patches.get(i) else { continue };
        // Пустой тайл (панель без единой колонки содержимого — R68) здесь
        // законен, а `patch.width() - 1` на нём завернулся бы в u32::MAX.
        if patch.width() == 0 || patch.height() == 0 {
            continue;
        }
        // nearest-neighbour: превью показывает геометрию, а не качество
        // фильтра. Усечение один раз здесь (F1): отдельного примитива блита
        // нет, а `put_pixel` по правому столбцу панели, которая свесилась за
        // кадр на пиксель из-за расхождения `round`, — это паника на файле,
        // который rc 3 обязан пропустить. Делителем остаётся `r.w` (честная
        // ширина панели), поэтому усекается именно хвост, а не растягивается
        // оставшееся содержимое.
        let blit = r.clamped_into(frame);
        for dy in 0..blit.h {
            for dx in 0..blit.w {
                let sx = (u64::from(dx) * u64::from(patch.width()) / u64::from(r.w.max(1))) as u32;
                let sy = (u64::from(dy) * u64::from(patch.height()) / u64::from(r.h.max(1))) as u32;
                img.put_pixel(
                    blit.x + dx,
                    blit.y + dy,
                    *patch.get_pixel(sx.min(patch.width() - 1), sy.min(patch.height() - 1)),
                );
            }
        }
    }

    for r in dead_rects(&built.desk, px_per_mm, pad_px) {
        hatch(&mut img, r, HATCH_STEP, DEAD);
    }

    for (i, fit) in built.fits.iter().enumerate() {
        // Граница есть только там, где поле действительно достраивалось.
        if fit.fill.missing.is_empty() {
            continue;
        }
        let (Some(p), Some(content)) =
            (built.desk.panels.get(i), built.content.get(i).copied().flatten())
        else {
            continue;
        };
        let r = panel_rect(&built.desk, p, px_per_mm, pad_px);
        let kx = f64::from(r.w) / f64::from(fit.dst.w.max(1));
        let ky = f64::from(r.h) / f64::from(fit.dst.h.max(1));
        let cr = RectPx {
            x: r.x + (f64::from(content.x) * kx).round() as u32,
            y: r.y + (f64::from(content.y) * ky).round() as u32,
            w: (f64::from(content.w) * kx).round() as u32,
            h: (f64::from(content.h) * ky).round() as u32,
        };
        // Усечение кадру делает сам `stroke` (F1), поэтому здесь остаётся
        // честный прямоугольник поля, а не его копия, порезанная производителем.
        stroke(&mut img, cr, STROKE_PX, FIELD);
    }
    img
}

#[cfg(test)]
mod tests {
    #![allow(clippy::unwrap_used, clippy::expect_used)]

    use super::*;
    use image::RgbaImage;

    fn blank(w: u32, h: u32) -> RgbaImage {
        RgbaImage::from_pixel(w, h, Rgba([0, 0, 0, 255]))
    }

    fn count(im: &RgbaImage, color: Rgba<u8>) -> u32 {
        (0..im.height()).flat_map(|y| (0..im.width()).map(move |x| (x, y)))
            .filter(|(x, y)| im.get_pixel(*x, *y) == &color)
            .count() as u32
    }

    #[test]
    fn stroke_is_the_outline_of_the_rect_inward() {
        let mut im = blank(5, 5);
        stroke(&mut im, RectPx { x: 1, y: 1, w: 3, h: 3 }, 1, Rgba([255, 0, 0, 255]));
        assert_eq!(count(&im, Rgba([255, 0, 0, 255])), 8, "периметр 3x3 = 8 пикселей");
        assert_eq!(im.get_pixel(2, 2), &Rgba([0, 0, 0, 255]), "центр не залит");
    }

    #[test]
    fn band_is_the_ring_outward_and_clips_at_the_image_edge() {
        let mut im = blank(8, 8);
        band(&mut im, RectPx { x: 2, y: 2, w: 4, h: 4 }, 2, Rgba([0, 255, 0, 255]));
        assert_eq!(count(&im, Rgba([0, 255, 0, 255])), 64 - 16, "кольцо 8x8 минус 4x4");
        let mut clipped = blank(6, 6);
        band(&mut clipped, RectPx { x: 0, y: 0, w: 4, h: 4 }, 2, Rgba([0, 255, 0, 255]));
        assert_eq!(count(&clipped, Rgba([0, 255, 0, 255])), 36 - 16, "слева и сверху урезано краем");
    }

    #[test]
    fn hatch_is_one_line_in_step_of_the_area() {
        let mut im = blank(12, 8);
        hatch(&mut im, RectPx { x: 0, y: 0, w: 12, h: 8 }, 4, Rgba([255, 255, 255, 255]));
        assert_eq!(count(&im, Rgba([255, 255, 255, 255])), 24, "96 px / шаг 4");
    }

    #[test]
    fn canvas_size_adds_bezels_on_all_sides() {
        let desk = crate::desk::Desk {
            panels: vec![],
            left_mm: 20.0, top_mm: 0.0, width_mm: 893.0, height_mm: 340.0,
        };
        assert_eq!(canvas_size(&desk, 20.0, 4.0), (3732, 1520));
        assert_eq!(canvas_size(&desk, 0.0, 4.0), (3572, 1360));
    }

    /// F1: примитивы рисуют `put_pixel` по координатам прямоугольника, поэтому
    /// усечение кадром — обязанность примитива, а не производителя: любой вход,
    /// где `round` начала и `round` размера разошлись с `round` габарита.
    /// Без усечения такой вход роняет инструмент паникой на законном файле:
    /// `bezel_mm = 0.0` код возврата 3 пропускает.
    #[test]
    fn stroke_and_hatch_clip_at_the_right_and_bottom_edge() {
        let mut im = blank(8, 8);
        stroke(&mut im, RectPx { x: 4, y: 4, w: 8, h: 8 }, 1, Rgba([255, 0, 0, 255]));
        assert_eq!(
            count(&im, Rgba([255, 0, 0, 255])),
            12,
            "усечённый угол 4x4: периметр 12 пикселей, за кадром рисовать нечего"
        );
        let mut hatched = blank(8, 8);
        hatch(&mut hatched, RectPx { x: 4, y: 4, w: 8, h: 8 }, 4, Rgba([0, 255, 0, 255]));
        assert_eq!(count(&hatched, Rgba([0, 255, 0, 255])), 4, "16 px кадра при шаге 4");
        // Начало ЦЕЛИКОМ за краем кадра — пустой прямоугольник, а не паника.
        let mut beyond = blank(8, 8);
        stroke(&mut beyond, RectPx { x: 9, y: 0, w: 4, h: 4 }, 1, Rgba([255, 0, 0, 255]));
        hatch(&mut beyond, RectPx { x: 0, y: 9, w: 4, h: 4 }, 4, Rgba([0, 255, 0, 255]));
        assert_eq!(count(&beyond, Rgba([255, 0, 0, 255])), 0, "контур целиком за краем не рисуется");
        assert_eq!(count(&beyond, Rgba([0, 255, 0, 255])), 0, "штриховка целиком за краем не рисуется");
    }

    /// M9: сквозной лист рисует границу поля при `STROKE_PX = 2`, а юнит-тест
    /// выше и тест брифа покрыли только толщину 1.
    #[test]
    fn stroke_at_the_preview_thickness_is_two_pixels_wide() {
        let mut im = blank(8, 8);
        stroke(&mut im, RectPx { x: 1, y: 1, w: 6, h: 6 }, STROKE_PX, Rgba([255, 0, 0, 255]));
        assert_eq!(count(&im, Rgba([255, 0, 0, 255])), 32, "6x6 минус внутренние 2x2");
        assert_eq!(im.get_pixel(2, 2).0, [255, 0, 0, 255], "второй слой внутрь ещё контур");
        assert_eq!(im.get_pixel(3, 3).0, [0, 0, 0, 255], "третьим слоем контур не лезет");
    }

    /// F1: тот же выход за кадр на реальном пути. Раскладка законна: два
    /// монитора по 100.4 мм с нулевыми рамками (rc 3 пропускает 0.0), ppm 4.0.
    /// Лист = ровно стол, `round` габарита 803, а правый край второй панели
    /// 402 + round(401.6) = 804: последний столбец свешивается на пиксель, и
    /// без усечения на границе блита это `panicked at ... out of bounds`.
    #[test]
    fn desk_preview_clips_the_panel_blit_to_the_sheet() {
        let layout = crate::layout::Layout {
            width: 804,
            height: 402,
            monitors: vec![
                crate::layout::Monitor {
                    name: "A".to_string(),
                    x: 0,
                    y: 0,
                    w: 402,
                    h: 402,
                    mm_w: 100.4,
                    mm_h: 100.4,
                    bezel_mm: 0.0,
                },
                crate::layout::Monitor {
                    name: "B".to_string(),
                    x: 402,
                    y: 0,
                    w: 402,
                    h: 402,
                    mm_w: 100.4,
                    mm_h: 100.4,
                    bezel_mm: 0.0,
                },
            ],
            bezels: std::collections::BTreeMap::new(),
        };
        let desk = crate::desk::desk_geometry(&layout).expect("стол");
        let built = crate::render::Built {
            canvas: RgbaImage::new(804, 402),
            patches: vec![
                RgbaImage::from_pixel(2, 2, Rgba([255, 0, 0, 255])),
                RgbaImage::from_pixel(2, 2, Rgba([0, 255, 0, 255])),
            ],
            fits: vec![],
            desk,
            layout,
            content: vec![],
        };
        let img = desk_preview(&built, 4.0);
        assert_eq!((img.width(), img.height()), (803, 402), "лист = стол без отступа при нулевых рамках");
        assert_eq!(img.get_pixel(802, 0).0, [0, 255, 0, 255], "последний столбец кадра взят из тайля B");
        assert_eq!(img.get_pixel(400, 0).0, [255, 0, 0, 255], "панель A до своего правого края цела");
    }
}
