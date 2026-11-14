#![cfg_attr(test, allow(clippy::unwrap_used, clippy::expect_used))]

pub mod config;
pub mod desk;
pub mod error;
pub mod fill;
pub mod fit;
pub mod geom;
pub mod layout;
pub mod quality;
pub mod render;
pub mod renderer;
pub mod synth;

use std::path::{Path, PathBuf};

use image::RgbaImage;

use crate::desk::desk_geometry;
use crate::error::Error;
use crate::fit::{desk_fit, panel_fits, Anchor, FillKind, PanelFit};
use crate::geom::RectPx;
use crate::layout::Layout;
use crate::quality::Scrim;
use crate::render::SynthCtx;
use crate::renderer::load_source;
use crate::synth::SynthConfig;

/// Настройки одного прохода рендера (спека, раздел 7): якорь, сдвиг в мм,
/// порог достройки поля и потолок апскейла. Значений по умолчанию у самого
/// типа нет — их задаёт CLI (Task 15) из флагов.
#[derive(Debug, Clone)]
pub struct Render {
    /// Файл `--monitors`, из которого берётся раскладка.
    pub monitors: PathBuf,
    /// Куда ставить окно внутри источника (`--anchor`, `--focus`).
    pub anchor: Anchor,
    /// `--shift` в миллиметрах стола, прибавляется к позиции окна после якоря.
    pub shift_mm: (f64, f64),
    /// `--threshold-mm`: до сколько мм провала ещё crossfade.
    pub threshold_mm: f64,
    /// `--allow-upscale`: потолок физического растяжения источника.
    pub allow_upscale: f64,
    /// Запрошенная стратегия достройки поля (`--fill`).
    pub fill: Fill,
    /// `--synthesizer`: явный путь к бинарю патч-синтеза. `None` — искать по
    /// `PATH` (`synth::discover`), и если там тоже пусто — поле остаётся
    /// каркасом crossfade с предупреждением в stderr при rc 0 (спека §8).
    pub synthesizer: Option<PathBuf>,
    /// `--seed`: зерно синтезатора.
    pub seed: u64,
    /// `--threads`: потоков синтезатору. 1 — детерминированный выход
    /// (специально дефолт: больше потоков — другой растр).
    pub threads: usize,
}

/// Стратегия достройки поля, запрошенная вызывающим (спека, раздел 6).
/// `Auto` оставляет вердикт `panel_fits` (он считает `gap_mm` и порог),
/// остальные руки переопределяют его через [`Fill::kind_override`].
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Fill {
    Auto,
    Mirror,
    Edge,
    Stretch,
    Crossfade,
    Patches,
}

impl Fill {
    /// `Auto` не переопределяет выбор по порогу, остальные руки — переопределяют.
    pub fn kind_override(self) -> Option<FillKind> {
        match self {
            Fill::Auto => None,
            Fill::Mirror => Some(FillKind::Mirror),
            Fill::Edge => Some(FillKind::Edge),
            Fill::Stretch => Some(FillKind::Stretch),
            Fill::Crossfade => Some(FillKind::Crossfade),
            Fill::Patches => Some(FillKind::Patches),
        }
    }
}

impl Render {
    /// Геометрия для тестов измерения непрерывности (тестовая поддержка, а
    /// НЕ дефолты CLI — их объявляет Task 15): раскладка автора из
    /// зафиксированной `tests/fixtures/layout.json`, нулевой сдвиг и якорь в
    /// левый верхний угол. При таком раскладе cover-окно совпадает с
    /// источником, поэтому `missing` пуст и достройка поля (Task 11) в
    /// измерении не участвует. Файл читается при вызове по пути из
    /// `CARGO_MANIFEST_DIR`, то есть конструктор годен только из дерева
    /// исходников.
    ///
    /// `threshold_mm = 60.0` и `allow_upscale = 2.0` — значения флагов
    /// `--threshold-mm` и `--allow-upscale` из спецификации, раздел 7.
    ///
    /// `synthesizer = None` означает поиск по `PATH`, то есть машинно-зависимое
    /// поведение. Тестам, которым настоящий синтезатор не нужен, этот путь
    /// обязан быть перебит заведомо несуществующим (см. `opts` в
    /// `tests/continuity.rs`), иначе прогон на машине с установленным
    /// `texture-synthesis` ждёт 17-95 с и меняет пиксели.
    pub fn authors_default() -> Self {
        Self {
            monitors: PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/layout.json"),
            anchor: Anchor::TopLeft,
            shift_mm: (0.0, 0.0),
            threshold_mm: 60.0,
            allow_upscale: 2.0,
            fill: Fill::Auto,
            synthesizer: None,
            seed: 0,
            threads: 1,
        }
    }
}

