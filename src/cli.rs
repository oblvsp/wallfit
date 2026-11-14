//! Разбор argv и печать. Ни одного пикселя здесь не рисуется (спека §7).
//!
//! Имена стратегии достройки и режима затемнения приходят из тех же типов,
//! что у библиотеки: `--fill` принимает `crate::Fill`, `--scrim` —
//! `crate::quality::Scrim` (решение 1). Отсюда следует то, ради чего это
//! сделано: строка флага `--scrim auto` и строка отчёта `scrim auto`
//! физически не могут разойтись, потому что и там, и там один variant.
//! Числовые же имена в отчёте идут через `Display` (`FillKind`, `Side`,
//! `Scrim`), поэтому таблица в stdout и `--json` печатают одно и то же
//! дерево слов.

use std::collections::BTreeMap;
use std::path::PathBuf;

use clap::{Args, Parser, Subcommand};
use serde::Serialize;

use crate::desk::Desk;
use crate::error::Error;
use crate::fit::{Anchor, PanelFit};
use crate::geom::RectPx;
use crate::layout::{bezel_for, zone_host, Layout};
use crate::quality::{Conflict, Scrim};
use crate::{Fill, Report};

/// `--threshold-mm`: до какого провала в мм ещё дотягивает crossfade (§6).
pub const DEFAULT_THRESHOLD_MM: f64 = 60.0;
/// `--allow-upscale`: потолок физического растяжения источника (§8, rc 8).
pub const DEFAULT_ALLOW_UPSCALE: f64 = 2.0;
/// `--seed`: зерно патч-синтеза.
pub const DEFAULT_SEED: u64 = 0;
/// `--threads`: help `texture-synthesis` обещает 100 % детерминированный
/// выход только при одном потоке, поэтому дефолт — 1, а не число ядер.
pub const DEFAULT_THREADS: usize = 1;
/// 25 мм зазора = 100 px, стол 893 мм = 3572 px (спека §7).
pub const DEFAULT_PREVIEW_PX_PER_MM: f64 = 4.0;
/// 1 - 1/phi: `--gravity golden` сажает интерес в золотое сечение кадра.
pub const GOLDEN: f64 = 0.381_966;

#[derive(Debug, Parser)]
#[command(
    name = "wallfit",
    version,
    about = "one image -> seamless multi-monitor wallpaper, continuous in millimetres",
    propagate_version = true
)]
pub struct Cli {
    /// Подкоманда обязательна: голый `wallfit` обязан быть usage-ошибкой с
    /// rc 2, а не тихим нулём (решение 9).
    #[command(subcommand)]
    pub cmd: Cmd,
}

#[derive(Debug, Subcommand)]
pub enum Cmd {
    /// xrandr -> Layout, картинку не создаёт
    Probe(Probe),
    /// одно фото -> холст раскладки
    Fit(Box<Fit>),
}

#[derive(Debug, Args)]
pub struct Probe {
    /// Раскладка из файла; перекрывает живой `xrandr` (§7).
    #[arg(long)]
    pub monitors: Option<PathBuf>,
    /// Чужой `config.json` апстрима как источник рамок.
    #[arg(long)]
    pub config: Option<PathBuf>,
    /// `NAME=MM[,NAME=MM]` — рамки поверх всего остального.
    #[arg(long)]
    pub bezels: Option<String>,
    /// Куда положить раскладку в формате `--monitors`.
    #[arg(short, long)]
    pub out: Option<PathBuf>,
    #[arg(long)]
    pub json: bool,
}

