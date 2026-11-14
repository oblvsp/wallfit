//! Cover-окно источника в мм-столе (спека §5): масштаб cover, якорь и
//! сдвиг в миллиметрах. Окно НЕ зажимается в границы источника: выход
//! наружу легален и означает `FillPlan`.
//!
//! Вторая половина §5 (шаг 2) — `panel_fits`: окно разворачивается в одну
//! запись `(src, dst, fill)` на панель, а иерархия достройки из §6 выбирается
//! порогом в миллиметрах.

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
/// Не зажимается в границы источника — выход наружу легален и означает
/// `FillPlan` (спека §5, Task 8).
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
/// в источник. Без этого разрыва достройка недостижима из argv: cover-окно
/// по построению целиком внутри кадра, поэтому `missing` рождается только
/// плотностью панелей, а не выбранным кадрированием. HTML-редактор знает и
/// масштаб, и положение окна — `--mm-per-px` вместе с `--shift` переносят их
/// в CLI, и рецепт перестаёт дублировать достройку внутри оболочки.
///
/// Проверка `need` стоит до якорей и сдвига, чтобы `SourceTooSmall`
/// возвращал честное число даже при якорях 0/1. `need` здесь —
/// физический апскейл `mm_per_px * худшая плотность панели`, а не
/// отношение осей окна к источнику (оно для cover-окна равно 1.0).
///
/// `allow_upscale` обязан быть конечным (`ConfigInvalid`, rc 3); пороги
/// `<= 1.0`, включая 0 и отрицательные, остаются допустимы (R24).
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
    let mm_per_px =
        explicit_mm_per_px.unwrap_or_else(|| (desk.width_mm / fw).max(desk.height_mm / fh));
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
        upscale: need,
        x_px,
        y_px,
        w_px,
        h_px,
    })
}

/// Сторона, по которой окно вышло за источник (спека §6). `Left`/`Right` —
/// горизонталь, `Top`/`Bottom` — вертикаль.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Side {
    Left,
    Right,
    Top,
    Bottom,
}

/// Имя стороны в отчёте. Один источник слов для таблицы
/// и `--json` (Task 15): вывод не может назвать сторону иначе, чем
/// её печатает другой форматтер.
impl std::fmt::Display for Side {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(match self {
            Side::Left => "left",
            Side::Right => "right",
            Side::Top => "top",
            Side::Bottom => "bottom",
        })
    }
}

/// Стратегия достройки поля. `panel_fits` конструирует только
/// `None | Crossfade | Patches`. `Mirror | Edge | Stretch` здесь не создаёт
/// никто: спека §6 отвергла их замерами (edge и stretch — мёртвые зоны с
/// 8-10 % детализации против 1.236 у патч-синтеза), но интерфейс задал их
/// списком, поэтому варианты остаются, пока у каждого не найдётся
/// производитель (R27).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum FillKind {
    None,
    Crossfade,
    Mirror,
    Edge,
    Stretch,
    Patches,
}

/// Строка вердикта достройки для отчёта (Task 15). Совпадает с
/// именами `--fill`, поэтому `fill: "patches"` в таблице и в `--json`
/// означает тот же variant, что пришёл из флага.
impl std::fmt::Display for FillKind {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(match self {
            FillKind::None => "none",
            FillKind::Crossfade => "crossfade",
            FillKind::Mirror => "mirror",
            FillKind::Edge => "edge",
            FillKind::Stretch => "stretch",
            FillKind::Patches => "patches",
        })
    }
}

/// Что достраивать на одной панели: реальная часть окна, стороны провала и
/// вердикт иерархии §6.
#[derive(Debug, Clone, PartialEq)]
pub struct FillSpec {
    /// часть `src`, которая реально есть в источнике (px окна)
    pub present: RectF64,
    /// сторона -> насколько мм окно вышло за источник
    pub missing: Vec<(Side, f64)>,
    /// худший провал по всем сторонам, мм
    pub gap_mm: f64,
    pub kind: FillKind,
}

