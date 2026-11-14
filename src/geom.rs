//! Пиксельные (`RectPx`) и миллиметровые (`RectF64`) прямоугольники и
//! операции над ними. Перевод мм <-> пиксели здесь не живёт: он привязан к
//! раскладке и считается в `fit::panel_fits` (мм стола -> px окна по
//! `mm_per_px`), `desk::px_per_mm` (плотность панели) и `preview::mm_px`
//! (постоянный масштаб предпросмотра).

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

impl RectPx {
    /// Зажимает начало в `[0, outer.w] x [0, outer.h]` и усекает размеры
    /// оставшимся местом. Начало именно усекается, а не сдвигается: сдвиг
    /// переставил бы содержимое панели относительно шва (R60).
    pub fn clamped_into(self, outer: RectPx) -> RectPx {
        let x = self.x.min(outer.w);
        let y = self.y.min(outer.h);
        RectPx {
            x,
            y,
            w: self.w.min(outer.w - x),
            h: self.h.min(outer.h - y),
        }
    }

    /// Правый край. Потребитель в продукте: `preview::blit` и расчёт мёртвых
    /// полос в `src/preview.rs` сверяют пиксель с `r.right()`, поэтому метод
    /// живёт не только ради тестов.
    pub fn right(&self) -> u32 {
        self.x + self.w
    }

    /// Нижний край. Потребитель в продукте тот же, что у [`RectPx::right`]:
    /// циклы `preview::blit` и `dead_strips` идут до `r.bottom()`.
    pub fn bottom(&self) -> u32 {
        self.y + self.h
    }
}

#[cfg(test)]
mod tests {
    use super::*;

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

    #[test]
    fn clamped_into_truncates_a_rect_hanging_over_the_outer_edges() {
        // (5,5,9,9) в (0,0,12,12): начало остаётся на месте, размеры режутся
        // по остатку внешнего прямоугольника.
        let inner = RectPx { x: 5, y: 5, w: 9, h: 9 };
        let outer = RectPx { x: 0, y: 0, w: 12, h: 12 };
        assert_eq!(inner.clamped_into(outer), RectPx { x: 5, y: 5, w: 7, h: 7 });
        // Начало за пределами внешнего прямоугольника не сдвигается, а
        // усекается до нуля: сдвиг переставил бы содержимое панели.
        assert_eq!(
            RectPx { x: 13, y: 0, w: 4, h: 4 }.clamped_into(outer),
            RectPx { x: 12, y: 0, w: 0, h: 4 }
        );
        // Внутренний прямоугольник целиком внутри внешнего не меняется.
        let whole = RectPx { x: 0, y: 0, w: 12, h: 12 };
        assert_eq!(whole.clamped_into(outer), whole);
    }
}