#[derive(Debug, Args)]
pub struct Fit {
    #[arg(short, long)]
    pub input: PathBuf,
    #[arg(short, long, default_value = "wallfit.png")]
    pub out: PathBuf,
    #[arg(long)]
    pub monitors: Option<PathBuf>,
    #[arg(long)]
    pub config: Option<PathBuf>,
    #[arg(long)]
    pub bezels: Option<String>,
    /// Доли [0,1] по каждой оси; несовместим с `--gravity` (§7, rc 2).
    ///
    /// `Option<String>`, а не `(f64, f64)` с `value_parser`: разбор делает
    /// наша функция (решение 102). Приставленный `value_parser` clap
    /// переписывал наш `ConfigInvalid` в usage-ошибку, и битая форма
    /// `--focus a,b` давала rc 2 там, где `--bezels HDMI-0=wide` честно
    /// отдавал rc 3. `allow_hyphen_values` — по той же причине, что у
    /// `--shift`: отрицательная доля читалась бы неизвестным флагом.
    #[arg(long, allow_hyphen_values = true, conflicts_with = "gravity")]
    pub focus: Option<String>,
    #[arg(long, value_parser = ["center", "top", "golden"])]
    pub gravity: Option<String>,
    /// Миллиметры стола, прибавляются к позиции окна ПОСЛЕ якоря.
    /// `allow_hyphen_values`: отрицательное смещение — рабочий случай, а без
    /// флага clap прочитал бы `-60,0` как неизвестный флаг и отдал rc 2.
    /// Разбор — ours, см. `focus`.
    #[arg(long, allow_hyphen_values = true)]
    pub shift: Option<String>,
    #[arg(long, value_enum, default_value_t = Fill::Auto)]
    pub fill: Fill,
    /// Явный масштаб мм/px вместо cover-правила по входному кадру.
    ///
    /// Значение проверяет `desk_fit`, а не разбор argv: отказ обязан быть и на
    /// библиотечном пути, а `clap` из `--mm-per-px inf` и `--mm-per-px -1`
    /// делает законные числа — без `allow_hyphen_values` последнее ушло бы в
    /// usage-ошибку rc 2 там, где `0` честно отдаёт rc 3 (решение 102).
    #[arg(long, allow_hyphen_values = true)]
    pub mm_per_px: Option<f64>,
    #[arg(long, default_value_t = DEFAULT_THRESHOLD_MM)]
    pub threshold_mm: f64,
    #[arg(long, default_value_t = DEFAULT_ALLOW_UPSCALE)]
    pub allow_upscale: f64,
    /// Явный путь к бинарю патч-синтеза; `None` — поиск по `PATH` (§8, rc 0).
    #[arg(long)]
    pub synthesizer: Option<PathBuf>,
    #[arg(long, default_value_t = DEFAULT_SEED)]
    pub seed: u64,
    #[arg(long, default_value_t = DEFAULT_THREADS)]
    pub threads: usize,
    #[arg(long, value_enum, default_value_t = Scrim::Never)]
    pub scrim: Scrim,
    /// Панель, на которой лежит зона иконок: имя из раскладки или `auto`.
    ///
    /// Рядом с `--scrim`, а не в `Render`: зона — предмет приёмки (§10.1), а
    /// не геометрии растра. Значение НЕ разбирает clap: проверять имя по
    /// раскладке всё равно пришлось бы нам, а `value_parser` переписал бы
    /// rc 3 в usage-ошибку rc 2 (решение 102).
    #[arg(long)]
    pub icon_zone: Option<String>,
    #[arg(long)]
    pub preview: Option<PathBuf>,
    #[arg(long, default_value_t = DEFAULT_PREVIEW_PX_PER_MM)]
    pub preview_px_per_mm: f64,
    #[arg(long)]
    pub json: bool,
}

/// `HDMI-0=20,DP-2=5`. Пустая строка — пустая карта (рамок нет).
///
/// Здесь проверяется только ФОРМА записи. Граница 0..=40 мм живёт в
/// `config::check_bezels`, которую `resolve_layout` зовёт для всей карты ДО
/// развилки источников (решение 101): на живом `xrandr` значение из карты
/// применяется без всякой проверки, и `--bezels HDMI-0=45` проходил бы с
/// rc 0, а записанная им же раскладка читалась бы `--monitors` как rc 3.
pub fn parse_bezels(flag: &str, text: &str) -> Result<BTreeMap<String, f64>, Error> {
    let mut out = BTreeMap::new();
    for item in text.split(',').map(str::trim).filter(|s| !s.is_empty()) {
        let (name, value) = item.split_once('=').ok_or_else(|| bad(flag, text, "expected NAME=MM"))?;
        if name.trim().is_empty() {
            return Err(bad(flag, text, "expected NAME=MM"));
        }
        let value = value
            .trim()
            .parse::<f64>()
            .map_err(|_| bad(flag, text, "bezel value is not a number"))?;
        if !value.is_finite() {
            return Err(bad(flag, text, "bezel value must be finite"));
        }
        out.insert(name.trim().to_string(), value);
    }
    Ok(out)
}

/// `u,v` и `dx,dy`: одна и та же форма, поэтому один разбор.
pub fn parse_pair(flag: &str, text: &str) -> Result<(f64, f64), Error> {
    let (a, b) = text
        .split_once(',')
        .ok_or_else(|| bad(flag, text, "expected two comma-separated numbers"))?;
    let a = a
        .trim()
        .parse::<f64>()
        .map_err(|_| bad(flag, text, "first number is invalid"))?;
    let b = b
        .trim()
        .parse::<f64>()
        .map_err(|_| bad(flag, text, "second number is invalid"))?;
    if !a.is_finite() || !b.is_finite() {
        return Err(bad(flag, text, "numbers must be finite"));
    }
    Ok((a, b))
}

