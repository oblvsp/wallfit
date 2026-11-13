//! Cover-окно источника в мм-столе (спека §5): масштаб cover, якорь и
//! сдвиг в миллиметрах. Окно НЕ зажимается в границы источника: выход
//! наружу легален и означает `FillPlan` в Task 8.

use crate::desk::Desk;
use crate::error::Error;
use crate::geom::RectF64;

/// Эталонная плотность растра стола: 10 px/мм = 0.1 мм/px (~254 DPI). Это та
/// базовая шкала, на которой построены фикстуры спеки §5: панорама
/// 8930x3400 px для стола 893x340 мм даёт `upscale() == 1.0` — источник
/// ровно 1:1 относительно стола, растяжения нет.
const REF_PX_PER_MM: f64 = 10.0;

#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Anchor {
    TopLeft,
    Center,
    BottomRight,
    /// доли [0,1] по каждой оси
    Focus(f64, f64),
}

impl Anchor {
    fn uv(self) -> (f64, f64) {
        match self {
            Anchor::TopLeft => (0.0, 0.0),
            Anchor::Center => (0.5, 0.5),
            Anchor::BottomRight => (1.0, 1.0),
            Anchor::Focus(u, v) => (u, v),
        }
    }
}

/// Cover-окно источника: какие пиксели фотографии накрывают весь стол.
/// Не зажимается в границы источника — выход наружу легален и означает
/// `FillPlan` (спека §5, Task 8).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Window {
    pub src_w: u32,
    pub src_h: u32,
    pub mm_per_px: f64,
    pub x_px: f64,
    pub y_px: f64,
    pub w_px: f64,
    pub h_px: f64,
}

impl Window {
    pub fn rect(&self) -> RectF64 {
        RectF64::new(self.x_px, self.y_px, self.w_px, self.h_px)
    }

    /// Во сколько раз нужно растянуть источник относительно эталонной
    /// плотности стола (10 px/мм), чтобы cover-окно накрыло стол.
    /// Больше 1.0 — апскейл. Ровно это число сравнивает с `--allow-upscale`
    /// дверь в `desk_fit`.
    pub fn upscale(&self) -> f64 {
        upscale_factor(
            self.mm_per_px,
            f64::from(self.src_w.max(1)),
            f64::from(self.src_h.max(1)),
            self.w_px,
            self.h_px,
        )
    }
}

/// Осевая потребность в апскейле по каждой оси, взятая по минимуму.
///
/// По определению cover-окна хотя бы одна ось окна равна размеру источника,
/// поэтому `max(w_px/fw, h_px/fh)` тождественно 1.0 и как дверь не годится
/// вовсе. min же превышает `allow` ровно тогда, когда стола не хватает в
/// источнике по обеим осям — то есть источник физически мал (замечание
/// плана к Task 7: «need > allow возможно только когда стол не влезает в
/// источник по обеим осям»).
fn upscale_factor(mm_per_px: f64, fw: f64, fh: f64, w_px: f64, h_px: f64) -> f64 {
    let by_w = REF_PX_PER_MM * mm_per_px * w_px / fw;
    let by_h = REF_PX_PER_MM * mm_per_px * h_px / fh;
    by_w.min(by_h)
}

