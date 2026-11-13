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

use std::path::{Path, PathBuf};

use image::RgbaImage;

use crate::desk::desk_geometry;
use crate::error::Error;
use crate::fit::{desk_fit, panel_fits, Anchor, FillKind, PanelFit};
use crate::layout::Layout;
use crate::renderer::load_source;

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
    pub fn authors_default() -> Self {
        Self {
            monitors: PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/layout.json"),
            anchor: Anchor::TopLeft,
            shift_mm: (0.0, 0.0),
            threshold_mm: 60.0,
            allow_upscale: 2.0,
            fill: Fill::Auto,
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
    render::compose(&src.data, &fits, canvas, opts.fill.kind_override())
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
