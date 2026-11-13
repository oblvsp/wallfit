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
///
/// Из продукта не вызывается: рука `edge` в `arm` берёт `anchor` напрямую,
/// он уже зажат в содержимое по построению. Функция пришла из брифа Task 11
/// (блок Interfaces требует `fill::clamp_idx`), а в плане её имя встречается
/// ровно три раза — в списке интерфейсов (строка 2611), в юните `clamp_table`
/// (2678) и в определении (2787): запланированного потребителя нет. Пометка
/// для финального ревью — срезать вместе с юнитом, если потребитель не
/// объявится к Task 12/13.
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
        // `k * (len - 1) / max(gap - 1, 1)`: при `k = 0` индекс ровно `anchor`,
        // то есть шов цел во всех руках, а при `k = gap - 1` — `anchor +- (len - 1)`,
        // то есть дальний край поля дотягивается до противоположной границы
        // содержимого. `max(1)` нужен разряду `gap - 1`: при однопиксельном
        // поле (`gap = 1`) знаменатель обнулился бы. Прежняя форма
        // `(k + 1) * (len - 1) / gap` давала при `k = 0` сдвиг на `(len - 1) / gap`
        // и рвала шов, как только `len - 1 >= gap` (Important 2).
        FillKind::Stretch => (anchor + sign * (k * (len - 1) / (gap - 1).max(1))).clamp(0, size - 1),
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
///
/// Предусловие: `content` обязан лежать внутри `img` (`content.right() <=
/// img.width()` и `content.bottom() <= img.height()`). Все чтения идут по
/// индексам, построенным из `content` (`fold`, формула `stretch` и `anchor`
/// наружу `[0, len)` не выходят), поэтому выход `content` за растр — это
/// паника `get_pixel`, а не тихое усечение. Единственный вызов в продукте
/// (`render::panel_patch`) получает `content` из `content_rect`, уже вписанный
/// туда через `clamped_into` в тайл ровно размера `dst`, то есть предусловие
/// держится по построению; с Task 12 (`patches_arm`) оно не меняется.
/// `debug_assert!` ловит нарушение в сборке тестов, а не у пользователя:
/// production-панки запрещены гейтом.
pub fn extend(img: &mut RgbaImage, content: RectPx, kind: FillKind) {
    if content.is_empty() {
        return;
    }
    debug_assert!(
        content.right() <= img.width() && content.bottom() <= img.height(),
        "extend: содержимое {content:?} выходит за растр {}x{}",
        img.width(),
        img.height()
    );
    // Рука `Patches`: тут строится только каркас crossfade, а синтезированные
    // пиксели поля вставляет поверх `render::patches_arm` (Task 12).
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
        assert_eq!(vals(&im), [8, 7, 7, 6, 6, 6, 6, 7, 8]);
    }

    /// Случай, где сломанная формула `(k + 1) * (len - 1) / gap` рвёт шов с
    /// обеих сторон: здесь содержимое ШИРЕ поля (`len - 1 = 7 >= gap = 3` на
    /// правом поле и `>= gap = 1` на левом), поэтому при `k = 0` она даёт не
    /// `anchor`, а сдвиг на `(len - 1) / gap`. То же самое происходит на
    /// реальном столе автора: поле 60 мм = 228 px при содержимом 796 px (оба
    /// числа закреплены тестом `sixty_mm_shift_leaves_228_canvas_px_of_field_on_hdmi0`),
    /// поэтому старая формула при `k = 0` даёт сдвиг `795 / 228 = 3` колонки
    /// (целочисленное деление) — пиксель вплотную к шву читает 231-ю вместо
    /// 228-й (Important 2).
    #[test]
    fn stretch_keeps_the_seam_exact_when_content_is_wider_than_the_field() {
        let mut im = columns(12);
        extend(&mut im, RectPx { x: 1, y: 0, w: 8, h: 1 }, FillKind::Stretch);
        assert_eq!(vals(&im), [1, 1, 2, 3, 4, 5, 6, 7, 8, 8, 5, 1]);
    }

    #[test]
    fn crossfade_starts_at_the_seam_and_ends_on_mirror() {
        let mut im = columns(9);
        extend(&mut im, CONTENT, FillKind::Crossfade);
        assert_eq!(vals(&im), [6, 7, 7, 7, 6, 6, 6, 7, 8]);
    }

    /// Различающий случай для веса кроссфейда: `gap = 4 == len = 4`, поэтому
    /// на внешнем пикселе поля (`k = gap - 1 = 3`) вес обязан дойти ровно до
    /// 1.0 и дать чистое зеркало `7`, а не смесь. Мутант `t = k / gap`
    /// (рампа никогда не доходит до зеркала) меняет ровно нулевой столбец —
    /// замерено мутацией б: `[6, 5, 4, 4, 4, 5, 6, 7]`. Мутант «якорь на
    /// единицу левее» (`anchor = start - 1`) меняет все четыре столбца поля —
    /// замерено дополнительно: `[6, 4, 3, 3, 4, 5, 6, 7]`; у него рвётся и шов,
    /// потому что пиксель `k = 0` читает `start - 1`, то есть колонку поля.
    /// Зеркальный мутант «якорь на единицу правее» (`anchor = start + 1`)
    /// добивает этот же тест паникой `get_pixel`: индекс `(8, 0)` вне растра
    /// `8x1`, поэтому массив значений не успевает сложиться. Для сравнения,
    /// сквозной тест
    /// `crossfade_is_continuous_with_the_seam` сверяет только `k = 0`, а там
    /// обе руки читают один индекс при любом весе, поэтому он не мог упасть
    /// ни на одном из этих мутантов (Important 3).
    #[test]
    fn crossfade_ramp_reaches_the_mirror_at_the_outer_edge() {
        // 8 столбцов, содержимое (4,0,4,1): левое поле k = 3..0, gap = 4.
        let content = RectPx {
            x: 4,
            y: 0,
            w: 4,
            h: 1,
        };
        let mut cf = columns(8);
        extend(&mut cf, content, FillKind::Crossfade);
        assert_eq!(vals(&cf), [7, 5, 4, 4, 4, 5, 6, 7]);
        // Соседние руки на той же раскладке обязан дать ДРУГИЕ массивы, иначе
        // кроссфейд совпал бы с зеркалом или edge случайно.
        let mut mi = columns(8);
        extend(&mut mi, content, FillKind::Mirror);
        assert_eq!(vals(&mi), [7, 6, 5, 4, 4, 5, 6, 7]);
        let mut ed = columns(8);
        extend(&mut ed, content, FillKind::Edge);
        assert_eq!(vals(&ed), [4, 4, 4, 4, 4, 5, 6, 7]);
        assert_ne!(vals(&cf), vals(&mi), "кроссфейд обязан отличаться от зеркала");
        assert_ne!(vals(&cf), vals(&ed), "кроссфейд обязан отличаться от edge");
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

    /// Инвариант руки `Patches` на этом уровне: каркас поля = crossfade.
    /// Синтезированные пиксели сюда не приходят — их вставляет
    /// `render::patches_arm` поверх готового каркаса, поэтому `extend` обязан
    /// отдавать ровно тот же растр, что и `Crossfade`, и с синтезатором, и
    /// без него.
    #[test]
    fn patches_frame_is_the_crossfade_frame() {
        let mut a = columns(9);
        let mut b = columns(9);
        extend(&mut a, CONTENT, FillKind::Patches);
        extend(&mut b, CONTENT, FillKind::Crossfade);
        assert_eq!(vals(&a), vals(&b), "каркас Patches обязан быть crossfade, а не чёрным полем: вставку синтезы делает patches_arm");
    }

    #[test]
    fn empty_content_is_a_no_op_not_a_hang() {
        let mut im = columns(9);
        let before = vals(&im);
        extend(&mut im, RectPx { x: 0, y: 0, w: 0, h: 9 }, FillKind::Mirror);
        assert_eq!(vals(&im), before);
    }
}
