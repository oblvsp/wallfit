#![cfg_attr(test, allow(clippy::unwrap_used, clippy::expect_used))]

pub mod band;
pub mod cli;
pub mod config;
pub mod desk;
pub mod error;
pub mod fit;
pub mod geom;
pub mod layout;
pub mod preview;
pub mod render;
pub mod renderer;

use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};

use image::RgbaImage;

use crate::band::Band;
use crate::desk::desk_geometry;
use crate::error::Error;
use crate::fit::{desk_fit, panel_fits, Anchor, PanelFit};
use crate::layout::Layout;
use crate::render::Built;
use crate::renderer::load_source;

/// Настройки одного прохода рендера (спека, раздел 7): якорь, сдвиг в мм и
/// потолок апскейла. Значений по умолчанию у самого типа нет — их задаёт CLI
/// (Task 15) из флагов.
///
/// Порога достройки, руки достройки, зерна и числа потоков здесь больше нет:
/// 15.11 из продукта вырезаны все методы дорисовки поля, остались обрезка,
/// масштабирование и кадрирование (R156).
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
    /// `--mm-per-px`: явный масштаб мм/px вместо cover-правила по входному
    /// кадру. `None` — как всегда: `max(desk.width/src_w, desk.height/src_h)`.
    /// Нужен редактору, который знает выбранный пользователем масштаб: крупнее
    /// cover-числа он означает вырезанное из кадра окно, мельче — отказ rc 8,
    /// потому что стол не накрывается фото.
    pub mm_per_px: Option<f64>,
    /// `--allow-upscale`: потолок физического растяжения источника.
    pub allow_upscale: f64,
    /// Полоса под иконки на верхней панели (R165): ширина в мм, толщина линии
    /// в мм и два цвета — `None` значит «посчитать по кадру».
    ///
    /// В [`Render::authors_default`] полоса ВЫКЛЮЧЕНА, хотя дефолт флага в CLI —
    /// 40 мм: тесты кроя и непрерывности сверяют байты растра у верха панелей,
    /// и включённая полоса залила бы ровно те строки, которые они измеряют.
    /// Выключенная полоса — единственный способ подать такому тесту прежний
    /// кадр, поэтому `authors_default` обязан оставаться без неё.
    pub band: Band,
}

impl Render {
    /// Геометрия для тестов измерения непрерывности (тестовая поддержка, а
    /// НЕ дефолты CLI — их объявляет Task 15): раскладка автора из
    /// зафиксированной `tests/fixtures/layout.json`, нулевой сдвиг и якорь в
    /// левый верхний угол. При таком раскладе cover-окно совпадает с
    /// источником, поэтому измерение непрерывности идёт по настоящему содержимому
    /// обеих панелей. Файл читается при вызове по пути из
    /// `CARGO_MANIFEST_DIR`, то есть конструктор годен только из дерева
    /// исходников.
    ///
    /// `allow_upscale = 2.0` — значение флага `--allow-upscale` из
    /// спецификации, раздел 7.
    pub fn authors_default() -> Self {
        Self {
            monitors: PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/layout.json"),
            anchor: Anchor::TopLeft,
            shift_mm: (0.0, 0.0),
            mm_per_px: None,
            allow_upscale: 2.0,
            band: Band::disabled(),
        }
    }
}

/// Сквозная точка входа: прочитать `--monitors`, собрать стол и отрендерить
/// фото на холст размером с bounding box раскладки. Коды ошибок — по таблице
/// спецификации, раздел 8 (3 конфиг, 4 геометрия, 5 декод, 6 ввод, 8 источник
/// мал или кадр не накрывает стол).
///
/// Панель, у которой окно целиком вне источника (экстремальный `--shift`),
/// остаётся непрозрачно чёрной: рендер падает с `GeometryUnavailable` (rc 4)
/// только когда ни у одной панели не осталось ни одной колонки и ни одной
/// строки содержимого — с учётом округления кроя (R63).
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
/// [`Built`]: холст, тайлы панелей, план, стол и раскладку.
///
/// Это приватная функция, а не второй публичный вход: `fit_file` обязан рисовать
/// лист `--preview` по ТОМУ ЖЕ одному проходу, который дал записанный кадр
/// (R75, R84). Второй вызов конвейера ради одного только листа переиграл бы
/// Lanczos на обеих панелях.
///
/// Полоса (R165) ложится ПОСЛЕ `build` и ПОСЛЕ проверки покрытия: отказ rc 8
/// обязан означать «файла нет», а не «файла нет, но полоса посчитана». Рисует
/// она и на холст, и на тайл той же панели — лист `--preview` собирается из
/// тайлов, и расхождение двух картинок одного прогона поймал бы глаз.
fn render_core(path: &Path, layout: &Layout, opts: &Render) -> Result<Built, Error> {
    let src = load_source(path)?;
    // FIND-009: геометрия считается один раз и передаётся в `build`, а не
    // пересчитывается второй раз внутри него.
    let (desk, fits) = plan_with_desk((src.width, src.height), layout, opts)?;
    let mut built = render::build_with_desk(&src.data, layout, &fits, desk)?;
    band::paint(&mut built, &src.data, &opts.band);
    Ok(built)
}

