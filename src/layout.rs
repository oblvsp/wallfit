use crate::error::Error;
use crate::geom::RectPx;
use std::collections::BTreeMap;
use std::process::Command;

/// Отклонение отношения сторон, при котором ещё считаем экран повёрнутым.
/// Порт значения из апстрима (`engine.py:panel_mm`), не выдуманное число.
const ROTATION_TOLERANCE: f64 = 0.03;

#[derive(Debug, Clone, PartialEq, serde::Serialize)]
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

/// Цифровая цепочка, обязанная заканчиваться ровно на `delim` — это `\d+`
/// апстрима, прижатый следующим символом формата. Без требования разделителя
/// `1024z/340x...` молча разобралось бы в `1024`. Разделитель сюда входит, а
/// не остаётся следующему шагу, как `+` в `\+(-?\d+)`: тот снимает `take_offset`.
fn take_uint_before(s: &str, delim: char) -> Option<(u64, &str)> {
    let (v, rest) = take_uint(s)?;
    Some((v, rest.strip_prefix(delim)?))
}

/// `+0`, `+1024`, `+-1080`: xrandr пишет префикс `+`, а знак смещения — внутри.
/// Префикс обязателен (как `\+` у апстрима), двойной `++1024` не разбирается.
/// Арифметика знаков — только `checked_*`: на `-9223372036854775808` обычное
/// `-v` паникует ещё в debug. Значение остаётся в `i64`, а в `i32` замыкается
/// уже на уровне строки: отказ по диапазону не должен сбивать левое совпадение.
fn take_offset(s: &str) -> Option<(i64, &str)> {
    let rest = s.strip_prefix('+')?;
    let (neg, digits) = match rest.strip_prefix('-') {
        Some(d) => (true, d),
        None => (false, rest),
    };
    let (v, rest) = take_uint(digits)?;
    let magnitude = i64::try_from(v).ok()?;
    Some((if neg { magnitude.checked_neg()? } else { magnitude }, rest))
}

/// Потолок геометрии `xrandr`: размеры панели — значения протокола, практически
/// не выше 32767 (спека §4). Всё, что больше, — уже не вывод `xrandr`, и в
/// `i32`-арифметике канваса такой размер врёт знаком.
const XRANDR_GEOMETRY_MAX: u64 = 32_767;

/// Шесть полей геометрии, которые автомат вынимает из строки: только
/// грамматический результат, до имени, до потолка `xrandr` и до сужения в `i32`.
#[derive(Debug, Clone, Copy, PartialEq)]
struct Geometry {
    w: u64,
    mm_w: u64,
    h: u64,
    mm_h: u64,
    x: i64,
    y: i64,
}

/// Попытка сопоставить автомат, начиная ровно с первого символа `s`.
/// Все `\d+` здесь — максимальные цепочки: откатываться внутри них некуда,
/// следующий символ обязан быть разделителем, поэтому жадность `re.search`
/// воспроизводится без бэктрекинга.
fn match_geometry(s: &str) -> Option<Geometry> {
    let (w, rest) = take_uint_before(s, '/')?;
    let (mm_w, rest) = take_uint_before(rest, 'x')?;
    let (h, rest) = take_uint_before(rest, '/')?;
    // здесь `+` не снимаем: он принадлежит `\+(-?\d+)`, а его проверяет
    // `take_offset` — без цифр после `+` кандидат отваливается сам
    let (mm_h, rest) = take_uint(rest)?;
    let (x, rest) = take_offset(rest)?;
    let (y, _) = take_offset(rest)?;
    Some(Geometry {
        w,
        mm_w,
        h,
        mm_h,
        x,
        y,
    })
}

/// То же, что `re.search` у апстрима: шаблон ищется по всей строке, а не
/// берётся из одного заранее выбранного поля. Хвост после последнего смещения
/// апстрим не смотрит, поэтому и мы его не смотрим.
fn search_geometry(line: &str) -> Option<Geometry> {
    line.char_indices()
        .filter(|(_, c)| c.is_ascii_digit())
        .find_map(|(i, _)| match_geometry(&line[i..]))
}