/// Ошибка разбора argv. В `path` — ИМЯ ФЛАГА, а не пустота (решение 105):
/// `invalid config : ...` не говорит, куда смотреть, а rc 3 по §8 обязан
/// называть причину отказа.
fn bad(flag: &str, text: &str, reason: &str) -> Error {
    Error::ConfigInvalid {
        path: PathBuf::from(flag),
        reason: format!("`{text}`: {reason}"),
    }
}

/// `--focus u,v` обязаны лежать в [0,1] (спека §7), `--shift` — миллиметры
/// без ограничения. Вне отрезка это `ConfigInvalid` (rc 3): §8 отдаёт rc 2
/// только ошибкам самого clap, а сюда значение попадает уже после разбора.
pub fn anchor_of(focus: Option<(f64, f64)>, gravity: Option<&str>) -> Result<Anchor, Error> {
    if let Some((u, v)) = focus {
        if !(0.0..=1.0).contains(&u) || !(0.0..=1.0).contains(&v) {
            return Err(bad("--focus", &format!("{u},{v}"), "must be inside 0..=1"));
        }
        return Ok(Anchor::Focus(u, v));
    }
    Ok(match gravity {
        None | Some("center") => Anchor::Center,
        Some("top") => Anchor::Focus(0.5, 0.0),
        Some("golden") => Anchor::Focus(GOLDEN, GOLDEN),
        Some(other) => return Err(bad("--gravity", other, "unknown --gravity")),
    })
}

/// `--icon-zone ПАНЕЛЬ|auto` (R140, спека §6): `auto` — левая по канвасу
/// панель, всё остальное — точное имя из раскладки.
///
/// Неизвестное имя обязано упасть, а не откатиться в `auto`: весь смысл флага
/// в том, что вердикт «зона легальна» считался не по тому экрану. Молчаливый
/// откат воспроизвёл бы ровно эту ошибку и добавил бы к ней обманутое ожидание
/// пользователя. Поэтому rc 3 (§8 — ошибки разбора argv, а не опечатка) со
/// списком панелей, которые xrandr действительно отдал.
pub fn icon_zone_of(layout: &Layout, value: Option<&str>) -> Result<Option<String>, Error> {
    let Some(text) = value else {
        return Ok(None);
    };
    let name = text.trim();
    if name == "auto" {
        return Ok(None);
    }
    if name.is_empty() {
        return Err(bad("--icon-zone", text, "expected a panel name or `auto`"));
    }
    if zone_host(layout, Some(name)).is_some() {
        return Ok(Some(name.to_string()));
    }
    let mut names: Vec<&str> = layout.monitors.iter().map(|m| m.name.as_str()).collect();
    names.sort_unstable();
    Err(bad(
        "--icon-zone",
        text,
        &format!("no such panel on this desk; available: {}", names.join(", ")),
    ))
}

/// Числовой флаг обязан быть конечным, а масштабу листа ещё и строго
/// положительным: `f64` парсится из `nan` и `inf`, и дальше по §8 ждёт либо
/// внятный rc 3, либо молчаливая деградация растра (лист 0x0 px).
pub fn check_number(flag: &str, value: f64, positive: bool) -> Result<(), Error> {
    if !value.is_finite() || (positive && value <= 0.0) {
        return Err(Error::ConfigInvalid {
            path: PathBuf::from(format!("--{flag}")),
            reason: format!(
                "must be {}finite number, got {value}",
                if positive { "strictly positive " } else { "" }
            ),
        });
    }
    Ok(())
}

