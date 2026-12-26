use std::collections::BTreeMap;
use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};

use crate::error::Error;
use crate::layout::{bezel_for, Layout, Monitor};

/// Верхняя граница рамки: то же число, что клампит апстрим (`settings.py:141`).
/// Апстрим обрезает молча, мы — `Error::BezelOutOfRange` (rc=3), как требует
/// §4 спеки: инвариант нарушен, значит это явная ошибка пользователя.
pub const MAX_BEZEL_MM: f64 = 40.0;

/// Потолок холста: сторона и суммарная площадь (FIND-001). Без него
/// `--monitors` с `width/height: 4e9` просит у `RgbaImage::from_pixel`
/// десятки гигабайт и валит процесс OOM/паникой вместо rc 3.
pub const MAX_CANVAS_SIDE: u32 = 32_767;
/// 100 Мпикс — с большим запасом для любого многомониторного стола.
pub const MAX_CANVAS_PIXELS: u64 = 100_000_000;

/// Ключ в ключ с `Layout.as_dict()` (`engine.py:278`): `width`, `height`,
/// `monitors`, `bezels`; поля монитора — в том же порядке, что `Monitor.__dict__`
/// (`engine.py:168-176`). Поэтому дамп Python-приложения читается без перевода,
/// а `write_monitors` пишет словарь, который апстрим прочитал бы так же.
///
/// `mm_*` здесь — уже пост-`panel_mm` значения (§4 спеки): `panel_mm` у нас
/// выводится из вывода `xrandr`, а файл описывает готовую раскладку, поэтому
/// второй раз стороны не переставляются.
#[derive(Serialize, Deserialize)]
struct MonitorDto {
    name: String,
    x: i32,
    y: i32,
    w: u32,
    h: u32,
    mm_w: f64,
    mm_h: f64,
    #[serde(default)]
    bezel_mm: f64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    top_mm: Option<f64>,
}

#[derive(Serialize, Deserialize)]
struct LayoutDto {
    width: u32,
    height: u32,
    monitors: Vec<MonitorDto>,
    #[serde(default)]
    bezels: BTreeMap<String, f64>,
}

fn config_invalid(path: &Path, reason: String) -> Error {
    Error::ConfigInvalid {
        path: path.to_path_buf(),
        reason,
    }
}

/// Инварианты §4 спеки для раскладки, пришедшей из файла. Арифметики здесь
/// нет намеренно: поля `u32`/`i32` уже прошли сужение на уровне serde (число
/// вне типа — ошибка разбора, rc=3), а всё, что считает канвас, живёт в Task 6
/// и обязано быть `checked_*`.
fn validate(layout: &Layout, path: &Path) -> Result<(), Error> {
    if layout.width == 0 || layout.height == 0 {
        return Err(config_invalid(
            path,
            "canvas width and height must be non-zero".to_string(),
        ));
    }
    if layout.width > MAX_CANVAS_SIDE
        || layout.height > MAX_CANVAS_SIDE
        || u64::from(layout.width) * u64::from(layout.height) > MAX_CANVAS_PIXELS
    {
        return Err(config_invalid(
            path,
            format!(
                "canvas {}x{} exceeds limit (side <= {MAX_CANVAS_SIDE}, area <= {MAX_CANVAS_PIXELS} px)",
                layout.width, layout.height
            ),
        ));
    }
    if layout.monitors.is_empty() {
        return Err(config_invalid(
            path,
            "no monitors in layout".to_string(),
        ));
    }
    // FIND-006: имена мониторов — ключ для `--bezels`, `apply_bezels` и поиска
    // рамки на листе превью. Дубли молча применяли бы одну рамку ко всем тёзкам.
    let mut seen = std::collections::BTreeSet::new();
    for m in &layout.monitors {
        if !seen.insert(m.name.as_str()) {
            return Err(config_invalid(
                path,
                format!("duplicate monitor name `{}` in layout", m.name),
            ));
        }
    }
    for m in &layout.monitors {
        if m.w == 0 || m.h == 0 {
            return Err(config_invalid(
                path,
                format!("monitor `{}` has zero size", m.name),
            ));
        }
    }
    for m in &layout.monitors {
        check_bezel(&m.name, m.bezel_mm)?;
    }
    for (name, value) in &layout.bezels {
        check_bezel(name, *value)?;
    }
    Ok(())
}

fn check_bezel(name: &str, value: f64) -> Result<(), Error> {
    if !value.is_finite() || value < 0.0 || value > MAX_BEZEL_MM {
        return Err(Error::BezelOutOfRange {
            name: name.to_string(),
            value,
        });
    }
    Ok(())
}