/// Сквозная точка входа: прочитать `--monitors`, собрать стол и отрендерить
/// фото на холст размером с bounding box раскладки. Коды ошибок — по таблице
/// спецификации, раздел 8 (3 конфиг, 4 геометрия, 5 декод, 6 ввод, 8 источник
/// мал).
///
/// Панель, у которой окно целиком вне источника (экстремальный `--shift`),
/// остаётся непрозрачно чёрной: рендер падает с `GeometryUnavailable` (rc 4)
/// только когда ни у одной панели не осталось ни одной колонки и ни одной
/// строки содержимого — с учётом округления кроя, а не только `content_rect`
/// (R63).
pub fn render_one(path: &Path, opts: &Render) -> Result<RgbaImage, Error> {
    let layout = config::read_monitors(&opts.monitors)?;
    render_with_layout(path, &layout, opts)
}

/// Тот же рендер по уже известной раскладке: без чтения файла конфигурации,
/// чтобы тесты геометрии могли подать собранную `Layout` напрямую.
///
/// Арифметика одна и та же, что у [`plan`]: рендер берёт `plan_with_layout` и
/// добавляет к нему загрузку входа, холст и `render::compose`.
pub fn render_with_layout(path: &Path, layout: &Layout, opts: &Render) -> Result<RgbaImage, Error> {
    Ok(render_core(path, layout, opts)?.0)
}

/// Ядро прохода: загрузка входа, план панелей, холст и `render::compose` —
/// ровно то же, что делает [`render_with_layout`], но вместе с растром
/// возвращает ещё и `Vec<PanelFit>`.
///
/// Это приватная функция, а не второй публичный вход: `fit_file` обязан
/// измерять зону иконок по ТОМУ ЖЕ растру, который уходит в файл, поэтому
/// пайплайн переиспользуется, а не копируется (R75). Вторая копия разъехалась бы с
/// первой при первой же правке, а захардкоженный в ней `SynthCtx::none()`
/// молча деградировал бы продуктовый путь (CLI из Task 15) с патч-синтеза на
/// crossfade, и ни один тест этого не заметил бы.
fn render_core(
    path: &Path,
    layout: &Layout,
    opts: &Render,
) -> Result<(RgbaImage, Vec<PanelFit>), Error> {
    let src = load_source(path)?;
    let fits = plan_with_layout((src.width, src.height), layout, opts)?;
    let canvas = renderer::canvas(layout);
    let override_bin = opts.synthesizer.as_deref();
    // Сначала ищем бинарь, и только с найденным создаём рабочий каталог: при
    // явном `--fill patches`, отсутствующем `texture-synthesis` и недоступном
    // на запись /tmp каталог дал бы rc 6 там, где спека §8 обещает
    // предупреждение и rc 0 (у синтезатора своего кода возврата нет).
    let bin = if needs_patches(&fits, opts) {
        synth::discover(override_bin)
    } else {
        None
    };
    let rendered = if let Some(bin) = bin {
        let cfg = SynthConfig { seed: opts.seed, threads: opts.threads };
        // Каталог объявлен внутри ветки и живёт до конца блока: он нужен
        // `synthesize` до последней вставки пикселей внутри `compose`, а `bin`
        // сюда переезжает владением — клонировать его незачем.
        let work = synth::WorkDir::new("synth")?;
        render::compose(
            &src.data,
            &fits,
            canvas,
            opts.fill.kind_override(),
            &SynthCtx { bin: Some(bin), cfg, work: work.path() },
        )
    } else {
        // `SynthCtx::none()`: либо патчи не нужны вовсе, либо бинарь не найден
        // (спека §8) — в обоих случаях рука `Patches` остаётся каркасом
        // crossfade, а рабочий каталог создавать нечем.
        render::compose(&src.data, &fits, canvas, opts.fill.kind_override(), &SynthCtx::none())
    };
    Ok((rendered?, fits))
}

