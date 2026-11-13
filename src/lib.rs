#![cfg_attr(test, allow(clippy::unwrap_used, clippy::expect_used))]

pub mod config;
pub mod desk;
pub mod error;
pub mod fill;
pub mod fit;
pub mod geom;
pub mod layout;
pub mod render;
pub mod renderer;
pub mod synth;

use std::path::{Path, PathBuf};

use image::RgbaImage;

use crate::desk::desk_geometry;
use crate::error::Error;
use crate::fit::{desk_fit, panel_fits, Anchor, FillKind, PanelFit};
use crate::layout::Layout;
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
    if let Some(bin) = bin {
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
    }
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