/// Проекция раскладки в схему файла: только перенос полей, без логики.
fn to_dto(layout: &Layout) -> LayoutDto {
    LayoutDto {
        width: layout.width,
        height: layout.height,
        monitors: layout
            .monitors
            .iter()
            .map(|m| MonitorDto {
                name: m.name.clone(),
                x: m.x,
                y: m.y,
                w: m.w,
                h: m.h,
                mm_w: m.mm_w,
                mm_h: m.mm_h,
                bezel_mm: m.bezel_mm,
                top_mm: m.top_mm,
            })
            .collect(),
        bezels: layout.bezels.clone(),
    }
}

/// Обратная проекция, поле в поле.
fn from_dto(dto: LayoutDto) -> Layout {
    Layout {
        width: dto.width,
        height: dto.height,
        monitors: dto
            .monitors
            .into_iter()
            .map(|m| Monitor {
                name: m.name,
                x: m.x,
                y: m.y,
                w: m.w,
                h: m.h,
                mm_w: m.mm_w,
                mm_h: m.mm_h,
                bezel_mm: m.bezel_mm,
                top_mm: m.top_mm,
            })
            .collect(),
        bezels: dto.bezels,
    }
}

/// `--monitors FILE`: раскладка из файла, без `xrandr` и без сессии.
pub fn read_monitors(path: &Path) -> Result<Layout, Error> {
    let text = std::fs::read_to_string(path)?;
    read_monitors_from_str(&text, path)
}

/// Разбор и проверка уже прочитанного текста. `path` участвует только в
/// сообщениях об ошибке, поэтому один код обслуживает и файл, и строку: в
/// тестах на round-trip туда подаётся служебная метка `"memory"`.
pub fn read_monitors_from_str<P: AsRef<Path>>(text: &str, path: P) -> Result<Layout, Error> {
    let path = path.as_ref();
    let dto: LayoutDto =
        serde_json::from_str(text).map_err(|e| config_invalid(path, e.to_string()))?;
    let layout = from_dto(dto);
    validate(&layout, path)?;
    Ok(layout)
}

/// Дамп раскладки в тот же формат, что читает `read_monitors`.
///
/// Запись атомарная (FIND-007): сначала уникальный временный файл рядом с
/// целью, затем `rename`; при ошибке прежний файл остаётся нетронутым.
pub fn write_monitors(layout: &Layout, path: &Path) -> Result<(), Error> {
    let dto = to_dto(layout);
    let text =
        serde_json::to_string_pretty(&dto).map_err(|e| config_invalid(path, e.to_string()))?;
    let tmp = crate::atomic_temp_path(path);
    if let Err(err) = std::fs::write(&tmp, text) {
        let _ = std::fs::remove_file(&tmp);
        return Err(Error::Io(err));
    }
    if let Err(err) = std::fs::rename(&tmp, path) {
        let _ = std::fs::remove_file(&tmp);
        return Err(Error::Io(err));
    }
    Ok(())
}

/// `bezels` из конфига Python-приложения. Только чтение, всегда: чужой
/// `config.json` этот инструмент не пишет.
pub fn bezels_from_config(path: &Path) -> Result<BTreeMap<String, f64>, Error> {
    let text = std::fs::read_to_string(path)?;
    let value: serde_json::Value =
        serde_json::from_str(&text).map_err(|e| config_invalid(path, e.to_string()))?;
    let mut out = number_map(&value, path, "bezels", "bezel")?;
    // legacy: скаляр `bezel_mm` апстрим превращает в {"*": значение}, но только
    // когда словарь `bezels` пуст (`settings.py:130-131`). Непустой словарь
    // перекрывает скаляр: иначе wildcard доживает до `bezel_for` и меняет
    // рамку панелям, у которых она уже задана по имени.
    if out.is_empty() {
        let legacy = value.get("bezel_mm").and_then(|v| v.as_f64());
        out.extend(legacy.map(|v| ("*".to_string(), v)));
    }
    check_bezels(&out)?;
    Ok(out)
}

/// Ключ-в-число из уже разобранного JSON: `{"DP-2": 5.0}`. Строка, массив или
/// число вместо словаря и не-число внутри — `ConfigInvalid` (rc 3), а не
/// молчаливый пропуск: половина прочитанной карты была бы хуже отказа.
/// `label` участвует только в сообщении про отдельную запись.
fn number_map(
    value: &serde_json::Value,
    path: &Path,
    key: &str,
    label: &str,
) -> Result<BTreeMap<String, f64>, Error> {
    let mut out: BTreeMap<String, f64> = BTreeMap::new();
    match value.get(key) {
        Some(serde_json::Value::Object(map)) => {
            for (k, v) in map {
                match v.as_f64() {
                    Some(n) => {
                        out.insert(k.clone(), n);
                    }
                    None => {
                        return Err(config_invalid(
                            path,
                            format!("{label} `{k}` is not a number"),
                        ))
                    }
                }
            }
        }
        Some(other) => {
            return Err(config_invalid(
                path,
                format!("`{key}` must be an object, found {other}"),
            ))
        }
        None => {}
    }
    Ok(out)
}