/// Уникальный временный путь рядом с целью: атомарная запись не должна
/// сталкиваться с другим процессом/потоком (FIND-007).
pub(crate) fn atomic_temp_path(path: &Path) -> PathBuf {
    static TEMP_SEQ: AtomicU64 = AtomicU64::new(0);
    let seq = TEMP_SEQ.fetch_add(1, Ordering::Relaxed);
    let name = path
        .file_name()
        .map(|n| n.to_string_lossy().into_owned())
        .unwrap_or_else(|| "wallfit".to_string());
    let ext = path
        .extension()
        .and_then(|e| e.to_str())
        .unwrap_or("png");
    path.with_file_name(format!(
        ".{name}.tmp-{}-{seq}.{ext}",
        std::process::id()
    ))
}

fn save_image_atomic(image: &RgbaImage, path: &Path) -> Result<(), Error> {
    let tmp = atomic_temp_path(path);
    if let Err(err) = image.save(&tmp) {
        let _ = std::fs::remove_file(&tmp);
        return Err(Error::ImageEncode {
            path: path.to_path_buf(),
            reason: err.to_string(),
        });
    }
    if let Err(err) = std::fs::rename(&tmp, path) {
        let _ = std::fs::remove_file(&tmp);
        return Err(Error::ImageEncode {
            path: path.to_path_buf(),
            reason: err.to_string(),
        });
    }
    Ok(())
}

/// Аргументы сквозного прогона «файл -> файл».
#[derive(Debug, Clone)]
pub struct FitArgs {
    /// Входное фото (`-i`).
    pub input: PathBuf,
    /// Куда положить готовый холст (`-o`).
    pub out: PathBuf,
    /// Настройки одного прохода: якорь, сдвиг, масштаб, потолок апскейла.
    pub opts: Render,
    /// Куда положить лист предпросмотра (`--preview`). `None` — лист не
    /// рисуется вовсе, и второго файла на диске не появляется.
    pub preview: Option<PathBuf>,
    /// Пикселей на миллиметр в листе (спека §7: по умолчанию 4 px/мм).
    /// Читается только когда задан `preview`.
    pub preview_px_per_mm: f64,
}

/// Вердикт прогона: что записали и по какой геометрии.
#[derive(Debug, Clone)]
pub struct Report {
    /// Размер холста — bounding box раскладки.
    pub canvas: (u32, u32),
    /// Стол в миллиметрах: нужен `--json` и предупреждениям про корпуса.
    pub desk: crate::desk::Desk,
    /// План панелей: что откуда вырезано.
    pub fits: Vec<PanelFit>,
    /// Куда реально записан файл.
    pub out: PathBuf,
}

/// Прогон «фото -> файл».
///
/// Растр собирается и пишется, затем тем же прогоном рисуется лист
/// `--preview`. Отказа по читаемости нет вовсе: зона иконок и метрики
/// контраста вырезаны из продукта 15.11 (R156), поэтому у прогона осталось три
/// отказа — геометрия, декодирование и запись.
///
/// Стол приходит из [`Built`], то есть посчитан до записи, и единственный
/// `Err` после того, как кадр лёг на диск, — файловая ошибка записи листа
/// (rc 5). Лист `--preview` пишется ПОСЛЕДНИМ: при отказе на записи холста
/// второго файла на диске не появляется.
///
/// Лист рисуется по тайлам из [`Built`] — тот же один проход, что дал
/// записанный кадр (R84).
pub fn fit_file(args: &FitArgs, layout: &Layout) -> Result<Report, Error> {
    if let Some(path) = &args.preview {
        // FIND-008: один путь для холста и листа молча перезаписывал бы холст.
        if path == &args.out {
            return Err(Error::ConfigInvalid {
                path: PathBuf::from("--preview"),
                reason: "preview path must differ from --out".to_string(),
            });
        }
        crate::cli::check_preview_px_per_mm(args.preview_px_per_mm)?;
    }
    let built = render_core(&args.input, layout, &args.opts)?;
    let dims = (built.canvas.width(), built.canvas.height());
    // FIND-007: атомарная запись — прежний файл не усекается до кодирования.
    save_image_atomic(&built.canvas, &args.out)?;
    if let Some(path) = &args.preview {
        let sheet = preview::desk_preview(&built, args.preview_px_per_mm)?;
        save_image_atomic(&sheet, path)?;
    }
    Ok(Report { canvas: dims, desk: built.desk, fits: built.fits, out: args.out.clone() })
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
    Ok(plan_with_desk(src, layout, opts)?.1)
}

fn plan_with_desk(
    src: (u32, u32),
    layout: &Layout,
    opts: &Render,
) -> Result<(crate::desk::Desk, Vec<PanelFit>), Error> {
    let desk = desk_geometry(layout)?;
    let win =
        desk_fit(src, &desk, opts.anchor, opts.shift_mm, opts.allow_upscale, opts.mm_per_px)?;
    let fits = panel_fits(&win, &desk);
    Ok((desk, fits))
}

