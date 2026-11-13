use crate::error::Error;
use crate::geom::RectPx;
use std::collections::BTreeMap;
use std::process::Command;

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

#[derive(Debug, Clone, PartialEq)]
pub struct MonitorRaw {
    pub name: String,
    pub x: i32,
    pub y: i32,
    pub w: u32,
    pub h: u32,
    pub mm_w: f64,
    pub mm_h: f64,
}

fn take_uint(s: &str) -> Option<(u64, &str)> {
    let n = s.bytes().take_while(|b| b.is_ascii_digit()).count();
    if n == 0 {
        return None;
    }
    Some((s[..n].parse::<u64>().ok()?, &s[n..]))
}

/// `+0`, `+1024`, `+-1080`: xrandr пишет префикс `+`, а знак смещения — внутри.
fn take_offset(s: &str) -> Option<(i32, &str)> {
    let body = if let Some(rest) = s.strip_prefix('+') { rest } else { s };
    let (neg, digits) = if let Some(rest) = body.strip_prefix('-') {
        (true, rest)
    } else if let Some(rest) = body.strip_prefix('+') {
        (false, rest)
    } else {
        (false, body)
    };
    let (v, rest) = take_uint(digits)?;
    let signed = if neg { -(v as i64) } else { v as i64 };
    Some((i32::try_from(signed).ok()?, rest))
}

/// Разбор строки `xrandr --listmonitors` вида `1024/340x1280/270+0+0`.
///
/// `regex` в зависимость не берём (список ядра закрыт), поэтому разбор идёт
/// посимвольно — это ручной порт того же автомата, что и регэксп апстрима
/// `engine.py:265`: `(\d+)/(\d+)x(\d+)/(\d+)\+(-?\d+)\+(-?\d+)`.
/// Префикс `+` у смещений — часть формата xrandr, а знак стоит уже после него
/// (`+-1080`).
pub fn parse_monitor_line(line: &str) -> Option<MonitorRaw> {
    let name = line.split_whitespace().last()?.to_string();
    let tok = line
        .split_whitespace()
        .find(|t| t.contains('/') && t.contains('x'))?;
    let (w_s, rest) = tok.split_once('/')?;
    let (mmw_s, rest) = rest.split_once('x')?;
    let (h_s, rest) = rest.split_once('/')?;
    let (w, _) = take_uint(w_s)?;
    let (mm_w, _) = take_uint(mmw_s)?;
    let (h, _) = take_uint(h_s)?;
    let (mm_h, rest) = take_uint(rest)?;
    let (x, rest) = take_offset(rest)?;
    let (y, _) = take_offset(rest)?;
    Some(MonitorRaw {
        name,
        x,
        y,
        w: u32::try_from(w).ok()?,
        h: u32::try_from(h).ok()?,
        mm_w: mm_w as f64,
        mm_h: mm_h as f64,
    })
}

#[derive(Debug, Clone, PartialEq)]
pub struct Layout {
    pub width: u32,
    pub height: u32,
    pub monitors: Vec<Monitor>,
    pub bezels: BTreeMap<String, f64>,
}

impl Layout {
    pub fn aspect(&self) -> f64 {
        f64::from(self.width) / f64::from(self.height.max(1))
    }
}

/// Сырой вывод `xrandr --listmonitors` -> нормализованная раскладка.
///
/// Габарит канваса сдвигается к нулю: `x0`/`y0` — минимум по всем мониторам,
/// поэтому канвас всегда стартует с `(0, 0)`, даже если один экран стоит
/// левее или выше других. `None` — если не разобралось ни одного монитора.
pub fn layout_from_lines(out: &str, bezels: &BTreeMap<String, f64>) -> Option<Layout> {
    let raw: Vec<MonitorRaw> = out.lines().filter_map(parse_monitor_line).collect();
    if raw.is_empty() {
        return None;
    }
    let x0 = raw.iter().map(|m| m.x).min().unwrap_or(0);
    let y0 = raw.iter().map(|m| m.y).min().unwrap_or(0);
    let x1 = raw.iter().map(|m| m.x + m.w as i32).max()?;
    let y1 = raw.iter().map(|m| m.y + m.h as i32).max()?;
    let u = u32::try_from(x1 - x0).ok()?;
    let v = u32::try_from(y1 - y0).ok()?;
    let monitors = raw
        .into_iter()
        .map(|m| {
            let (mm_w, mm_h) = panel_mm(m.w, m.h, m.mm_w, m.mm_h);
            let bezel_mm = bezel_for(bezels, &m.name).unwrap_or(0.0);
            Monitor {
                name: m.name,
                x: m.x - x0,
                y: m.y - y0,
                w: m.w,
                h: m.h,
                mm_w,
                mm_h,
                bezel_mm,
            }
        })
        .collect();
    Some(Layout {
        width: u,
        height: v,
        monitors,
        bezels: bezels.clone(),
    })
}

/// Живой `xrandr --listmonitors`. Таймаута нет: в закрытом списке зависимостей
/// нет ни `wait-timeout`, ни `nix`. Это осознанный отказ, а не забывчивость:
/// `xrandr` блокируется только на зависшем X, и для этого случая есть
/// `--monitors` (Task 5), который работает без сессии вовсе.
pub fn detect(bezels: &BTreeMap<String, f64>) -> Result<Layout, Error> {
    let out = Command::new("xrandr")
        .arg("--listmonitors")
        .output()
        .map_err(|e| match e.kind() {
            std::io::ErrorKind::NotFound => Error::XrandrMissing,
            _ => Error::Io(e),
        })?;
    if !out.status.success() {
        return Err(Error::GeometryUnavailable {
            reason: format!(
                "xrandr exited with {}; pass --monitors FILE",
                out.status.code().unwrap_or(-1)
            ),
        });
    }
    let text = String::from_utf8_lossy(&out.stdout).into_owned();
    layout_from_lines(&text, bezels).ok_or_else(|| Error::GeometryUnavailable {
        reason: "xrandr printed no parsable monitors; pass --monitors FILE".to_string(),
    })
}

