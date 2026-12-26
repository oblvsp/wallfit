//! Физическая раскладка панелей в миллиметрах.
//!
//! Порт `desk_geometry` (`engine.py:325-360`) формула в формулу: порядок
//! обхода, пороги совпадения краёв и три ветки вертикали — апстримные.
//! Отличия только мандатные (спека §4): некорректные мм — нулевые,
//! отрицательные или неконечные — пустая раскладка и стол, схлопнутый точностью
//! f64 в нулевой габарит, дают `Error::GeometryUnavailable` (rc=4) вместо
//! молчаливого пиксельного фолбэка,
//! а панель хранит `RectPx` целиком вместо четырёх полей канваса — поэтому её
//! смещение обязано влезать в `u32`, иначе оно читалось бы как заворот.

use crate::error::Error;
use crate::geom::RectPx;
use crate::layout::{Layout, Monitor};

/// Панель стола: прямоугольник видимой картинки в мм плюс куда её клеить на
/// пиксельном холсте.
#[derive(Debug, Clone, PartialEq)]
pub struct DeskPanel {
    pub name: String,
    pub left_mm: f64,
    pub top_mm: f64,
    pub width_mm: f64,
    pub height_mm: f64,
    pub dst: RectPx,
}

/// Стол целиком: его габарит в мм — это размер выходной картинки, а начало
/// отсчёта — левый верхний угол самой левой панели, не канваса.
#[derive(Debug, Clone, PartialEq)]
pub struct Desk {
    pub panels: Vec<DeskPanel>,
    pub left_mm: f64,
    pub top_mm: f64,
    pub width_mm: f64,
    pub height_mm: f64,
}

/// Размер в мм обязан быть конечным и строго положительным. Одного `mm <= 0`
/// мало: `inf <= 0.0` и `NaN <= 0.0` — оба false, поэтому бесконечность
/// проходила проверку и молча уезжала в габарит стола. В `--monitors` она
/// достижима напрямую (`serde_json` насыщает `1e999` до inf).
fn invalid_mm(mm: f64) -> bool {
    !(mm.is_finite() && mm > 0.0)
}

/// Пиксели на миллиметр по каждой оси панели отдельно: числа анаморфны
/// (портрет 1024x1280 на 270x340 мм даёт 3.793 x 3.765, а 1920x1080 на
/// 598x336 мм — 3.211 x 3.214), поэтому «один масштаб»
/// на панель — ошибка, а не упрощение.
///
/// `None` — если мм нулевые, отрицательные или неконечные, либо сторона
/// канваса пуста. Отказ держит сама функция, а не потребитель: `dst.w / inf`
/// и пустая сторона дают плотность 0.0, а `fit::worst_panel_px_per_mm`
/// проверяет `max` двух осей (`src/fit.rs:93`), так что одна нулевая ось
/// спряталась бы за второй, и дверь `--allow-upscale` её не увидела бы.
pub fn px_per_mm(p: &DeskPanel) -> Option<(f64, f64)> {
    if invalid_mm(p.width_mm) || invalid_mm(p.height_mm) || p.dst.w == 0 || p.dst.h == 0 {
        return None;
    }
    Some((
        f64::from(p.dst.w) / p.width_mm,
        f64::from(p.dst.h) / p.height_mm,
    ))
}

/// Габарит холста обязан вмещать каждую панель. `renderer::canvas` берёт
/// размер прямо из `layout.width`/`layout.height`, а не из прямоугольников
/// панелей, поэтому вылезшая панель раньше просто не дорисовывалась: прогон с
/// `width: 3000` при панелях до 4224 px писал PNG, в котором от третьего
/// монитора оставалось 56 колонок из 1280, и rc был 0.
///
/// Арифметика — через `u64` (спека §4 про `checked_*`): `u32 + u32` на
/// смещении из `--monitors` завернулся бы именно там, где отказ нужнее всего,
/// а в `u64` переполнение недостижимо, и сравнение с холстом остаётся честным.
fn canvas_too_small(
    names: &[String],
    layout: &Layout,
    need_w: u64,
    need_h: u64,
) -> Error {
    Error::GeometryUnavailable {
        reason: format!(
            "canvas {}x{} cannot hold the panels placed on it: {} reach \
             {need_w}x{need_h} px; raise `width`/`height` in --monitors to at \
             least that, or let xrandr report the screen",
            layout.width,
            layout.height,
            names.join(", ")
        ),
    }
}

/// Монитор на время расчёта: он же плюс его место в мм, которое по вертикали
/// ещё не известно — `top_mm` проставляется вторым проходом, как `raw` у
/// апстрима.
struct Acc<'a> {
    m: &'a Monitor,
    left_mm: f64,
    top_mm: f64,
}

/// Отрицательное смещение панели не выражается в `RectPx` (у него `u32`), а
/// `x as u32` на таком значении заворачивается в 4294967295 и рисует молча
/// неверный канвас. Спецификация §4 требует нормализации к нулю bounding box,
/// поэтому вердикт — та же «геометрия недоступна».
fn negative_offset(m: &Monitor) -> Error {
    Error::GeometryUnavailable {
        reason: format!(
            "monitor `{}` sits at negative canvas offset ({}, {}); layout \
             coordinates must be normalized to zero before desk geometry is \
             computed",
            m.name,
            m.x,
            m.y
        ),
    }
}