/// Одна запись конвейера (спека §5, шаг 2): что взять из источника и куда
/// это клеить на холсте.
#[derive(Debug, Clone, PartialEq)]
pub struct PanelFit {
    pub name: String,
    /// окно в пикселях источника (может выходить за `[0, sw] x [0, sh]`)
    pub src: RectF64,
    /// панель в пикселях холста
    pub dst: RectPx,
    /// физические размеры панели в мм: их читает отчёт (`cli::density`), а
    /// пиксели достройки считает контентный путь `render::content_rect`
    pub panel_mm: (f64, f64),
    pub fill: FillSpec,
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
/// масштабе карта даёт NaN, все сравнения ложны, и функция отдаёт
/// `None`/`Crossfade` вместо ошибки; проверку вручную собранного `Window`
/// держат Task 15 и проперти Task 16, а `desk_fit` такой экран уже
/// отвергает как `GeometryUnavailable` (rc 4).
///
/// Порог `threshold_mm` сравнивается с `gap_mm` в миллиметрах, а не в
/// пикселях: при 3.793 px/мм на HDMI-0 против 3.211 px/мм на DP-2 один и тот
/// же физический сдвиг получил бы разную стратегию на двух экранах (спека
/// §6). Знак включительный: ровно 60 мм — ещё crossfade.
///
/// Сторона имеет поле только когда провал строго больше половины пикселя
/// окна: в миллиметрах это `mm > 0.5 * win.mm_per_px`, по всем четырём
/// сторонам одинаково (R30). Без допуска панель, легшая физически впритык,
/// давала бы фантомную дыру в единицах ulp: на источнике 3739 x 1737 правый
/// край DP-2 выходит 3739.0000000000005, то есть 1.086e-13 мм при допуске
/// 0.1194 мм.
///
/// Цена допуска измеряется пикселем ОКНА, а не холста, поэтому обещание
/// «ничего рисуемого не теряется» держит ровно пока пиксель окна не мельче
/// пикселя холста (нужный апскейл не больше 1). Прощаемое поле — половина
/// пикселя окна, а на холсте это до `0.5 * allow_upscale` пикселя: на
/// дефолтном пороге двери 2.0 ещё не больше 1 пикселя холста, при потолке 4.0
/// — почти 2. При апскейле больше 1 прощённая дыра — уже видимая полоса
/// холста, и снаружи она отличается только пустым `missing` (следом
/// `content_rect` отдаёт содержимое от нулевой колонки), поэтому ветвить
/// достройку надо по `kind` и `missing`.
///
/// Пустой `present` в кроссфейд не попадает (R31): перекрывать с источником
/// нечем, поэтому вердикт `Patches` независимо от порога.
pub fn panel_fits(win: &Window, desk: &Desk, threshold_mm: f64) -> Vec<PanelFit> {
    let inv = 1.0 / win.mm_per_px;
    let tol_mm = 0.5 * win.mm_per_px;
    desk.panels
        .iter()
        .map(|p| {
            let rel_x = p.left_mm - desk.left_mm;
            let rel_y = p.top_mm - desk.top_mm;
            let src = RectF64::new(
                win.x_px + rel_x * inv,
                win.y_px + rel_y * inv,
                p.width_mm * inv,
                p.height_mm * inv,
            );
            let bounds = RectF64::new(0.0, 0.0, f64::from(win.src_w), f64::from(win.src_h));
            let present = src.intersection(&bounds);
            let mut missing: Vec<(Side, f64)> = Vec::new();
            let left_mm = -src.x * win.mm_per_px;
            if left_mm > tol_mm {
                missing.push((Side::Left, left_mm));
            }
            let right_mm = (src.right() - bounds.right()) * win.mm_per_px;
            if right_mm > tol_mm {
                missing.push((Side::Right, right_mm));
            }
            let top_mm = -src.y * win.mm_per_px;
            if top_mm > tol_mm {
                missing.push((Side::Top, top_mm));
            }
            let bottom_mm = (src.bottom() - bounds.bottom()) * win.mm_per_px;
            if bottom_mm > tol_mm {
                missing.push((Side::Bottom, bottom_mm));
            }
            let gap_mm = missing.iter().map(|(_, v)| *v).fold(0.0f64, f64::max);
            let kind = if missing.is_empty() {
                FillKind::None
            } else if present.is_empty() {
                // R31: дыра может влезать в порог, но перекрывать её с
                // источником нечем — crossfade над нулём пикселей
                FillKind::Patches
            } else if gap_mm <= threshold_mm {
                FillKind::Crossfade
            } else {
                FillKind::Patches
            };
            PanelFit {
                name: p.name.clone(),
                src,
                dst: p.dst,
                panel_mm: (p.width_mm, p.height_mm),
                fill: FillSpec { present, missing, gap_mm, kind },
            }
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::desk::{desk_geometry, Desk, DeskPanel};
    use crate::layout::{Layout, Monitor};
    use crate::render::content_rect;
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

    #[test]
    fn shift_moves_window_out_of_source_without_clamping() {
        let d = authors_desk();
        let w = desk_fit((8930, 3400), &d, Anchor::TopLeft, (150.0, 0.0), 4.0, None).expect("fit");
        // 150 мм / 0.1 мм/px = 1500 px: окно сдвинуто вправо, и его правый
        // край торчит за источник на те же 1500 px выдуманного содержимого
        assert!((w.x_px - 1500.0).abs() < 1e-9, "{}", w.x_px);
        assert!((w.x_px + w.w_px - 8930.0 - 1500.0).abs() < 1e-9, "{}", w.x_px + w.w_px);

        let left = desk_fit((8930, 3400), &d, Anchor::TopLeft, (-150.0, 0.0), 4.0, None).expect("fit");
        assert!((left.x_px + 1500.0).abs() < 1e-9, "{}", left.x_px);
    }

    #[test]
    fn shift_and_anchor_compose_additively() {
        let d = authors_desk();
        let a = desk_fit((8930, 3400), &d, Anchor::Center, (0.0, 0.0), 4.0, None).expect("a");
        let b = desk_fit((8930, 3400), &d, Anchor::Center, (50.0, 0.0), 4.0, None).expect("b");
        assert!((b.x_px - a.x_px - 500.0).abs() < 1e-9, "a={} b={}", a.x_px, b.x_px);
    }

    #[test]
    fn explicit_mm_per_px_replaces_the_cover_scale() {
        let d = authors_desk();
        // Кадр 4096x1802 при 893/4731 мм/px: стол шире кадра на 635 px, то
        // есть cover-масштаб кадра (893/4096) тут заведомо крупнее нужного.
        let m = 893.0 / 4731.0;
        let w = desk_fit((4096, 1802), &d, Anchor::TopLeft, (0.0, 0.0), 4.0, Some(m)).expect("fit");
        assert!((w.mm_per_px - m).abs() < 1e-12, "{}", w.mm_per_px);
        assert!((w.w_px - 4731.0).abs() < 1e-6, "окно шире кадра: {}", w.w_px);
        assert!((w.h_px - 340.0 / m).abs() < 1e-9, "h_px={}", w.h_px);
        assert!(w.h_px < 1802.0, "по высоте кадр стол накрывает: {}", w.h_px);
        // Без флага — прежнее cover-окно, целиком внутри кадра.
        let cover = desk_fit((4096, 1802), &d, Anchor::TopLeft, (0.0, 0.0), 4.0, None).expect("fit");
        assert!((cover.mm_per_px - 893.0 / 4096.0).abs() < 1e-12, "{}", cover.mm_per_px);
        assert!((cover.w_px - 4096.0).abs() < 1e-6, "{}", cover.w_px);
    }

    #[test]
    fn explicit_mm_per_px_reproduces_the_bands_the_editor_promises() {
        let d = authors_desk();
        let m = 893.0 / 4731.0;
        // Позицию окна редактор печатает в пикселях кадра: штамп начинается
        // на 101 px левее кадра -> `--shift` в миллиметрах стола.
        let win = desk_fit((4096, 1802), &d, Anchor::TopLeft, (-101.0 * m, 0.0), 4.0, Some(m))
            .expect("fit");
        let fits = panel_fits(&win, &d, 25.0);
        let (left, right) = (&fits[0], &fits[1]);
        assert_eq!(left.name, "HDMI-0");
        assert_eq!(
            left.fill.missing.iter().map(|(s, _)| format!("{s:?}")).collect::<Vec<_>>(),
            ["Left"],
            "левая полоса: {:?}",
            left.fill.missing
        );
        assert!(
            (left.fill.missing[0].1 - 19.064).abs() < 0.01,
            "101 px при {} мм/px = {} мм",
            win.mm_per_px,
            left.fill.missing[0].1
        );
        assert!(matches!(left.fill.kind, FillKind::Crossfade), "{:?}", left.fill.kind);
        assert!(matches!(right.fill.kind, FillKind::Patches), "{:?}", right.fill.kind);
        assert!(
            (right.fill.missing.iter().find(|(s, _)| format!("{s:?}") == "Right").unwrap().1
                - 100.796)
                .abs()
                < 0.01,
            "правая полоса: {:?}",
            right.fill.missing
        );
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
        assert!(matches!(e, Error::SourceTooSmall { need, allow } if (allow - 2.0).abs() < 1e-9 && need > 2.0), "{e}");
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
    // Error::SourceTooSmall { need, allow } на отказывающих источниках.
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
        let Error::SourceTooSmall { need, allow } = e else {
            panic!("unexpected {e}");
        };
        assert!((need - want).abs() < 5e-4, "need {need} vs {want}");
        assert!((allow - 2.0).abs() < 1e-12, "{allow}");
        assert!(need > allow, "{need} не больше {allow}");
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
        let shifted = desk_fit((2944, 1280), &d, Anchor::BottomRight, (120.0, 0.0), 4.0, None).expect("fit");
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
            let Error::SourceTooSmall { need, allow } = e else { panic!("{e}") };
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
            Err(Error::SourceTooSmall { need, allow: got }) => {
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
        // (x, y, w, h), а не любую перестановку четырёх чисел
        let w = desk_fit(
            (4592, 6888),
            &authors_desk(),
            Anchor::Focus(0.25, 0.75),
            (120.0, 70.0),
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
    fn portrait_source_turns_horizontal_shift_into_overflow() {
        // Спека §5 «ключевое следствие»: у портрета отношение сторон уже
        // стола, поэтому w_px == fw и горизонтального запаса нет — весь
        // --shift dx уходит за правый край источника, а якорь BottomRight
        // не даёт в x_px ничего
        let w = desk_fit((4592, 6888), &authors_desk(), Anchor::BottomRight, (120.0, 0.0), 2.0, None)
            .expect("fit");
        let fw = 4592.0;
        assert!((fw - w.w_px).abs() < 1e-6, "горизонтальный запас {} px", fw - w.w_px);
        assert!((w.x_px - 120.0 / w.mm_per_px).abs() < 1e-9, "x_px={}", w.x_px);
        // и ровно столько же торчит за границей источника
        assert!(
            (w.x_px + w.w_px - fw - 120.0 / w.mm_per_px).abs() < 1e-6,
            "вынос за край {}",
            w.x_px + w.w_px - fw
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
        // библиотека принимает любую конечную пару; вне отрезка фокус
        // ведёт себя ровно как дальнейший вынос окна за источник
        let w = desk_fit((9000, 2000), &authors_desk(), Anchor::Focus(2.0, 0.0), (0.0, 0.0), 2.0, None)
            .expect("любой конечный фокус легален");
        assert!((w.x_px - 2.0 * (9000.0 - w.w_px)).abs() < 1e-9, "x_px={}", w.x_px);
        assert_eq!(w.y_px, 0.0);
        assert!(w.x_px + w.w_px > 9000.0, "окно обязано торчать за правым краем");
    }

    /// Окно при заданном `--shift` и его разбивка на панели. Порог —
    /// аргумент: он обязан быть флагом, а не константой.
    fn fits(shift_mm: (f64, f64), threshold: f64, src: (u32, u32)) -> Vec<PanelFit> {
        let d = authors_desk();
        let w = desk_fit(src, &d, Anchor::TopLeft, shift_mm, 4.0, None).expect("window");
        panel_fits(&w, &d, threshold)
    }

    #[test]
    fn no_shift_gives_two_panels_with_no_fill() {
        let f = fits((0.0, 0.0), 60.0, (8930, 3400));
        assert_eq!(f.len(), 2);
        assert_eq!((f[0].name.as_str(), f[1].name.as_str()), ("HDMI-0", "DP-2"));
        assert_eq!((f[0].src.x, f[0].src.w), (0.0, 2700.0));
        assert_eq!((f[0].src.y, f[0].src.h), (0.0, 3400.0));
        // DP-2 начинается на 295 мм от левого края стола: 295 / 0.1 = 2950 px
        assert_eq!((f[1].src.x, f[1].src.w), (2950.0, 5980.0));
        for p in &f {
            assert!(matches!(p.fill.kind, FillKind::None), "{:?}", p.fill);
            assert!(p.fill.missing.is_empty());
        }
    }

    #[test]
    fn shift_right_exhausts_the_right_panel_by_exactly_the_shift_in_mm() {
        let f = fits((150.0, 0.0), 60.0, (8930, 3400));
        assert!(matches!(f[0].fill.kind, FillKind::None), "левая панель в безопасности: {:?}", f[0].fill);
        assert_eq!(f[1].src.x, 1500.0 + 2950.0);
        assert_eq!(f[1].src.right(), 4450.0 + 5980.0); // 10430 > 8930
        assert_eq!(f[1].fill.missing.as_slice(), &[(Side::Right, 150.0)]);
        assert!(matches!(f[1].fill.kind, FillKind::Patches));
        // present = то, что реально есть в источнике
        assert_eq!((f[1].fill.present.x, f[1].fill.present.right()), (4450.0, 8930.0));
        assert_eq!(f[1].fill.present.w, 8930.0 - 4450.0);
    }

    #[test]
    fn shift_left_puts_the_field_under_the_icons() {
        let f = fits((-150.0, 0.0), 60.0, (8930, 3400));
        assert_eq!(f[0].src.x, -1500.0);
        assert_eq!(f[0].fill.missing.as_slice(), &[(Side::Left, 150.0)]);
        assert!(matches!(f[0].fill.kind, FillKind::Patches));
        assert_eq!(f[0].fill.present.x, 0.0);
        assert_eq!(f[0].fill.present.w, 2700.0 - 1500.0);
    }

    #[test]
    fn small_field_takes_crossfade_not_patches() {
        // 40 мм < 60 мм
        let f = fits((-40.0, 0.0), 60.0, (8930, 3400));
        assert_eq!(f[0].fill.gap_mm, 40.0);
        assert!(matches!(f[0].fill.kind, FillKind::Crossfade), "{:?}", f[0].fill.kind);
    }

    #[test]
    fn threshold_is_a_flag_not_a_constant() {
        let a = fits((-40.0, 0.0), 30.0, (8930, 3400));
        assert!(matches!(a[0].fill.kind, FillKind::Patches));
        let b = fits((-40.0, 0.0), 150.0, (8930, 3400));
        assert!(matches!(b[0].fill.kind, FillKind::Crossfade));
    }

    #[test]
    fn exactly_the_threshold_is_still_crossfade() {
        // спека §6: «поле <= 60 мм» — знак сравнения включительный, поэтому
        // ровно 60 мм остаётся crossfade, а 61 мм уже уходит в патчи. Сам
        // знак `<=` различает и контраст 150 мм при пороге 150 в
        // unusable_threshold_falls_to_patches_not_a_silent_crossfade; этот
        // тест держит ту же границу на shipped значении порога — 60 мм по
        // спеке §7, тогда как 150 там подобрано под геометрию фикстуры
        let at = fits((-60.0, 0.0), 60.0, (8930, 3400));
        assert_eq!(at[0].fill.gap_mm, 60.0);
        assert!(matches!(at[0].fill.kind, FillKind::Crossfade), "{:?}", at[0].fill);
        let over = fits((-61.0, 0.0), 60.0, (8930, 3400));
        assert_eq!(over[0].fill.gap_mm, 61.0);
        assert!(matches!(over[0].fill.kind, FillKind::Patches), "{:?}", over[0].fill);
    }

    #[test]
    fn vertical_shift_reports_top_and_bottom() {
        let f = fits((0.0, -50.0), 60.0, (8930, 3400));
        assert_eq!(f[0].fill.missing.as_slice(), &[(Side::Top, 50.0)]);
        let g = fits((0.0, 50.0), 60.0, (8930, 3400));
        assert_eq!(g[0].fill.missing.as_slice(), &[(Side::Bottom, 50.0)]);
    }

    #[test]
    fn corner_shift_reports_two_sides_and_max_gap() {
        let f = fits((-150.0, -50.0), 60.0, (8930, 3400));
        assert_eq!(f[0].fill.missing.len(), 2);
        assert!(f[0].fill.missing.contains(&(Side::Left, 150.0)));
        assert!(f[0].fill.missing.contains(&(Side::Top, 50.0)));
        assert_eq!(f[0].fill.gap_mm, 150.0);
    }

    #[test]
    fn dst_rects_are_the_canvas_rects_untouched() {
        let f = fits((150.0, 0.0), 60.0, (8930, 3400));
        assert_eq!(f[0].dst, RectPx { x: 0, y: 0, w: 1024, h: 1280 });
        assert_eq!(f[1].dst, RectPx { x: 1024, y: 200, w: 1920, h: 1080 });
    }

    #[test]
    fn panorama_wider_than_desk_runs_out_vertically_instead() {
        // 8930 x 1200 => окно по высоте = весь источник, и дыра обязана
        // появляться по вертикали, а не по горизонтали
        let d = authors_desk();
        let w = desk_fit((8930, 1200), &d, Anchor::TopLeft, (0.0, 0.0), 4.0, None).expect("w");
        assert!((w.h_px - 1200.0).abs() < 1e-6, "h_px={}", w.h_px);
        let f = panel_fits(&w, &d, 60.0);
        assert!(f.iter().all(|p| p.fill.missing.is_empty()), "при нулевом сдвиге дыр нет");
        // по вертикали запас ровно ноль, поэтому -80 мм дают ровно 80 мм
        // провала; сравнение с допуском, а не точное: здесь как раз то
        // место, где край окна сходится с границей источника через ulp
        let g = fits((0.0, -80.0), 60.0, (8930, 1200));
        assert!((g[0].fill.gap_mm - 80.0).abs() < 1e-6, "gap_mm={}", g[0].fill.gap_mm);
    }

    #[test]
    fn field_px_comes_from_panel_mm_not_from_source_px() {
        // 60 мм поля на HDMI-0: 1024 px / 270 мм = 3.7926 px/мм -> 228 px холста.
        // Считается на контентном пути (`content_rect`), которым рисует
        // `tiles`: плотность источника сюда домножать нельзя — это перевело
        // бы мм в пиксели дважды.
        let f = fits((-60.0, 0.0), 60.0, (8930, 3400));
        assert_eq!(f[0].fill.missing.as_slice(), &[(Side::Left, 60.0)]);
        assert_eq!(
            content_rect(&f[0]).expect("content").x,
            228,
            "60 мм на HDMI-0 = 228 px поля"
        );
        // у DP-2 при том же сдвиге левой дыры нет вообще: src.x = 2350 > 0,
        // значит и содержимое начинается с нулевой колонки панели
        assert!(f[1].fill.missing.is_empty(), "{:?}", f[1].fill.missing);
        assert_eq!(
            content_rect(&f[1]).expect("content").x,
            0,
            "у DP-2 левого поля нет"
        );
        // те же 60 мм поля на DP-2 даёт другой сдвиг: rel_x 295 мм съедается
        // первым, значит нужно -355 мм. Плотность здесь 1920 px / 598 мм =
        // 3.2107 px/мм -> 193 px холста, а не 228
        let g = fits((-355.0, 0.0), 60.0, (8930, 3400));
        assert_eq!(g[1].fill.missing.as_slice(), &[(Side::Left, 60.0)]);
        assert_eq!(
            content_rect(&g[1]).expect("content").x,
            193,
            "те же 60 мм на DP-2 = 193 px, а не 228"
        );
        // обе оси panel_mm читаются отчётом (`cli::density`), поэтому
        // закреплены напрямую: анаморфность экрана (3.793x3.765 и 3.211x3.214)
        // иначе потерялась бы молча
        assert_eq!(f[0].panel_mm, (270.0, 340.0));
        assert_eq!(f[1].panel_mm, (598.0, 336.0));
    }

    #[test]
    fn panel_wholly_past_the_source_has_an_empty_present_and_overflow_gap() {
        // dx = +2000 мм: HDMI-0 целиком за правым краем (src 20000..22700 при
        // ширине источника 8930), пересечение обязано схлопнуться в нуль
        let f = fits((2000.0, 0.0), 60.0, (8930, 3400));
        assert!(f[0].fill.present.is_empty(), "{:?}", f[0].fill.present);
        assert_eq!(f[0].fill.present.w, 0.0);
        assert!(f[1].fill.present.is_empty(), "{:?}", f[1].fill.present);
        // дыра — вынос за границу источника (22700 - 8930) * 0.1 = 1377 мм, а
        // не весь сдвиг 2000 мм: левый край панели за источником не торчал
        assert_eq!(f[0].fill.missing.as_slice(), &[(Side::Right, 1377.0)]);
        assert_eq!(f[0].fill.gap_mm, 1377.0);
        assert!(matches!(f[0].fill.kind, FillKind::Patches), "{:?}", f[0].fill);
        // провал (1377 мм) шире панели, и в плане он не зажимается: вся
        // панель уходит под достройку. На контентном пути это видно как
        // отсутствие содержимого — `content_rect` обязан отдать None, а не
        // урезанный прямоугольник (обрезка по экрану — Task 11)
        assert!(content_rect(&f[0]).is_none(), "{:?}", content_rect(&f[0]));
    }

    #[test]
    fn unusable_threshold_falls_to_patches_not_a_silent_crossfade() {
        let f = fits((-150.0, 0.0), f64::NAN, (8930, 3400));
        // gap_mm <= NaN ложно, поэтому при битом пороге ветка Crossfade
        // недостижима: молчаливого crossfade не бывает, вердикт — самый
        // строгий из двух возможных
        assert_eq!(f[0].fill.gap_mm, 150.0);
        assert!(matches!(f[0].fill.kind, FillKind::Patches), "{:?}", f[0].fill);
        // тот же сдвиг при конечном пороге даёт crossfade: отвергнут именно
        // порог, а не геометрия
        let ok = fits((-150.0, 0.0), 150.0, (8930, 3400));
        assert!(matches!(ok[0].fill.kind, FillKind::Crossfade), "{:?}", ok[0].fill);
    }

    #[test]
    fn physically_flush_edge_is_not_a_field() {
        // R30: источник 3739 x 1737, стол 893 x 340 мм. Правый край DP-2 —
        // (295 * inv + 598 * inv) с двумя округлениями, то есть
        // 3739.0000000000005 при границе источника 3739: фантомная дыра
        // 1.086e-13 мм. Половина пикселя окна здесь 0.1194 мм, и панель,
        // которая легла впритык, обязана остаться без поля, а не уходить в
        // Crossfade из-за единиц ulp
        let f = fits((0.0, 0.0), 60.0, (3739, 1737));
        assert_eq!(f.len(), 2);
        for p in &f {
            assert!(p.fill.missing.is_empty(), "{}: {:?}", p.name, p.fill.missing);
            assert!(matches!(p.fill.kind, FillKind::None), "{}: {:?}", p.name, p.fill);
        }
    }

    #[test]
    fn field_over_half_a_window_pixel_survives_the_tolerance() {
        // Верхний край пары, закрепляющей множитель 0.5 в допуске (R30).
        // Фикстура даёт mm_per_px ровно 0.1, значит допуск — 0.05 мм. Провал
        // окна на -0.08 мм это -0.7999999999999999 px: дыра меньше пикселя
        // окна, но больше половины, поэтому обязана остаться в missing ровно
        // со своим размером — обратный ход (-0.08 / 0.1) * 0.1 в f64 даёт
        // бит-в-бит 0.08, и ассерт ниже точный. На холсте такое поле
        // округляется до нуля пикселей, то есть содержимое занимает панель
        // целиком, а вердикт обязан быть Crossfade
        let f = fits((-0.08, 0.0), 60.0, (8930, 3400));
        assert_eq!(f[0].fill.missing.as_slice(), &[(Side::Left, 0.08)]);
        assert_eq!(f[0].fill.gap_mm, 0.08);
        assert!(matches!(f[0].fill.kind, FillKind::Crossfade), "{:?}", f[0].fill);
        let c = content_rect(&f[0]).expect("content");
        assert_eq!((c.x, c.w), (0, f[0].dst.w), "0.08 мм поля = 0.3 px -> 0 px");
    }

    #[test]
    fn field_under_half_a_window_pixel_is_forgiven() {
        // Нижний край той же пары: -0.045 мм дают дыру 0.045 мм, что ниже
        // допуска 0.05 мм, поэтому сторона не считается имеющей поле —
        // missing пустой, вердикт None, достройки нет вовсе. Границу ровно
        // 0.05 мм не пиним: она лежит на самом допуске и держится на
        // округлении, то есть была бы нестабильным пином
        let f = fits((-0.045, 0.0), 60.0, (8930, 3400));
        assert!(f[0].fill.missing.is_empty(), "{:?}", f[0].fill.missing);
        assert!(matches!(f[0].fill.kind, FillKind::None), "{:?}", f[0].fill);
    }

    #[test]
    fn panel_without_a_single_source_pixel_is_never_a_crossfade() {
        // R31: -355 мм при пороге 400 мм. У HDMI-0 src = -3550..-850 px,
        // пересечение с источником пустое, а дыра 355 мм в порог влезает —
        // прежний код давал Crossfade над нулём пикселей источника.
        // Кроссфейдить нечем, поэтому вердикт обязан быть Patches
        // независимо от порога
        let f = fits((-355.0, 0.0), 400.0, (8930, 3400));
        assert!(f[0].fill.present.is_empty(), "{:?}", f[0].fill.present);
        assert_eq!(f[0].fill.gap_mm, 355.0);
        assert!(matches!(f[0].fill.kind, FillKind::Patches), "{:?}", f[0].fill);
        // правило попанельное: у DP-2 (src -600..5380) содержимое есть, и он
        // при том же пороге остаётся crossfade
        assert!(!f[1].fill.present.is_empty(), "{:?}", f[1].fill.present);
        assert!(matches!(f[1].fill.kind, FillKind::Crossfade), "{:?}", f[1].fill);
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
