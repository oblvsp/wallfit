//! Cover-окно источника в мм-столе (спека §5): масштаб cover, якорь и
//! сдвиг в миллиметрах. Окно не зажимается в границы источника арифметикой,
//! но и не выходит за них легально: кадрирование, при котором стол целиком
//! не накрывается фото, — отказ `FrameNotCovered` (rc 8), а не полоса
//! достройки.
//!
//! Вторая половина §5 (шаг 2) — `panel_fits`: окно разворачивается в одну
//! запись `(src, dst)` на панель. Иерархия достройки поля из §6 снята 15.11:
//! замер стенда V показал, что синтезированное поле выглядит хуже, чем
//! бесплатное кадрирование руками, поэтому в продукте остались только крой,
//! масштаб и кадрирование.

use crate::desk::{px_per_mm, Desk};
use crate::error::Error;
use crate::geom::{RectF64, RectPx};

#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Anchor {
    TopLeft,
    Center,
    BottomRight,
    /// Доли `[0,1]` по каждой оси. Библиотека принимает любую конечную
    /// пару (R25): вне отрезка фокус ведёт себя ровно как дальнейший
    /// сдвиг окна, а окно не зажимается в границы источника (спека §5).
    /// Сам отрезок проверяет CLI на `--focus` (Task 15 `cli::anchor_of`,
    /// спека §7, rc 3), а не `desk_fit`.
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
/// Окно, которое выглянуло бы за кадр, здесь недопустимо: `desk_fit`
/// отказывает с `FrameNotCovered` (rc 8) и называет минимальный масштаб.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Window {
    pub src_w: u32,
    pub src_h: u32,
    pub mm_per_px: f64,
    /// Во сколько раз пиксели окна нужно растянуть до пикселей
    /// панели — по худшей панели стола (максимум px/мм по осям и по
    /// панелям). Это же число сравнивается с `--allow-upscale` в двери
    /// `desk_fit`; значение 1.0 означает «растягивать не нужно».
    /// Поле, а не вычисление: `Window` не знает плотности панелей.
    pub upscale: f64,
    pub x_px: f64,
    pub y_px: f64,
    pub w_px: f64,
    pub h_px: f64,
}

impl Window {
    pub fn rect(&self) -> RectF64 {
        RectF64::new(self.x_px, self.y_px, self.w_px, self.h_px)
    }

    /// Во сколько раз пиксели окна нужно растянуть до пикселей
    /// панели (худшая панель стола). Больше 1.0 — апскейл. Ровно это
    /// число сравнивает с `--allow-upscale` дверь `desk_fit` и ровно оно
    /// же попадает в `Error::SourceTooSmall { need, .. }`.
    pub fn upscale(&self) -> f64 {
        self.upscale
    }
}

/// Худшая плотность панели стола: `max` по панелям от `max` по осям
/// `px_per_mm`. Агрегация — максимум, потому что дверь обязана отвергнуть
/// источник, если хоть бы одна панель требует растяжения больше
/// порога; среднее или «первая панель в списке» занизили бы порог.
///
/// Плотность нигде не выдумывается: `px_per_mm` отдаёт `None` на битых мм
/// панели или пустой стороне канваса, и это `GeometryUnavailable` (rc 4).
/// Пустой `desk.panels` — то же самое: `desk_fit` принимает `Desk` по
/// ссылке, поэтому индексация `panels[0]` здесь недопустима.
fn worst_panel_px_per_mm(desk: &Desk) -> Result<f64, Error> {
    if desk.panels.is_empty() {
        return Err(Error::GeometryUnavailable {
            reason: "desk has no panels; required upscale cannot be computed".to_string(),
        });
    }
    let mut worst = 0.0f64;
    for p in &desk.panels {
        let Some((px, py)) = px_per_mm(p) else {
            return Err(Error::GeometryUnavailable {
                reason: format!("panel `{}` has no usable px/mm density", p.name),
            });
        };
        let axis = px.max(py);
        // делить на плотность и умножать на неё можно только
        // конечное строго положительное число (R17)
        if !axis.is_finite() || axis <= 0.0 {
            return Err(Error::GeometryUnavailable {
                reason: format!(
                    "panel `{}` density {axis} px/mm is not finite and positive",
                    p.name
                ),
            });
        }
        worst = worst.max(axis);
    }
    Ok(worst)
}