/// Разброс измеренных верхов правдоподобен, пока влезает в десять метров:
/// стол больше — это опечатка в `config.json`, а не геометрия.
const MAX_TOP_SPAN_MM: f64 = 10_000.0;

/// Измеренные верха панелей, приведённые к нулю самой верхней из них.
///
/// `Ok(None)` — верха не заданы ни у одной панели, и стол считается из строк
/// канваса, как его считал апстрим. `Ok(Some(_))` — заданы у всех, и вывод не
/// используется вовсе: он делит смещение строк канваса плотностью эталонного
/// монитора, а на столе из панелей разной высоты и разного масштаба это даёт
/// 33 мм видимого расхождения там, где линейка показывает одно.
///
/// Частичная карта отвергается, а не дополняется выводом: смесь измеренного
/// верха одной панели и выведенного у соседней не описывает ни один реальный
/// стол, и заметить это по готовому кадру нельзя.
///
/// Система отсчёта произвольная — вычитание минимума снимает любой датаум, —
/// но направление одно: вниз. Высота верха панели над столешницей даёт тот же
/// набор чисел с обратным знаком, то есть зеркальный стол, который ничем не
/// отличается от правильного, пока не приложишь линейку к готовому кадру.
fn measured_tops(mons: &[&Monitor]) -> Result<Option<Vec<f64>>, Error> {
    let given = mons.iter().filter(|m| m.top_mm.is_some()).count();
    if given == 0 {
        return Ok(None);
    }
    if given != mons.len() {
        let missing: Vec<&str> = mons
            .iter()
            .filter(|m| m.top_mm.is_none())
            .map(|m| m.name.as_str())
            .collect();
        return Err(Error::GeometryUnavailable {
            reason: format!(
                "top_mm is measured for {given} of {} monitors but not for `{}`; \
                 measured tops are all-or-nothing — pass top_mm for every monitor \
                 or for none",
                mons.len(),
                missing.join("`, `")
            ),
        });
    }
    let mut tops: Vec<f64> = Vec::with_capacity(mons.len());
    for m in mons {
        // `1e400` в JSON проходит serde и приходит уже бесконечностью, поэтому
        // проверка на `is_finite` здесь — не косметика.
        match m.top_mm {
            Some(v) if v.is_finite() => tops.push(v),
            _ => {
                return Err(Error::GeometryUnavailable {
                    reason: format!(
                        "monitor `{}` has top_mm {:?}; measured tops must be plain \
                         millimetre numbers",
                        m.name, m.top_mm
                    ),
                })
            }
        }
    }
    let span = tops
        .iter()
        .fold(f64::NEG_INFINITY, |a, &b| a.max(b))
        - tops.iter().fold(f64::INFINITY, |a, &b| a.min(b));
    if span > MAX_TOP_SPAN_MM {
        return Err(Error::GeometryUnavailable {
            reason: format!(
                "measured tops span {span} mm, which is more than {MAX_TOP_SPAN_MM} \
                 mm; check top_mm in the layout or config"
            ),
        });
    }
    let floor = tops.iter().fold(f64::INFINITY, |a, &b| a.min(b));
    Ok(Some(tops.into_iter().map(|v| v - floor).collect()))
}