/// Приоритет §7: `--monitors` > живой `xrandr`; `--bezels` > `config.json`
/// апстрима > ничего.
///
/// Два молчания здесь на виду, оба по §7:
/// при `--monitors` файл-раскладка уже несёт свои рамки, поэтому `--config`
/// на этом пути не читается (его перекрывает только `--bezels`); отсутствие
/// конфига по умолчанию значит «рамок нет», а не ошибку — это чужой файл, и
/// его нет у пользователя, который никогда не ставил приложение.
///
/// Порядок проверок — тоже контракт, а не побочный эффект развилки:
///
/// - карта `--bezels` проходит `config::check_bezels` ДО выбора источника
///   раскладки (решение 101). `layout::detect` значения из карты не
///   проверяет, поэтому раньше `--bezels HDMI-0=45` на живом `xrandr`
///   проходил с rc 0, а та же раскладка, записанная этим же прогоном по
///   `-o`, читалась `--monitors` как rc 3;
/// - явно названный `--config` обязан существовать на обоих путях
///   (решение 109), хотя читаем мы его только когда рамки не пришли из
///   `--monitors`/`--bezels`: принятый флаг не игнорируется. Путь из
///   `default_config_path` отсутствовать вправе, и это rc 0.
pub fn resolve_layout(
    monitors: Option<&PathBuf>,
    config: Option<&PathBuf>,
    bezels: Option<&str>,
) -> Result<Layout, Error> {
    let explicit = parse_bezels("--bezels", bezels.unwrap_or(""))?;
    crate::config::check_bezels(&explicit)?;
    if let Some(path) = config {
        if !path.exists() {
            return Err(Error::Io(std::io::Error::other(format!(
                "no config at {}: `--config` names a file that does not exist",
                path.display()
            ))));
        }
    }
    if let Some(path) = monitors {
        let mut layout = crate::config::read_monitors(path)?;
        if !explicit.is_empty() {
            // Решение 3: на этом пути источник истины — поле `Monitor`, а не
            // карта `layout.bezels`: и `desk_geometry`, и лист `--preview`
            // (Task 14) читают `Monitor.bezel_mm`. Пиши флаг только в карту,
            // `--bezels HDMI-0=0` молча игнорировался бы там, где стол
            // считают из поля (диапазон к этому моменту уже проверен).
            crate::config::apply_bezels(&mut layout, &explicit)?;
        }
        return Ok(layout);
    }
    let bezels_map = if !explicit.is_empty() {
        explicit
    } else {
        match config.cloned().or_else(crate::config::default_config_path) {
            Some(p) => crate::config::bezels_from_config(&p)?,
            None => BTreeMap::new(),
        }
    };
    crate::layout::detect(&bezels_map)
}

/// `writeln!` в строку не может упасть, но пишет мы в неё, а не
/// прямо в стдаут: один `write_all` на таблицу значит, что
/// половина строк не уйдет в трубу перед ошибкой записи.
fn io_err(e: std::fmt::Error) -> Error {
    Error::Io(std::io::Error::other(e))
}

/// Таблица в stdout: имена мониторов, прямоугольники холста и источника, мм и
/// вердикт достройки (спека §7 — подписей на листе нет, всё здесь).
pub fn print_table(rep: &Report, out: &mut impl std::io::Write) -> Result<(), Error> {
    use std::fmt::Write as _;
    let mut line = String::new();
    writeln!(
        &mut line,
        "canvas   {}x{}   desk {:.1}x{:.1} mm",
        rep.canvas.0, rep.canvas.1, rep.desk.width_mm, rep.desk.height_mm
    ).map_err(io_err)?;
    for fit in &rep.fits {
        let fill = if fit.fill.missing.is_empty() {
            "none".to_string()
        } else {
            let sides = fit
                .fill
                .missing
                .iter()
                .map(|(s, v)| format!("{s} {:.1} mm", v))
                .collect::<Vec<_>>()
                .join(" ");
            format!("{} {sides}", fit.fill.kind)
        };
        writeln!(
            &mut line,
            "{:<8} canvas {}x{} at {},{}   src {:.1},{:.1} {:.1}x{:.1}   fill {fill}",
            fit.name, fit.dst.w, fit.dst.h, fit.dst.x, fit.dst.y, fit.src.x, fit.src.y, fit.src.w,
            fit.src.h
        ).map_err(io_err)?;
    }
    // «not measured» и `null` в `--json` — один вердикт из одной функции
    // (решение 107): у пустой зоны `min_cr` = +inf, и печатать его числом
    // значит сделать вид, что замер был.
    let min_cr = match measured_min_cr(&rep.conflict) {
        Some(v) => format!("{v:.2}"),
        None => "not measured".to_string(),
    };
    writeln!(
        &mut line,
        "quality  icon_zone {}x{} on {}  conflict {:.2}%  min CR {min_cr}  scrim {}",
        rep.zone.w,
        rep.zone.h,
        rep.zone_host,
        rep.conflict.pct(),
        rep.scrim
    ).map_err(io_err)?;
    writeln!(&mut line, "out      {}", rep.out.display()).map_err(io_err)?;
    out.write_all(line.as_bytes()).map_err(Error::Io)
}

/// Худший контраст зоны иконок ИЛИ «замер не проводился». Пустая зона даёт в
/// `Conflict::min_cr` нейтраль сравнения `+inf` — это артефакт свёртки min, а
/// не результат измерения, и оба вывода (`--json` и таблица) обязаны
/// сказать «не измерялось» одними словами (решение 107).
fn measured_min_cr(conflict: &Conflict) -> Option<f64> {
    (conflict.pixels > 0).then_some(conflict.min_cr)
}

#[derive(Serialize)]
struct JSize {
    w: u32,
    h: u32,
}