/// Разбор строки `xrandr --listmonitors` вида `1024/340x1280/270+0+0`.
///
/// `regex` в зависимость не берём (список ядра закрыт), поэтому разбор идёт
/// посимвольно — это ручной порт того же автомата, что и регэксп апстрима
/// `engine.py:241`: `(\d+)/(\d+)x(\d+)/(\d+)\+(-?\d+)\+(-?\d+)`. Множество
/// принятых/отвергнутых строк обязано совпадать с ним: шаблон ищем по всей
/// строке, числовое поле обязано упираться в разделитель, `+` перед каждым
/// смещением обязателен, а знак стоит уже после него (`+-1080`).
///
/// Отличия от апстрима мандатные (спека §4) и применяются уже к левому
/// совпадению, как `re.search`: `w`/`h` выше потолка `xrandr` 32767 и смещения
/// вне `i32` отвергаются целиком, а не доезжают до арифметики канваса.
pub fn parse_monitor_line(line: &str) -> Option<MonitorRaw> {
    let g = search_geometry(line)?;
    if g.w > XRANDR_GEOMETRY_MAX || g.h > XRANDR_GEOMETRY_MAX {
        return None;
    }
    // имя — последнее поле строки, как `line.split()[-1]` у апстрима: у строки,
    // кончающейся `[unknown]`, геометрия стоит до него (спека §12, риск 2)
    let name = line.split_whitespace().last()?.to_string();
    Some(MonitorRaw {
        name,
        x: i32::try_from(g.x).ok()?,
        y: i32::try_from(g.y).ok()?,
        w: u32::try_from(g.w).ok()?,
        h: u32::try_from(g.h).ok()?,
        mm_w: g.mm_w as f64,
        mm_h: g.mm_h as f64,
    })
}

#[derive(Debug, Clone, PartialEq, serde::Serialize)]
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
///
/// Вся арифметика полей, пришедших извне, идёт в `i64` и замыкается
/// `try_from`: в `i32`/`u32` bounding box попадает только то, что в них влезаёт
/// (спека §4: «арифметика геометрии — `checked_*`»). Наивное `m.x + m.w as i32`
/// на выводе, похожем на xrandr, но не настоящем, переполняется — panic в debug
/// и молча неверный канвас в release.
pub fn layout_from_lines(out: &str, bezels: &BTreeMap<String, f64>) -> Option<Layout> {
    let raw: Vec<MonitorRaw> = out.lines().filter_map(parse_monitor_line).collect();
    if raw.is_empty() {
        return None;
    }
    let x0 = i64::from(raw.iter().map(|m| m.x).min()?);
    let y0 = i64::from(raw.iter().map(|m| m.y).min()?);
    let x1 = raw.iter().map(|m| i64::from(m.x) + i64::from(m.w)).max()?;
    let y1 = raw.iter().map(|m| i64::from(m.y) + i64::from(m.h)).max()?;
    // размах bbox не обязан влезать в u32: i64 тут как раз для этого
    let u = u32::try_from(x1 - x0).ok()?;
    let v = u32::try_from(y1 - y0).ok()?;
    let monitors = raw
        .into_iter()
        .map(|m| -> Option<Monitor> {
            let (mm_w, mm_h) = panel_mm(m.w, m.h, m.mm_w, m.mm_h);
            let bezel_mm = bezel_for(bezels, &m.name).unwrap_or(0.0);
            // сдвиг к нулю тоже в i64: `m.x - x0` при x0 около i32::MIN не влезает в i32
            let x = i32::try_from(i64::from(m.x) - x0).ok()?;
            let y = i32::try_from(i64::from(m.y) - y0).ok()?;
            Some(Monitor {
                name: m.name,
                x,
                y,
                w: m.w,
                h: m.h,
                mm_w,
                mm_h,
                bezel_mm,
            })
        })
        .collect::<Option<Vec<Monitor>>>()?;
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

/// Панель, объявленная хостом зоны иконок (R140).
///
/// `None` — это `auto`: левая по канвасу панель, как исторически (§6).
/// Названная панель ищется по точному имени из вывода xrandr; отсутствие
/// возврата означает «такой панели на столе нет», и решать это обязан вызов
/// с rc 3, а не молча затемнить левый экран.
pub fn zone_host<'a>(layout: &'a Layout, name: Option<&str>) -> Option<&'a Monitor> {
    match name {
        None => layout.monitors.iter().min_by_key(|m| (m.x, m.y)),
        Some(name) => layout.monitors.iter().find(|m| m.name == name),
    }
}

