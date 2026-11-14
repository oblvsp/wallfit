//! Метрики читаемости подписи на обоях: WCAG-контраст к белому тексту.
//!
//! Считаем по зоне, в которой живут иконки: панель-хост (`--icon-zone`, по
//! умолчанию левая) и верхние 42 % высоты холста (спека §3). Приёмка §10.1
//! требует 0 % конфликтов.

use image::{Pixel, Rgba, RgbaImage};

use crate::geom::RectPx;

/// Порог спеки §10.1: ниже 3:1 белая подпись нечитаема.
///
/// Это единственный порог **вердикта**: [`zone_conflict`] и [`scrim`] считают
/// конфликты только по нему, даже когда [`scrim`] вызван с другим `target` —
/// `target` выбирает размер плёнки, а не гранулярность приёмки (см. его док).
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

// Тот же мотив, что у `crate::Fill` (решение 1): `--scrim auto` и
// `quality.scrim == "auto"` обязаны быть одним variant'ом.
#[derive(Debug, Clone, Copy, PartialEq, Eq, clap::ValueEnum)]
pub enum Scrim {
    Never,
    /// попиксельно: легальные по контрасту пиксели остаются как есть
    Auto,
    /// одна плёнка на всю зону, размер без замера зоны
    Force,
}

/// Строка режима плёнки в отчёте: те же слова, что и у `--scrim`
/// (`ValueEnum` без явных имён), поэтому конфиг `scrim: "auto"` и
/// `scrim` в `--json` не могут разойтись (решение 1).
impl std::fmt::Display for Scrim {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(match self {
            Scrim::Never => "never",
            Scrim::Auto => "auto",
            Scrim::Force => "force",
        })
    }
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
/// `Never` ничего не меняет, но всё равно считает — иначе в отчёте по
/// незакрытому скриму не было бы числа.
///
/// `target` выбирает только размер плёнки; вердикт лёгкости в возвращаемом
/// [`Conflict`] всегда считается по [`MIN_CONTRAST`], потому что приёмка §10.1
/// знает один порог. Пока единственный вызов передаёт `target == MIN_CONTRAST`
/// и расхождение не видно; кто передаст другой `target`, обязан либо смириться
/// с вердиктом по 3:1, либо завести отдельную метрику — молча подменять порог
/// замера здесь нельзя.
pub fn scrim(img: &mut RgbaImage, zone: RectPx, mode: Scrim, target: f64) -> Conflict {
    let z = clamp_zone(zone, img);
    if mode != Scrim::Never && (z.w > 0 && z.h > 0) {
        let cap = f64::from(channel_cap_u8(target));
        let label = luminance(&WHITE_LABEL);
        for y in z.y..z.bottom() {
            for x in z.x..z.right() {
                let p = *img.get_pixel(x, y);
                let c = p.channels();
                let m = c[0].max(c[1].max(c[2]));
                let k = match mode {
                    // Критерий — контраст пикселя к белой подписи, а не величина
                    // его канала: `(0, 0, 250)` легален (8.8220) и не обязан
                    // темнеть, `(250, 250, 0)` конфликтует (1.1207) и тянется к
                    // потолку. Если `cr < 3`, то `m > 148.877`, значит `k < 1` и
                    // после масштабирования каждый канал `<= 148`, то есть
                    // `lum <= 0.296138` и `cr >= 3.0335` при любом цвете.
                    Scrim::Auto => {
                        if contrast(luminance(&p), label) >= MIN_CONTRAST {
                            1.0
                        } else {
                            (cap / f64::from(m.max(1))).min(1.0)
                        }
                    }
                    // Единая плёнка на всю зону без замера (спека §7): тот же
                    // `cap` по максимуму возможного канала 255, поэтому любой
                    // канал после неё `<= 148` и приёмка держится на любом входе.
                    Scrim::Force => cap / 255.0,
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

    /// Плёнка по контрасту, а не по каналу (спека §7, пункт `auto`):
    /// легальный пиксель не трогаем, даже если его максимальный канал выше
    /// потолка. Синий `(0, 0, 250)` даёт яркость 0.069021 и контраст 8.8220 —
    /// он легален и обязан остаться как есть, хотя его канал 250 больше
    /// потолка 148. Конфликтный жёлтый `(250, 250, 0)` (яркость 0.886952,
    /// контраст 1.1207) при `k = 148/250 = 0.592` становится `(148, 148, 0)`
    /// с яркостью 0.274757 и контрастом 3.2332.
    #[test]
    fn scrim_auto_scales_by_contrast_not_by_channel() {
        let mut im = RgbaImage::new(2, 1);
        im.put_pixel(0, 0, Rgba([0, 0, 250, 255]));
        im.put_pixel(1, 0, Rgba([250, 250, 0, 255]));
        let after = scrim(&mut im, RectPx { x: 0, y: 0, w: 2, h: 1 }, Scrim::Auto, 3.0);
        assert!(after.is_legible(), "pct {} min {}", after.pct(), after.min_cr);
        assert_eq!(im.get_pixel(0, 0).0, [0, 0, 250, 255], "легальный синий не трогаем");
        assert_eq!(im.get_pixel(1, 0).0, [148, 148, 0, 255], "конфликтный жёлтый к потолку");
    }

    /// `force` — та же плёнка по всей зоне без замера (спека §7): множитель
    /// всегда `148/255 = 0.5803921568627451`, а не `cap / худший канал`. В
    /// зоне без 255 прочтения расходятся: серый `[100, 200]` старая формула
    /// давала `k = 148/200 = 0.74` то есть `[74, 148]`, единая плёнка обязана
    /// дать `[58, 116]` (контраст 116 к белому 4.6740 — легально).
    #[test]
    fn scrim_force_is_the_same_film_without_measuring_the_zone() {
        let mut im = grey(&[100, 200]);
        let after = scrim(&mut im, RectPx { x: 0, y: 0, w: 2, h: 1 }, Scrim::Force, 3.0);
        assert!(after.is_legible(), "pct {} min {}", after.pct(), after.min_cr);
        assert_eq!(ch(&im, 0), 58, "100 под единой плёнкой: 58.039 -> 58");
        assert_eq!(ch(&im, 1), 116, "200 под единой плёнкой: 116.078 -> 116");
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
