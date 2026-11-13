//! Пиксельные и миллиметровые прямоугольники + арифметика между ними.

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct RectPx {
    pub x: u32,
    pub y: u32,
    pub w: u32,
    pub h: u32,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct RectF64 {
    pub x: f64,
    pub y: f64,
    pub w: f64,
    pub h: f64,
}

impl RectF64 {
    pub fn new(x: f64, y: f64, w: f64, h: f64) -> Self {
        Self { x, y, w, h }
    }

    pub fn is_empty(&self) -> bool {
        !(self.w > 0.0 && self.h > 0.0)
    }

    /// Пустой (`is_empty()`) прямоугольник при касании границ.
    pub fn intersection(&self, other: &Self) -> Self {
        let x = self.x.max(other.x);
        let y = self.y.max(other.y);
        let r = (self.x + self.w).min(other.x + other.w);
        let b = (self.y + self.h).min(other.y + other.h);
        Self::new(x, y, (r - x).max(0.0), (b - y).max(0.0))
    }

    pub fn right(&self) -> f64 {
        self.x + self.w
    }

    pub fn bottom(&self) -> f64 {
        self.y + self.h
    }
}

/// мм -> пиксели с округлением до целого. `None` на отрицательных, NaN,
/// бесконечностях и всём, что не влезает в `u32`.
pub fn mm_to_px(mm: f64, px_per_mm: f64) -> Option<u32> {
    if !mm.is_finite() || !px_per_mm.is_finite() || mm < 0.0 || px_per_mm <= 0.0 {
        return None;
    }
    let px = (mm * px_per_mm).round();
    u32::try_from(px as i128).ok().filter(|&v| (v as f64) <= f64::from(u32::MAX))
}

/// Обратное преобразование: сколько миллиметров занимает полоса в `px` пикселей.
pub fn px_span(px: u32, px_per_mm: f64) -> f64 {
    f64::from(px) / px_per_mm
}

#[cfg(test)]
mod tests {
    use super::*;
    use rstest::rstest;

    #[test]
    fn intersection_of_overlapping_rects_is_the_overlap() {
        let a = RectF64 { x: 0.0, y: 0.0, w: 10.0, h: 10.0 };
        let b = RectF64 { x: 4.0, y: -2.0, w: 10.0, h: 10.0 };
        assert_eq!(
            a.intersection(&b),
            RectF64 { x: 4.0, y: 0.0, w: 6.0, h: 8.0 }
        );
    }

    #[test]
    fn touching_rects_do_not_overlap() {
        let a = RectF64 { x: 0.0, y: 0.0, w: 10.0, h: 10.0 };
        let b = RectF64 { x: 10.0, y: 0.0, w: 10.0, h: 10.0 };
        assert!(a.intersection(&b).is_empty());
    }

    #[rstest]
    #[case(100.0, 3.7926, Some(379))]
    #[case(100.0, 3.2107, Some(321))]
    #[case(0.0, 3.7926, Some(0))]
    #[case(-1.0, 3.7926, None)]
    #[case(1e18, 3.7926, None)]
    #[case(100.0, 0.0, None)]
    #[case(f64::NAN, 1.0, None)]
    fn mm_to_px_rounds_and_refuses_garbage(
        #[case] mm: f64,
        #[case] px_per_mm: f64,
        #[case] want: Option<u32>,
    ) {
        assert_eq!(mm_to_px(mm, px_per_mm), want);
    }

    #[test]
    fn px_span_is_inverse_of_mm_to_px_within_one_pixel() {
        let px_per_mm = 1920.0 / 598.0;
        let mm = 25.0;
        let back = px_span(mm_to_px(mm, px_per_mm).unwrap(), px_per_mm);
        assert!((back - mm).abs() < 1.0 / px_per_mm, "back={back}");
    }
}