/// Зона иконок на панели-хосте: порт `Layout.icon_zone` (`engine.py:280`),
/// где верхние 42 % ВЫСОТЫ ХОЛСТА (не панели), усечённые до целого:
/// int(1280 * 0.42) = 537. Холст, а не панель, потому что 42 % — доля рабочей
/// области стола, а не свойство экрана; при хосте ниже этой доли зона упирается
/// в его нижний край.
pub fn icon_zone_rect(layout: &Layout, host: Option<&str>) -> Option<RectPx> {
    let panel = zone_host(layout, host)?;
    let h = ((f64::from(layout.height) * 0.42) as u32).min(panel.h).max(1);
    Some(RectPx {
        x: u32::try_from(panel.x).ok()?,
        y: u32::try_from(panel.y).ok()?,
        w: panel.w.max(1),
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

    /// Границы автомата в обе стороны. Ожидаемое значение — дословный вердикт
    /// регэкспа апстрима (`engine.py:241`), сверенный `python3` на этих же
    /// строках: то, что принимает `re.search`, принимаем мы, и наоборот.
    #[rstest]
    // реальный формат xrandr
    #[case(" 1: +HDMI-0 1024/340x1280/270+0+0        HDMI-0", Some((1024, 1280, 0, 0)))]
    #[case(" 2: +DP-0 1920/527x1080/297+1024+-1080   DP-0", Some((1920, 1080, 1024, -1080)))]
    // `re.search` ищет по всей строке: мусор перед геометрией не мешает
    #[case(" 0: +*DP-2 foo/1920/598x1080/336+1024+200   DP-2", Some((1920, 1080, 1024, 200)))]
    // хвост после последнего смещения апстрим не смотрит
    #[case(" 0: +*DP-2 1920/598x1080/336+1024+200z   DP-2", Some((1920, 1080, 1024, 200)))]
    // мусор внутри числового поля: `(\d+)` обязан упёреться в разделитель
    #[case(" 1: +HDMI-0 1024z/340x1280/270+0+0        HDMI-0", None)]
    #[case(" 1: +HDMI-0 1024/340x1280/270z+0+0        HDMI-0", None)]
    // префикс `+` у смещения обязателен: `\+(-?\d+)`
    #[case(" 2: +DP-0 1920/527x1080/297+1024-1080   DP-0", None)]
    #[case(" 2: +DP-0 1920/527x1080/297-1024+-1080   DP-0", None)]
    // двойной `+` — не `\+(-?\d+)`
    #[case(" 0: +*DP-2 1920/598x1080/336++1024+200   DP-2", None)]
    // заголовочные и пустые строки
    #[case("Monitors: 2", None)]
    #[case("Screen 0: current 2944 x 1280", None)]
    #[case("", None)]
    fn parse_monitor_line_matches_upstream_grammar(
        #[case] line: &str,
        #[case] want: Option<(u32, u32, i32, i32)>,
    ) {
        assert_eq!(
            parse_monitor_line(line).map(|m| (m.w, m.h, m.x, m.y)),
            want,
            "расхождение с `re.search` апстрима на {line:?}"
        );
    }

    /// Кривой случай апстрима: у строки, кончающейся `[unknown]`, имя — последнее
    /// поле (`[unknown]`), а геометрия стоит до него. Спека §12, риск 2.
    #[test]
    fn parse_monitor_line_accepts_line_terminated_by_unknown() {
        let m = parse_monitor_line(" 0: + 1024/340x1280/270+0+0        [unknown]")
            .expect("апстрим принимает такую строку");
        assert_eq!((m.w, m.h, m.x, m.y), (1024, 1280, 0, 0));
        assert_eq!(m.name, "[unknown]");
    }

    #[rstest]
    #[case("Monitors: 2")]
    #[case("Screen 0: current 2944 x 1280")]
    #[case("")]
    fn parse_monitor_line_rejects_junk(#[case] line: &str) {
        // строка заголовка и пустая не должны порождать монитор
        assert!(parse_monitor_line(line).is_none());
    }

    #[test]
    fn parse_monitor_line_rejects_offsets_outside_i32() {
        // i64::MIN: `-(v as i64)` на этом значении и есть «attempt to negate with overflow»
        assert!(take_offset("+-9223372036854775808").is_none());
        assert!(take_offset("+9223372036854775808").is_none());
        // знак внутри смещения легален, i32::MIN целиком влезает
        assert_eq!(take_offset("+-1080"), Some((-1080_i64, "")));
        assert_eq!(take_offset("+-2147483648"), Some((i64::from(i32::MIN), "")));
        assert_eq!(take_offset("+2147483647"), Some((i64::from(i32::MAX), "")));
        for line in [
            " 0: +DP-0 1920/527x1080/297+0+-9223372036854775808 DP-0",
            " 0: +DP-0 1920/527x1080/297+0+-2147483649 DP-0",
            " 0: +DP-0 1920/527x1080/297+2147483648+0 DP-0",
        ] {
            assert!(parse_monitor_line(line).is_none(), "смещение вне i32: {line:?}");
        }
        // в i64 такое смещение — ещё левое совпадение автомата: на вторую
        // геометрию в строке мы не перескакиваем, как и `re.search`
        let jump = " 0: +DP-0 1920/527x1080/297+0+2147483648 1024/340x1280/270+0+0 DP-0";
        assert!(parse_monitor_line(jump).is_none());
    }

    #[test]
    fn parse_monitor_line_rejects_geometry_above_xrandr_ceiling() {
        // 3_000_000_000 влезает в u32, но `m.w as i32` на нём становится
        // отрицательным -> канвас молча считался бы иначе (спека §4: потолок 32767)
        assert!(parse_monitor_line(" 0: +DP-2 3000000000/598x1080/336+1024+200 DP-2").is_none());
        assert!(parse_monitor_line(" 0: +DP-2 1920/598x4294967295/336+1024+200 DP-2").is_none());
        assert!(parse_monitor_line(" 0: +DP-2 99999999999999999999/598x1080/336+0+0 DP-2").is_none());
        // на границе потолка разбор живёт
        assert!(parse_monitor_line(" 0: +DP-2 32767/598x32767/336+0+0 DP-2").is_some());
    }

    #[test]
    fn layout_from_lines_drops_monitors_above_xrandr_ceiling() {
        // сегодня без потолка §4: x1 = max(1024 + (3000000000 as i32), 1024) = 1024,
        // т. е. канвас 1024x1280, в который монитор шириной 3e9 вошёл кривым знаком
        let only_huge = " 0: +DP-2 3000000000/598x1080/336+1024+200   DP-2";
        assert!(layout_from_lines(only_huge, &BTreeMap::new()).is_none());

        let mixed = " 0: +DP-2 3000000000/598x1080/336+1024+200   DP-2\n\
                     1: +HDMI-0 1024/340x1280/270+0+0        HDMI-0";
        let l = layout_from_lines(mixed, &BTreeMap::new()).expect("целый монитор остаётся");
        assert_eq!(l.monitors.len(), 1);
        assert_eq!(l.monitors[0].name, "HDMI-0");
        assert_eq!((l.width, l.height), (1024, 1280));
    }

    #[test]
    fn layout_from_lines_is_none_when_bbox_span_does_not_fit_u32() {
        // i32::MIN .. i32::MAX + ширина: `m.x + m.w as i32` на этом диапазоне
        // в debug падает с «attempt to add with overflow»
        let out = " 0: +DP-0 1920/527x1080/297+-2147483648+0 DP-0\n\
                   1: +DP-2 1920/598x1080/336+2147483647+0 DP-2";
        assert!(layout_from_lines(out, &BTreeMap::new()).is_none());
    }

    #[test]
    fn layout_from_lines_still_normalizes_a_single_monitor_at_i32_min() {
        // экстремальный, но замкнутый вход: сдвиг к нулю считается в i64 и не паникует
        let out = " 0: +DP-0 1920/527x1080/297+-2147483648+0 DP-0";
        let l = layout_from_lines(out, &BTreeMap::new()).expect("один монитор");
        assert_eq!((l.width, l.height), (1920, 1080));
        assert_eq!((l.monitors[0].x, l.monitors[0].y), (0, 0));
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
        assert_eq!(icon_zone_rect(&l, None).expect("non-empty layout"), RectPx { x: 0, y: 0, w: 1024, h: 537 });
    }

    /// R140: хостом зоны может быть названная панель, а не только левая.
    #[test]
    fn named_host_moves_the_icon_zone_to_that_panel() {
        let out = " 0: +*DP-2 1920/598x1080/336+1024+200   DP-2\n\
                   1: +HDMI-0 1024/340x1280/270+0+0        HDMI-0";
        let l = layout_from_lines(out, &BTreeMap::new()).expect("layout");
        assert_eq!(icon_zone_rect(&l, Some("DP-2")), Some(RectPx { x: 1024, y: 200, w: 1920, h: 537 }));
        assert_eq!(icon_zone_rect(&l, Some("HDMI-0")), icon_zone_rect(&l, None));
    }

    #[test]
    fn named_host_is_clamped_to_its_own_panel_height() {
        // 42 % от ХОЛСТА (1280) = 537, а панель ниже — обязано упереться в её
        // нижний край, иначе зона уходит за экран.
        let out = " 0: +*DP-2 1920/598x500/156+1024+200   DP-2\n\
                   1: +HDMI-0 1024/340x1280/270+0+0        HDMI-0";
        let l = layout_from_lines(out, &BTreeMap::new()).expect("layout");
        assert_eq!(icon_zone_rect(&l, Some("DP-2")).map(|r| (r.y, r.h)), Some((200, 500)));
    }

    #[test]
    fn unknown_host_is_not_silently_the_left_panel() {
        let out = " 0: +*DP-2 1920/598x1080/336+1024+200   DP-2\n\
                   1: +HDMI-0 1024/340x1280/270+0+0        HDMI-0";
        let l = layout_from_lines(out, &BTreeMap::new()).expect("layout");
        assert!(zone_host(&l, Some("NOPE")).is_none());
        assert_eq!(zone_host(&l, Some("DP-2")).map(|m| m.name.as_str()), Some("DP-2"));
        assert_eq!(zone_host(&l, None).map(|m| m.name.as_str()), Some("HDMI-0"));
    }
}
