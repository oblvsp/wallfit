use std::collections::BTreeMap;

/// Отклонение отношения сторон, при котором ещё считаем экран повёрнутым.
/// Порт значения из апстрима (`engine.py:panel_mm`), не выдуманное число.
const ROTATION_TOLERANCE: f64 = 0.03;

#[derive(Debug, Clone, PartialEq)]
pub struct Monitor {
    pub name: String,
    pub x: i32,
    pub y: i32,
    pub w: u32,
    pub h: u32,
    pub mm_w: f64,
    pub mm_h: f64,
    pub bezel_mm: f64,
}

/// Физический размер панели с учётом поворота экрана.
///
/// `xrandr` отдаёт размер в родной ориентации панели: у повёрнутого 17" это
/// 340x270 мм при портретном режиме 1024x1280. У LCD пиксель квадратный,
/// поэтому если при переставленных сторонах масштаб по осям выравнивается —
/// экран повёрнут, и стороны надо поменять местами.
pub fn panel_mm(w: u32, h: u32, mm_w: f64, mm_h: f64) -> (f64, f64) {
    if mm_w <= 0.0 || mm_h <= 0.0 || w == 0 || h == 0 {
        return (mm_w, mm_h);
    }
    let (fw, fh) = (f64::from(w), f64::from(h));
    let direct = (fw / mm_w) * (mm_h / fh);
    let swapped = (fw / mm_h) * (mm_w / fh);
    if (direct - 1.0).abs() > ROTATION_TOLERANCE && (swapped - 1.0).abs() <= ROTATION_TOLERANCE {
        (mm_h, mm_w)
    } else {
        (mm_w, mm_h)
    }
}

/// Ширина рамки: своя или общая для всех (ключ `"*"`). `None` — не задана.
pub fn bezel_for(bezels: &BTreeMap<String, f64>, name: &str) -> Option<f64> {
    bezels
        .get(name)
        .or_else(|| bezels.get("*"))
        .copied()
}

#[cfg(test)]
mod tests {
    use super::*;
    use rstest::rstest;

    // HDMI-0: xrandr отдаёт 340x270 мм (родная ориентация панели) при
    // портретном режиме 1024x1280 -> стороны надо поменять местами.
    #[rstest]
    #[case(1024, 1280, 340.0, 270.0, (270.0, 340.0))]
    // повторный вызов на уже поменянных сторонах ничего не меняет
    #[case(1024, 1280, 270.0, 340.0, (270.0, 340.0))]
    // ландшафтный DP-2: direct = 0.99888 (допуск 0.03) -> не трогаем
    #[case(1920, 1080, 598.0, 336.0, (598.0, 336.0))]
    // нули и неизвестность прокидываем как есть
    #[case(1024, 1280, 0.0, 0.0, (0.0, 0.0))]
    #[case(1024, 1280, 0.0, 270.0, (0.0, 270.0))]
    fn panel_mm_infers_rotation(
        #[case] w: u32,
        #[case] h: u32,
        #[case] mm_w: f64,
        #[case] mm_h: f64,
        #[case] want: (f64, f64),
    ) {
        assert_eq!(panel_mm(w, h, mm_w, mm_h), want);
    }

    // Границы допуска 0.03 со обеих сторон: отклонение direct на 0.0201
    // ещё не поворот, на 0.0302 при swapped внутри допуска — уже поворот.
    #[test]
    fn panel_mm_tolerance_edge_is_exclusive_on_direct_side() {
        // mm_w == mm_h: свап сторон ничего не меняет, (1.0, 1.0) в любом случае.
        assert_eq!(panel_mm(2, 1, 1.0, 1.0), (1.0, 1.0));
        // direct = 1.0201 (внутри допуска 0.03), swapped = 1.0 -> стороны как есть.
        assert_eq!(panel_mm(101, 100, 100.0, 101.0), (100.0, 101.0));
        // direct = 1.0403 (снаружи), swapped = 1.0099 (внутри) -> свап.
        assert_eq!(panel_mm(102, 100, 100.0, 101.0), (101.0, 100.0));
    }

    #[test]
    fn panel_mm_swaps_only_when_swapped_is_inside_tolerance() {
        // direct = 1.1025 (вне 0.03), swapped = 1.0 (внутри) -> свап
        let (a, b) = panel_mm(1050, 1000, 1000.0, 1050.0);
        assert_eq!((a, b), (1050.0, 1000.0));
    }

    #[test]
    fn bezel_for_prefers_exact_name_over_star() {
        let mut b = BTreeMap::new();
        b.insert("*".to_string(), 7.0);
        b.insert("DP-2".to_string(), 5.0);
        assert_eq!(bezel_for(&b, "DP-2"), Some(5.0));
        assert_eq!(bezel_for(&b, "HDMI-0"), Some(7.0));
        assert_eq!(bezel_for(&b, "eDP-1"), Some(7.0));
    }

    #[test]
    fn bezel_for_without_any_key_is_none() {
        assert_eq!(bezel_for(&BTreeMap::new(), "DP-2"), None);
    }
}