#[derive(Serialize)]
struct JRect {
    x: u32,
    y: u32,
    w: u32,
    h: u32,
}

#[derive(Serialize)]
struct JRectF {
    x: f64,
    y: f64,
    w: f64,
    h: f64,
}

#[derive(Serialize)]
struct JDesk {
    left_mm: f64,
    top_mm: f64,
    width_mm: f64,
    height_mm: f64,
    /// Панели в мм-пространстве стола — те же `desk.panels`, из которых
    /// `fit::panel_fits` считает окна источника. Порядок — обхода канваса
    /// `(x, y)`, а не порядок вывода xrandr: это геометрия стола.
    panels: Vec<JPanelMM>,
}

#[derive(Serialize)]
struct JPanelMM {
    name: String,
    /// `[left, top, width, height]` в миллиметрах: без положения редактор
    /// стойки вынужден был бы заново считать безели и вертикальное
    /// выравнивание, а это второй источник правды.
    mm_rect: [f64; 4],
    canvas: JRect,
}

fn desk_panels(desk: &Desk) -> Vec<JPanelMM> {
    desk.panels
        .iter()
        .map(|p| JPanelMM {
            name: p.name.clone(),
            mm_rect: [p.left_mm, p.top_mm, p.width_mm, p.height_mm],
            canvas: rect(p.dst),
        })
        .collect()
}

#[derive(Serialize)]
struct JFill {
    kind: String,
    gap_mm: f64,
    missing: Vec<(String, f64)>,
}

#[derive(Serialize)]
struct JPanel {
    name: String,
    dst: JRect,
    src: JRectF,
    desk_mm: (f64, f64),
    /// `null`, а не число: панель без пикселя не даёт плотности, и `0/0`
    /// дал бы `NaN`, который serde_json пишет как `null` сам (1.0.154,
    /// src/ser.rs:169-175). Guard нужен не ради отказа сериализации, а ради
    /// неразличимого иначе случая: `dst.w == 0` при ненулевом `panel_mm` без
    /// него дал бы честное на вид `0.0` (решение 104). Тот же мотив, что у
    /// `min_cr: Option` в Task 13.
    px_per_mm: (Option<f64>, Option<f64>),
    fill: JFill,
}

#[derive(Serialize)]
struct JQuality {
    pixels: u64,
    conflicts: u64,
    pct: f64,
    min_cr: Option<f64>,
    scrim: String,
}

#[derive(Serialize)]
struct JReport {
    /// Объект `{w, h}`, а не массив: тест читает `v["canvas"]["w"]`
    /// (решение 4).
    canvas: JSize,
    desk: JDesk,
    zone: JRect,
    /// Панель, для которой посчитана `zone`: редактор по этому полю решает,
    /// какой экран показывать в превью зоны, и не имеет права угадывать его
    /// по координатам (R140).
    zone_host: String,
    quality: JQuality,
    panels: Vec<JPanel>,
    out: String,
}

fn rect(r: RectPx) -> JRect {
    JRect { x: r.x, y: r.y, w: r.w, h: r.h }
}

/// Плотность панели: ровно та же формула, что у `desk::px_per_mm`, и тот же
/// отказ на нулевых или неконечных мм. Без guard'а `dst.w == 0` дал бы `0.0`
/// — правдоподобное число там, где измерения нет; в `null` это превращает
/// уже сам serde_json только при `NaN`, поэтому проверка нужна здесь, а не
/// «в сериализаторе» (решение 104).
fn density(px: u32, mm: f64) -> Option<f64> {
    if px == 0 || !mm.is_finite() || mm <= 0.0 {
        return None;
    }
    Some(f64::from(px) / mm)
}

fn panel(f: &PanelFit) -> JPanel {
    JPanel {
        name: f.name.clone(),
        dst: rect(f.dst),
        src: JRectF { x: f.src.x, y: f.src.y, w: f.src.w, h: f.src.h },
        desk_mm: f.panel_mm,
        px_per_mm: (density(f.dst.w, f.panel_mm.0), density(f.dst.h, f.panel_mm.1)),
        fill: JFill {
            kind: f.fill.kind.to_string(),
            gap_mm: f.fill.gap_mm,
            missing: f.fill.missing.iter().map(|(s, v)| (s.to_string(), *v)).collect(),
        },
    }
}

