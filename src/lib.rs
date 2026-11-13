#![cfg_attr(test, allow(clippy::unwrap_used, clippy::expect_used))]

pub mod config;
pub mod desk;
pub mod error;
pub mod fit;
pub mod geom;
pub mod layout;
pub mod render;
pub mod renderer;

use std::path::{Path, PathBuf};

use image::RgbaImage;

use crate::desk::desk_geometry;
use crate::error::Error;
use crate::fit::{desk_fit, panel_fits, Anchor};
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
/// Значение пока только переносится: рендер его не читает, вердикт считает
/// `panel_fits` по `gap_mm` и порогу, а потребление начинается в Task 11.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Fill {
    Auto,
    Mirror,
    Edge,
    Stretch,
    Crossfade,
    Patches,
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
/// Заведомо неполное состояние: при непустом `fill.missing` (часть панели вне
/// источника) патч усечён и растянут на весь `dst`, то есть непрерывность в
/// миллиметрах на этой панели не гарантирована до Task 11.
pub fn render_one(path: &Path, opts: &Render) -> Result<RgbaImage, Error> {
    let layout = config::read_monitors(&opts.monitors)?;
    render_with_layout(path, &layout, opts)
}

/// Тот же рендер по уже известной раскладке: без чтения файла конфигурации,
/// чтобы тесты геометрии могли подать собранную `Layout` напрямую.
///
/// При непустом `fill.missing` патч усечён и растянут на весь `dst`:
/// непрерывность в миллиметрах на такой панели не гарантирована до Task 11.
pub fn render_with_layout(path: &Path, layout: &Layout, opts: &Render) -> Result<RgbaImage, Error> {
    let src = load_source(path)?;
    let desk = desk_geometry(layout)?;
    let win = desk_fit((src.width, src.height), &desk, opts.anchor, opts.shift_mm, opts.allow_upscale)?;
    let fits = panel_fits(&win, &desk, opts.threshold_mm);
    let canvas = renderer::canvas(layout);
    Ok(render::compose(&src.data, &fits, canvas))
}

pub fn version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}