/// Панели в мм: корпуса стоят вплотную, зазор между видимыми картинками —
/// сумма рамок соседей, вертикаль — из измеренных верхов (`Monitor::top_mm`),
/// а если их нет — из совпадения краёв канваса.
///
/// Порядок обхода — по канвасу `(x, y)`, как `sorted` у апстрима: у первой
/// панели корпус слева даёт отступ `left_mm = bezel`, дальше курсор идёт на
/// `mm_w + 2 * bezel`, то есть между соседями остаётся `bezel_1 + bezel_2`.
///
/// Вся арифметика краёв канваса — в `i64`: `m.y + m.h as i32` на смещении из
/// файла `--monitors` переполняется (спека §4), а результат этого сложения
/// попадает и в сравнение краёв, и в пропорциональный сдвиг третьей ветки.
pub fn desk_geometry(layout: &Layout) -> Result<Desk, Error> {
    if layout.monitors.is_empty() {
        return Err(Error::GeometryUnavailable {
            reason: "layout has no monitors; physical continuity cannot be \
                     computed"
                .to_string(),
        });
    }

    if layout.monitors.iter().any(|m| invalid_mm(m.mm_w) || invalid_mm(m.mm_h)) {
        return Err(Error::GeometryUnavailable {
            reason: "xrandr reported non-positive or non-finite mm for at least \
                     one monitor; physical continuity cannot be computed, pass \
                     --monitors with real mm sizes"
                .to_string(),
        });
    }

    let mut mons: Vec<&Monitor> = layout.monitors.iter().collect();
    mons.sort_by_key(|m| (m.x, m.y));
    // раскладка непустая — проверка выше, так что первый монитор есть всегда
    let reference = mons[0];
    let ref_px_y = f64::from(reference.h) / reference.mm_h;
    let ref_bottom = i64::from(reference.y) + i64::from(reference.h);
    let ref_top = i64::from(reference.y);

    let mut acc: Vec<Acc> = Vec::with_capacity(mons.len());
    let mut cursor = 0.0f64;
    for m in mons.iter().copied() {
        acc.push(Acc {
            m,
            left_mm: cursor + m.bezel_mm,
            top_mm: 0.0,
        });
        cursor += m.mm_w + 2.0 * m.bezel_mm;
    }

    // у первой панели верхний край принят за ноль отсчёта, остальные тянутся от
    // него — `raw[0][2]` у апстрима, читаем до цикла, пока `acc` занят `iter_mut`
    match measured_tops(&mons)? {
        Some(tops) => {
            for (p, top) in acc.iter_mut().zip(tops) {
                p.top_mm = top;
            }
        }
        None => {
            let ref_top_mm = acc[0].top_mm;
            for p in acc.iter_mut().skip(1) {
                let own_bottom = i64::from(p.m.y) + i64::from(p.m.h);
                let own_top = i64::from(p.m.y);
                if (own_bottom - ref_bottom).abs() <= 1 {
                    // нижние края канваса совпали -> совпадают нижние края панелей
                    p.top_mm = reference.mm_h - p.m.mm_h;
                } else if (own_top - ref_top).abs() <= 1 {
                    // совпали верхние края канваса -> совпадают верхние края панелей
                    p.top_mm = ref_top_mm;
                } else {
                    // ни того, ни другого: сдвиг канваса пересчитывается в мм
                    // плотностью эталонного монитора
                    p.top_mm = ref_top_mm + (own_top - ref_top) as f64 / ref_px_y;
                }
            }
        }
    }

    let mut panels: Vec<DeskPanel> = Vec::with_capacity(acc.len());
    for p in &acc {
        let x = u32::try_from(p.m.x).map_err(|_| negative_offset(p.m))?;
        let y = u32::try_from(p.m.y).map_err(|_| negative_offset(p.m))?;
        panels.push(DeskPanel {
            name: p.m.name.clone(),
            left_mm: p.left_mm,
            top_mm: p.top_mm,
            width_mm: p.m.mm_w,
            height_mm: p.m.mm_h,
            dst: RectPx {
                x,
                y,
                w: p.m.w,
                h: p.m.h,
            },
        });
    }

    // Заявленный холст обязан покрывать каждую панель: ниже этот же габарит
    // уходит в `renderer::canvas`, и панель за его краем исчезает молча.
    let mut need_w = 0u64;
    let mut need_h = 0u64;
    for p in &panels {
        need_w = need_w.max(u64::from(p.dst.x) + u64::from(p.dst.w));
        need_h = need_h.max(u64::from(p.dst.y) + u64::from(p.dst.h));
    }
    let outside: Vec<String> = panels
        .iter()
        .filter(|p| {
            u64::from(p.dst.x) + u64::from(p.dst.w) > u64::from(layout.width)
                || u64::from(p.dst.y) + u64::from(p.dst.h) > u64::from(layout.height)
        })
        .map(|p| p.name.clone())
        .collect();
    if !outside.is_empty() {
        return Err(canvas_too_small(&outside, layout, need_w, need_h));
    }

    let left = panels.iter().map(|p| p.left_mm).fold(f64::INFINITY, f64::min);
    let right = panels
        .iter()
        .map(|p| p.left_mm + p.width_mm)
        .fold(f64::NEG_INFINITY, f64::max);
    let top = panels.iter().map(|p| p.top_mm).fold(f64::INFINITY, f64::min);
    let bottom = panels
        .iter()
        .map(|p| p.top_mm + p.height_mm)
        .fold(f64::NEG_INFINITY, f64::max);
    let (width_mm, height_mm) = (right - left, bottom - top);
    // Годные мм ещё не означают годный габарит: если сторона панели тоньше
    // рамки настолько, что `left_mm + width_mm == left_mm` в f64 (10.0 +
    // 1e-300), стол схлопывается в ноль. Молча вернуть такой ноль — значит
    // показать в `probe --json` нулевую ширину стола как измеренное число,
    // поэтому отказ здесь, где ноль и появился (спека §4, свойство 1 Task 16).
    if !(width_mm.is_finite() && width_mm > 0.0 && height_mm.is_finite() && height_mm > 0.0) {
        return Err(Error::GeometryUnavailable {
            reason: format!(
                "desk extent collapsed to {width_mm} x {height_mm} mm: a panel is \
                 too thin next to the bezels to survive the addition; pass real mm \
                 sizes in --monitors or zero the bezels with --bezels"
            ),
        });
    }

    Ok(Desk {
        panels,
        left_mm: left,
        top_mm: top,
        width_mm,
        height_mm,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::layout::{Layout, Monitor};
    use std::collections::BTreeMap;

    /// `clippy::too_many_arguments` (гейт `-D warnings`) не пропускает восемь
    /// аргументов, поэтому физические миллиметры едут в фикстуру одной парой.
    fn mon(name: &str, x: i32, y: i32, w: u32, h: u32, mm: (f64, f64), bezel: f64) -> Monitor {
        let (mm_w, mm_h) = mm;
        Monitor { name: name.to_string(), x, y, w, h, mm_w, mm_h, bezel_mm: bezel, top_mm: None }
    }

    fn authors_layout() -> Layout {
        Layout {
            width: 2944,
            height: 1280,
            monitors: vec![
                mon("HDMI-0", 0, 0, 1024, 1280, (270.0, 340.0), 20.0),
                mon("DP-2", 1024, 200, 1920, 1080, (598.0, 336.0), 5.0),
            ],
            bezels: BTreeMap::new(),
        }
    }

    #[test]
    fn desk_of_authors_setup_is_893_by_340_mm_with_25_mm_gap() {
        let d = desk_geometry(&authors_layout()).expect("desk");
        assert_eq!(d.panels.len(), 2);
        assert_eq!((d.left_mm, d.top_mm), (20.0, 0.0));
        assert_eq!((d.width_mm, d.height_mm), (893.0, 340.0));
        let (a, b) = (&d.panels[0], &d.panels[1]);
        assert_eq!((a.left_mm, a.top_mm, a.width_mm, a.height_mm), (20.0, 0.0, 270.0, 340.0));
        assert_eq!((b.left_mm, b.top_mm, b.width_mm, b.height_mm), (315.0, 4.0, 598.0, 336.0));
        // зазор между видимыми картинками = правая рамка HDMI + левая рамка DP-2
        assert_eq!(b.left_mm - (a.left_mm + a.width_mm), 25.0);
        assert_eq!(a.dst, RectPx { x: 0, y: 0, w: 1024, h: 1280 });
        assert_eq!(b.dst, RectPx { x: 1024, y: 200, w: 1920, h: 1080 });
    }

    #[test]
    fn panel_px_per_mm_is_anisotropic_and_per_panel() {
        let d = desk_geometry(&authors_layout()).expect("desk");
        let (hx, hy) = px_per_mm(&d.panels[0]).expect("valid");
        let (dx, dy) = px_per_mm(&d.panels[1]).expect("valid");
        assert!((hx - 1024.0 / 270.0).abs() < 1e-9, "hx={hx}");
        assert!((hy - 1280.0 / 340.0).abs() < 1e-9, "hy={hy}");
        assert!((dx - 1920.0 / 598.0).abs() < 1e-9, "dx={dx}");
        assert!((dy - 1080.0 / 336.0).abs() < 1e-9, "dy={dy}");
        assert!((hx - dx).abs() > 0.5, "панели обязаны различаться: {hx} vs {dx}");
    }

    #[test]
    fn unsorted_monitor_list_is_laid_out_in_canvas_order() {
        // тот же стол автора, но DP-2 перечислен раньше HDMI-0: обход обязан
        // идти по канвасу (x, y) — иначе курсор стартует с корпуса DP-2, а
        // эталоном вертикали станет правый монитор
        let l = Layout {
            width: 2944,
            height: 1280,
            monitors: vec![
                mon("DP-2", 1024, 200, 1920, 1080, (598.0, 336.0), 5.0),
                mon("HDMI-0", 0, 0, 1024, 1280, (270.0, 340.0), 20.0),
            ],
            bezels: BTreeMap::new(),
        };
        let d = desk_geometry(&l).expect("desk");
        assert_eq!(d.panels[0].name, "HDMI-0");
        assert_eq!(d.panels[1].name, "DP-2");
        // числа ровно те же, что у отсортированной фикстуры: 20 -> 315 при
        // зазоре 20 + 5, правый монитор опущен на 4 мм
        assert_eq!((d.panels[0].left_mm, d.panels[1].left_mm), (20.0, 315.0));
        assert_eq!((d.panels[0].top_mm, d.panels[1].top_mm), (0.0, 4.0));
        assert_eq!((d.left_mm, d.width_mm, d.height_mm), (20.0, 893.0, 340.0));
        assert_eq!(d.panels[0].dst, RectPx { x: 0, y: 0, w: 1024, h: 1280 });
        assert_eq!(d.panels[1].dst, RectPx { x: 1024, y: 200, w: 1920, h: 1080 });
    }

    #[test]
    fn equal_x_panels_are_ordered_by_y_so_upper_one_is_the_reference() {
        // колонка из двух мониторов при одном x: tie-break по y обязан ставить
        // первым верхний (y = 0), хотя в списке он второй — он задаёт и порядок
        // курсора, и плотность эталона, от которого считается вертикаль
        let l = Layout {
            width: 1920,
            height: 2360,
            monitors: vec![
                mon("HDMI-0", 0, 1080, 1024, 1280, (270.0, 340.0), 20.0),
                mon("DP-3", 0, 0, 1920, 1080, (598.0, 336.0), 5.0),
            ],
            bezels: BTreeMap::new(),
        };
        let d = desk_geometry(&l).expect("desk");
        assert_eq!(d.panels[0].name, "DP-3");
        assert_eq!(d.panels[1].name, "HDMI-0");
        // курсор идёт за первым отсортированным: 598 + 2 * 5 = 608, затем
        // плюс левый корпус HDMI-0 -> 628
        assert_eq!((d.panels[0].left_mm, d.panels[1].left_mm), (5.0, 628.0));
        // эталон DP-3 даёт плотность 1080/336 px/мм, поэтому сдвиг канваса в
        // 1080 px — это ровно 336 мм; от эталона HDMI-0 вышло бы -286.875
        assert_eq!((d.panels[0].top_mm, d.panels[1].top_mm), (0.0, 336.0));
        assert_eq!((d.left_mm, d.width_mm, d.height_mm), (5.0, 893.0, 676.0));
    }

    #[test]
    fn bottom_aligned_branch_when_canvas_bottoms_match() {
        // HDMI-0 1280 высоты с y=0, DP-2 1080 с y=200 -> низ канваса 1280 у обоих
        let d = desk_geometry(&authors_layout()).expect("desk");
        assert_eq!(d.panels[1].top_mm, 4.0); // 340 - 336
    }

    #[test]
    fn top_aligned_branch_when_canvas_tops_match() {
        // верхние края канваса совпали (y=0 у обоих), нижние — нет (1280 против
        // 1080): иначе сработала бы первая ветка, и тест проверял бы не её
        let l = Layout {
            width: 2944,
            height: 1280,
            monitors: vec![
                mon("HDMI-0", 0, 0, 1024, 1280, (270.0, 340.0), 20.0),
                mon("DP-2", 1024, 0, 1920, 1080, (598.0, 336.0), 5.0),
            ],
            bezels: BTreeMap::new(),
        };
        let d = desk_geometry(&l).expect("desk");
        assert_eq!(d.panels[0].top_mm, d.panels[1].top_mm);
        // нижняя выравнивающая ветка дала бы здесь 340 - 336 = 4 мм
        assert_eq!(d.panels[1].top_mm, 0.0);
        assert_eq!((d.left_mm, d.width_mm, d.height_mm), (20.0, 893.0, 340.0));
    }

    #[test]
    fn third_branch_scales_canvas_offset_by_reference_density() {
        let l = Layout {
            width: 2944,
            height: 1400,
            monitors: vec![
                mon("HDMI-0", 0, 0, 1024, 1280, (270.0, 340.0), 20.0),
                mon("DP-2", 1024, 320, 1920, 1080, (598.0, 336.0), 5.0),
            ],
            bezels: BTreeMap::new(),
        };
        let d = desk_geometry(&l).expect("desk");
        // ref_px_y = 1280 / 340 = 3.7647; (320 - 0) / 3.7647 = 85.0 мм
        assert!((d.panels[1].top_mm - 85.0).abs() < 1e-6, "{}", d.panels[1].top_mm);
    }

    #[test]
    fn single_monitor_desk_has_no_gap_and_zero_origin() {
        let l = Layout {
            width: 1920,
            height: 1080,
            monitors: vec![mon("eDP-1", 0, 0, 1920, 1080, (309.5, 174.1), 6.0)],
            bezels: BTreeMap::new(),
        };
        let d = desk_geometry(&l).expect("desk");
        assert_eq!(d.panels.len(), 1);
        assert_eq!((d.left_mm, d.top_mm), (6.0, 0.0));
        assert_eq!((d.width_mm, d.height_mm), (309.5, 174.1));
    }

    #[test]
    fn missing_mm_is_geometry_unavailable_not_pixel_fallback() {
        let l = Layout {
            width: 2944,
            height: 1280,
            monitors: vec![
                mon("HDMI-0", 0, 0, 1024, 1280, (270.0, 340.0), 20.0),
                mon("DP-2", 1024, 200, 1920, 1080, (0.0, 0.0), 5.0),
            ],
            bezels: BTreeMap::new(),
        };
        let e = desk_geometry(&l).expect_err("must fail");
        assert_eq!(e.rc(), 4);
        assert!(matches!(e, Error::GeometryUnavailable { .. }), "{e}");
    }

    /// Раскладка автора, у которой у первого монитора битая пара мм.
    fn bad_mm_layout(mm: (f64, f64)) -> Layout {
        Layout {
            width: 2944,
            height: 1280,
            monitors: vec![
                mon("HDMI-0", 0, 0, 1024, 1280, mm, 20.0),
                mon("DP-2", 1024, 200, 1920, 1080, (598.0, 336.0), 5.0),
            ],
            bezels: BTreeMap::new(),
        }
    }

    #[test]
    fn infinite_or_nan_mm_is_geometry_unavailable_not_silent_infinity() {
        // путь достижим из `--monitors`: serde_json насыщает `1e999` до inf, а
        // `config.rs` конечность мм не проверяет. Прежний guard (`mm <= 0.0`)
        // такой пропуск не ловил: `inf <= 0.0` — false, поэтому бесконечность
        // уезжала прямо в `Desk.width_mm`, а при битом `mm_h` плотность
        // эталона становилась нулём и третья ветка рисовала inf в
        // `Desk.top_mm`/`height_mm` вместо rc 4
        for bad in [f64::INFINITY, f64::NAN] {
            for l in [bad_mm_layout((bad, 340.0)), bad_mm_layout((270.0, bad))] {
                let e = desk_geometry(&l).expect_err("неконечные мм обязаны быть ошибкой");
                assert_eq!(e.rc(), 4);
                assert!(matches!(e, Error::GeometryUnavailable { .. }), "{e}");
            }
        }
    }

    #[test]
    fn panel_mm_sum_plus_gaps_equals_desk_width() {
        let d = desk_geometry(&authors_layout()).expect("desk");
        let gap = d.panels[1].left_mm - (d.panels[0].left_mm + d.panels[0].width_mm);
        assert!((d.panels.iter().map(|p| p.width_mm).sum::<f64>() + gap - d.width_mm).abs() < 1e-9);
    }

    #[test]
    fn empty_layout_is_geometry_unavailable_not_a_panic() {
        // апстрим проверяет `if not mons` той же веткой, что и нулевые мм
        let l = Layout { width: 0, height: 0, monitors: vec![], bezels: BTreeMap::new() };
        let e = desk_geometry(&l).expect_err("пустить пустую раскладку нельзя");
        assert_eq!(e.rc(), 4);
        assert!(matches!(e, Error::GeometryUnavailable { .. }), "{e}");
    }

    /// Раскладка стола из трёх панелей, у которой холст меньше, чем панель.
    /// Числа — замер 16.11.2026 (стол автора плюс LG Flatron L1933S справа);
    /// живым столом они были до 19.11.2026, после чего LG снят и на DP-5
    /// стоит портрет 1024x1280. Фикстура остаётся закреплённой моделью:
    /// именно стабильность этих чисел и проверяют тесты ниже.
    fn three_panel_layout(width: u32, height: u32) -> Layout {
        Layout {
            width,
            height,
            monitors: vec![
                mon("HDMI-0", 0, 0, 1024, 1280, (270.0, 338.0), 20.0),
                mon("DP-2", 1024, 200, 1920, 1080, (598.0, 336.0), 5.0),
                mon("DP-5", 2944, 197, 1280, 1024, (376.0, 301.0), 7.0),
            ],
            bezels: BTreeMap::new(),
        }
    }

    /// Стол автора 16.11.2026 плюс LG Flatron L1933S справа: 1280x1024, рамка
    /// 7 мм. С 16.11 вертикаль здесь НЕ выводится из строк канваса:
    /// `top_mm` в фикстуре — смещения верхов видимых областей, снятые линейкой
    /// 16.11.2026 пробником `probe3lines.png` (три линии на 100 / 194.82 /
    /// 330 мм от верха стола сошлись на всех трёх панелях). Числа: низы
    /// панелей над столешницей 141.448 / 138.467 / 89.808 мм, то есть
    /// DP-2 на 4.980 мм и DP-5 на 88.639 мм ниже верха HDMI-0.
    ///
    /// Прежняя версия этого теста утверждала 353.0203125 мм высоты и
    /// 50.0203125 мм смещения LG — это был вывод из `y = 197` плотностью
    /// эталона, и он расходился с линейкой на 36.6 мм.
    #[test]
    fn three_monitor_desk_fixture_is_1281_by_389_639_mm_with_12_mm_gap() {
        let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("tests/fixtures/three-monitors-l1933s.json");
        let l = crate::config::read_monitors(&path).expect("фикстура читается");
        let d = desk_geometry(&l).expect("desk");
        assert_eq!(d.panels.len(), 3);
        let near = |a: f64, b: f64| (a - b).abs() < 1e-9;
        assert!(near(d.width_mm, 1281.0), "ширина стола {}", d.width_mm);
        assert!(near(d.height_mm, 389.639), "высота стола {}", d.height_mm);
        let (a, b, c) = (&d.panels[0], &d.panels[1], &d.panels[2]);
        assert_eq!((a.left_mm, b.left_mm, c.left_mm), (20.0, 315.0, 925.0));
        assert_eq!(a.name, "HDMI-0");
        assert_eq!(c.name, "DP-5", "коннектор третьего монитора в фикстуре, а не предполагаемый DP-0");
        // зазор DP-2..LG = правая рамка DP-2 плюс левая рамка LG: 5 + 7
        assert!(near(b.left_mm - (a.left_mm + a.width_mm), 25.0));
        assert!(near(c.left_mm - (b.left_mm + b.width_mm), 12.0));
        // вертикаль — измеренные числа, а не 197 px / 3.786982 px/mm
        assert!(near(a.top_mm, 0.0), "верх HDMI-0 {}", a.top_mm);
        assert!(near(b.top_mm, 4.98), "верх DP-2 {}", b.top_mm);
        assert!(near(c.top_mm, 88.639), "верх DP-5 {}", c.top_mm);
        assert!(near(c.top_mm - b.top_mm, 83.659), "смещение LG вниз");
        assert!(near(a.height_mm + a.top_mm, 338.0));
        assert!(near(c.top_mm + c.height_mm, 389.639), "низ LG — самое низкое место");
        assert!(near(c.width_mm, 376.0) && near(c.height_mm, 301.0));
        assert_eq!(c.dst, RectPx { x: 2944, y: 197, w: 1280, h: 1024 });
    }

    /// Два измеренных верха из трёх панелей — это не «один вывод, два замера»,
    /// а стол, у которого соседние панели отсчитаны разными способами:
    /// разница в 33 мм, из-за которой `top_mm` вообще появился. Отказ обязан
    /// назвать панель без верха, иначе правка `config.json` превращается в
    /// перебор имён.
    #[test]
    fn partial_measured_tops_refuse_and_name_the_panel_without_one() {
        let mut l = three_panel_layout(4224, 1280);
        l.monitors[0].top_mm = Some(0.0);
        l.monitors[2].top_mm = Some(88.639);
        let e = desk_geometry(&l).expect_err("два верха из трёх — отказ");
        assert_eq!(e.rc(), 4);
        assert!(matches!(e, Error::GeometryUnavailable { .. }), "{e}");
        let msg = e.to_string();
        assert!(msg.contains("`DP-2`"), "отказ называет панель без верха: {msg}");
        assert!(msg.contains("2 of 3"), "отказ называет, сколько измерено: {msg}");
        assert!(
            !msg.contains("`HDMI-0`") && !msg.contains("`DP-5`"),
            "виноват ровно один: {msg}"
        );
    }

    /// Датаум снят вычитанием минимума: смещения вниз от потолка дают тот же
    /// стол, что и смещения вниз от верха верхней панели. Без нормализации
    /// `probe --json` показал бы верх HDMI-0 на 1200 мм и высоту стола за
    /// потолок, а кроп `panel_fits` поехал бы по каждой панели.
    #[test]
    fn measured_tops_from_any_downward_datum_give_the_same_desk() {
        let mut l = three_panel_layout(4224, 1280);
        for (m, top) in l.monitors.iter_mut().zip([1200.0, 1204.98, 1288.639]) {
            m.top_mm = Some(top);
        }
        let d = desk_geometry(&l).expect("desk");
        let near = |a: f64, b: f64| (a - b).abs() < 1e-9;
        let (a, b, c) = (&d.panels[0], &d.panels[1], &d.panels[2]);
        assert!(near(a.top_mm, 0.0), "верх HDMI-0 {}", a.top_mm);
        assert!(near(b.top_mm, 4.98), "верх DP-2 {}", b.top_mm);
        assert!(near(c.top_mm, 88.639), "верх DP-5 {}", c.top_mm);
        assert!(near(d.top_mm, 0.0), "начало отсчёта стола {}", d.top_mm);
        assert!(near(d.height_mm, 389.639), "высота стола {}", d.height_mm);
    }

    /// Разброс верхов больше десяти метров — это не стол, а опечатка в
    /// `config.json` (метры вместо миллиметров). Отказ обязан назвать и разброс,
    /// и границу: без чисел правка превращается в угадывание, какая из трёх
    /// панелей записана не в тех единицах.
    #[test]
    fn measured_tops_over_ten_metres_are_refused_with_both_numbers() {
        let mut l = three_panel_layout(4224, 1280);
        for (m, top) in l.monitors.iter_mut().zip([0.0, 4.98, 12088.639]) {
            m.top_mm = Some(top);
        }
        let e = desk_geometry(&l).expect_err("разброс 12 м — отказ");
        assert_eq!(e.rc(), 4);
        let msg = e.to_string();
        assert!(msg.contains("12088.639"), "в отказе обязан быть измеренный разброс: {msg}");
        assert!(msg.contains("10000"), "в отказе обязана быть граница: {msg}");
    }

    /// Бесконечность приходит извне (`1e400` в JSON serde отдаёт уже `inf`), а
    /// `inf - inf` — это NaN: стол с нулевым габаритом либо с NaN в `probe
    /// --json`. Проверка конечности обязана стоять до нормализации.
    #[test]
    fn non_finite_measured_top_is_refused_not_normalized_to_nan() {
        let mut l = three_panel_layout(4224, 1280);
        for (m, top) in l.monitors.iter_mut().zip([0.0, 4.98, f64::INFINITY]) {
            m.top_mm = Some(top);
        }
        let e = desk_geometry(&l).expect_err("inf — отказ, а не NaN");
        assert_eq!(e.rc(), 4);
        let msg = e.to_string();
        assert!(msg.contains("DP-5"), "отказ называет панель: {msg}");
        assert!(msg.contains("inf"), "отказ называет значение: {msg}");
    }

    #[test]
    fn panel_wider_than_declared_canvas_is_geometry_unavailable_not_silent_clip() {
        let e = desk_geometry(&three_panel_layout(3000, 1280))
            .expect_err("панель за правым краем холста — отказ, а не обрез");
        assert_eq!(e.rc(), 4);
        assert!(matches!(e, Error::GeometryUnavailable { .. }), "{e}");
        let msg = e.to_string();
        assert!(msg.contains("DP-5"), "в отказе обязан быть виноватый: {msg}");
        assert!(
            !msg.contains("HDMI-0") && !msg.contains("DP-2"),
            "отказ обязан называть только вылезшую панель: {msg}"
        );
        // Человек, правящий файл, обязан увидеть, до чего именно надо
        // расставить `width`: 2944 + 1280, а не «что-то не так».
        assert!(msg.contains("4224"), "в отказе обязан быть минимальный холст: {msg}");
    }

    #[test]
    fn panel_lower_than_declared_canvas_is_geometry_unavailable_not_silent_clip() {
        // Классическая ошибка ручной раскладки: панель передвинули, а `height`
        // забыли поднять. y 260 + 1024 = 1284 при заявленных 1280 — HDMI-0 и
        // DP-2 в холст влезают, поэтому виноват обязан быть ровно один.
        let mut l = three_panel_layout(4224, 1280);
        l.monitors[2].y = 260;
        let e = desk_geometry(&l).expect_err("панель за нижним краем холста — отказ, а не обрез");
        assert_eq!(e.rc(), 4);
        let msg = e.to_string();
        assert!(msg.contains("DP-5"), "в отказе обязан быть виноватый: {msg}");
        assert!(msg.contains("1284"), "в отказе обязан быть минимальный холст: {msg}");
    }

    #[test]
    fn canvas_exactly_covering_the_panels_is_accepted() {
        // Позитивный контроль к обоим отказам выше: дверь не должна
        // срабатывать на впритык, иначе живой `xrandr` (холст == экран ==
        // объединение панелей) стал бы rc 4.
        let d = desk_geometry(&three_panel_layout(4224, 1280)).expect("впритык влезает");
        assert_eq!(d.panels.len(), 3);
    }

    #[test]
    fn canvas_reach_beyond_u32_is_a_refusal_not_an_overflow() {
        // Дверь складывает `x + w` в u64. Оба числа читаются из `--monitors`
        // как есть: `x` — i32, `w` — u32, и их сумма перелезает через u32 при
        // x = 2_147_483_647 и w = 2_147_483_649. В u32-арифметике это паника
        // «attempt to add with overflow» в отладочном профиле и молча
        // НЕВЕРНОЕ число в релизном сообщении, а продукт на пользовательском
        // вводе не паникует (спека §4 про `checked_*`). Числа синтетические:
        // панель в 2,1 млрд px физически не существует, но ровно так же
        // синтетичен и отрицательный `x` выше — правка файла руками.
        let mut l = three_panel_layout(4224, 1280);
        l.monitors[2].x = 2_147_483_647;
        l.monitors[2].w = 2_147_483_649;
        let e = desk_geometry(&l).expect_err("сумма за u32 обязана быть отказом");
        assert_eq!(e.rc(), 4);
        assert!(matches!(e, Error::GeometryUnavailable { .. }), "{e}");
        let msg = e.to_string();
        assert!(msg.contains("DP-5"), "виноватый обязан быть назван: {msg}");
        assert!(
            msg.contains("4294967296"),
            "минимальный холст обязан быть честным числом, а не заворотом: {msg}"
        );
    }

    #[test]
    fn negative_canvas_offset_is_geometry_unavailable() {
        // RectPx хранит u32: `x as u32` на отрицательном смещении заворачивается
        // в 4294967295, и канвас считается молча неверно -> явная ошибка (спека §4)
        let l = Layout {
            width: 2944,
            height: 1280,
            monitors: vec![
                mon("HDMI-0", -1, 0, 1024, 1280, (270.0, 340.0), 20.0),
                mon("DP-2", 1024, 200, 1920, 1080, (598.0, 336.0), 5.0),
            ],
            bezels: BTreeMap::new(),
        };
        let e = desk_geometry(&l).expect_err("отрицательный канвас не влезает в u32");
        assert_eq!(e.rc(), 4);
        assert!(matches!(e, Error::GeometryUnavailable { .. }), "{e}");
    }

    #[test]
    fn px_per_mm_refuses_non_finite_panel_mm() {
        let base = DeskPanel {
            name: "HDMI-0".to_string(),
            left_mm: 0.0,
            top_mm: 0.0,
            width_mm: 270.0,
            height_mm: 340.0,
            dst: RectPx { x: 0, y: 0, w: 1024, h: 1280 },
        };
        // `dst.w / inf` = 0.0, и прежняя проверка возвращала Some((0.0, ..)):
        // одна нулевая ось прячется за второй в `max` у
        // `worst_panel_px_per_mm`, поэтому отказывать надо здесь, а не в
        // потребителе
        for bad in [f64::INFINITY, f64::NAN] {
            assert_eq!(px_per_mm(&DeskPanel { width_mm: bad, ..base.clone() }), None);
            assert_eq!(px_per_mm(&DeskPanel { height_mm: bad, ..base.clone() }), None);
        }
    }

    #[test]
    fn px_per_mm_refuses_degenerate_panels() {
        let p = DeskPanel {
            name: "HDMI-0".to_string(),
            left_mm: 0.0,
            top_mm: 0.0,
            width_mm: 270.0,
            height_mm: 0.0,
            dst: RectPx { x: 0, y: 0, w: 1024, h: 1280 },
        };
        assert_eq!(px_per_mm(&p), None);
        let q = DeskPanel { dst: RectPx { x: 0, y: 0, w: 0, h: 1280 }, ..p };
        assert_eq!(px_per_mm(&q), None);
    }

    /// Минимизированный вход свойства 1 (Task 16): мм конечны и положительны,
    /// но настолько малы на фоне рамки, что `left_mm + width_mm` в f64 равна
    /// `left_mm` (10.0 + 1e-300 == 10.0). Стол схлопывался в нулевую ширину,
    /// `probe --json` печатал бы её как измеренное число, а rc 4 приходил лишь
    /// позже — из `desk_fit`. Спецификация §4 требует отказа там, где ноль
    /// появляется.
    #[test]
    fn desk_collapsed_by_bezel_precision_is_geometry_unavailable() {
        let l = Layout {
            width: 3001,
            height: 3001,
            monitors: vec![mon("M0", 3000, 3000, 1, 1, (1e-300, 220.0), 10.0)],
            bezels: BTreeMap::new(),
        };
        let e = desk_geometry(&l).expect_err("нулевой габарит стола — отказ, а не число");
        assert_eq!(e.rc(), 4);
        assert!(matches!(e, Error::GeometryUnavailable { .. }), "{e}");
    }
}