pub fn print_json(rep: &Report, out: &mut impl std::io::Write) -> Result<(), Error> {
    let desk = &rep.desk;
    let doc = JReport {
        canvas: JSize { w: rep.canvas.0, h: rep.canvas.1 },
        desk: JDesk {
            left_mm: desk.left_mm,
            top_mm: desk.top_mm,
            width_mm: desk.width_mm,
            height_mm: desk.height_mm,
            panels: desk_panels(desk),
        },
        zone: rect(rep.zone),
        zone_host: rep.zone_host.clone(),
        quality: JQuality {
            pixels: rep.conflict.pixels,
            conflicts: rep.conflict.conflicts,
            pct: rep.conflict.pct(),
            // Пустая зона — «не измерялось», а не число: тот же вердикт, что
            // печатает таблица (решение 107).
            min_cr: measured_min_cr(&rep.conflict),
            scrim: rep.scrim.to_string(),
        },
        panels: rep.fits.iter().map(panel).collect(),
        out: rep.out.display().to_string(),
    };
    // `&mut *out` — перезаим записи: `to_writer_pretty` забирает
    // аргумент по значению, а финальный перенос строки пишется
    // в тот же поток.
    serde_json::to_writer_pretty(&mut *out, &doc)
        .map_err(|e| Error::Io(std::io::Error::other(e)))?;
    out.write_all(b"\n").map_err(Error::Io)
}

/// Вывод сцены `probe`: та же геометрия, что потом уйдёт в `fit`, но без
/// растра. `bezel_for(...).unwrap_or(m.bezel_mm)`: конфиг рамки приоритетнее
/// значения монитора, но монитор без записи в карте не должен печатать пустоту.
pub fn print_probe(layout: &Layout, out: &mut impl std::io::Write) -> Result<(), Error> {
    use std::fmt::Write as _;
    let mut s = String::new();
    writeln!(&mut s, "canvas   {}x{}", layout.width, layout.height).map_err(io_err)?;
    for m in &layout.monitors {
        let bezel = bezel_for(&layout.bezels, &m.name).unwrap_or(m.bezel_mm);
        writeln!(
            &mut s,
            "{:<8} {}x{} at {},{}   mm {:.1}x{:.1}   bezel {:.1} mm",
            m.name, m.w, m.h, m.x, m.y, m.mm_w, m.mm_h, bezel
        ).map_err(io_err)?;
    }
    out.write_all(s.as_bytes()).map_err(Error::Io)
}

#[derive(Serialize)]
struct JProbeMonitor {
    name: String,
    x: i32,
    y: i32,
    w: u32,
    h: u32,
    /// физические стороны панели, мм: та же пара, что печатает таблица
    mm: (f64, f64),
    /// рамка, применимая к панели: приоритет у карты `bezels` (ключ `"*"`
    /// тоже оттуда), значение поля — фолбэк монитора без записи
    bezel_mm: f64,
    px_per_mm: (Option<f64>, Option<f64>),
}

#[derive(Serialize)]
struct JProbe {
    canvas: JSize,
    desk: JDesk,
    monitors: Vec<JProbeMonitor>,
}

/// `probe --json` (§7): то же дерево, что у `fit --json`, но без растра.
///
/// Стол приходит аргументом, а не пересчитывается здесь:
/// `main::probe` уже позвал `desk_geometry` ради порядка проверок
/// §8, и второй вызов печатал бы геометрию, которую никто не
/// проверял. Деление плотности тот же guard, что у `fit --json`
/// (решение 104): нулевые или неконечные мм → `null`, а не правдоподобное
/// `0.0`.
pub fn print_probe_json(
    layout: &Layout,
    desk: &Desk,
    out: &mut impl std::io::Write,
) -> Result<(), Error> {
    let doc = JProbe {
        canvas: JSize {
            w: layout.width,
            h: layout.height,
        },
        desk: JDesk {
            left_mm: desk.left_mm,
            top_mm: desk.top_mm,
            width_mm: desk.width_mm,
            height_mm: desk.height_mm,
            panels: desk_panels(desk),
        },
        monitors: layout
            .monitors
            .iter()
            .map(|m| JProbeMonitor {
                bezel_mm: bezel_for(&layout.bezels, &m.name).unwrap_or(m.bezel_mm),
                name: m.name.clone(),
                x: m.x,
                y: m.y,
                w: m.w,
                h: m.h,
                mm: (m.mm_w, m.mm_h),
                px_per_mm: (density(m.w, m.mm_w), density(m.h, m.mm_h)),
            })
            .collect(),
    };
    serde_json::to_writer_pretty(&mut *out, &doc)
        .map_err(|e| Error::Io(std::io::Error::other(e)))?;
    out.write_all(b"\n").map_err(Error::Io)
}

#[cfg(test)]
mod tests {
    #![allow(clippy::unwrap_used, clippy::expect_used)]

    use super::*;
    use crate::desk::Desk;
    use crate::fit::{FillKind, FillSpec, Side};
    use crate::quality::Conflict;

