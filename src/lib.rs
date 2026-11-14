#![cfg_attr(test, allow(clippy::unwrap_used, clippy::expect_used))]

pub mod cli;
pub mod config;
pub mod desk;
pub mod error;
pub mod fill;
pub mod fit;
pub mod geom;
pub mod layout;
pub mod preview;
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
use crate::render::{Built, SynthCtx};
use crate::renderer::load_source;
use crate::synth::SynthConfig;

/// Настройки одного прохода рендера (спека, раздел 7): якорь, сдвиг в мм,
/// порог достройки поля и потолок апскейла. Значений по умолчанию у самого
/// типа нет — их задаёт CLI (Task 15) из флагов.
#[derive(Debug, Clone)]
pub struct Render {
    /// Путь тестовой фикстуры, и только.
    ///
    /// Боевой путь раскладку из этого поля НЕ читает: CLI (Task 15)
    /// разрешает её по приоритетам §7 (`--monitors` > живой `xrandr`,
    /// `--bezels` > `config.json` апстрима) и инжектит готовую `Layout`
    /// в [`fit_file`] и [`plan_with_layout`]. Так `--monitors`, `--config`
    /// и `xrandr` не могут разойтись с тем, что видит рендер.
    ///
    /// Поле осталось, потому что [`Render::authors_default`] и [`plan`]
    /// читают фикстуру авторов, и равенство двух путей закреплено тестом
    /// `plan_agrees_with_plan_with_layout`: если бы `monitors` превратился
    /// во второй никем не проверяемый источник геометрии, тест упал бы.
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
// `ValueEnum` прямо на рабочем типе (решение 1): `--fill` принимает те же
// варианты, что и библиотека, поэтому строка флага, строка отчёта и
// переопределение `kind_override` расходятся только вместе.
#[derive(Debug, Clone, Copy, PartialEq, Eq, clap::ValueEnum)]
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
/// добавляет к нему загрузку входа, холст и `render::build`.
pub fn render_with_layout(path: &Path, layout: &Layout, opts: &Render) -> Result<RgbaImage, Error> {
    Ok(render_core(path, layout, opts)?.canvas)
}

/// Ядро прохода: загрузка входа, план панелей, холст и `render::build` —
/// ровно то же, что делает [`render_with_layout`], но возвращает весь
/// [`Built`]: холст, тайлы панелей, план, стол, раскладку и прямоугольники
/// содержимого.
///
/// Это приватная функция, а не второй публичный вход: `fit_file` обязан
/// измерять зону иконок по ТОМУ ЖЕ растру, который уходит в файл, поэтому
/// пайплайн переиспользуется, а не копируется (R75). Вторая копия разъехалась бы с
/// первой при первой же правке, а захардкоженный в ней `SynthCtx::none()`
/// молча деградировал бы продуктовый путь (CLI из Task 15) с патч-синтеза на
/// crossfade, и ни один тест этого не заметил бы.
///
/// Возврат — [`Built`], а не пара `(холст, план)`: `fit_file` обязан рисовать
/// лист `--preview` по тому же одному проходу, что дал записанный кадр (R84).
/// Второй вызов конвейера ради одного только листа переиграл бы Lanczos на
/// обеих панелях и, когда в `PATH` найден `texture-synthesis`, запустил бы
/// внешний бинарь дважды (+17-95 с), а честнее от этого лист бы не стал.
fn render_core(
    path: &Path,
    layout: &Layout,
    opts: &Render,
) -> Result<Built, Error> {
    let src = load_source(path)?;
    let fits = plan_with_layout((src.width, src.height), layout, opts)?;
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
        // `synthesize` до последней вставки пикселей внутри `render::tiles`, а `bin`
        // сюда переезжает владением — клонировать его незачем.
        let work = synth::WorkDir::new("synth")?;
        render::build(
            &src.data,
            layout,
            &fits,
            opts.fill.kind_override(),
            &SynthCtx { bin: Some(bin), cfg, work: work.path() },
        )
    } else {
        // `SynthCtx::none()`: либо патчи не нужны вовсе, либо бинарь не найден
        // (спека §8) — в обоих случаях рука `Patches` остаётся каркасом
        // crossfade, а рабочий каталог создавать нечем.
        render::build(&src.data, layout, &fits, opts.fill.kind_override(), &SynthCtx::none())
    }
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
    /// Имя панели, на которой лежит зона иконок (`--icon-zone`). `None` —
    /// `auto`, то есть левая по канвасу панель (§6). Проверяется на cli, до
    /// всякой работы с растром: неизвестное имя — rc 3, а не тихий `auto`.
    pub icon_zone: Option<String>,
    /// `--allow-icon-conflict`: писать файл даже при нелегальном контрасте.
    pub allow_icon_conflict: bool,
    /// Куда положить лист предпросмотра (`--preview`). `None` — лист не
    /// рисуется вовсе, и второго файла на диске не появляется.
    pub preview: Option<PathBuf>,
    /// Пикселей на миллиметр в листе (спека §7: по умолчанию 4 px/мм).
    /// Читается только когда задан `preview`.
    pub preview_px_per_mm: f64,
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
    /// Панель, для которой посчитана `zone` — имя из раскладки. Без него
    /// вердикт «зона легальна» неотличим от «мы смотрели не туда» (R140).
    pub zone_host: String,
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
/// на диске. При rc 9 выходной файл не создаётся и не перезаписывается: если
/// по пути `out` уже лежал чужой кадр, он остаётся байт в байт, потому что
/// удалять пользовательский файл из-за собственной ошибки хуже, чем не
/// написать свой. Совет «попробуйте --scrim auto» из сообщения об ошибке при
/// этом остаётся честным: испорченного вывода за спиной пользователя нет.
///
/// Стол приходит из [`Built`], то есть посчитан до записи, и единственный
/// `Err` после того, как кадр лёг на диск, — файловая ошибка записи листа
/// (rc 5). Лист `--preview` пишется ПОСЛЕДНИМ: кадр, отвергнутый rc 9, не
/// должен оставлять двух файлов вместо нуля.
///
/// Растр приходит из [`render_core`], то есть из того же прохода, что и
/// [`render_with_layout`], вместе с настоящим синтезатором, если он найден:
/// измерять зону по растру, отличному от записываемого, смысла нет.
///
/// Лист рисуется по тайлам из [`Built`], то есть ДО `--scrim`: затемнение
/// меняет пиксели холста, а не геометрию, и задача листа — раскладка, а не
/// вердикт приёмки (спека §7).
pub fn fit_file(args: &FitArgs, layout: &Layout) -> Result<Report, Error> {
    let mut built = render_core(&args.input, layout, &args.opts)?;
    // R140: зона берётся не «у левого монитора», а у объявленного хоста.
    // Имя уже проверено на cli (rc 3), поэтому сюда доходит либо реальная
    // панель, либо `auto`.
    let Some(host) = layout::zone_host(layout, args.icon_zone.as_deref()) else {
        return Err(Error::GeometryUnavailable {
            reason: "layout has no monitors, so the icon zone cannot be defined".to_string(),
        });
    };
    let Some(zone) = layout::icon_zone_rect(layout, Some(&host.name)) else {
        return Err(Error::GeometryUnavailable {
            reason: format!("panel `{}` is outside the canvas, so it has no icon zone", host.name),
        });
    };
    let zone_host = host.name.clone();
    let conflict = quality::scrim(&mut built.canvas, zone, args.scrim, quality::MIN_CONTRAST);
    if !conflict.is_legible() && !args.allow_icon_conflict {
        // rc 9 ОБЯЗАН случиться до записи: спека §8, пункт rc 9
        return Err(Error::IconConflict { pct: conflict.pct(), min_cr: conflict.min_cr });
    }
    // Порядок важен: стол посчитан ещё в `render_core`, поэтому после `save`
    // остаётся только запись листа, и `Report` не собирается на полуразобранном
    // выводе (F6).
    let dims = (built.canvas.width(), built.canvas.height());
    built.canvas.save(&args.out).map_err(|e| Error::ImageEncode {
        path: args.out.clone(),
        reason: e.to_string(),
    })?;
    if let Some(path) = &args.preview {
        preview::desk_preview(&built, args.preview_px_per_mm)
            .save(path)
            .map_err(|e| Error::ImageEncode { path: path.clone(), reason: e.to_string() })?;
    }
    Ok(Report {
        canvas: dims,
        desk: built.desk,
        zone,
        zone_host,
        fits: built.fits,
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
/// только когда бинарь найден: при отсутствующем `texture-synthesis` `build`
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

    /// Боевой путь CLI — `plan_with_layout`: `main` разрешает
    /// раскладку ОДИН раз (`cli::resolve_layout`, с учётом `--bezels`)
    /// и передаёт готовую в `fit_file`. `plan` читает путь из
    /// `Render.monitors`, и если бы это поле жило отдельной логикой,
    /// расхождение было бы невидно тестам. Равенство побитовое:
    /// планы считают одни и те же функции, а не похожие.
    #[test]
    fn plan_agrees_with_plan_with_layout() {
        let opts = Render::authors_default();
        let layout = config::read_monitors(&opts.monitors).expect("фикстура авторов читается");
        let src = (1786_u32, 680_u32);
        let by_path = plan(src, &opts).expect("план по пути");
        let by_layout = plan_with_layout(src, &layout, &opts).expect("план по раскладке");
        assert_eq!(by_path, by_layout);
        assert_eq!(by_path.len(), layout.monitors.len(), "по одной записи на панель");
    }

    /// Вход под всю зону иконок: сплошной белый кадр 2000x870. Белой подписи
    /// такой фон даёт контраст ровно 1.0000, то есть 100 % конфликтных пикселей
    /// без синтезатора и без подгонки чисел — ровно то, что приёмка §10.1
    /// обязана отвергнуть.
    ///
    /// Размер входа на приёмку не влияет: метрика считается по зоне холста, а
    /// холст и зону даёт раскладка, а не вход (F3). Прежние 8930x3400 стоили
    /// 30.4 Мпикс на декод и запись PNG в каждом из трёх тестов. При
    /// `Anchor::TopLeft` и нулевом сдвиге cover-окно целиком лежит внутри
    /// кадра (окно 2000x761.47 при кадре 2000x870), поэтому поле `missing`
    /// пусто, достройка поля не нужна, а `SourceTooSmall` не возникает: нужный
    /// апскейл 1.6934 при потолке `allow_upscale` 2.0.
    ///
    /// Имя входа уникально на процесс и на тест (R76: три теста живут в одном
    /// бинаре и идут параллельно, общий путь дал бы чтение наполовину
    /// записанного PNG), чистится до записи и после всех проверок — как
    /// `stripe_source` в `tests/common/mod.rs` (R46).
    fn white_desk_source(out: &str) -> PathBuf {
        // Резерв по шагам: иначе `out` без расширения вернул бы имя целиком
        // после уже снятой приставки, то есть
        // `wallfit-white-wallfit-rc9.png` (F6).
        let stem = out.strip_prefix("wallfit-").unwrap_or(out);
        let stem = stem.strip_suffix(".png").unwrap_or(stem);
        let pid = std::process::id();
        let p = std::env::temp_dir().join(format!("wallfit-white-{pid}-{stem}.png"));
        let im = RgbaImage::from_pixel(2000, 870, image::Rgba([255, 255, 255, 255]));
        std::fs::remove_file(&p).ok();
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
            icon_zone: None,
            allow_icon_conflict: allow,
            preview: None,
            preview_px_per_mm: 4.0,
        }
    }

    /// Тот же конструктор с листом предпросмотра: имя листа уникально на
    /// процесс (R46), потому что `--preview` пишет ВТОРОЙ файл рядом с холстом.
    fn args_with_preview(out: &str, sheet: &str) -> FitArgs {
        let mut a = args(out, Scrim::Never, false);
        a.preview = Some(std::env::temp_dir().join(format!(
            "wallfit-preview-{}-{}",
            std::process::id(),
            sheet
        )));
        a
    }

    /// Убирает вход и выход теста (R46). Выход — всегда, включая rc 9: при
    /// отказе там ничего не лежит, и `.ok()` на отсутствующем файле молчит.
    /// Лист убирается тем же вызовом: при отказе его нет, `.ok()` молчит.
    fn cleanup(a: &FitArgs) {
        std::fs::remove_file(&a.input).ok();
        std::fs::remove_file(&a.out).ok();
        if let Some(p) = &a.preview {
            std::fs::remove_file(p).ok();
        }
    }

    /// Превью пишется ПОСЛЕ проверки rc 9: кадр, отвергнутый приёмкой, не
    /// имеет права оставить на диске два файла вместо нуля. Позитивная ветка
    /// того же теста закрепляет, что лист — это мм-полотно стола 3732x1520, а
    /// не холст 2944x1280.
    #[test]
    fn preview_is_written_only_after_acceptance_passes() {
        // M10: и `out`, и лист получают pid в имени — тест пишет два файла,
        // и оба обязаны быть уникальны на процесс (R46).
        let out = format!("wallfit-preview-{}-rc9.png", std::process::id());
        let a = args_with_preview(&out, "sheet.png");
        let sheet = a.preview.clone().expect("preview path");
        std::fs::remove_file(&a.out).ok();
        std::fs::remove_file(&sheet).ok();
        let layout = config::read_monitors(&a.opts.monitors).expect("layout");
        let err = fit_file(&a, &layout).expect_err("белые обои обязаны дать rc 9");
        assert_eq!(err.rc(), 9, "{err}");
        assert!(!a.out.exists(), "при rc 9 холста на диске нет");
        assert!(
            !sheet.exists(),
            "при rc 9 листа предпросмотра тоже нет: отказ не оставляет двух файлов"
        );
        // Тот же кадр, но конфликт разрешён явным флагом: обязаны появиться
        // и холст, и лист. `a` не чистим посреди теста: `cleanup` снимает и
        // входной файл, а второй прогон обязан читать ровно тот же вход.
        let allowed = FitArgs { allow_icon_conflict: true, ..a.clone() };
        fit_file(&allowed, &layout).expect("ok");
        assert!(allowed.out.exists(), "после приёмки холст записан");
        let sheet = allowed.preview.clone().expect("preview path");
        assert!(sheet.exists(), "после приёмки записан и лист");
        let im = image::open(&sheet).expect("лист открылся").to_rgba8();
        assert_eq!((im.width(), im.height()), (3732, 1520), "лист = стол плюс корпуса при 4 px/мм");
        cleanup(&allowed);
    }

    #[test]
    fn unreadable_zone_fails_before_the_file_exists() {
        let a = args("wallfit-rc9.png", Scrim::Never, false);
        std::fs::remove_file(&a.out).ok();
        let layout = config::read_monitors(&a.opts.monitors).expect("layout");
        let err = fit_file(&a, &layout).expect_err("must fail");
        assert_eq!(err.rc(), 9, "{err}");
        assert!(!a.out.exists(), "при rc 9 выходного файла быть не должно");
        cleanup(&a);
    }

    /// Вторая ветка того же rc 9 (F5): отказ обязан не трогать то, что уже
    /// лежит по пути `out`. Код файл не создаёт и не перезаписывает, а удалять
    /// чужой кадр из-за собственной ошибки было бы хуже, чем не написать свой.
    #[test]
    fn rc9_leaves_a_foreign_file_at_out_untouched() {
        let a = args("wallfit-rc9-keep.png", Scrim::Never, false);
        let mark = RgbaImage::from_pixel(1, 1, image::Rgba([255, 0, 255, 255]));
        mark.save(&a.out).expect("метка записана");
        let before = std::fs::read(&a.out).expect("метка прочитана");
        let layout = config::read_monitors(&a.opts.monitors).expect("layout");
        let err = fit_file(&a, &layout).expect_err("must fail");
        assert_eq!(err.rc(), 9, "{err}");
        let after = std::fs::read(&a.out).expect("чужой файл не пропал");
        assert_eq!(after, before, "при rc 9 чужой кадр по пути out не перезаписан");
        let got = image::open(&a.out).expect("открылась").to_rgba8();
        assert_eq!(got.get_pixel(0, 0).0, [255, 0, 255, 255], "содержимое метки цело");
        cleanup(&a);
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
        cleanup(&a);
    }

    #[test]
    fn allow_icon_conflict_downgrades_to_a_written_file() {
        let a = args("wallfit-allow.png", Scrim::Never, true);
        std::fs::remove_file(&a.out).ok();
        let layout = config::read_monitors(&a.opts.monitors).expect("layout");
        let rep = fit_file(&a, &layout).expect("ok");
        assert_eq!(rep.conflict.pct(), 100.0, "белый фон под всей зоной");
        assert!(a.out.exists());
        cleanup(&a);
    }
}