pub fn version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}

#[cfg(test)]
mod tests {
    #![allow(clippy::unwrap_used, clippy::expect_used)]

    use super::*;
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

    /// Вход под всю раскладку: сплошной белый кадр 2000x870. Размер входа
    /// подбирался под прежнюю приёмку зоны иконок и оставлен как есть — он
    /// дешёвый (1.7 Мпикс на декод и запись PNG) и при `Anchor::TopLeft` с
    /// нулевым сдвигом лежит внутри cover-окна целиком.
    ///
    /// Имя входа уникально на процесс и на тест (R76: тесты живут в одном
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

    fn args(out: &str) -> FitArgs {
        FitArgs {
            input: white_desk_source(out),
            out: std::env::temp_dir().join(out),
            opts: Render::authors_default(),
            preview: None,
            preview_px_per_mm: 4.0,
        }
    }

    /// Тот же конструктор с листом предпросмотра: имя листа уникально на
    /// процесс (R46), потому что `--preview` пишет ВТОРОЙ файл рядом с холстом.
    fn args_with_preview(out: &str, sheet: &str) -> FitArgs {
        let mut a = args(out);
        a.preview = Some(std::env::temp_dir().join(format!(
            "wallfit-preview-{}-{}",
            std::process::id(),
            sheet
        )));
        a
    }

    /// Убирает вход и выход теста (R46). Выход — всегда, включая случай
    /// отказа до записи: там ничего не лежит, и `.ok()` на отсутствующем
    /// файле молчит.
    /// Лист убирается тем же вызовом: при отказе его нет, `.ok()` молчит.
    fn cleanup(a: &FitArgs) {
        std::fs::remove_file(&a.input).ok();
        std::fs::remove_file(&a.out).ok();
        if let Some(p) = &a.preview {
            std::fs::remove_file(p).ok();
        }
    }

    /// Превью пишется тем же прогоном, что и холст: двух файлов нужно
    /// добиваться одним вызовом. Позитивная ветка закрепляет, что лист — это
    /// мм-полотно стола 3732x1520, а не холст 2944x1280.
    #[test]
    fn preview_and_canvas_are_written_by_one_run() {
        // M10: и `out`, и лист получают pid в имени — тест пишет два файла,
        // и оба обязаны быть уникальны на процесс (R46).
        let out = format!("wallfit-preview-{}-zone.png", std::process::id());
        let a = args_with_preview(&out, "sheet.png");
        let sheet = a.preview.clone().expect("preview path");
        std::fs::remove_file(&a.out).ok();
        std::fs::remove_file(&sheet).ok();
        let layout = config::read_monitors(&a.opts.monitors).expect("layout");
        let rep = fit_file(&a, &layout).expect("ok");
        assert_eq!(rep.canvas, (2944, 1280), "холст = bounding box раскладки");
        assert!(a.out.exists(), "холст записан");
        assert!(sheet.exists(), "лист записан тем же прогоном");
        let im = image::open(&sheet).expect("лист открылся").to_rgba8();
        assert_eq!((im.width(), im.height()), (3732, 1520), "лист = стол плюс корпуса при 4 px/мм");
        cleanup(&a);
    }

    /// По пути `out` не должно оставаться чужого содержимого: прогон пишет
    /// ровно наш кадр целиком.
    #[test]
    fn written_canvas_replaces_a_foreign_file_at_out() {
        let a = args("wallfit-overwrite.png");
        let mark = RgbaImage::from_pixel(1, 1, image::Rgba([255, 0, 255, 255]));
        mark.save(&a.out).expect("метка записана");
        let layout = config::read_monitors(&a.opts.monitors).expect("layout");
        fit_file(&a, &layout).expect("ok");
        let got = image::open(&a.out).expect("открылась").to_rgba8();
        assert_eq!((got.width(), got.height()), (2944, 1280), "чужой кадр заменён нашим");
        assert_ne!(got.get_pixel(0, 0).0, [255, 0, 255, 255], "метки на холсте нет");
        cleanup(&a);
    }

    /// Кадр, который не накрывает стол, обязан отказать ДО всякой записи:
    /// путь `-o` с чужим файлом остаётся нетронутым.
    #[test]
    fn an_uncoverable_framing_writes_nothing() {
        let mut a = args("wallfit-refuse.png");
        // 0.4 мм/px мельче cover-числа кадра 2000x870 (893/2000 = 0.4465),
        // то есть окно 2232 px шире фото
        a.opts.mm_per_px = Some(0.4);
        let mark = RgbaImage::from_pixel(1, 1, image::Rgba([255, 0, 255, 255]));
        mark.save(&a.out).expect("метка записана");
        let layout = config::read_monitors(&a.opts.monitors).expect("layout");
        let e = fit_file(&a, &layout).expect_err("кадр не накрывает стол");
        assert_eq!(e.rc(), 8, "{e}");
        assert_eq!(
            image::open(&a.out).expect("чужой кадр цел").to_rgba8().get_pixel(0, 0).0,
            [255, 0, 255, 255],
            "отказ ничего не перезаписал"
        );
        cleanup(&a);
    }
}