    fn rc(text: &str) -> i32 {
        parse_bezels("--bezels", text).err().map(|e| e.rc()).unwrap_or(0)
    }

    /// `ConfigInvalid` обязан назвать флаг, а не молчать пустым путём
    /// (решение 105): `invalid config : ...` пользователь читает как
    /// «битый файл конфига», хотя сломано значение флага.
    fn flagged(err: Error, want: &str) {
        match err {
            Error::ConfigInvalid { path, .. } => assert_eq!(path, PathBuf::from(want)),
            other => panic!("ожидался ConfigInvalid, пришёл {other:?}"),
        }
    }

    #[test]
    fn parse_bezels_reads_the_documented_form() {
        let b = parse_bezels("--bezels", "HDMI-0=20,DP-2=5").expect("parses");
        assert_eq!(b.get("HDMI-0"), Some(&20.0));
        assert_eq!(b.get("DP-2"), Some(&5.0));
        assert_eq!(b.len(), 2);
        // пустая строка и хвостовая запятая — пустая карта, а не ошибка
        assert!(parse_bezels("--bezels", "").expect("parses").is_empty());
        assert!(parse_bezels("--bezels", " , ").expect("parses").is_empty());
    }

    #[rstest::rstest]
    #[case("HDMI-0=wide")]
    #[case("HDMI-0")]
    #[case("=20")]
    #[case("HDMI-0=nan")]
    #[case("HDMI-0=inf")]
    #[case("HDMI-0=1e999")]
    fn bad_bezel_strings_are_config_invalid(#[case] text: &str) {
        assert_eq!(rc(text), 3, "{text}");
    }

    #[test]
    fn parse_pair_accepts_negative_shift_and_rejects_junk() {
        assert_eq!(parse_pair("--shift", "-60,0").expect("parses"), (-60.0, 0.0));
        assert_eq!(parse_pair("--focus", "0.5, 0.5").expect("parses"), (0.5, 0.5));
        for bad_text in ["0.5", "a,b", "1,2,3", "nan,0", "inf,0"] {
            let err = parse_pair("--focus", bad_text).expect_err("rc 3");
            assert_eq!(err.rc(), 3, "{bad_text}");
            flagged(err, "--focus");
        }
    }

    #[test]
    fn anchor_of_maps_the_documented_gravity_set() {
        assert_eq!(anchor_of(None, None).expect("ok"), Anchor::Center);
        assert_eq!(anchor_of(None, Some("center")).expect("ok"), Anchor::Center);
        assert_eq!(anchor_of(None, Some("top")).expect("ok"), Anchor::Focus(0.5, 0.0));
        assert_eq!(
            anchor_of(None, Some("golden")).expect("ok"),
            Anchor::Focus(0.381_966, 0.381_966)
        );
        assert_eq!(anchor_of(None, Some("bottom")).err().unwrap().rc(), 3);
        assert_eq!(anchor_of(Some((0.25, 0.75)), None).expect("ok"), Anchor::Focus(0.25, 0.75));
    }

    /// Границы отрезка включительные, вне — rc 3 (§7). `Anchor::Focus` сам
    /// принимает любые конечные пары (R25), поэтому проверка живёт здесь.
    #[rstest::rstest]
    #[case((0.0, 0.0), 0)]
    #[case((1.0, 1.0), 0)]
    #[case((2.0, 0.0), 3)]
    #[case((0.0, -0.5), 3)]
    #[case((f64::NAN, 0.0), 3)]
    fn focus_outside_the_unit_interval_is_rejected(
        #[case] pair: (f64, f64),
        #[case] want: i32,
    ) {
        let got = anchor_of(Some(pair), None).err().map(|e| e.rc()).unwrap_or(0);
        assert_eq!(got, want, "{pair:?}");
    }

    #[test]
    fn check_number_guards_nan_and_zero_scale() {
        assert_eq!(check_number("threshold-mm", f64::NAN, false).err().unwrap().rc(), 3);
        assert_eq!(check_number("threshold-mm", f64::INFINITY, false).err().unwrap().rc(), 3);
        check_number("threshold-mm", 0.0, false).expect("нулевой порог легален");
        assert_eq!(check_number("preview-px-per-mm", 0.0, true).err().unwrap().rc(), 3);
        assert_eq!(check_number("preview-px-per-mm", -1.0, true).err().unwrap().rc(), 3);
        check_number("preview-px-per-mm", 4.0, true).expect("дефолт легален");
        // Имя флага в `path` — то же требование, что у разбора пар (решение 105).
        flagged(
            check_number("preview-px-per-mm", 0.0, true).expect_err("rc 3"),
            "--preview-px-per-mm",
        );
    }