/// `top_mm` из конфига Python-приложения: карта имён панели на её измеренный
/// верх в мм. Ключа нет — карты нет, и стол считается по-старому из строк
/// канваса; смысл поля в том, что его заполняет человек с линейкой.
pub fn tops_from_config(path: &Path) -> Result<BTreeMap<String, f64>, Error> {
    let text = std::fs::read_to_string(path)?;
    let value: serde_json::Value =
        serde_json::from_str(&text).map_err(|e| config_invalid(path, e.to_string()))?;
    number_map(&value, path, "top_mm", "top_mm")
}

/// Вся карта рамок целиком через тот же `check_bezel` (0..=40 мм, §4).
///
/// Порядок — сначала вся карта, потом запись: половина применённых рамок при
/// ошибке была бы хуже отказа. Вызывается ДО развилки источников раскладки
/// (`cli::resolve_layout`), потому что `layout::detect` значения из карты не
/// проверяет вовсе: без этого `--bezels HDMI-0=45` на живом `xrandr` прошёл
/// бы с rc 0 и по `-o` записал раскладку, которую его же читатель
/// `--monitors` отвергает как rc 3 (решение 101).
pub fn check_bezels(bezels: &BTreeMap<String, f64>) -> Result<(), Error> {
    for (name, value) in bezels {
        check_bezel(name, *value)?;
    }
    Ok(())
}

/// `--bezels` на пути `--monitors` (§7): явная карта перекрывает
/// рамки, причитанные из файла. Пишет в ОБА места: поле
/// `Monitor::bezel_mm` — из него считают стол (`desk_geometry`,
/// `src/desk.rs:130`) и лист `--preview` (`preview::desk_preview`), а карта
/// `layout.bezels` — общий ключ `"*"` и печать `probe`. Одно только
/// поле бы молча игнорировалось там, где читается карта, и наоборот.
///
/// Проверка диапазона — [`check_bezels`], та же, что для раскладки из файла.
/// Боевой путь зовёт её раньше, в `cli::resolve_layout`; вызов здесь держит
/// контракт для тех, кто приходит напрямую (тесты, будущий библиотеко-пользователь).
pub fn apply_bezels(layout: &mut Layout, bezels: &BTreeMap<String, f64>) -> Result<(), Error> {
    check_bezels(bezels)?;
    for m in &mut layout.monitors {
        if let Some(value) = bezel_for(bezels, &m.name) {
            m.bezel_mm = value;
        }
    }
    layout.bezels = bezels.clone();
    Ok(())
}

/// Измеренные верха по имени панели ([`tops_from_config`]) — в поле
/// `Monitor::top_mm`, откуда их читает `desk::desk_geometry`.
///
/// Применяется только то, что названо: правило «всё или ничего» живёт там, где
/// видно число панелей стола, а не здесь. Имя, которого нет среди мониторов,
/// проходит молча — ровно как имя вне карты рамок; отсутствующий верх той или
/// иной панели всё равно заметит `desk_geometry` и назовёт его.
pub fn apply_tops(layout: &mut Layout, tops: &BTreeMap<String, f64>) {
    for m in &mut layout.monitors {
        if let Some(value) = tops.get(&m.name) {
            m.top_mm = Some(*value);
        }
    }
}

/// `$XDG_CONFIG_HOME/wallgen-app/config.json`, иначе `$HOME/.config/...`.
/// Хардкода `~/.wallgen` нет: путь собирается из переменных окружения.
pub fn default_config_path() -> Option<PathBuf> {
    let root = match std::env::var_os("XDG_CONFIG_HOME") {
        // По спецификации XDG относительный путь в `XDG_CONFIG_HOME`
        // невалиден и должен игнорироваться — берём `$HOME/.config`.
        Some(v) if !v.is_empty() && Path::new(&v).is_absolute() => PathBuf::from(v),
        _ => {
            let home = std::env::var_os("HOME")?;
            PathBuf::from(home).join(".config")
        }
    };
    let p = root.join("wallgen-app").join("config.json");
    p.exists().then_some(p)
}

#[cfg(test)]
mod tests {
    use super::*;
    use rstest::rstest;

