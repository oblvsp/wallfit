//! Метрики читаемости подписи на обоях: WCAG-контраст к белому тексту.
//!
//! Считаем по зоне, в которой живут иконки: `Layout.icon_zone` — левый монитор,
//! верхние 42 % высоты холста (спека §3). Приёмка §10.1 требует 0 % конфликтов.

use image::{Pixel, Rgba, RgbaImage};

use crate::geom::RectPx;

/// Порог спеки §10.1: ниже 3:1 белая подпись нечитаема.
pub const MIN_CONTRAST: f64 = 3.0;

/// Белая подпись Cinnamon/Plasma по умолчанию.
pub const WHITE_LABEL: Rgba<u8> = Rgba([255, 255, 255, 255]);

pub fn srgb_to_linear(c: u8) -> f64 {
    let s = f64::from(c) / 255.0;
    if s <= 0.03928 {
        s / 12.92
    } else {
        ((s + 0.055) / 1.055).powf(2.4)
    }
}

pub fn luminance(p: &Rgba<u8>) -> f64 {
    let c = p.channels();
    0.2126 * srgb_to_linear(c[0]) + 0.7152 * srgb_to_linear(c[1]) + 0.0722 * srgb_to_linear(c[2])
}

pub fn contrast(a: f64, b: f64) -> f64 {
    let (hi, lo) = if a >= b { (a, b) } else { (b, a) };
    (hi + 0.05) / (lo + 0.05)
}

/// Потолок яркости фона, при котором белый текст ещё достигает `target`.
pub fn channel_cap(target: f64) -> f64 {
    let l_max = (1.05 / target) - 0.05;
    ((1.055 * l_max.powf(1.0 / 2.4)) - 0.055) * 255.0
}