    /// Имена в отчёте — один источник с флагом (решение 1): `--scrim auto`
    /// и `scrim: "auto"` в `--json` не могут разойтись.
    #[test]
    fn report_words_are_lowercase_and_stable() {
        assert_eq!(FillKind::Crossfade.to_string(), "crossfade");
        assert_eq!(FillKind::None.to_string(), "none");
        assert_eq!(Side::Left.to_string(), "left");
        assert_eq!(Scrim::Never.to_string(), "never");
        assert_eq!(Scrim::Force.to_string(), "force");
        assert_eq!(clap::ValueEnum::to_possible_value(&Fill::Patches).unwrap().get_name(), "patches");
        assert_eq!(clap::ValueEnum::to_possible_value(&Scrim::Auto).unwrap().get_name(), "auto");
    }

    /// Отчёт, у которого панель не получила ни пикселя, а зона иконок —
    /// ни измеряемого пикселя. Единственный экземпляр для двух проверок:
    /// `--json` и таблица обязаны расходиться только вместе.
    fn degenerate_report() -> Report {
        Report {
            canvas: (0, 0),
            desk: Desk {
                panels: vec![],
                left_mm: 0.0,
                top_mm: 0.0,
                width_mm: 0.0,
                height_mm: 0.0,
            },
            fits: vec![PanelFit {
                name: "ZERO".to_string(),
                src: crate::geom::RectF64::new(0.0, 0.0, 0.0, 0.0),
                dst: RectPx { x: 0, y: 0, w: 0, h: 0 },
                // panel_mm ненулевой: иначе `0/0` дало бы NaN, serde пишет из
                // NaN `null` и без guard'а, и assertion на `null` стал бы
                // пустой проверкой.
                panel_mm: (270.0, 340.0),
                fill: FillSpec {
                    present: crate::geom::RectF64::new(0.0, 0.0, 0.0, 0.0),
                    missing: vec![],
                    gap_mm: 0.0,
                    kind: FillKind::None,
                },
            }],
            zone: RectPx { x: 0, y: 0, w: 0, h: 0 },
            zone_host: "ZERO".to_string(),
            conflict: Conflict { pixels: 0, conflicts: 0, min_cr: f64::INFINITY },
            scrim: Scrim::Never,
            out: PathBuf::from("none.png"),
        }
    }

    /// Мотив guard'а делений — проверенный, а не заимствованный из брифа:
    /// `serde_json` 1.0.154 неконечный float пишет как `null` и не падает
    /// (src/ser.rs:169-175), поэтому отказ тут не `Error::Io`, а молчаливое
    /// `0.0` в поле плотности. Панель без пикселей — «не измерено», а не
    /// «измерено в ноль».
    #[test]
    fn json_serializes_a_degenerate_panel_instead_of_failing() {
        let rep = degenerate_report();
        let mut buf: Vec<u8> = Vec::new();
        print_json(&rep, &mut buf).expect("null вместо inf");
        let text = String::from_utf8(buf).expect("utf-8");
        let v: serde_json::Value = serde_json::from_str(&text).expect("читается обратно");
        assert_eq!(v["panels"][0]["px_per_mm"][0], serde_json::Value::Null);
        assert_eq!(v["panels"][0]["px_per_mm"][1], serde_json::Value::Null);
        assert_eq!(v["quality"]["min_cr"], serde_json::Value::Null);
        assert_eq!(v["quality"]["pct"], 0.0, "пустая зона даёт 0 %, а не NaN");
        assert_eq!(v["canvas"]["w"], 0, "канвас — объект (решение 4)");
    }

    /// Решение 107: «не измерено» в таблице и `null` в JSON — один вердикт,
    /// а не два независимо отформатированных числа. До фикса таблица
    /// печатала `min CR inf`, выдавая арифметический артефакт пустой зоны за
    /// результат замера.
    #[test]
    fn table_and_json_agree_that_an_empty_zone_is_not_measured() {
        let rep = degenerate_report();
        let mut json: Vec<u8> = Vec::new();
        print_json(&rep, &mut json).expect("json");
        let text = String::from_utf8(json).expect("utf-8");
        let v: serde_json::Value = serde_json::from_str(&text).expect("читается обратно");
        assert!(v["quality"]["min_cr"].is_null(), "в JSON пустая зона — null");
        let mut table: Vec<u8> = Vec::new();
        print_table(&rep, &mut table).expect("таблица");
        let got = String::from_utf8(table).expect("utf-8");
        assert!(got.contains("min CR not measured"), "таблица обязана сказать то же: {got}");
        assert!(!got.contains("inf"), "в таблице нет арифметического артефакта: {got}");
    }
}