    fn fixture(name: &str) -> PathBuf {
        Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("tests/fixtures")
            .join(name)
    }

    /// Значения взяты из текста фикстуры, а не из кода. Чтение и запись идут
    /// через один `MonitorDto`, поэтому без полной фиксации разбора
    /// переименование ключа в DTO или перестановка `x`<->`y` / `w`<->`h`
    /// прошли бы зелёным: сериализация и десериализация ошибались бы
    /// согласованно.
    #[test]
    fn reads_upstream_as_dict_shape_verbatim() {
        let l = read_monitors(&fixture("layout.json")).expect("reads");
        assert_eq!((l.width, l.height), (2944, 1280));
        assert_eq!(l.monitors.len(), 2);
        assert_eq!(
            l.monitors[0],
            Monitor {
                name: "HDMI-0".to_string(),
                x: 0,
                y: 0,
                w: 1024,
                h: 1280,
                mm_w: 270.0,
                mm_h: 340.0,
                bezel_mm: 20.0,
                top_mm: None,
            }
        );
        assert_eq!(
            l.monitors[1],
            Monitor {
                name: "DP-2".to_string(),
                x: 1024,
                y: 200,
                w: 1920,
                h: 1080,
                mm_w: 598.0,
                mm_h: 336.0,
                bezel_mm: 5.0,
                top_mm: None,
            }
        );
        let mut bezels = BTreeMap::new();
        bezels.insert("DP-2".to_string(), 5.0);
        bezels.insert("HDMI-0".to_string(), 20.0);
        assert_eq!(l.bezels, bezels);
        assert_eq!(l.bezels.get("*"), None);
    }

    /// `apply_bezels` (решение 3 к Task 15): флаг пишет в поле
    /// `Monitor::bezel_mm` — оттуда рамку читают стол и лист
    /// `--preview`; ключ `"*"` достигает монитора без именной
    /// записи, именная перекрывает её, а значение вне 0..=40
    /// отвергается ДО записи: половина применённых рамок
    /// была бы хуже отказа, и это единственная проверка, которая
    /// заметит порядок «сначала пиши, потом проверяй».
    #[test]
    fn apply_bezels_writes_monitor_field_and_validates_first() {
        let mut l = read_monitors(&fixture("layout.json")).expect("reads");
        let mut b = BTreeMap::new();
        b.insert("*".to_string(), 3.0);
        b.insert("DP-2".to_string(), 9.0);
        apply_bezels(&mut l, &b).expect("применяется");
        assert_eq!(l.monitors[0].bezel_mm, 3.0, "wildcard для HDMI-0");
        assert_eq!(l.monitors[1].bezel_mm, 9.0, "именная запись перекрывает wildcard");
        assert_eq!(l.bezels, b, "карта перезаписана целиком");

        let mut over = BTreeMap::new();
        over.insert("HDMI-0".to_string(), 45.0);
        let e = apply_bezels(&mut l, &over).expect_err("вне 0..=40");
        assert_eq!(e.rc(), 3);
        assert_eq!(l.monitors[0].bezel_mm, 3.0, "при ошибке рамка не изменена");
        assert_eq!(l.bezels, b, "и карта тоже");
    }

    #[test]
    fn round_trip_is_byte_stable() {
        let l = read_monitors(&fixture("layout.json")).expect("reads");
        let a = serde_json::to_string(&to_dto(&l)).expect("to json");
        let b =
            serde_json::to_string(&to_dto(&read_monitors_from_str(&a, "memory").expect("re-read")))
                .expect("to json");
        assert_eq!(a, b);
    }

    /// `top_mm` обязан переживать запись и чтение: `wallfit probe -o FILE`
    /// пишет раскладку, а `--monitors FILE` читает её обратно. Потеря поля по
    /// дороге молча вернула бы стол к выводу из строк канваса — ровно тот
    /// дефект на 33 мм, из-за которого поле появилось.
    #[test]
    fn round_trip_keeps_measured_tops() {
        let l = read_monitors(&fixture("three-monitors-l1933s.json")).expect("reads");
        let a = serde_json::to_string(&to_dto(&l)).expect("to json");
        let back = read_monitors_from_str(&a, "memory").expect("re-read");
        let tops: Vec<Option<f64>> = back.monitors.iter().map(|m| m.top_mm).collect();
        assert_eq!(tops, vec![Some(0.0), Some(4.98), Some(88.639)]);
        let b = serde_json::to_string(&to_dto(&back)).expect("to json");
        assert_eq!(a, b, "повторный дамп обязан совпасть побайтно");
        assert!(a.contains("88.639"), "верх записан в текст: {a}");
    }

