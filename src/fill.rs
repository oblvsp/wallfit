//! Достройка поля: чем заменить пиксель панели, у которого нет источника.
//!
//! Считается в пикселях панели (то есть в пикселях холста внутри `dst`), уже
//! после единственной интерполяции содержимого, поэтому реальное содержимое
//! ресемплится один раз, а поле получается копированием готовых пикселей.

use image::{Rgba, RgbaImage};

use crate::fit::FillKind;
use crate::geom::RectPx;

/// Зеркальная треугольная волна, период `2 * len`, граница повторяется
/// (как `gl_MIRRORED_REPEAT`): `fold(3, 4) == 3`, `fold(4, 4) == 3`,
/// `fold(-1, 4) == 0`.
pub fn fold(i: i64, len: i64) -> i64 {
    if len <= 0 {
        return 0;
    }
    let period = 2 * len;
    let m = i.rem_euclid(period);
    if m < len {
        m
    } else {
        period - 1 - m
    }
}

/// Edge-replicate: всё, что вышло за `0..len`, липнет к ближнему краю.
pub fn clamp_idx(i: i64, len: i64) -> i64 {
    if len <= 0 {
        0
    } else {
        i.clamp(0, len - 1)
    }
}

/// Одна ось: индексы руки `edge`, руки `mirror` и вес второй.
struct Arm {
    e: i64,
    m: i64,
    t: f64,
}

/// `i` — координата пикселя, `start..start+len` — содержимое, `size` — размер панели.
fn arm(i: i64, start: i64, len: i64, size: i64, kind: FillKind) -> Arm {
    if i >= start && i < start + len {
        return Arm { e: i, m: i, t: 0.0 };
    }
    let (k, gap, anchor, sign) = if i < start {
        (start - 1 - i, start, start, 1)
    } else {
        (i - (start + len), size - (start + len), start + len - 1, -1)
    };
    let gap = gap.max(1);
    let mirrored = anchor + sign * fold(k, len);
    let t = match kind {
        FillKind::Mirror => 1.0,
        FillKind::Crossfade => (k as f64 / (gap as f64 - 1.0).max(1.0)).clamp(0.0, 1.0),
        _ => 0.0,
    };
    let edge = match kind {
        FillKind::Stretch => (anchor + sign * ((k + 1) * (len - 1) / gap)).clamp(0, size - 1),
        _ => anchor,
    };
    Arm {
        e: edge,
        m: mirrored,
        t,
    }
}

/// Линейная смесь двух пикселей. Массивы, а не срезы: `Pixel::channels()`
/// возвращает `&[u8]`, и срез держал бы заимствование `img` через
/// `img.put_pixel` (R56).
fn mix(a: [u8; 4], b: [u8; 4], t: f64) -> Rgba<u8> {
    let f = |x: u8, y: u8| {
        (f64::from(x) * (1.0 - t) + f64::from(y) * t)
            .round()
            .clamp(0.0, 255.0) as u8
    };
    Rgba([f(a[0], b[0]), f(a[1], b[1]), f(a[2], b[2]), f(a[3], b[3])])
}

/// Заполняет всё поле вне `content`. Читает только из `content`, поэтому
/// пишет in-place: второй буфер не нужен и порядок обхода не значим.
pub fn extend(img: &mut RgbaImage, content: RectPx, kind: FillKind) {
    if content.is_empty() {
        return;
    }
    // рука Patches наполняется синтезатором в Task 12; до него — каркас crossfade
    let kind = if kind == FillKind::Patches {
        FillKind::Crossfade
    } else {
        kind
    };
    let (w, h) = (i64::from(img.width()), i64::from(img.height()));
    let (cx, cy, cw, ch) = (
        i64::from(content.x),
        i64::from(content.y),
        i64::from(content.w),
        i64::from(content.h),
    );
    for y in 0..h {
        let ay = arm(y, cy, ch, h, kind);
        for x in 0..w {
            // Проускаем только пиксели, лежащие внутри содержимого по обеим
            // осям (R57): полоса сверху/снизу над колонками содержимого обязана
            // быть достроена, иначе она остаётся чёрной.
            if x >= cx && x < cx + cw && y >= cy && y < cy + ch {
                continue;
            }
            let ax = arm(x, cx, cw, w, kind);
            let e = img.get_pixel(ax.e as u32, ay.e as u32).0;
            let m = img.get_pixel(ax.m as u32, ay.m as u32).0;
            let t = ax.t.max(ay.t);
            img.put_pixel(x as u32, y as u32, mix(e, m, t));
        }
    }
}

#[cfg(test)]
mod tests {
    #![allow(clippy::unwrap_used, clippy::expect_used)]

    use super::*;
    use image::RgbaImage;
    use rstest::rstest;

    /// 9x1, значение канала = номер столбца; содержимое — столбцы 6,7,8.
    const CONTENT: RectPx = RectPx { x: 6, y: 0, w: 3, h: 1 };