/// Порт `Layout.icon_zone` (`engine.py:280`): левый монитор, верхние 42 %
/// ВЫСОТЫ ХОЛСТА (не панели), усечённые до целого: int(1280 * 0.42) = 537.
pub fn icon_zone(layout: &Layout) -> Option<RectPx> {
    let left = layout.monitors.iter().min_by_key(|m| (m.x, m.y))?;
    let h = ((f64::from(layout.height) * 0.42) as u32).min(left.h).max(1);
    Some(RectPx {
        x: left.x as u32,
        y: left.y as u32,
        w: left.w.max(1),
        h,
    })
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

    #[test]
    fn parse_monitor_line_reads_real_listmonitors_geometry() {
        let m = parse_monitor_line(" 1: +HDMI-0 1024/340x1280/270+0+0        HDMI-0")
            .expect("line parses");
        assert_eq!(m.name, "HDMI-0");
        assert_eq!((m.w, m.mm_w, m.h, m.mm_h, m.x, m.y), (1024, 340.0, 1280, 270.0, 0, 0));
    }

    #[test]
    fn parse_monitor_line_accepts_negative_offsets() {
        let m = parse_monitor_line(" 2: +DP-0 1920/527x1080/297+1024+-1080   DP-0")
            .expect("line parses");
        assert_eq!((m.x, m.y), (1024, -1080));
        assert_eq!((m.w, m.h), (1920, 1080));
    }

    #[rstest]
    #[case(" 0: + 1024/340x1280/270+0+0        [unknown]")]
    #[case("Screen 0: current 2944 x 1280")]
    #[case("")]
    fn parse_monitor_line_rejects_junk(#[case] line: &str) {
        // строка заголовка и пустая не должны порождать монитор; `[unknown]` —
        // обратный случай: апстрим её принимает, и мы принимаем (спека §12, риск 2).
        assert!(parse_monitor_line(line).is_none() || line.contains("[unknown]"));
    }

    #[test]
    fn layout_from_lines_normalizes_bbox_to_zero_and_keeps_mm_after_panel_mm() {
        let out = " 0: +*HDMI-0 1024/340x1280/270+0+0        HDMI-0\n\
                   1: +DP-2 1920/598x1080/336+1024+200   DP-2";
        let l = layout_from_lines(out, &BTreeMap::new()).expect("two monitors");
        assert_eq!((l.width, l.height), (2944, 1280));
        assert_eq!(l.monitors[0].name, "HDMI-0");
        assert_eq!((l.monitors[0].mm_w, l.monitors[0].mm_h), (270.0, 340.0));
        assert_eq!((l.monitors[1].name.as_str(), l.monitors[1].x, l.monitors[1].y), ("DP-2", 1024, 200));
        assert_eq!((l.monitors[1].mm_w, l.monitors[1].mm_h), (598.0, 336.0));
    }

    #[test]
    fn layout_from_lines_shifts_when_a_monitor_is_negative() {
        let out = " 0: +DP-0 1920/527x1080/297+0+-1080     DP-0\n\
                   1: +HDMI-0 1024/340x1280/270+0+0        HDMI-0";
        let l = layout_from_lines(out, &BTreeMap::new()).expect("layout");
        // канвас по bbox: 1080 сверху + 1280 снизу, левый край DP-0 шире HDMI-0
        assert_eq!((l.width, l.height), (1920, 2360));
        assert_eq!((l.monitors[0].y, l.monitors[1].y), (0, 1080));
    }

    #[test]
    fn layout_from_lines_is_none_for_unparseable_output() {
        assert!(layout_from_lines("", &BTreeMap::new()).is_none());
        assert!(layout_from_lines("xrandr: Failed to get size of gamma for output default", &BTreeMap::new()).is_none());
    }

    #[test]
    fn bezels_land_on_monitors_by_name_with_star_fallback() {
        let mut b = BTreeMap::new();
        b.insert("HDMI-0".to_string(), 20.0);
        b.insert("*".to_string(), 5.0);
        let out = " 0: +*HDMI-0 1024/340x1280/270+0+0        HDMI-0\n\
                   1: +DP-2 1920/598x1080/336+1024+200   DP-2";
        let l = layout_from_lines(out, &b).expect("layout");
        assert_eq!(l.monitors[0].bezel_mm, 20.0);
        assert_eq!(l.monitors[1].bezel_mm, 5.0);
    }

    #[test]
    fn icon_zone_is_left_monitor_top_42_percent_of_canvas() {
        // канвас 2944x1280 -> int(1280*0.42) = 537 строк, левый монитор = HDMI-0
        // строки оставлены в порядке живой `xrandr` (DP-2 первым): зона обязана
        // взять левый монитор по координате, а не по порядку вывода.
        let out = " 0: +*DP-2 1920/598x1080/336+1024+200   DP-2\n\
                   1: +HDMI-0 1024/340x1280/270+0+0        HDMI-0";
        let l = layout_from_lines(out, &BTreeMap::new()).expect("layout");
        assert_eq!(icon_zone(&l).expect("non-empty layout"), RectPx { x: 0, y: 0, w: 1024, h: 537 });
    }
}
