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
use crate::layout::bezel_for;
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
pub fn stroke(img: &mut RgbaImage, r: RectPx, width: u32, color: Rgba<u8>) {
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
/// Усечение обязательное, а не страховка: у HDMI-0 рамка 20 мм, и кольцо
/// уезжает влево за нуль ровно там, где начинается лист.
pub fn band(img: &mut RgbaImage, inner: RectPx, thickness: u32, color: Rgba<u8>) {
    let outer = RectPx {
        x: inner.x.saturating_sub(thickness),
        y: inner.y.saturating_sub(thickness),
        w: inner.w.saturating_add(2 * thickness),
        h: inner.h.saturating_add(2 * thickness),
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
/// Панель берётся со СВОЕЙ рамкой из `layout.bezels` (`bezel_for`), а отступ
/// листа — от самой широкой рамки целиком: иначе кольцо левой панели уехало
/// бы за край листа. `DeskPanel` поля `bezel_mm` не имеет намеренно (Task 6
/// не переписываем), поэтому источник рамки один — раскладка.
pub fn desk_preview(built: &Built, px_per_mm: f64) -> RgbaImage {
    let max_bezel = built.layout.bezels.values().copied().fold(0.0f64, f64::max);
    let (w, h) = canvas_size(&built.desk, max_bezel, px_per_mm);
    let pad_px = ((max_bezel * px_per_mm).round() as u32).min(w / 2).min(h / 2);
    let mut img = RgbaImage::from_pixel(w, h, BACKGROUND);

    for (i, p) in built.desk.panels.iter().enumerate() {
        let r = panel_rect(&built.desk, p, px_per_mm, pad_px);
        let bezel_mm = bezel_for(&built.layout.bezels, &p.name).unwrap_or(0.0);
        let bezel = ((bezel_mm * px_per_mm).round() as u32).max(1);
        band(&mut img, r, bezel, BODY);
        let Some(patch) = built.patches.get(i) else { continue };
        // Пустой тайл (панель без единой колонки содержимого — R68) здесь
        // законен, а `patch.width() - 1` на нём завернулся бы в u32::MAX.
        if patch.width() == 0 || patch.height() == 0 {
            continue;
        }
        // nearest-neighbour: превью показывает геометрию, а не качество фильтра
        for dy in 0..r.h {
            for dx in 0..r.w {
                let sx = (u64::from(dx) * u64::from(patch.width()) / u64::from(r.w.max(1))) as u32;
                let sy = (u64::from(dy) * u64::from(patch.height()) / u64::from(r.h.max(1))) as u32;
                img.put_pixel(
                    r.x + dx,
                    r.y + dy,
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
        // `round` начала и `round` размера могут разойтись на пиксель, и при
        // нулевых рамках (лист = стол без отступа) этот пиксель вылезает за
        // правый край; `clamped_into` убирает и панику `put_pixel` за краем.
        stroke(&mut img, cr.clamped_into(RectPx { x: 0, y: 0, w, h }), STROKE_PX, FIELD);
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
}