/// Аргументы сквозного прогона «файл -> файл» с проверкой читаемости.
///
/// Отдельный тип, а не новые параметры `render_one`: `--scrim` и
/// `--allow-icon-conflict` меняют не геометрию растра, а вердикт приёмки
/// (спека §10.1), и тащить их в `Render` означало бы совать флаги приёмки в
/// настройки пиксельного прохода.
#[derive(Debug, Clone)]
pub struct FitArgs {
    /// Входное фото (`-i`).
    pub input: PathBuf,
    /// Куда положить готовый холст (`-o`).
    pub out: PathBuf,
    /// Настройки одного прохода: якорь, сдвиг, порог достройки, поле, зерно.
    pub opts: Render,
    /// Режим затемнения зоны иконок.
    pub scrim: Scrim,
    /// `--allow-icon-conflict`: писать файл даже при нелегальном контрасте.
    pub allow_icon_conflict: bool,
}

/// Вердикт прогона: что записали, по какой зоне считали читаемость и что в ней
/// стало после `--scrim`.
#[derive(Debug, Clone)]
pub struct Report {
    /// Размер холста — bounding box раскладки.
    pub canvas: (u32, u32),
    /// Стол в миллиметрах: нужен `--json` и предупреждениям про корпуса.
    pub desk: crate::desk::Desk,
    /// План панелей: что откуда вырезано и чем достроено.
    pub fits: Vec<PanelFit>,
    /// прямоугольник зоны иконок, по которому считается конфликт
    pub zone: RectPx,
    /// Замер читаемости ПОСЛЕ применения `scrim`.
    pub conflict: quality::Conflict,
    /// Каким режимом зона была тронута (или нет).
    pub scrim: Scrim,
    /// Куда реально записан файл.
    pub out: PathBuf,
}

/// Прогон «фото -> файл» с проверкой читаемости ДО записи.
///
/// Порядок здесь — часть контракта (спека §8, строка rc 9): растр собирается,
/// зона иконок затемняется согласно `--scrim`, и только если контраст белой
/// подписи легален — либо вызывающий явно разрешил конфликт — файл появляется
/// на диске. При rc 9 выходного файла нет вовсе: иначе `--set-wallpaper` из
/// Task 15 подхватил бы нечитаемые обои молча, а «попробуйте --scrim auto» из
/// сообщения об ошибке стало бы советом поверх уже испорченного вывода.
///
/// Растр приходит из [`render_core`], то есть из того же прохода, что и
/// [`render_with_layout`], вместе с настоящим синтезатором, если он найден:
/// измерять зону по растру, отличному от записываемого, смысла нет.
pub fn fit_file(args: &FitArgs, layout: &Layout) -> Result<Report, Error> {
    let (mut canvas, fits) = render_core(&args.input, layout, &args.opts)?;
    let zone = layout::icon_zone(layout).ok_or_else(|| Error::GeometryUnavailable {
        reason: "layout has no monitors, so the icon zone cannot be defined".to_string(),
    })?;
    let conflict = quality::scrim(&mut canvas, zone, args.scrim, quality::MIN_CONTRAST);
    if !conflict.is_legible() && !args.allow_icon_conflict {
        // rc 9 ОБЯЗАН случиться до записи: спека §8, пункт rc 9
        return Err(Error::IconConflict { pct: conflict.pct(), min_cr: conflict.min_cr });
    }
    canvas.save(&args.out).map_err(|e| Error::ImageEncode {
        path: args.out.clone(),
        reason: e.to_string(),
    })?;
    Ok(Report {
        canvas: (canvas.width(), canvas.height()),
        desk: desk_geometry(layout)?,
        zone,
        fits,
        conflict,
        scrim: args.scrim,
        out: args.out.clone(),
    })
}

/// Нужен ли вообще рабочий каталог синтезатора: явная рука `--fill patches`
/// или вердикт порога (`gap_mm > threshold_mm`) хотя бы на одной панели.
///
/// Предикат намеренно шире, чем «бинарь найден»: он отвечает только на вопрос
/// «искать ли бинарь вообще». Рабочий каталог создаётся уже после поиска и
/// только когда бинарь найден: при отсутствующем `texture-synthesis` `compose`
/// честно отдаёт каркас crossfade (спека §8, rc 0), и каталог ему для этого не
/// нужен вовсе.
pub fn needs_patches(fits: &[PanelFit], opts: &Render) -> bool {
    let explicit = opts.fill.kind_override() == Some(FillKind::Patches);
    explicit || fits.iter().any(|f| f.fill.kind == FillKind::Patches)
}