/// Целый потолок: берём `floor`, потому что `ceil` уже даёт контраст ниже порога
/// (149 -> 2.9953 при целевых 3.0).
pub fn channel_cap_u8(target: f64) -> u8 {
    channel_cap(target).floor().clamp(0.0, 255.0) as u8
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Conflict {
    pub pixels: u64,
    pub conflicts: u64,
    pub min_cr: f64,
}

impl Conflict {
    pub fn pct(&self) -> f64 {
        if self.pixels == 0 {
            0.0
        } else {
            100.0 * self.conflicts as f64 / self.pixels as f64
        }
    }

    pub fn is_legible(&self) -> bool {
        self.conflicts == 0
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Scrim {
    Never,
    /// попиксельно: легальные пиксели остаются как есть
    Auto,
    /// одна плёнка на всю зону, размер по худшему пикселю
    Force,
}

fn clamp_zone(zone: RectPx, img: &RgbaImage) -> RectPx {
    let outer = RectPx { x: 0, y: 0, w: img.width(), h: img.height() };
    zone.clamped_into(outer)
}

pub fn zone_conflict(img: &RgbaImage, zone: RectPx) -> Conflict {
    let z = clamp_zone(zone, img);
    let mut out = Conflict { pixels: 0, conflicts: 0, min_cr: f64::INFINITY };
    let label = luminance(&WHITE_LABEL);
    for y in z.y..z.bottom() {
        for x in z.x..z.right() {
            let cr = contrast(luminance(img.get_pixel(x, y)), label);
            out.pixels += 1;
            if cr < MIN_CONTRAST {
                out.conflicts += 1;
            }
            if cr < out.min_cr {
                out.min_cr = cr;
            }
        }
    }
    out
}

/// Затемняет зону до `target` и возвращает **замер после** применения.
/// `Never` ничего не меняет, но всё равно считает — иначе `--scrim never`
/// не смог бы отдать rc 9.
pub fn scrim(img: &mut RgbaImage, zone: RectPx, mode: Scrim, target: f64) -> Conflict {
    let z = clamp_zone(zone, img);
    if mode != Scrim::Never && (z.w > 0 && z.h > 0) {
        let cap = f64::from(channel_cap_u8(target));
        let worst = (z.y..z.bottom())
            .flat_map(|y| (z.x..z.right()).map(move |x| (x, y)))
            .map(|(x, y)| img.get_pixel(x, y).channels()[0].max(
                img.get_pixel(x, y).channels()[1].max(img.get_pixel(x, y).channels()[2]),
            ))
            .max()
            .unwrap_or(0);
        // единый множитель для Force: по худшему пикселю зоны
        let uniform = (cap / f64::from(worst.max(1))).min(1.0);
        for y in z.y..z.bottom() {
            for x in z.x..z.right() {
                let p = *img.get_pixel(x, y);
                let c = p.channels();
                let m = c[0].max(c[1].max(c[2]));
                let k = match mode {
                    Scrim::Auto => (cap / f64::from(m.max(1))).min(1.0),
                    Scrim::Force => uniform,
                    Scrim::Never => 1.0,
                };
                if k < 1.0 {
                    let f = |v: u8| (f64::from(v) * k).round() as u8;
                    img.put_pixel(x, y, Rgba([f(c[0]), f(c[1]), f(c[2]), c[3]]));
                }
            }
        }
    }
    zone_conflict(img, z)
}

#[cfg(test)]
mod tests {
    #![allow(clippy::unwrap_used, clippy::expect_used)]

    use super::*;
    use image::RgbaImage;
    use rstest::rstest;

    fn grey(values: &[u8]) -> RgbaImage {
        let mut im = RgbaImage::new(values.len() as u32, 1);
        for (x, v) in values.iter().enumerate() {
            im.put_pixel(x as u32, 0, Rgba([*v, *v, *v, 255]));
        }
        im
    }

    #[rstest]
    #[case(0, 0.0)]
    #[case(255, 1.0)]
    #[case(10, 0.003035)]
    #[case(187, 0.496933)]
    #[case(148, 0.296138)]
    fn linearization(#[case] c: u8, #[case] want: f64) {
        assert!((srgb_to_linear(c) - want).abs() < 5e-7, "{c} -> {}", srgb_to_linear(c));
    }

    #[rstest]
    #[case(0, 21.0)]
    #[case(10, 19.7981)]
    #[case(100, 5.9176)]
    #[case(128, 3.9494)]
    #[case(148, 3.0335)]
    #[case(149, 2.9953)]
    #[case(187, 1.9198)]
    #[case(255, 1.0)]
    fn contrast_to_white(#[case] c: u8, #[case] want: f64) {
        let got = contrast(luminance(&Rgba([c, c, c, 255])), luminance(&WHITE_LABEL));
        assert!((got - want).abs() < 5e-4, "{c}: {got} != {want}");
    }

    #[test]
    fn cap_is_the_last_legal_integer_channel() {
        assert!((channel_cap(3.0) - 148.877).abs() < 1e-3, "{}", channel_cap(3.0));
        assert_eq!(channel_cap_u8(3.0), 148);
        assert!(contrast(luminance(&Rgba([148, 148, 148, 255])), 1.0) >= 3.0);
        assert!(contrast(luminance(&Rgba([149, 149, 149, 255])), 1.0) < 3.0);
    }

    #[test]
    fn zone_conflict_counts_only_illegible_pixels() {
        let im = grey(&[255, 187, 100, 0]);
        let c = zone_conflict(&im, RectPx { x: 0, y: 0, w: 4, h: 1 });
        assert_eq!((c.pixels, c.conflicts), (4, 2));
        assert!((c.pct() - 50.0).abs() < 1e-9, "{}", c.pct());
        assert!((c.min_cr - 1.0).abs() < 1e-9, "{}", c.min_cr);
        assert!(!c.is_legible());
    }

    #[test]
    fn empty_zone_is_legible_by_definition() {
        let im = grey(&[255]);
        let c = zone_conflict(&im, RectPx { x: 0, y: 0, w: 0, h: 1 });
        assert_eq!((c.pixels, c.conflicts, c.min_cr), (0, 0, f64::INFINITY));
        assert!(c.is_legible());
    }

    #[test]
    fn zone_is_clamped_to_the_image() {
        let im = grey(&[255, 187]);
        let c = zone_conflict(&im, RectPx { x: 0, y: 0, w: 999, h: 999 });
        assert_eq!(c.pixels, 2, "зона шире холста не должна считать выдуманные пиксели");
    }

    #[test]
    fn scrim_auto_touches_only_illegible_pixels() {
        let mut im = grey(&[255, 187, 100, 0]);
        let after = scrim(&mut im, RectPx { x: 0, y: 0, w: 4, h: 1 }, Scrim::Auto, 3.0);
        assert!(after.is_legible(), "pct {} min {}", after.pct(), after.min_cr);
        assert_eq!(ch(&im, 0), 148, "белый прижимается к потолку");
        assert_eq!(ch(&im, 1), 148, "187 тоже прижимается к потолку");
        assert_eq!(ch(&im, 2), 100, "легальный пиксель не трогаем");
        assert_eq!(ch(&im, 3), 0, "чёрный остаётся чёрным");
    }

    #[test]
    fn scrim_force_is_one_uniform_film() {
        let mut im = grey(&[255, 187, 100, 0]);
        let after = scrim(&mut im, RectPx { x: 0, y: 0, w: 4, h: 1 }, Scrim::Force, 3.0);
        assert!(after.is_legible());
        assert_eq!(ch(&im, 0), 148);
        assert_eq!(ch(&im, 1), 109, "единый множитель 148/255: 187 -> 108.533 -> 109");
        assert_eq!(ch(&im, 2), 58, "и легальный 100 затемнён до 58.039 -> 58");
        assert_eq!(ch(&im, 3), 0);
    }

    #[test]
    fn scrim_never_is_a_no_op() {
        let mut im = grey(&[255, 187]);
        let before = (ch(&im, 0), ch(&im, 1));
        let after = scrim(&mut im, RectPx { x: 0, y: 0, w: 2, h: 1 }, Scrim::Never, 3.0);
        assert_eq!((ch(&im, 0), ch(&im, 1)), before);
        assert_eq!(after.conflicts, 2, "замер делается в любом случае");
    }

    fn ch(im: &RgbaImage, x: u32) -> u8 {
        im.get_pixel(x, 0)[0]
    }
}