/// Cover-окно источника в мм-столе: `s = max(desk.width_mm/src_w,
/// desk.height_mm/src_h)` мм/px, окно `desk.width_mm/s x desk.height_mm/s`
/// px. Якорь задаёт положение окна внутри источника; `--shift` (миллиметры)
/// прибавляется к позиции после якоря (спека §5.1).
///
/// Проверка `need` стоит до якорей и сдвига, чтобы `SourceTooSmall`
/// возвращал честное число даже при якорях 0/1.
pub fn desk_fit(
    src: (u32, u32),
    desk: &Desk,
    anchor: Anchor,
    shift_mm: (f64, f64),
    allow_upscale: f64,
) -> Result<Window, Error> {
    let (sw, sh) = src;
    // Конечность обязательна, не только знак (R17, урок Task 6):
    // `inf <= 0` и `NaN <= 0` — оба false, и один знак пропускал
    // бесконечный габарит стола в окно из inf/NaN.
    if sw == 0
        || sh == 0
        || !(desk.width_mm.is_finite() && desk.width_mm > 0.0)
        || !(desk.height_mm.is_finite() && desk.height_mm > 0.0)
    {
        return Err(Error::GeometryUnavailable {
            reason: format!(
                "source {sw}x{sh} and desk {}x{} mm must be finite and non-zero",
                desk.width_mm, desk.height_mm
            ),
        });
    }
    let (fw, fh) = (f64::from(sw), f64::from(sh));
    let mm_per_px = (desk.width_mm / fw).max(desk.height_mm / fh);
    if !mm_per_px.is_finite() || mm_per_px <= 0.0 {
        return Err(Error::GeometryUnavailable {
            reason: format!("cover scale {mm_per_px} mm/px is not usable for this source and desk"),
        });
    }
    let w_px = desk.width_mm / mm_per_px;
    let h_px = desk.height_mm / mm_per_px;

    let need = upscale_factor(mm_per_px, fw, fh, w_px, h_px);
    if need > allow_upscale {
        return Err(Error::SourceTooSmall { need, allow: allow_upscale });
    }

    let (u, v) = anchor.uv();
    if !u.is_finite() || !v.is_finite() {
        return Err(Error::ConfigInvalid {
            path: std::path::PathBuf::new(),
            reason: format!("anchor focus must be finite, got u={u} v={v}"),
        });
    }
    let (dx, dy) = shift_mm;
    if !dx.is_finite() || !dy.is_finite() {
        return Err(Error::ConfigInvalid {
            path: std::path::PathBuf::new(),
            reason: format!("--shift must be finite, got {dx},{dy}"),
        });
    }

    let x_px = u * (fw - w_px) + dx / mm_per_px;
    let y_px = v * (fh - h_px) + dy / mm_per_px;
    if !x_px.is_finite() || !y_px.is_finite() {
        return Err(Error::ConfigInvalid {
            path: std::path::PathBuf::new(),
            reason: format!("window position {x_px},{y_px} px is not finite; shift or focus too large for scale {mm_per_px} mm/px"),
        });
    }

    Ok(Window {
        src_w: sw,
        src_h: sh,
        mm_per_px,
        x_px,
        y_px,
        w_px,
        h_px,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::desk::desk_geometry;
    use crate::layout::{Layout, Monitor};
    use rstest::rstest;
    use std::collections::BTreeMap;

    fn authors_desk() -> Desk {
        desk_geometry(&Layout {
            width: 2944,
            height: 1280,
            monitors: vec![
                Monitor { name: "HDMI-0".into(), x: 0, y: 0, w: 1024, h: 1280, mm_w: 270.0, mm_h: 340.0, bezel_mm: 20.0 },
                Monitor { name: "DP-2".into(), x: 1024, y: 200, w: 1920, h: 1080, mm_w: 598.0, mm_h: 336.0, bezel_mm: 5.0 },
            ],
            bezels: BTreeMap::new(),
        })
        .expect("desk")
    }

    #[test]
    fn cover_window_for_portrait_photo_spans_full_source_width() {
        // 4592 x 6888, стол 893 x 340 мм
        let w = desk_fit((4592, 6888), &authors_desk(), Anchor::Center, (0.0, 0.0), 2.0).expect("fit");
        assert!((w.mm_per_px - 893.0 / 4592.0).abs() < 1e-9, "{}", w.mm_per_px);
        assert!((w.w_px - 4592.0).abs() < 1e-6, "ширина окна = весь источник: {}", w.w_px);
        let want_h = 340.0 / w.mm_per_px;
        assert!((w.h_px - want_h).abs() < 1e-6, "h_px={} want={}", w.h_px, want_h);
        // 340 мм из 6888 px при 0.19447 мм/px => видно 25.4 % высоты
        assert!((w.h_px / 6888.0 - 0.2538).abs() < 0.001, "{}", w.h_px / 6888.0);
    }

    #[test]
    fn anchor_positions_window_within_source() {
        let d = authors_desk();
        // панорама ровно под стол: окно = источник, любые якоря дают 0
        let pano = desk_fit((8930, 3400), &d, Anchor::TopLeft, (0.0, 0.0), 2.0).expect("fit");
        assert_eq!((pano.x_px, pano.y_px), (0.0, 0.0));
        assert!((pano.mm_per_px - 0.1).abs() < 1e-12, "{}", pano.mm_per_px);

        let tall = desk_fit((2000, 8000), &d, Anchor::TopLeft, (0.0, 0.0), 2.0).expect("fit");
        assert_eq!((tall.x_px, tall.y_px), (0.0, 0.0));
        let bot = desk_fit((2000, 8000), &d, Anchor::BottomRight, (0.0, 0.0), 2.0).expect("fit");
        assert_eq!((bot.x_px, (bot.y_px - (8000.0 - bot.h_px)).abs() < 1e-9), (0.0, true));
        let mid = desk_fit((2000, 8000), &d, Anchor::Center, (0.0, 0.0), 2.0).expect("fit");
        assert!((mid.x_px - (2000.0 - mid.w_px) / 2.0).abs() < 1e-9);
        assert!((mid.y_px - (8000.0 - mid.h_px) / 2.0).abs() < 1e-9);
    }

    #[test]
    fn shift_moves_window_out_of_source_without_clamping() {
        let d = authors_desk();
        let w = desk_fit((8930, 3400), &d, Anchor::TopLeft, (150.0, 0.0), 4.0).expect("fit");
        // 150 мм / 0.1 мм/px = 1500 px: окно сдвинуто вправо, и его правый
        // край торчит за источник на те же 1500 px выдуманного содержимого
        assert!((w.x_px - 1500.0).abs() < 1e-9, "{}", w.x_px);
        assert!((w.x_px + w.w_px - 8930.0 - 1500.0).abs() < 1e-9, "{}", w.x_px + w.w_px);

        let left = desk_fit((8930, 3400), &d, Anchor::TopLeft, (-150.0, 0.0), 4.0).expect("fit");
        assert!((left.x_px + 1500.0).abs() < 1e-9, "{}", left.x_px);
    }

    #[test]
    fn shift_and_anchor_compose_additively() {
        let d = authors_desk();
        let a = desk_fit((8930, 3400), &d, Anchor::Center, (0.0, 0.0), 4.0).expect("a");
        let b = desk_fit((8930, 3400), &d, Anchor::Center, (50.0, 0.0), 4.0).expect("b");
        assert!((b.x_px - a.x_px - 500.0).abs() < 1e-9, "a={} b={}", a.x_px, b.x_px);
    }

    #[rstest]
    // need = min по осям от (desk.axis_mm / src_axis_px), нормированное на
    // эталонную плотность стола 10 px/мм: для 8930x3400 need == 1.0,
    // для 2000x1000 need == 3.4, для 100x40 need == 85. Дверь обязан
    // срабатывать только когда стол не влезает в источник по обеим осям.
    #[case(8930, 3400, 2.0, true)]
    #[case(2000, 1000, 2.0, false)]
    #[case(100, 40, 2.0, false)]
    fn upscale_gate_reports_needed_factor(
        #[case] sw: u32,
        #[case] sh: u32,
        #[case] allow: f64,
        #[case] fits_allow: bool,
    ) {
        let d = authors_desk();
        let r = desk_fit((sw, sh), &d, Anchor::Center, (0.0, 0.0), allow);
        match r {
            Ok(w) => assert!(fits_allow, "need {} прошёл дверь allow {allow}", w.upscale()),
            Err(Error::SourceTooSmall { need, .. }) => assert!(!fits_allow, "need {need} не должен был отказать при allow {allow}"),
            Err(e) => panic!("unexpected {e}"),
        }
    }

    #[test]
    fn tiny_source_is_source_too_small_rc_8() {
        let e = desk_fit((100, 40), &authors_desk(), Anchor::Center, (0.0, 0.0), 2.0)
            .expect_err("must fail");
        assert_eq!(e.rc(), 8);
        assert!(matches!(e, Error::SourceTooSmall { need, allow } if (allow - 2.0).abs() < 1e-9 && need > 2.0), "{e}");
    }

    #[test]
    fn one_pixel_source_is_error_not_panic() {
        let e = desk_fit((1, 1), &authors_desk(), Anchor::Center, (0.0, 0.0), 2.0).expect_err("must fail");
        assert_eq!(e.rc(), 8);
    }

    #[test]
    fn zero_sized_source_is_geometry_unavailable() {
        let e = desk_fit((0, 0), &authors_desk(), Anchor::Center, (0.0, 0.0), 2.0).expect_err("must fail");
        assert_eq!(e.rc(), 4, "{e}");
    }

    #[test]
    fn garbage_inputs_are_coded_errors_not_panics_nor_nan_windows() {
        // R17: арифметика на внешних числах не должна молча выдавать inf/NaN
        // окно и не должна паниковать — только коды возврата спеки §8.
        let d = authors_desk();

        // стол с бесконечным габаритом (desk_geometry такое не отдаёт, но
        // Desk — публичная структура и может быть собранна вручную) -> rc 4
        let bad_desk = Desk {
            width_mm: f64::INFINITY,
            ..d.clone()
        };
        let e = desk_fit((8930, 3400), &bad_desk, Anchor::Center, (0.0, 0.0), 2.0)
            .expect_err("inf стол обязан быть ошибкой");
        assert_eq!(e.rc(), 4, "{e}");

        // неконечный фокус -> rc 3 (значения конфигурации пользователя)
        let e = desk_fit((8930, 3400), &d, Anchor::Focus(f64::NAN, 0.5), (0.0, 0.0), 2.0)
            .expect_err("NaN focus обязан быть ошибкой");
        assert_eq!(e.rc(), 3, "{e}");

        // конечный, но гигантский сдвиг: dx/mm_per_px уходит в inf -> rc 3,
        // NaN-координаты окна наружу не выпускаются
        let e = desk_fit((8930, 3400), &d, Anchor::TopLeft, (1e308, 0.0), 4.0)
            .expect_err("inf позиция окна обязана быть ошибкой");
        assert_eq!(e.rc(), 3, "{e}");
    }

    #[test]
    fn at_least_one_window_axis_equals_the_source_axis() {
        // инвариант cover-окна из спеки §5: по определению s хотя бы одна
        // ось окна равна соответствующему размеру источника
        let d = authors_desk();
        for src in [(4592u32, 6888u32), (8930, 3400), (2000, 8000), (9000, 2000)] {
            let w = desk_fit(src, &d, Anchor::Center, (0.0, 0.0), 4.0).expect("fit");
            let fw = f64::from(src.0);
            let fh = f64::from(src.1);
            assert!(
                (w.w_px - fw).abs() < 1e-6 || (w.h_px - fh).abs() < 1e-6,
                "{:?}: w_px={} h_px={} не равны источнику ни по одной оси",
                src, w.w_px, w.h_px
            );
        }
    }
}