/// План панелей без растра: нужен `--json`, таблице в stdout и тестам
/// инвариантов.
pub fn plan(src: (u32, u32), opts: &Render) -> Result<Vec<PanelFit>, Error> {
    let layout = config::read_monitors(&opts.monitors)?;
    plan_with_layout(src, &layout, opts)
}

/// Тот же план по уже известной раскладке: без чтения файла конфигурации.
pub fn plan_with_layout(
    src: (u32, u32),
    layout: &Layout,
    opts: &Render,
) -> Result<Vec<PanelFit>, Error> {
    let desk = desk_geometry(layout)?;
    let win = desk_fit(src, &desk, opts.anchor, opts.shift_mm, opts.allow_upscale)?;
    Ok(panel_fits(&win, &desk, opts.threshold_mm))
}

pub fn version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}

#[cfg(test)]
mod tests {
    #![allow(clippy::unwrap_used, clippy::expect_used)]

    use super::*;
    use crate::quality::Scrim;
    use image::RgbaImage;

    /// Вход под всю зону иконок: сплошной белый кадр 8930x3400. Белой подписи
    /// такой фон даёт контраст ровно 1.0000, то есть 100 % конфликтных пикселей
    /// без синтезатора и без подгонки чисел — ровно то, что приёмка §10.1
    /// обязана отвергнуть.
    ///
    /// Имя входного файла выводится из имени выходного, а не одно на всех:
    /// тесты живут в одном тестовом бинаре и в nextest идут параллельно
    /// потоками, поэтому общий путь дал бы чтение наполовину записанного PNG
    /// (R76).
    fn white_desk_source(out: &str) -> PathBuf {
        let stem = out
            .strip_prefix("wallfit-")
            .unwrap_or(out)
            .strip_suffix(".png")
            .unwrap_or(out);
        let p = std::env::temp_dir().join(format!("wallfit-white-{stem}.png"));
        let im = RgbaImage::from_pixel(8930, 3400, image::Rgba([255, 255, 255, 255]));
        im.save(&p).expect("save");
        p
    }

    /// Синтезатор задаётся заведомо несуществующим путём: `authors_default`
    /// оставляет `None`, а это поиск по `PATH`, то есть машинно-зависимый
    /// прогон (R76). Для белых обоев он и не нужен: вердикт зоны иконок от
    /// достройки поля не зависит.
    fn args(out: &str, scrim: Scrim, allow: bool) -> FitArgs {
        let mut opts = Render::authors_default();
        opts.synthesizer = Some(PathBuf::from("/nonexistent/texture-synthesis"));
        FitArgs {
            input: white_desk_source(out),
            out: std::env::temp_dir().join(out),
            opts,
            scrim,
            allow_icon_conflict: allow,
        }
    }

    #[test]
    fn unreadable_zone_fails_before_the_file_exists() {
        let a = args("wallfit-rc9.png", Scrim::Never, false);
        std::fs::remove_file(&a.out).ok();
        let layout = config::read_monitors(&a.opts.monitors).expect("layout");
        let err = fit_file(&a, &layout).expect_err("must fail");
        assert_eq!(err.rc(), 9, "{err}");
        assert!(!a.out.exists(), "при rc 9 выходного файла быть не должно");
    }

    #[test]
    fn scrim_auto_makes_the_same_run_legal_and_writes() {
        let a = args("wallfit-auto.png", Scrim::Auto, false);
        std::fs::remove_file(&a.out).ok();
        let layout = config::read_monitors(&a.opts.monitors).expect("layout");
        let rep = fit_file(&a, &layout).expect("ok");
        assert!(rep.conflict.is_legible(), "pct {}", rep.conflict.pct());
        assert!(a.out.exists());
        assert_eq!(rep.canvas, (2944, 1280));
    }

    #[test]
    fn allow_icon_conflict_downgrades_to_a_written_file() {
        let a = args("wallfit-allow.png", Scrim::Never, true);
        std::fs::remove_file(&a.out).ok();
        let layout = config::read_monitors(&a.opts.monitors).expect("layout");
        let rep = fit_file(&a, &layout).expect("ok");
        assert_eq!(rep.conflict.pct(), 100.0, "белый фон под всей зоной");
        assert!(a.out.exists());
    }
}