/// Cover-окно источника в мм-столе: `s = max(desk.width_mm/src_w,
/// desk.height_mm/src_h)` мм/px, окно `desk.width_mm/s x desk.height_mm/s`
/// px. Якорь задаёт положение окна внутри источника; `--shift` (миллиметры)
/// прибавляется к позиции после якоря (спека §5.1).
///
/// `mm_per_px = Some(s)` заменяет собой cover-масштаб: окно остаётся
/// `desk.width_mm/s x desk.height_mm/s`, но перестаёт гарантированно влезать
/// в источник. Здесь же и заканчивается разница с прежней иерархией §6:
/// такой вход больше не достраивается, а отвергается как `FrameNotCovered`
/// (rc 8). HTML-редактор знает и масштаб, и положение окна — `--mm-per-px`
/// вместе с `--shift` переносят их в CLI, и отказ называет ровно тот
/// масштаб, при котором выбранное кадрирование ещё накрывает стол.
///
/// Проверка `need` стоит до якорей и сдвига, чтобы `SourceTooSmall`
/// возвращал честное число даже при якорях 0/1. `need` здесь —
/// физический апскейл `mm_per_px * худшая плотность панели`, а не
/// отношение осей окна к источнику (оно для cover-окна равно 1.0).
///
/// `allow_upscale` обязан быть конечным (`ConfigInvalid`, rc 3); пороги
/// `<= 1.0`, включая 0 и отрицательные, остаются допустимы (R24).
///
/// Последний шаг — проверка покрытия: окно обязано целиком лежать в
/// источнике. Сторона считается protruding только когда провал больше
/// половины пикселя окна (`0.5 * mm_per_px` мм): при cover-масштабе `w_px`
/// равен `src_w` с ulp-хвостом, и без допуска ровный кадр отвергался бы как
/// неполный (тот же допуск, что держал фантомную дыру в `panel_fits`).
/// Отказ называется худшей стороной, а рычаг — наименьшим `--mm-per-px`,
/// который накрывает стол при тех же якоре и сдвиге (см.
/// [`min_cover_scale`]); `INFINITY` в этом поле означает, что рычага нет
/// вовсе: при `--focus 0,0` отрицательный `--shift` уводит стол за левый
/// край фото при любом масштабе.
pub fn desk_fit(
    src: (u32, u32),
    desk: &Desk,
    anchor: Anchor,
    shift_mm: (f64, f64),
    allow_upscale: f64,
    explicit_mm_per_px: Option<f64>,
) -> Result<Window, Error> {
    // R24: allow_upscale — единственный внешний вход самой двери, и
    // `need > NaN`, `need > +-inf` ложны: неконечный порог молча снимал
    // бы rc 8. Проверка стоит первой, чтобы ни один другой отказ не
    // маскировал битый порог. Пороги < 1.0, включая 0 и отрицательные,
    // легальны: дверь означает «отказать, когда нужный апскейл больше N».
    if !allow_upscale.is_finite() {
        return Err(Error::ConfigInvalid {
            path: std::path::PathBuf::new(),
            reason: format!("--allow-upscale must be finite, got {allow_upscale}"),
        });
    }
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
    // Явный масштаб (`--mm-per-px`) заменяет cover-правило. Проверяется здесь,
    // а не в разборе argv: библиотека обязана отказать на битом масштабе,
    // каким бы путём он в неё ни пришёл (`--mm-per-px inf` clap читает как
    // число, и до rc 3 он должен дойти нашим текстом).
    if let Some(m) = explicit_mm_per_px {
        if !m.is_finite() || m <= 0.0 {
            return Err(Error::ConfigInvalid {
                path: std::path::PathBuf::from("--mm-per-px"),
                reason: format!("--mm-per-px must be a finite positive mm/px, got {m}"),
            });
        }
    }
    let w_ratio = desk.width_mm / fw;
    let h_ratio = desk.height_mm / fh;
    // Ось, член `.max()`-а которой дал cover-масштаб: она же связывает и
    // `need` (умножение на худшую плотность — общий множитель). На равенстве
    // берётся то же плечо, что и `.max()`.
    let cover_axis = if w_ratio >= h_ratio { "width" } else { "height" };
    let mm_per_px = explicit_mm_per_px.unwrap_or_else(|| w_ratio.max(h_ratio));
    if !mm_per_px.is_finite() || mm_per_px <= 0.0 {
        return Err(Error::GeometryUnavailable {
            reason: format!("scale {mm_per_px} mm/px is not usable for this source and desk"),
        });
    }
    // R32: конечный положительный mm_per_px ещё не значит, что годен
    // обратный множитель: ниже ~5.56e-309 это субнормал, и 1.0 / mm_per_px
    // уже inf. Дальше rel_x * inv при rel_x == 0 даёт NaN, и panel_fits
    // молча выдаёт kind None для панели без содержимого. Проверка стоит до
    // двери need, чтобы окно с вырожденным масштабом не выходило наружу.
    let inv = 1.0 / mm_per_px;
    if !inv.is_finite() {
        return Err(Error::GeometryUnavailable {
            reason: format!("scale {mm_per_px} mm/px has no finite reciprocal px/mm"),
        });
    }
    let w_px = desk.width_mm / mm_per_px;
    let h_px = desk.height_mm / mm_per_px;

    // need = честный апскейл cover-окна до пикселей худшей панели
    // (спека §8, строка 248: `SourceTooSmall` ⇔ required upscale >
    // `--allow-upscale`). `max(w_px/fw, h_px/fh)` для cover-окна тождественно
    // 1.0, а номинальные плотности врут на ровном источнике
    // 2944x1280, поэтому только физическая плотность панели.
    let need = mm_per_px * worst_panel_px_per_mm(desk)?;
    if !need.is_finite() {
        return Err(Error::GeometryUnavailable {
            reason: format!("required upscale {need} is not finite at scale {mm_per_px} mm/px"),
        });
    }
    if need > allow_upscale {
        return Err(Error::SourceTooSmall {
            need,
            allow: allow_upscale,
            limited_by: if explicit_mm_per_px.is_some() {
                "--mm-per-px"
            } else {
                cover_axis
            },
        });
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

    let mut gap_mm = 0.0f64;
    for over_px in [-x_px, x_px + w_px - fw, -y_px, y_px + h_px - fh] {
        gap_mm = gap_mm.max(over_px * mm_per_px);
    }
    if gap_mm > 0.5 * mm_per_px {
        let min = min_cover_scale(desk.width_mm, fw, u, dx)
            .max(min_cover_scale(desk.height_mm, fh, v, dy));
        return Err(Error::FrameNotCovered { gap_mm, min_mm_per_px: ceil_advertised(min) });
    }

    Ok(Window {
        src_w: sw,
        src_h: sh,
        mm_per_px,
        upscale: need,
        x_px,
        y_px,
        w_px,
        h_px,
    })
}

/// Наименьший масштаб `mm_per_px`, при котором ось окна целиком влезает в
/// ось источника при данном якоре `u` и сдвиге `d` в миллиметрах.
///
/// Позиция и правый край оси линейны по `1/s`
/// (`x = u*f + (d - u*a)/s`, `x + w = u*f + (d + a*(1-u))/s`), поэтому оба
/// ограничения решаются одной операцией деления и берутся максимумом. Когда
/// числитель неотрицательен, ограничение снимается самим знаком и масштаб
/// на него не влияет; когда нулевой знаменатель при положительном
/// числителе — провал не убирается ничем, и ответ `INFINITY`.
///
/// Формула годится и для `u` вне `[0,1]` (R25: библиотека принимает любые
/// конечные доли), потому что опирается только на знаки.
fn min_cover_scale(a_mm: f64, src_px: f64, u: f64, d_mm: f64) -> f64 {
    let mut min = 0.0f64;
    let dl = d_mm - u * a_mm;
    if dl < 0.0 {
        let left = u * src_px;
        if left <= 0.0 {
            return f64::INFINITY;
        }
        min = min.max(-dl / left);
    }
    let dr = d_mm + a_mm * (1.0 - u);
    if dr > 0.0 {
        let right = (1.0 - u) * src_px;
        if right <= 0.0 {
            return f64::INFINITY;
        }
        min = min.max(dr / right);
    }
    min
}

/// Масштаб, который отказ ОБЕЩАЕТ пользователю, — потолок истинного минимума
/// на шесть печатных знаков. `Error` форматирует его как `{:.6}`, а это
/// округление к ближнему: подсказка, оказавшаяся чуть меньше настоящего
/// минимума, при возврате в `desk_fit` повторяла бы ровно тот отказ, который
/// сама же и обещала закрыть (ловит
/// `the_reported_minimum_scale_actually_covers_the_desk`).
///
/// Бесконечность остаётся бесконечностью: она и есть ветка «никакой
/// `--mm-per-px` не покрывает стол при этом `--focus`/`--shift`».
fn ceil_advertised(min: f64) -> f64 {
    if min.is_finite() {
        (min * 1e6).ceil() / 1e6
    } else {
        min
    }
}

/// Одна запись конвейера (спека §5, шаг 2): что взять из источника и куда
/// это клеить на холсте. `src` по построению целиком лежит внутри источника:
/// рамка, которая бы выглянула за фото, отвергнута ещё `desk_fit`
/// (`FrameNotCovered`, rc 8), поэтому усечение кроя осталось страховкой
/// округления, а не рабочим путём.
#[derive(Debug, Clone, PartialEq)]
pub struct PanelFit {
    pub name: String,
    /// окно в пикселях источника
    pub src: RectF64,
    /// панель в пикселях холста
    pub dst: RectPx,
    /// физические размеры панели в мм: их читает отчёт (`cli::density`)
    pub panel_mm: (f64, f64),
}

/// Шаг 2 конвейера: по одной записи на панель, в порядке `desk.panels`.
///
/// Панель занимает в столе мм-прямоугольник `(left_mm - desk.left_mm,
/// top_mm - desk.top_mm, width_mm, height_mm)`; оси стол-источник
/// изотропны (`mm_per_px` одна на весь стол), поэтому `src = win.x +
/// rel / mm_per_px`, `w = width_mm / mm_per_px` — та же аффинная карта, что
/// и у всего окна, без второй интерполяции (спека §5).
///
/// Предусловие (R32): окно обязано приходить из `desk_fit` — с конечным
/// положительным `mm_per_px`, у которого и обратный множитель конечен, и с
/// конечными `x_px`/`y_px`. Здесь оно не проверяется: при вырожденном
/// масштабе карта даёт NaN, и панель уехала бы за границы растров без
/// сообщения; проверку вручную собранного `Window` держат проперти Task 16,
/// а `desk_fit` такой экран уже отвергает как `GeometryUnavailable` (rc 4).
pub fn panel_fits(win: &Window, desk: &Desk) -> Vec<PanelFit> {
    let inv = 1.0 / win.mm_per_px;
    desk.panels
        .iter()
        .map(|p| {
            let rel_x = p.left_mm - desk.left_mm;
            let rel_y = p.top_mm - desk.top_mm;
            PanelFit {
                name: p.name.clone(),
                src: RectF64::new(
                    win.x_px + rel_x * inv,
                    win.y_px + rel_y * inv,
                    p.width_mm * inv,
                    p.height_mm * inv,
                ),
                dst: p.dst,
                panel_mm: (p.width_mm, p.height_mm),
            }
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::desk::{desk_geometry, Desk, DeskPanel};
    use crate::layout::{Layout, Monitor};
    use rstest::rstest;
    use std::collections::BTreeMap;

    /// Двухпанельный стол автора в замере 15.11.2026 (893x340 мм, холст
    /// 2944x1280). Закреплённая модель, а не текущая раскладка: живые числа
    /// берутся из `probe`, а этот помощник остаётся, потому что на нём
    /// посчитаны ожидаемые окна ниже.
    fn authors_desk() -> Desk {
        desk_geometry(&Layout {
            width: 2944,
            height: 1280,
            monitors: vec![
                Monitor { name: "HDMI-0".into(), x: 0, y: 0, w: 1024, h: 1280, mm_w: 270.0, mm_h: 340.0, bezel_mm: 20.0, top_mm: None },
                Monitor { name: "DP-2".into(), x: 1024, y: 200, w: 1920, h: 1080, mm_w: 598.0, mm_h: 336.0, bezel_mm: 5.0, top_mm: None },
            ],
            bezels: BTreeMap::new(),
        })
        .expect("desk")
    }

    #[test]
    fn cover_window_for_portrait_photo_spans_full_source_width() {
        // 4592 x 6888, стол 893 x 340 мм
        let w = desk_fit((4592, 6888), &authors_desk(), Anchor::Center, (0.0, 0.0), 2.0, None).expect("fit");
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
        let pano = desk_fit((8930, 3400), &d, Anchor::TopLeft, (0.0, 0.0), 2.0, None).expect("fit");
        assert_eq!((pano.x_px, pano.y_px), (0.0, 0.0));
        assert!((pano.mm_per_px - 0.1).abs() < 1e-12, "{}", pano.mm_per_px);

        let tall = desk_fit((2000, 8000), &d, Anchor::TopLeft, (0.0, 0.0), 2.0, None).expect("fit");
        assert_eq!((tall.x_px, tall.y_px), (0.0, 0.0));
        let bot = desk_fit((2000, 8000), &d, Anchor::BottomRight, (0.0, 0.0), 2.0, None).expect("fit");
        assert_eq!((bot.x_px, (bot.y_px - (8000.0 - bot.h_px)).abs() < 1e-9), (0.0, true));
        let mid = desk_fit((2000, 8000), &d, Anchor::Center, (0.0, 0.0), 2.0, None).expect("fit");
        assert!((mid.x_px - (2000.0 - mid.w_px) / 2.0).abs() < 1e-9);
        assert!((mid.y_px - (8000.0 - mid.h_px) / 2.0).abs() < 1e-9);
    }

    /// Сдвиг, при котором окно вылезает за фото, — отказ rc 8, а не выдуманное
    /// содержимое: до R156 здесь строилась полоса достройки.
    #[test]
    fn a_shift_that_leaves_the_desk_outside_the_photo_is_refused() {
        let d = authors_desk();
        // 150 мм / 0.1 мм/px = 1500 px: правый край окна торчит за источник
        // ровно на столько же, сколько сам сдвиг
        let e = desk_fit((8930, 3400), &d, Anchor::TopLeft, (150.0, 0.0), 4.0, None)
            .expect_err("окно за правым краем фото");
        assert_eq!(e.rc(), 8, "{e}");
        assert!(e.to_string().contains("150.0 mm"), "провал = сдвиг: {e}");

        let e = desk_fit((8930, 3400), &d, Anchor::TopLeft, (-150.0, 0.0), 4.0, None)
            .expect_err("окно за левым краем фото");
        assert_eq!(e.rc(), 8, "{e}");
        assert!(e.to_string().contains("150.0 mm"), "провал = сдвиг: {e}");
    }

    /// Якорь и сдвиг складываются, а не перекрывают друг друга. Кадр взят
    /// заведомо шире cover-окна (17860x3400 px при 0.1 мм/px даёт окно 8930 px
    /// и 8930 px запаса по горизонтали): кадр ровно в стол сдвигать некуда, и
    /// такой вход теперь отказывает, а не проверяет сложение.
    #[test]
    fn shift_and_anchor_compose_additively() {
        let d = authors_desk();
        let a = desk_fit((17860, 3400), &d, Anchor::Center, (0.0, 0.0), 4.0, None).expect("a");
        let b = desk_fit((17860, 3400), &d, Anchor::Center, (50.0, 0.0), 4.0, None).expect("b");
        assert!((b.x_px - a.x_px - 500.0).abs() < 1e-9, "a={} b={}", a.x_px, b.x_px);
    }

    #[test]
    fn explicit_mm_per_px_replaces_the_cover_scale() {
        let d = authors_desk();
        // Кадр 4096x1802: cover-масштаб 893/4096 = 0.218 мм/px берёт из кадра
        // всё. Явный 0.25 мм/px крупнее, то есть окно 3572x1360 px вырезано из
        // кадра, и стол он накрывает целиком — отказывать здесь права нет.
        let m = 0.25;
        let w = desk_fit((4096, 1802), &d, Anchor::TopLeft, (0.0, 0.0), 4.0, Some(m)).expect("fit");
        assert!((w.mm_per_px - m).abs() < 1e-12, "{}", w.mm_per_px);
        assert!((w.w_px - 3572.0).abs() < 1e-6, "w_px={}", w.w_px);
        assert!((w.h_px - 1360.0).abs() < 1e-6, "h_px={}", w.h_px);
        // Без флага — прежнее cover-окно, целиком внутри кадра.
        let cover = desk_fit((4096, 1802), &d, Anchor::TopLeft, (0.0, 0.0), 4.0, None).expect("fit");
        assert!((cover.mm_per_px - 893.0 / 4096.0).abs() < 1e-12, "{}", cover.mm_per_px);
        assert!((cover.w_px - 4096.0).abs() < 1e-6, "{}", cover.w_px);
    }

    #[rstest]
    #[case(0.0)]
    #[case(-1.0)]
    #[case(f64::NAN)]
    #[case(f64::INFINITY)]
    fn explicit_mm_per_px_must_be_finite_and_positive(#[case] m: f64) {
        let e = desk_fit((4096, 1802), &authors_desk(), Anchor::TopLeft, (0.0, 0.0), 4.0, Some(m))
            .expect_err("битый масштаб обязан отказать");
        assert!(matches!(e, Error::ConfigInvalid { .. }), "{e:?}");
    }

    #[rstest]
    // need = честный апскейл окна до пикселей панели (спека §8, строка 248):
    // need = mm_per_px * максимальная плотность панели стола.
    // На столе автора худшая панель — HDMI-0 (3.79259 px/мм). Граница
    // строгого `>` пинится с обеих сторон: 1693x1000 (need 2.000464)
    // отказывает, 1694x1000 (need 1.999283) проходит.
    #[case(8930, 3400, 2.0, true)]
    #[case(2000, 1000, 2.0, true)]
    #[case(100, 40, 2.0, false)]
    #[case(1693, 1000, 2.0, false)]
    #[case(1694, 1000, 2.0, true)]
    fn upscale_gate_reports_needed_factor(
        #[case] sw: u32,
        #[case] sh: u32,
        #[case] allow: f64,
        #[case] fits_allow: bool,
    ) {
        let d = authors_desk();
        let r = desk_fit((sw, sh), &d, Anchor::Center, (0.0, 0.0), allow, None);
        match r {
            Ok(w) => assert!(fits_allow, "need {} прошёл дверь allow {allow}", w.upscale()),
            Err(Error::SourceTooSmall { need, .. }) => assert!(!fits_allow, "need {need} не должен был отказать при allow {allow}"),
            Err(e) => panic!("unexpected {e}"),
        }
    }

    #[test]
    fn tiny_source_is_source_too_small_rc_8() {
        let e = desk_fit((100, 40), &authors_desk(), Anchor::Center, (0.0, 0.0), 2.0, None)
            .expect_err("must fail");
        assert_eq!(e.rc(), 8);
        assert!(matches!(e, Error::SourceTooSmall { need, allow, .. } if (allow - 2.0).abs() < 1e-9 && need > 2.0), "{e}");
    }

    /// Кадрирование, при котором стол целиком не влезает в фото, — отказ, а
    /// не полоса. Сообщение обязано назвать и провал в мм, и минимальный
    /// `--mm-per-px`, при котором фото ещё накрывает стол.
    #[test]
    fn framing_smaller_than_the_desk_is_a_refusal_not_a_band() {
        let e = desk_fit(
            (1786, 680),
            &authors_desk(),
            Anchor::Focus(0.0, 0.0),
            (0.0, 0.0),
            2.0,
            Some(0.48),
        )
        .expect_err("окно шире кадра");
        assert_eq!(e.rc(), 8, "{e}");
        // 893 - 1786*0.48 = 35.72 мм справа, 340 - 680*0.48 = 13.6 мм снизу.
        let text = e.to_string();
        assert!(text.contains("35.7"), "провал в мм в тексте: {text}");
        assert!(text.contains("--mm-per-px >= 0.500"), "минимум масштаба в тексте: {text}");
    }

    /// Отрицательный контроль: тот же кадр при cover-масштабе накрывает стол
    /// ровно, и отказывать права нет.
    #[test]
    fn the_cover_scale_itself_is_never_a_refusal() {
        let w = desk_fit((1786, 680), &authors_desk(), Anchor::Center, (0.0, 0.0), 2.0, Some(0.5))
            .expect("cover-окно целиком в кадре");
        assert!((w.w_px - 1786.0).abs() < 1e-9, "{}", w.w_px);
        assert!((w.h_px - 680.0).abs() < 1e-9, "{}", w.h_px);
    }

    /// Сдвиг за край фото — тот же отказ, и минимум масштаба здесь крупнее
    /// cover-числа: окно обязано уместить и сдвиг.
    #[test]
    fn a_shift_beyond_the_photo_is_a_refusal() {
        let e = desk_fit((8930, 3400), &authors_desk(), Anchor::TopLeft, (150.0, 0.0), 4.0, None)
            .expect_err("окно выехало за правый край кадра");
        assert_eq!(e.rc(), 8, "{e}");
        let text = e.to_string();
        assert!(text.contains("150.0 mm"), "провал = сам сдвиг: {text}");
        // (150 + 893) / 8930 = 0.11679 мм/px
        assert!(text.contains("--mm-per-px >= 0.1167"), "минимум масштаба в тексте: {text}");
    }

    /// Минимальный масштаб из сообщения обязан быть рабочим: подставленный
    /// обратно в `desk_fit`, он уже не отказывает.
    #[test]
    fn the_reported_minimum_scale_actually_covers_the_desk() {
        let d = authors_desk();
        for (src, anchor, shift) in [
            ((1786_u32, 680_u32), Anchor::Focus(0.0, 0.0), (0.0, 0.0)),
            ((8930, 3400), Anchor::TopLeft, (150.0, 0.0)),
            ((2000, 8000), Anchor::BottomRight, (-100.0, -200.0)),
        ] {
            let e = desk_fit(src, &d, anchor, shift, 9.0, Some(0.01))
                .expect_err("0.01 мм/px просит кадр больше самого себя");
            let text = e.to_string();
            let min: f64 = text
                .split("--mm-per-px >= ")
                .nth(1)
                .unwrap()
                .split_whitespace()
                .next()
                .unwrap()
                .parse()
                .unwrap();
            let w = desk_fit(src, &d, anchor, shift, 9.0, Some(min))
                .unwrap_or_else(|e| panic!("{min} из «{text}» не покрывает стол: {e}"));
            assert!(w.x_px >= -1e-9 && w.y_px >= -1e-9, "{:?} {:?}", w.x_px, w.y_px);
            assert!(w.x_px + w.w_px <= f64::from(src.0) + 1e-6, "{:?}", w.w_px);
            assert!(w.y_px + w.h_px <= f64::from(src.1) + 1e-6, "{:?}", w.h_px);
        }
    }

    #[test]
    fn one_pixel_source_is_error_not_panic() {
        let e = desk_fit((1, 1), &authors_desk(), Anchor::Center, (0.0, 0.0), 2.0, None).expect_err("must fail");
        assert_eq!(e.rc(), 8);
    }

    #[test]
    fn zero_sized_source_is_geometry_unavailable() {
        let e = desk_fit((0, 0), &authors_desk(), Anchor::Center, (0.0, 0.0), 2.0, None).expect_err("must fail");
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
        let e = desk_fit((8930, 3400), &bad_desk, Anchor::Center, (0.0, 0.0), 2.0, None)
            .expect_err("inf стол обязан быть ошибкой");
        assert_eq!(e.rc(), 4, "{e}");

        // неконечный фокус -> rc 3 (значения конфигурации пользователя)
        let e = desk_fit((8930, 3400), &d, Anchor::Focus(f64::NAN, 0.5), (0.0, 0.0), 2.0, None)
            .expect_err("NaN focus обязан быть ошибкой");
        assert_eq!(e.rc(), 3, "{e}");

        // конечный, но гигантский сдвиг: dx/mm_per_px уходит в inf -> rc 3,
        // NaN-координаты окна наружу не выпускаются
        let e = desk_fit((8930, 3400), &d, Anchor::TopLeft, (1e308, 0.0), 4.0, None)
            .expect_err("inf позиция окна обязана быть ошибкой");
        assert_eq!(e.rc(), 3, "{e}");
    }

    #[rstest]
    // Числа двери — физический апскейл окна до пикселей худшей
    // панели: need = mm_per_px * 3.7925926. Порог 4.0 здесь только чтобы
    // пропустить дверь и прочитать число у самого окна.
    #[case(8930, 3400, 0.3792593)]
    #[case(2944, 1280, 1.1504033)]
    #[case(4592, 6888, 0.7375400)]
    #[case(2000, 8000, 1.6933931)]
    #[case(2000, 1000, 1.6933931)]
    #[case(1694, 1000, 1.9992834)]
    fn need_is_physical_upscale_to_worst_panel(
        #[case] sw: u32,
        #[case] sh: u32,
        #[case] want: f64,
    ) {
        let w = desk_fit((sw, sh), &authors_desk(), Anchor::Center, (0.0, 0.0), 4.0, None)
            .expect("порог 4.0 пропускает эти источники");
        assert!((w.upscale() - want).abs() < 5e-4, "{} vs {want}", w.upscale());
    }

    #[rstest]
    // То же число обязано попадать в самотверждающееся сообщение:
    // Error::SourceTooSmall { need, allow, .. } на отказывающих источниках.
    #[case(1693, 1000, 2.0004640)]
    #[case(100, 40, 33.8678519)]
    #[case(1, 1, 3386.7851852)]
    fn rejected_source_reports_the_same_need_number(
        #[case] sw: u32,
        #[case] sh: u32,
        #[case] want: f64,
    ) {
        let e = desk_fit((sw, sh), &authors_desk(), Anchor::Center, (0.0, 0.0), 2.0, None)
            .expect_err("дверь обязана отказать");
        assert_eq!(e.rc(), 8);
        let Error::SourceTooSmall { need, allow, .. } = e else {
            panic!("unexpected {e}");
        };
        assert!((need - want).abs() < 5e-4, "need {need} vs {want}");
        assert!((allow - 2.0).abs() < 1e-12, "{allow}");
        assert!(need > allow, "{need} не больше {allow}");
    }

    /// Отказ обязан называть число так, чтобы по нему было видно, *почему*
    /// дверь закрылась: при `need 2.00x` и пороге `2.00x` текст утверждал
    /// «нужно ровно столько, сколько разрешено», а два источника с разным
    /// `need` давали побайтово равный отказ. Плюс называется сторона стола,
    /// которая связала масштаб.
    #[test]
    fn refusal_names_four_decimals_and_the_limiting_axis() {
        let wide = desk_fit((100, 40), &authors_desk(), Anchor::Center, (0.0, 0.0), 2.0, None)
            .expect_err("893 мм стола в 100 px по ширине");
        let tall = desk_fit((2000, 500), &authors_desk(), Anchor::Center, (0.0, 0.0), 2.0, None)
            .expect_err("340 мм стола в 500 px по высоте");
        assert_eq!(
            wide.to_string(),
            "source is too small: need 33.867852x upscale limited by width, --allow-upscale is 2.000000x"
        );
        assert_eq!(
            tall.to_string(),
            "source is too small: need 2.578963x upscale limited by height, --allow-upscale is 2.000000x"
        );
        // Явный `--mm-per-px` снимает выбор оси с источника: нужное растяжение
        // задаёт флаг, и связывает тоже он.
        let forced = desk_fit((4000, 2000), &authors_desk(), Anchor::Center, (0.0, 0.0), 2.0, Some(1.0))
            .expect_err("1.0 мм/px при 3.79 px/mm");
        assert_eq!(
            forced.to_string(),
            "source is too small: need 3.792593x upscale limited by --mm-per-px, --allow-upscale is 2.000000x"
        );
    }

    #[test]
    fn need_is_honest_at_every_anchor_and_shift() {
        // дверь стоит до якорей и сдвига: одно и то же число
        // при u,v ∈ {0, 0.5, 1} и любом --shift
        let d = authors_desk();
        let anchors = [
            Anchor::TopLeft,
            Anchor::Center,
            Anchor::BottomRight,
            Anchor::Focus(0.0, 1.0),
            Anchor::Focus(1.0, 0.0),
        ];
        for a in anchors {
            for shift in [(0.0, 0.0), (150.0, -150.0), (0.0, 400.0)] {
                let e = desk_fit((100, 40), &d, a, shift, 2.0, None).expect_err("малый источник");
                let Error::SourceTooSmall { need, .. } = e else {
                    panic!("unexpected {e} at {a:?} {shift:?}");
                };
                assert!((need - 33.8678519).abs() < 5e-4, "{a:?} {shift:?} need {need}");
            }
            let w = desk_fit((4592, 6888), &d, a, (0.0, 0.0), 2.0, None).expect("fit");
            assert!((w.upscale() - 0.7375400).abs() < 5e-4, "{a:?} {}", w.upscale());
        }
    }

    /// Панель стола автора собирается вручную: порядок и
    /// плотность панелей здесь — параметр теста, а не следствие
    /// desk_geometry.
    fn panel(name: &str, mm: (f64, f64), dst: (u32, u32)) -> DeskPanel {
        DeskPanel {
            name: name.to_string(),
            left_mm: 0.0,
            top_mm: 0.0,
            width_mm: mm.0,
            height_mm: mm.1,
            dst: RectPx { x: 0, y: 0, w: dst.0, h: dst.1 },
        }
    }

    fn desk_of(panels: Vec<DeskPanel>, mm: (f64, f64)) -> Desk {
        Desk {
            panels,
            left_mm: 0.0,
            top_mm: 0.0,
            width_mm: mm.0,
            height_mm: mm.1,
        }
    }

    #[test]
    fn gate_uses_the_worst_panel_and_not_the_first_one() {
        // тот же стол автора, но панели перечислены справа налево:
        // дверь берёт худшую панель (HDMI-0, 3.79259), а не первую в
        // списке (DP-2, 3.21429) — иначе порог был бы занижен на 15 %
        let d = desk_of(
            vec![
                panel("DP-2", (598.0, 336.0), (1920, 1080)),
                panel("HDMI-0", (270.0, 340.0), (1024, 1280)),
            ],
            (893.0, 340.0),
        );
        let w = desk_fit((2944, 1280), &d, Anchor::Center, (0.0, 0.0), 4.0, None).expect("fit");
        assert!((w.upscale() - 1.1504033).abs() < 5e-4, "{}", w.upscale());
        // первая панель здесь дала бы 0.9749615
        assert!((w.upscale() - 0.9749615).abs() > 0.05, "{}", w.upscale());
    }

    #[test]
    fn gate_takes_the_worse_axis_of_a_single_panel() {
        // DP-2 анаморфен: 3.21070 x 3.21429 px/мм; худшая ось — вертикаль,
        // порог по одной только горизонтали был бы занижен
        let d = desk_of(vec![panel("DP-2", (598.0, 336.0), (1920, 1080))], (598.0, 336.0));
        let w = desk_fit((5980, 3360), &d, Anchor::Center, (0.0, 0.0), 4.0, None).expect("fit");
        assert!((w.upscale() - 0.3214286).abs() < 1e-5, "{}", w.upscale());
    }

    #[test]
    fn window_stores_the_physical_upscale_factor() {
        // Поле `upscale` — то же число, что видит дверь: его нельзя
        // пересчитать из геометрии окна (`Window` не знает плотностей
        // панелей), а якорь и --shift на него не влияют
        let d = authors_desk();
        let plain = desk_fit((2944, 1280), &d, Anchor::Center, (0.0, 0.0), 4.0, None).expect("fit");
        // Сдвиг по вертикали: по горизонтали cover-окно кадра 2944x1280 равно
        // ширине стола, то есть запаса нет и любой `--shift X` теперь отказ.
        let shifted =
            desk_fit((2944, 1280), &d, Anchor::BottomRight, (0.0, -40.0), 4.0, None)
                .expect("fit");
        assert_eq!(plain.upscale, plain.upscale());
        assert_eq!(plain.upscale, shifted.upscale);
        assert!((plain.upscale - 1.1504033).abs() < 5e-4, "{}", plain.upscale);
        // отношение осей окна к источнику здесь ровно 1.0 — не оно показывает
        // растяжение, поэтому поле и отличается от нейтрального 1.0
        assert!(plain.upscale > 1.05, "{}", plain.upscale);
    }

    #[test]
    fn gate_boundary_is_strict_equality_still_passes() {
        // Дверь — строгое `need > allow` (спека §8, строка 248), поэтому
        // равенство allow == need проходит. Порог берётся из самого окна,
        // чтобы попасть в разрядность точного совпадения
        let d = authors_desk();
        for src in [(2944u32, 1280u32), (8930, 3400), (2000, 1000), (4592, 6888)] {
            let exact = desk_fit(src, &d, Anchor::Center, (0.0, 0.0), 1e9, None)
                .expect("порог 1e9 пропускает все эти источники")
                .upscale();
            desk_fit(src, &d, Anchor::Center, (0.0, 0.0), exact, None)
                .expect("allow == need не отказывает: дверь строгая");
        }
    }

    #[test]
    fn gate_stands_before_anchor_and_shift_validation() {
        // план требует: дверь стоит до вычисления x_px, иначе rc 3 от
        // неконечного сдвига или якоря заглушал бы честный rc 8 и число need
        let d = authors_desk();
        for (anchor, shift) in [
            (Anchor::Focus(f64::NAN, 0.5), (0.0, 0.0)),
            (Anchor::Center, (f64::INFINITY, 0.0)),
            (Anchor::Focus(0.5, f64::NEG_INFINITY), (0.0, 1.0)),
        ] {
            let e = desk_fit((100, 40), &d, anchor, shift, 2.0, None).expect_err("малый источник");
            assert_eq!(e.rc(), 8, "{e}");
            let Error::SourceTooSmall { need, allow, .. } = e else { panic!("{e}") };
            assert!((need - 33.8678519).abs() < 5e-4, "need {need}");
            assert!((allow - 2.0).abs() < 1e-12, "{allow}");
        }
    }

    #[test]
    fn empty_desk_panels_is_geometry_unavailable_not_a_panic() {
        // desk_geometry пустого стола не отдаёт, но `desk_fit` принимает
        // `Desk` по ссылке и может увидеть пустые панели: пользоваться
        // `panels[0]` без проверки здесь нельзя
        let d = desk_of(vec![], (893.0, 340.0));
        let e = desk_fit((2944, 1280), &d, Anchor::Center, (0.0, 0.0), 2.0, None)
            .expect_err("пустой стол");
        assert_eq!(e.rc(), 4, "{e}");
        assert!(matches!(e, Error::GeometryUnavailable { .. }), "{e}");
    }

    #[rstest]
    // px_per_mm отдаёт None на битых мм панели и на пустой стороне
    // канваса: плотность нельзя выдумывать — только rc 4.
    #[case(0.0, 340.0, 1024, 1280)]
    #[case(270.0, 0.0, 1024, 1280)]
    #[case(270.0, 340.0, 0, 1280)]
    #[case(270.0, 340.0, 1024, 0)]
    #[case(f64::INFINITY, 340.0, 1024, 1280)]
    #[case(f64::NAN, 340.0, 1024, 1280)]
    fn panel_without_density_is_geometry_unavailable(
        #[case] mm_w: f64,
        #[case] mm_h: f64,
        #[case] dst_w: u32,
        #[case] dst_h: u32,
    ) {
        let mut p = panel("HDMI-0", (mm_w, mm_h), (dst_w, dst_h));
        p.left_mm = 20.0;
        let d = desk_of(vec![p], (893.0, 340.0));
        let e = desk_fit((2944, 1280), &d, Anchor::Center, (0.0, 0.0), 2.0, None)
            .expect_err("плотности панели нет");
        assert_eq!(e.rc(), 4, "{e}");
        assert!(matches!(e, Error::GeometryUnavailable { .. }), "{e}");
    }

    #[test]
    fn at_least_one_window_axis_equals_the_source_axis() {
        // инвариант cover-окна из спеки §5: по определению s хотя бы одна
        // ось окна равна соответствующему размеру источника
        let d = authors_desk();
        for src in [(4592u32, 6888u32), (8930, 3400), (2000, 8000), (9000, 2000)] {
            let w = desk_fit(src, &d, Anchor::Center, (0.0, 0.0), 4.0, None).expect("fit");
            let fw = f64::from(src.0);
            let fh = f64::from(src.1);
            assert!(
                (w.w_px - fw).abs() < 1e-6 || (w.h_px - fh).abs() < 1e-6,
                "{:?}: w_px={} h_px={} не равны источнику ни по одной оси",
                src, w.w_px, w.h_px
            );
        }
    }

    #[rstest]
    // R24: `need > NaN` и `need > +-inf` оба ложны, поэтому неконечный
    // порог молча снимал бы дверь rc 8 — единственную защиту от
    // апскейла в тысячи раз. Порог приходит из CLI/конфига, значит
    // это значение конфигурации: rc 3 (спека §8).
    #[case(f64::NAN)]
    #[case(f64::INFINITY)]
    #[case(f64::NEG_INFINITY)]
    fn non_finite_allow_upscale_is_config_invalid(#[case] allow: f64) {
        let e = desk_fit((2944, 1280), &authors_desk(), Anchor::Center, (0.0, 0.0), allow, None)
            .expect_err("неконечный --allow-upscale обязан быть ошибкой");
        assert_eq!(e.rc(), 3, "{allow}");
        assert!(matches!(e, Error::ConfigInvalid { .. }), "{e}");
    }

    #[rstest]
    // R24: недопустима только неконечность. Пороги ниже 1.0, ноль и
    // отрицательные значения остаются валидной настройкой: дверь
    // означает «отказать, когда нужный апскейл больше N»; N = 0.5 —
    // режим даунскейла с запасом, N <= 0 отказывает любому рендеру.
    #[case(0.5, 8930, 3400, true)]
    #[case(0.5, 4592, 6888, false)]
    #[case(0.0, 8930, 3400, false)]
    #[case(-1.0, 8930, 3400, false)]
    fn sub_unit_and_negative_allow_upscale_stay_valid_thresholds(
        #[case] allow: f64,
        #[case] sw: u32,
        #[case] sh: u32,
        #[case] passes: bool,
    ) {
        let d = authors_desk();
        match desk_fit((sw, sh), &d, Anchor::Center, (0.0, 0.0), allow, None) {
            Ok(w) => {
                assert!(passes, "need {} прошёл дверь allow {allow}", w.upscale());
                assert!(w.upscale() <= allow, "{} не должен был пройти {allow}", w.upscale());
            }
            Err(Error::SourceTooSmall { need, allow: got, .. }) => {
                assert!(!passes, "need {need} не должен был отказать при allow {allow}");
                assert_eq!(got, allow, "порог обязан попасть в сообщение");
                assert!(need > allow, "{need} не больше {allow}");
            }
            Err(e) => panic!("unexpected {e}"),
        }
    }

    #[rstest]
    // Спека §5: u — доля горизонтального запаса источника, v — доля
    // вертикального. Cover-окно оставляет запас только по одной оси,
    // поэтому пара источников пинит обе доли независимо: на портрете
    // подмена доли серединой убивает y_px, на панораме — x_px.
    #[case(4592, 6888)]
    #[case(9000, 2000)]
    fn focus_anchor_uses_its_own_fraction_per_axis(#[case] sw: u32, #[case] sh: u32) {
        let w = desk_fit((sw, sh), &authors_desk(), Anchor::Focus(0.25, 0.75), (0.0, 0.0), 2.0, None)
            .expect("fit");
        let fw = f64::from(sw);
        let fh = f64::from(sh);
        assert!(
            (w.x_px - 0.25 * (fw - w.w_px)).abs() < 1e-9,
            "x_px={} при запасе {} px",
            w.x_px,
            fw - w.w_px
        );
        assert!(
            (w.y_px - 0.75 * (fh - w.h_px)).abs() < 1e-9,
            "y_px={} при запасе {} px",
            w.y_px,
            fh - w.h_px
        );
    }

    #[test]
    fn window_rect_maps_its_fields_in_the_documented_order() {
        // rect() — вход Task 8 в геометрию окна: он обязан нести ровно
        // (x, y, w, h), а не любую перестановку четырёх чисел. Сдвиг стоит
        // по вертикали: у портрета горизонталь впритык, и вынос по ней —
        // уже отказ rc 8, а не окно
        let w = desk_fit(
            (4592, 6888),
            &authors_desk(),
            Anchor::Focus(0.25, 0.75),
            (0.0, 70.0),
            2.0,
            None,
        )
        .expect("fit");
        let r = w.rect();
        assert_eq!((r.x, r.y, r.w, r.h), (w.x_px, w.y_px, w.w_px, w.h_px));
        // все четыре числа окна попарно различны, иначе перестановка
        // полей прошла бы незамеченной
        assert!(
            w.x_px != w.y_px && w.x_px != w.w_px && w.x_px != w.h_px
                && w.y_px != w.w_px && w.y_px != w.h_px && w.w_px != w.h_px,
            "{}, {}, {}, {}",
            w.x_px,
            w.y_px,
            w.w_px,
            w.h_px
        );
    }

    #[test]
    fn a_portrait_photo_has_no_horizontal_slack_to_shift_into() {
        // Спека §5 «ключевое следствие»: у портрета отношение сторон уже
        // стола, поэтому w_px == fw и горизонтального запаса нет совсем.
        // Значит любой --shift dx уходит за правый край фото, и при якоре
        // BottomRight (u = 1) не помогает даже укрупнение масштаба: правый
        // край окна торчит на dx/s при любом конечном s.
        let e = desk_fit((4592, 6888), &authors_desk(), Anchor::BottomRight, (120.0, 0.0), 2.0, None)
            .expect_err("вынос за правый край");
        assert_eq!(e.rc(), 8, "{e}");
        let text = e.to_string();
        assert!(text.contains("120.0 mm"), "провал = сам сдвиг: {text}");
        assert!(
            text.contains("no --mm-per-px covers"),
            "по этой оси запаса нет ни при каком масштабе: {text}"
        );
    }

    #[test]
    fn allow_upscale_guard_stands_before_every_other_check() {
        // R24: guard порога стоит первым — иначе сломанный стол или
        // источник заглушал бы rc 3 неконечного порога своим rc 4, и
        // «починить» дверь можно было бы мусорным источником
        let d = authors_desk();
        for allow in [f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
            let e = desk_fit((0, 0), &d, Anchor::Center, (0.0, 0.0), allow, None)
                .expect_err("нулевой источник с неконечным порогом");
            assert_eq!(e.rc(), 3, "allow {allow}");
            assert!(matches!(e, Error::ConfigInvalid { .. }), "{e}");

            let no_panels = desk_of(vec![], (893.0, 340.0));
            let e = desk_fit((2944, 1280), &no_panels, Anchor::Center, (0.0, 0.0), allow, None)
                .expect_err("пустые панели с неконечным порогом");
            assert_eq!(e.rc(), 3, "allow {allow}");
            assert!(matches!(e, Error::ConfigInvalid { .. }), "{e}");
        }
    }

    #[test]
    fn focus_outside_the_unit_interval_is_a_further_shift() {
        // R25 (спека §7): диапазон [0,1] проверяет CLI на `--focus`,
        // библиотека принимает любую конечную пару; вне отрезка фокус ведёт
        // себя ровно как дальнейший вынос окна за фото, то есть отказ rc 8,
        // а не паника, не NaN-окно и не код 3
        let e = desk_fit((9000, 2000), &authors_desk(), Anchor::Focus(2.0, 0.0), (0.0, 0.0), 2.0, None)
            .expect_err("фокус вне отрезка уводит окно за кадр");
        assert_eq!(e.rc(), 8, "{e}");
    }

    /// План панелей при заданном кадрировании. Порога больше нет (R156):
    /// вместе с достройкой поля ушёл и вердикт руки, поэтому `panel_fits`
    /// принимает только окно и стол.
    fn fits(src: (u32, u32), mm_per_px: Option<f64>, shift_mm: (f64, f64)) -> Vec<PanelFit> {
        let d = authors_desk();
        let w = desk_fit(src, &d, Anchor::TopLeft, shift_mm, 4.0, mm_per_px).expect("window");
        panel_fits(&w, &d)
    }

    #[test]
    fn no_shift_splits_the_desk_at_the_panel_border() {
        // cover-масштаб кадра 8930x3400 ровно 0.1 мм/px: 270 мм HDMI-0 это
        // 2700 px, а DP-2 начинается на 295 мм от левого края стола
        let f = fits((8930, 3400), None, (0.0, 0.0));
        assert_eq!(f.len(), 2);
        assert_eq!((f[0].name.as_str(), f[1].name.as_str()), ("HDMI-0", "DP-2"));
        assert!(f[0].src.x.abs() < 1e-9, "{:?}", f[0].src);
        assert!((f[0].src.w - 2700.0).abs() < 1e-6, "{:?}", f[0].src);
        assert!((f[0].src.h - 3400.0).abs() < 1e-6, "{:?}", f[0].src);
        assert!((f[1].src.x - 2950.0).abs() < 1e-6, "{:?}", f[1].src);
        assert!((f[1].src.w - 5980.0).abs() < 1e-6, "{:?}", f[1].src);
        // dst — прямоугольники канваса без изменений: план не двигает экраны
        assert_eq!(f[0].dst, RectPx { x: 0, y: 0, w: 1024, h: 1280 });
        assert_eq!(f[1].dst, RectPx { x: 1024, y: 200, w: 1920, h: 1080 });
        // плотности читает отчёт (`cli::density`): анаморфность экрана
        // (3.793x3.765 и 3.211x3.214 px/мм) иначе потерялась бы молча
        assert_eq!(f[0].panel_mm, (270.0, 340.0));
        assert_eq!(f[1].panel_mm, (598.0, 336.0));
    }

    #[test]
    fn a_legal_shift_moves_the_whole_window_in_the_source() {
        // 0.15 мм/px вместо cover-0.1: окно 5953 px при кадре 8930, поэтому
        // запас 2977 px = 446 мм и сдвиг 150 мм легален
        let f = fits((8930, 3400), Some(0.15), (150.0, 0.0));
        // 150 мм / 0.15 = 1000 px — настолько сдвинут левый край HDMI-0
        assert!((f[0].src.x - 1000.0).abs() < 1e-6, "{:?}", f[0].src);
        assert!((f[0].src.w - 1800.0).abs() < 1e-3, "{:?}", f[0].src);
        // DP-2 начинается на 295 мм от края стола, то есть 1000 + 295/0.15:
        // между панелями в источнике остаётся 25 мм мёртвого зазора
        assert!((f[1].src.x - 2966.6667).abs() < 1e-3, "{:?}", f[1].src);
        assert!((f[1].src.right() - 6953.3333).abs() < 1e-3, "{:?}", f[1].src);
    }

    /// Инвариант, ради которого и сделан отказ rc 8: у принятого кадрирования
    /// каждая панель берёт содержимое целиком из фото. Как только это
    /// перестанет выполняться, `crop_src` начнёт молча усекать тайл, и шов
    /// разъедется в миллиметрах.
    #[test]
    fn every_planned_panel_lies_inside_the_photo() {
        for (src, mm, shift) in [
            ((8930u32, 3400u32), None, (0.0, 0.0)),
            ((4592, 6888), None, (0.0, 0.0)),
            ((2000, 8000), None, (0.0, 0.0)),
            ((8930, 3400), Some(0.15), (150.0, 0.0)),
            ((2000, 8000), Some(0.5), (0.0, 400.0)),
        ] {
            let f = fits(src, mm, shift);
            assert_eq!(f.len(), 2, "{src:?} {mm:?} {shift:?}");
            for p in &f {
                assert!(p.src.x >= -1e-9 && p.src.y >= -1e-9, "{src:?} {mm:?} {shift:?} {:?}", p.src);
                assert!(
                    p.src.right() <= f64::from(src.0) + 1e-6,
                    "{src:?} {mm:?} {shift:?} {:?}",
                    p.src
                );
                assert!(
                    p.src.bottom() <= f64::from(src.1) + 1e-6,
                    "{src:?} {mm:?} {shift:?} {:?}",
                    p.src
                );
            }
        }
    }

    #[test]
    fn overhang_over_half_a_window_pixel_is_refused() {
        // mm_per_px ровно 0.1, значит допуск 0.05 мм. Провал 0.08 мм это
        // 0.8 px окна: меньше пикселя, но больше половины, поэтому отказ
        let e = desk_fit((8930, 3400), &authors_desk(), Anchor::TopLeft, (-0.08, 0.0), 4.0, None)
            .expect_err("0.08 мм = 0.8 px окна за край");
        assert_eq!(e.rc(), 8, "{e}");
    }

    #[test]
    fn overhang_under_half_a_window_pixel_is_forgiven() {
        // Нижний край той же пары: -0.045 мм дают 0.45 px, что ниже допуска,
        // поэтому кадр принят. Границу ровно 0.05 мм не пиним: она лежит на
        // самом допуске и держится на округлении
        let w = desk_fit((8930, 3400), &authors_desk(), Anchor::TopLeft, (-0.045, 0.0), 4.0, None)
            .expect("0.045 мм меньше половины пикселя окна");
        assert!(w.x_px < 0.0, "окно всё равно выехало за левый край: {}", w.x_px);
    }

    #[test]
    fn a_flush_cover_window_is_not_a_refusal() {
        // R30: источник 3739x1737 при столе 893x340 мм. Правый край окна
        // сходится с границей кадра через ulp: 3739.0000000000005 при 3739,
        // то есть фантомный провал 1.086e-13 мм. Половина пикселя окна здесь
        // 0.119 мм, поэтому единицы ulp отказа не дают
        let w = desk_fit((3739, 1737), &authors_desk(), Anchor::TopLeft, (0.0, 0.0), 4.0, None)
            .expect("cover-окно впритык к краю кадра");
        assert!((w.x_px + w.w_px - 3739.0).abs() < 1e-6, "{}", w.x_px + w.w_px);
    }

    #[test]
    fn a_photo_short_in_the_other_axis_refuses_there_too() {
        // 8930x1200: по высоте окно равно всему источнику, поэтому -80 мм
        // уходят за верхний край ровно на 80 мм, хотя по горизонтали запас
        // огромный. Проверяется ось, а не «фото шире стола»
        let e = desk_fit((8930, 1200), &authors_desk(), Anchor::TopLeft, (0.0, -80.0), 4.0, None)
            .expect_err("кадра не хватает по высоте");
        assert_eq!(e.rc(), 8, "{e}");
        assert!(e.to_string().contains("80.0 mm"), "{e}");
    }

    #[test]
    fn subnormal_cover_scale_is_geometry_unavailable() {
        // R32: субнормальный mm_per_px конечен и положителен, но обратный
        // множитель уже inf, и rel_x * inv при rel_x == 0 даёт NaN —
        // panel_fits молча вернул бы None для панели без содержимого.
        // Одного маленького габарита мало: в максимум плотностей обязаны
        // попасть обе оси (1e-320 / 4000 = 5e-324, наименьший субнормал)
        let d = Desk { width_mm: 1e-320, height_mm: 1e-320, ..authors_desk() };
        let e = desk_fit((4000, 4000), &d, Anchor::TopLeft, (0.0, 0.0), 4.0, None)
            .expect_err("субнормальный масштаб наружу не выпускается");
        assert_eq!(e.rc(), 4, "{e}");
        assert!(matches!(e, Error::GeometryUnavailable { .. }), "{e}");
    }
}