    fn columns(n: u32) -> RgbaImage {
        let mut im = RgbaImage::new(n, 1);
        for x in 0..n {
            im.put_pixel(x, 0, image::Rgba([x as u8, 0, 0, 255]));
        }
        im
    }

    fn vals(im: &RgbaImage) -> Vec<u32> {
        (0..im.width()).map(|x| u32::from(im.get_pixel(x, 0)[0])).collect()
    }

    #[rstest]
    #[case(0, 4, 0)]
    #[case(3, 4, 3)]
    #[case(4, 4, 3)]
    #[case(6, 4, 1)]
    #[case(7, 4, 0)]
    #[case(8, 4, 0)]
    #[case(-1, 4, 0)]
    #[case(-2, 4, 1)]
    #[case(-4, 4, 3)]
    #[case(5, 0, 0)]
    fn fold_table(#[case] i: i64, #[case] len: i64, #[case] want: i64) {
        assert_eq!(fold(i, len), want);
    }

    #[rstest]
    #[case(-1, 4, 0)]
    #[case(0, 4, 0)]
    #[case(3, 4, 3)]
    #[case(9, 4, 3)]
    #[case(-9, 0, 0)]
    fn clamp_table(#[case] i: i64, #[case] len: i64, #[case] want: i64) {
        assert_eq!(clamp_idx(i, len), want);
    }

    #[test]
    fn edge_replicate_fills_the_field_with_the_border_column() {
        let mut im = columns(9);
        extend(&mut im, CONTENT, FillKind::Edge);
        assert_eq!(vals(&im), [6, 6, 6, 6, 6, 6, 6, 7, 8]);
    }

    #[test]
    fn mirror_folds_the_content_and_duplicates_the_seam() {
        let mut im = columns(9);
        extend(&mut im, CONTENT, FillKind::Mirror);
        assert_eq!(vals(&im), [6, 7, 8, 8, 7, 6, 6, 7, 8]);
    }

    #[test]
    fn stretch_smears_the_content_across_the_field() {
        let mut im = columns(9);
        extend(&mut im, CONTENT, FillKind::Stretch);
        assert_eq!(vals(&im), [8, 7, 7, 7, 6, 6, 6, 7, 8]);
    }

    #[test]
    fn crossfade_starts_at_the_seam_and_ends_on_mirror() {
        let mut im = columns(9);
        extend(&mut im, CONTENT, FillKind::Crossfade);
        assert_eq!(vals(&im), [6, 7, 7, 7, 6, 6, 6, 7, 8]);
    }

    #[test]
    fn corner_uses_both_axes() {
        // 4x4, значение = x + 4*y, содержимое (2,2) 2x2.
        let mut im = RgbaImage::new(4, 4);
        for y in 0..4 {
            for x in 0..4 {
                im.put_pixel(x, y, image::Rgba([(x + 4 * y) as u8, 0, 0, 255]));
            }
        }
        extend(&mut im, RectPx { x: 2, y: 2, w: 2, h: 2 }, FillKind::Mirror);
        assert_eq!(u32::from(im.get_pixel(0, 0)[0]), 15, "kx=1 -> x=3, ky=1 -> y=3");
        assert_eq!(u32::from(im.get_pixel(1, 0)[0]), 14, "kx=0 -> x=2, ky=1 -> y=3");
        assert_eq!(u32::from(im.get_pixel(0, 2)[0]), 11, "kx=1 -> x=3, y внутри -> y=2");
        // R57: x=2 лежит внутри колонок содержимого, y=0 — в верхней полосе.
        // Пропуск только по оси x оставлял такую полосу нетронутой (чёрной),
        // и три assertions выше его не ловят: у них x вне содержимого.
        assert_eq!(u32::from(im.get_pixel(2, 0)[0]), 14, "верхняя полоса над колонкой содержимого: ky=1 -> y=3, x=2");
    }

    #[test]
    fn content_pixels_are_never_touched() {
        let mut im = columns(9);
        let before = vals(&im);
        extend(&mut im, CONTENT, FillKind::Crossfade);
        assert_eq!(&vals(&im)[6..9], &before[6..9]);
    }

    #[test]
    fn patches_arm_falls_back_to_crossfade_until_task_12() {
        let mut a = columns(9);
        let mut b = columns(9);
        extend(&mut a, CONTENT, FillKind::Patches);
        extend(&mut b, CONTENT, FillKind::Crossfade);
        assert_eq!(vals(&a), vals(&b), "до Task 12 рука Patches обязана быть crossfade, а не чёрным полем");
    }

    #[test]
    fn empty_content_is_a_no_op_not_a_hang() {
        let mut im = columns(9);
        let before = vals(&im);
        extend(&mut im, RectPx { x: 0, y: 0, w: 0, h: 9 }, FillKind::Mirror);
        assert_eq!(vals(&im), before);
    }
}