    /// Ключа `top_mm` в чужом конфиге чаще всего нет — и это не ошибка, а «нет
    /// измерений, считай по канвасу». Отказ здесь означал бы, что любой стол
    /// ломается из-за файла приложения, которое про верха не слыхивало.
    #[test]
    fn config_without_tops_is_empty_map() {
        let t = tops_from_config(&fixture("bezels-and-legacy-config.json")).expect("читается");
        assert!(t.is_empty(), "ключа нет — верхов нет: {t:?}");
    }

    /// Живой путь кода: карта из `config.json` ложится в поле по имени панели
    /// (числа — снимок 16.11.2026 из `top-mm-config.json`, а не нынешние верха).
    /// Имя, которого нет среди мониторов, проходит молча — правило «всё или
    /// ничего» считает `desk_geometry`, только там видно число панелей.
    #[test]
    fn tops_from_config_apply_by_name_and_reach_the_desk() {
        let t = tops_from_config(&fixture("top-mm-config.json")).expect("читается");
        assert_eq!(t.get("DP-5"), Some(&88.639));
        let mut l = read_monitors(&fixture("layout.json")).expect("reads");
        assert_eq!(l.monitors[0].top_mm, None, "в фикстуре верхов нет");
        apply_tops(&mut l, &t);
        let tops: Vec<Option<f64>> = l.monitors.iter().map(|m| m.top_mm).collect();
        assert_eq!(tops, vec![Some(0.0), Some(4.98)], "DP-5 в карте не имеет монитора: {tops:?}");
        let d = crate::desk::desk_geometry(&l).expect("обе панели с измеренным верхом");
        assert!(
            (d.panels[1].top_mm - 4.98).abs() < 1e-9,
            "стол считает измеренный верх, а не 200 px плотностью HDMI-0: {}",
            d.panels[1].top_mm
        );
        l.monitors[1].top_mm = None;
        let e = crate::desk::desk_geometry(&l).expect_err("один верх из двух");
        assert_eq!(e.rc(), 4);
        assert!(e.to_string().contains("`DP-2`"), "отказ называет виноватого: {e}");
    }

    #[test]
    fn broken_json_is_config_invalid() {
        let e = read_monitors(&fixture("broken.json")).expect_err("must fail");
        assert_eq!(e.rc(), 3);
        assert!(matches!(e, Error::ConfigInvalid { .. }));
    }

    #[rstest]
    #[case("negative-bezel.json")]
    #[case("wide-bezel.json")]
    fn out_of_range_bezel_is_rc_3(#[case] name: &str) {
        let e = read_monitors(&fixture(name)).expect_err("must fail");
        assert!(matches!(e, Error::BezelOutOfRange { .. }), "{e}");
        assert_eq!(e.rc(), 3);
    }

    #[test]
    fn zero_size_monitor_is_config_invalid() {
        let e = read_monitors(&fixture("zero-size.json")).expect_err("must fail");
        assert_eq!(e.rc(), 3);
    }

    #[test]
    fn missing_file_is_io_rc_6() {
        // `&Path::new(..)` из текста плана: clippy::needless_borrow (гейт
        // `-D warnings`) требует просто `Path::new(..)` — предложение clippy
        // здесь вместо `#[allow]`.
        let e = read_monitors(Path::new("/nonexistent/layout.json")).expect_err("must fail");
        assert_eq!(e.rc(), 6);
    }

    #[test]
    fn legacy_scalar_bezel_becomes_star_key() {
        let b = bezels_from_config(&fixture("legacy-bezel-config.json")).expect("reads");
        assert_eq!(b.get("*"), Some(&12.0));
    }

    /// Ключ `"*"` из legacy-скаляра апстрим добавляет только к пустому
    /// словарю (`settings.py:130-131`): непустой `bezels` перекрывает скаляр,
    /// иначе wildcard доезжает до `bezel_for` и меняет физическую геометрию
    /// соседних панелей.
    #[test]
    fn legacy_scalar_is_ignored_when_bezels_is_not_empty() {
        let b = bezels_from_config(&fixture("bezels-and-legacy-config.json")).expect("reads");
        assert_eq!(b.get("HDMI-0"), Some(&12.0));
        assert_eq!(b.get("*"), None);
        assert_eq!(b.len(), 1);
    }

    #[test]
    fn non_dict_bezels_is_config_invalid_not_empty_map() {
        let e = bezels_from_config(&fixture("not-a-dict-config.json")).expect_err("must fail");
        assert_eq!(e.rc(), 3);
    }

    #[test]
    fn max_bezel_constant_matches_upstream() {
        assert_eq!(MAX_BEZEL_MM, 40.0);
    }
}
