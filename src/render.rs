//! Однопроходный конвейер рендера: одна интерполяция на панель.
//!
//! Апстрим (`engine.py:1107`) интерполировал дважды — пред-ресемпл всего
//! фотографии до `q = desk_scale()` пикселей/мм и затем `crop(box).resize(…,
//! BICUBIC)` на каждой панели. Здесь `panel_fits` уже отдаёт честные
//! миллиметровые окна, поэтому между `src` и `dst` стоит ровно один фильтр:
//! `imageops::crop_imm` по целочисленной версии `fill.present` +
//! `imageops::resize` ровно по размеру `content_rect` (при нулевом поле это и
//! есть весь `dst`). Дальше работают ДВА разных вызова, и путать их нельзя:
//! `imageops::overlay` ставит интерполированное содержимое ВНУТРЬ тайла панели
//! (`panel_patch`), и именно поэтому полупрозрачный источник смешивается с
//! непрозрачной чёрной подложкой тайла, а не с холстом; `renderer::paste_panel`
//! копирует уже готовый тайл в холст как есть, без альфа-композиции, и именно
//! поэтому прозрачный тайл оставил бы в холсте дыры (мутация D Task 10), а
//! панель обязана лежать непрозрачно и ровно в свой `RectPx`.
//!
//! Выбран `imageops::resize` (`imageops/sample.rs:964`), а не
//! `DynamicImage::resize` (`images/dynimage.rs:875`): второй масштабирует
//! «внутри» указанного прямоугольника, сохраняя пропорции, и на анаморфных
//! осях HDMI-0 (3.793 x 3.765 px/мм) молча добавил бы letterbox внутри
//! панели, то есть снова разъехал бы шов в миллиметрах. Первый работает точно
//! по указанным размерам и принимает `&ImageBuffer`, а не `DynamicImage`.
//!
//! `crop_imm` (`imageops/mod.rs:56`) за границы не паникует, а усекает через
//! `crop_dimms`, поэтому усечение делаем сами до вызова: `crop_src` зажимает
//! начало в `[0, sw] x [0, sh]`, а ширину и высоту — в оставшийся остаток
//! источника. Без этого `crop_imm` молча укоротил бы патч, а `compose`
//! растянул бы его на всю панель, то есть сдвинул бы шов в миллиметрах.
//!
//! Достройка поля (спека, раздел 6) считается уже в пикселях панели, поверх
//! единственной интерполяции: `fill::extend` читает готовые пиксели патча,
//! поэтому поле не проходит ресемпл вторично. Пятая рука, `Patches`, тем же
//! правилом не пользуется — она отдаёт поле внешнему бинарю (`synth`) и
//! вставляет готовый ответ только пиксель в пиксель (`patches_arm`), а
//! содержимое панели синтезатору не показывается: на `texture-synthesis` 0.8.3
//! маска `--inpaint` известные пиксели в выход не переносит.

use image::imageops::FilterType;
use image::RgbaImage;

use crate::desk::{desk_geometry, Desk};
use crate::error::Error;
use crate::fill;
use crate::fit::{FillKind, PanelFit};
use crate::geom::RectPx;
use crate::layout::Layout;
use crate::renderer::paste_panel;
use crate::synth::{self, SynthConfig};
use std::path::{Path, PathBuf};

/// Что нужно руке `Patches`: бинарь, его настройки и рабочий каталог.
pub struct SynthCtx<'a> {
    pub bin: Option<PathBuf>,
    pub cfg: SynthConfig,
    pub work: &'a Path,
}

impl SynthCtx<'_> {
    /// Без синтезатора: рука `Patches` честно остаётся каркасом crossfade.
    ///
    /// `work` при `bin: None` не читается вовсе — `patches_arm` выходит на
    /// проверке бинаря раньше, чем трогает каталог, поэтому пустой путь здесь
    /// не ошибка, а единственное честное значение: несуществующего каталога
    /// у вызывающего нет.
    pub fn none() -> SynthCtx<'static> {
        SynthCtx {
            bin: None,
            cfg: SynthConfig::default(),
            work: Path::new(""),
        }
    }
}

/// Охват всех полос поля вне `content` внутри панели. `None`, если поля нет.
///
/// Охват собирается по четырём полосам (`union` из `geom`), а НЕ берётся
/// целиком `panel`: именно поэтому из ответа синтезатора потом берутся только
/// пиксели вне `content` — иначе реальные пиксели затёрлись бы синтетикой
/// (спека §6).
pub fn field_bbox(content: RectPx, panel: RectPx) -> Option<RectPx> {
    if content.x == 0
        && content.y == 0
        && content.right() == panel.w
        && content.bottom() == panel.h
    {
        return None;
    }
    let mut acc: Option<RectPx> = None;
    let mut push = |r: RectPx| {
        if r.w > 0 && r.h > 0 {
            acc = Some(acc.map_or(r, |a| a.union(r)));
        }
    };
    push(RectPx { x: 0, y: 0, w: content.x, h: panel.h });
    push(RectPx {
        x: content.right(),
        y: 0,
        w: panel.w.saturating_sub(content.right()),
        h: panel.h,
    });
    push(RectPx { x: 0, y: 0, w: panel.w, h: content.y });
    push(RectPx {
        x: 0,
        y: content.bottom(),
        w: panel.w,
        h: panel.h.saturating_sub(content.bottom()),
    });
    acc
}

/// Синтезирует поле панели и вставляет его в `patch`, не трогая содержимое.
/// Любой промах синтезатора — предупреждение в stderr и уже готовый каркас
/// crossfade (спека §8: кода возврата у синтезатора нет, раннер остаётся на
/// rc 0).
///
/// Вызывается только после того, как `panel_patch` положил в тайл
/// интерполированное содержимое, то есть на панели, у которой есть и колонки,
/// и строки реального источника: чёрную панель (R68) рука не видит — она
/// выходит из `panel_patch` до `extend`.
fn patches_arm(patch: &mut RgbaImage, content: RectPx, ctx: &SynthCtx<'_>) {
    let panel = RectPx { x: 0, y: 0, w: patch.width(), h: patch.height() };
    let Some(bbox) = field_bbox(content, panel) else {
        return;
    };
    let Some(bin) = ctx.bin.as_deref() else {
        eprintln!("wallfit: warning: texture-synthesis not found, field stays crossfade");
        return;
    };
    let example =
        image::imageops::crop_imm(patch, content.x, content.y, content.w, content.h).to_image();
    let px = u64::from(bbox.w) * u64::from(bbox.h);
    eprintln!(
        "wallfit: patch synthesis for {px} px, ~{} s at {} px/s (--threads {})",
        synth::eta_seconds(px, ctx.cfg.threads),
        synth::MEASURED_PX_PER_SEC,
        ctx.cfg.threads
    );
    let generated = match synth::synthesize(bin, &example, (bbox.w, bbox.h), ctx.cfg, ctx.work) {
        Ok(im) => im,
        Err(reason) => {
            eprintln!("wallfit: warning: patch synthesis failed ({reason}), field stays crossfade");
            return;
        }
    };
    for dy in 0..bbox.h {
        for dx in 0..bbox.w {
            let (x, y) = (bbox.x + dx, bbox.y + dy);
            let inside = x >= content.x
                && x < content.right()
                && y >= content.y
                && y < content.bottom();
            if !inside {
                patch.put_pixel(x, y, *generated.get_pixel(dx, dy));
            }
        }
    }
}

/// Реальная часть окна в пикселях источника -> точный crop, усечённый до
/// границ источника.
///
/// Счёт идёт по `fill.present`, а не по `src`: `src` может выходить за фото,
/// и именно для него `panel_fits` посчитал `present` как пересечение с
/// границами. Начало берётся вниз (`floor`), размер — округлением: вместе это
/// даёт до ~1.5 px погрешности на позицию и ширину окна, поэтому тест
/// непрерывности проверяет диапазон, а не ровно 379.
///
/// Округление размера не доводится до единицы. `present` — уже пересечение
/// окна с границами источника, поэтому его толщина меньше половины пикселя
/// означает ровно ноль колонок: патч шириной в 1 px растянулся бы на всю
/// панель (одна колонка источника вместо честной чёрной дыры), а при пустом
/// `present` нулевой крой с `.max(1.0)` разрастался бы до 1x1 и возвращал
/// прозрачный пиксель, лёгший на холст вместо чёрного. Вырожденный крой
/// остаётся пустым изображением, и `panel_patch` на такой панели пишет только
/// чёрную подложку.
///
/// `gap_mm` обязан считаться с этого же округлённого кроя, а не с сырого
/// `present` — усечение идёт по `floor` смещения и `round` размера, поэтому
/// из неокруглённого прямоугольника расхождение патча и дыры доходит до
/// пикселя на сторону.
///
/// Тайл возвращается В ПИКСЕЛЯХ ИСТОЧНИКА (R60), а не в пикселях содержимого
/// холста: `content_rect` считает тот же прямоугольник уже в пикселях холста,
/// и `panel_patch` растягивает крой ровно до него — отсюда одна интерполяция
/// на панель.
fn crop_src(src: &RgbaImage, fit: &PanelFit) -> RgbaImage {
    let (sw, sh) = (src.width(), src.height());
    let p = &fit.fill.present;
    let x = p.x.max(0.0).min(f64::from(sw)).floor() as u32;
    let y = p.y.max(0.0).min(f64::from(sh)).floor() as u32;
    let w = p.w.max(0.0).min(f64::from(sw - x)).round() as u32;
    let h = p.h.max(0.0).min(f64::from(sh - y)).round() as u32;
    if w == 0 || h == 0 {
        return RgbaImage::new(0, 0);
    }
    image::imageops::crop_imm(src, x, y, w, h).to_image()
}

/// Прямоугольник реального содержимого внутри панели, в пикселях холста.
/// `None` — окно панели целиком вне источника (экстремальный `--shift`), то
/// есть на этой панели рисовать нечего. Это НЕ ошибка сама по себе: rc 4
/// даёт только `compose`, когда содержимого не получила ни одна панель
/// (спека §5 шаг 3, §8 строка 4).
///
/// Размеры округляются БЕЗ `.max(1.0)` (R55): `crop_src` мог легально
/// округлить толщину провала до нуля колонок, а раздутая до единицы ширина
/// вызвала бы `imageops::resize` на пустом входе — тот возвращает прозрачный
/// буфер (`sample.rs:974-982` через `buffer_with_dimensions`, `buffer.rs:1249`),
/// а не паникует. Ноль здесь честный ответ «содержимого на панели нет».
pub fn content_rect(fit: &PanelFit) -> Option<RectPx> {
    let p = &fit.fill.present;
    if p.is_empty() || fit.src.w <= 0.0 || fit.src.h <= 0.0 {
        return None;
    }
    let sx = f64::from(fit.dst.w) / fit.src.w;
    let sy = f64::from(fit.dst.h) / fit.src.h;
    let raw = RectPx {
        x: ((p.x - fit.src.x) * sx).round().max(0.0) as u32,
        y: ((p.y - fit.src.y) * sy).round().max(0.0) as u32,
        w: (p.w * sx).round().max(0.0) as u32,
        h: (p.h * sy).round().max(0.0) as u32,
    };
    Some(raw.clamped_into(RectPx {
        x: 0,
        y: 0,
        w: fit.dst.w,
        h: fit.dst.h,
    }))
}

/// Тайл панели размером ровно `fit.dst`: одна интерполяция содержимого и
/// достройка поля поверх него.
///
/// Промах панели за источник больше не ошибка (R63): при пустом `content_rect`
/// либо пустом крое тайл остаётся непрозрачно чёрным целиком, как постановил
/// Task 10, и `panel_patch` выходит, не вызывая ни `resize`, ни `extend`.
/// Достраивать поле нечем, а весь рендер убивает только `compose`, когда ни у
/// одной панели не осталось ни одной колонки и ни одной строки содержимого.
/// Раздувать размер содержимого до
/// единицы здесь нельзя: `resize` на пустом входе отдаёт прозрачный буфер, а
/// не паникует (R55).
///
/// `Result` в сигнатуре остаётся по брифу Task 11 (блок Interfaces): ветка
/// «нет содержимого» больше не ошибка, но контракт ради неё вне раунда не
/// меняется, и `compose` по-прежнему вызывает `panel_patch` через `?`.
///
/// `ctx` нужен только руке `Patches` (Task 12): ранняя проверка «содержимого
/// нет» стоит ВЫЗОВА `patches_arm`, поэтому чёрная панель синтезатор не
/// видит вовсе (R68), а `SynthCtx::none()` оставляют поле каркасом crossfade.
pub fn panel_patch(
    src: &RgbaImage,
    fit: &PanelFit,
    kind: FillKind,
    ctx: &SynthCtx<'_>,
) -> Result<RgbaImage, Error> {
    let mut patch = RgbaImage::from_pixel(fit.dst.w, fit.dst.h, image::Rgba([0, 0, 0, 255]));
    let Some(content) = content_rect(fit) else {
        return Ok(patch);
    };
    let present = crop_src(src, fit);
    if present.width() == 0 || present.height() == 0 || content.is_empty() {
        return Ok(patch);
    }
    let scaled = image::imageops::resize(&present, content.w, content.h, FilterType::Lanczos3);
    image::imageops::overlay(&mut patch, &scaled, i64::from(content.x), i64::from(content.y));
    if kind != FillKind::None {
        fill::extend(&mut patch, content, kind);
        if kind == FillKind::Patches {
            patches_arm(&mut patch, content, ctx);
        }
    }
    Ok(patch)
}

/// Получила ли панель хоть одну колонку и хоть одну строку содержимого.
/// Критерий геометрический (тот же `floor`/`round`, что в `crop_src`, и
/// `content_rect`, а не растр), поэтому `compose` считает его до единого
/// вызова `resize` и без лишней копии кроя.
///
/// Проверки одного только `content_rect` мало (defect 1, фикс-раунд 2):
/// `panel_patch` красит панель целиком чёрной уже при пустом КРОЕ — когда
/// `round(present.w)` даёт ноль колонок, — а `content_rect` при `sx > 1`
/// остаётся непустым на этой дробной доле пикселя. Не считая крой, такая
/// панель проходила бы предикат, и если в подобном окне оказываются все
/// панели сразу, `compose` отдавал бы чёрный холст с rc 0 и без сообщения.
fn has_content(fit: &PanelFit) -> bool {
    let p = &fit.fill.present;
    // Те же округления размера, что делает `crop_src`: `present` по
    // построению есть пересечение окна с границами источника, поэтому зажим
    // `min(sw - x)` в нём не активен и достаточно округлённых `w`/`h`.
    p.w.round() >= 1.0
        && p.h.round() >= 1.0
        && content_rect(fit).is_some_and(|c| c.w > 0 && c.h > 0)
}

/// Что отдал один пиксельный проход: холст, тайлы панелей и прямоугольники
/// их содержимого. Все три вектора параллельны `fits` по индексу панели.
///
/// Приватный, а не часть API: потребитель — `compose` (нужен только холст) и
/// `build` (нужно всё), и оба получают его из одного места.
struct Tiles {
    canvas: RgbaImage,
    patches: Vec<RgbaImage>,
    content: Vec<Option<RectPx>>,
}

/// Собирает холст: по одной интерполяции на панель, в порядке `fits`.
///
/// Единственный владелец цикла вставки (R83): `compose` отдаёт из этого только
/// холст, `build` забирает ещё и тайлы с прямоугольниками содержимого, и
/// второй копии цикла в crate нет ни в одном из путей.
///
/// `fill` переопределяет вердикт `panel_fits` (`--fill`), `None` — рука из
/// плана. `ctx` прокидывается в `panel_patch` без изменений: синтезатору
/// нужны бинарь, его настройки и рабочий каталог, а не план панелей. Панели
/// пишутся по порядку `fits`, поэтому на пересечении последняя перекрывает
/// предыдущую. Проверки покрытия здесь нет намеренно: пересечение панелей —
/// ошибка раскладки, и ловит её Task 15.
///
/// `GeometryUnavailable` (rc 4) — тогда и только тогда, когда ни у одной
/// панели не осталось ни одной колонки и ни одной строки содержимого (R63,
/// defect 1 фикс-раунда 2): считается и непустота `content_rect`, и
/// непустота того же кроя, который `panel_patch` кладёт в тайл. Промах
/// одной панели при живой второй рендерится полностью: мёртвая остаётся
/// непрозрачно чёрной. Иначе `--shift` наружу (спека §5 шаг 1 его не
/// зажимает) убивал бы рендер на половине стола, а rc 4 по §8 строка 4
/// зарезервирован за отказом физической геометрии, а не за пользовательским
/// сдвигом. Но и обратная ошибка запрещена: если у всех панелей крой
/// округляется до нуля колонок при непустом `content_rect` (дробная доля
/// пикселя и `sx > 1`), инструмент выдал бы сплошное чёрное поле с rc 0 и
/// без сообщения.
fn tiles(
    src: &RgbaImage,
    fits: &[PanelFit],
    mut canvas: RgbaImage,
    fill: Option<FillKind>,
    ctx: &SynthCtx<'_>,
) -> Result<Tiles, Error> {
    if !fits.iter().any(has_content) {
        let need = fits
            .iter()
            .map(|f| format!("panel {} needs source rect {:?}", f.name, f.src))
            .collect::<Vec<_>>()
            .join("; ");
        return Err(Error::GeometryUnavailable {
            reason: format!(
                "none of the {} panels received content, so the desk would be solid black: {need}, which lie entirely outside the {}x{} image",
                fits.len(),
                src.width(),
                src.height()
            ),
        });
    }
    let mut patches = Vec::with_capacity(fits.len());
    let mut content = Vec::with_capacity(fits.len());
    for fit in fits {
        let kind = painted_kind(fill, fit.fill.kind);
        let patch = panel_patch(src, fit, kind, ctx)?;
        content.push(content_rect(fit));
        paste_panel(&mut canvas, &patch, fit.dst);
        patches.push(patch);
    }
    Ok(Tiles { canvas, patches, content })
}

/// Публичная тонкая обёртка над `tiles`: только холст, ровно как раньше.
///
/// Это публичная проекция `tiles`: в продукте вызовов у неё нет, единственный
/// вызов в crate — закрепляющий равенство тест
/// `compose_and_build_paint_the_same_canvas`, который сверяет её ответ с
/// `build(..).canvas` пиксель в пиксель. Внешнего потребителя у crate пока нет.
/// Сигнатура не менялась (R83); `mut` с параметра холста снят — это не часть
/// сигнатуры, а холст теперь переезжает в `tiles` владением. Утверждение брифа
/// про «все вызовы Task 10/11/12 остаются в силе» относилось к
/// `render_one`/`render_with_layout`/`content_rect`, а не к `compose` (M4).
/// Судьбу обёртки без вызовов решает общий просмотр ветки.
pub fn compose(
    src: &RgbaImage,
    fits: &[PanelFit],
    canvas: RgbaImage,
    fill: Option<FillKind>,
    ctx: &SynthCtx<'_>,
) -> Result<RgbaImage, Error> {
    Ok(tiles(src, fits, canvas, fill, ctx)?.canvas)
}

/// Один пиксельный проход целиком: холст плюс всё, чего на холсте не видно.
///
/// Поля параллельны по индексу панели: `patches[i]`, `content[i]` и
/// `fits[i]`/`desk.panels[i]` говорят об одной и той же панели. `patches` —
/// тайл размером ровно `fits[i].dst`, то есть буквально то, что видит экран,
/// а не усреднённый по холсту пиксель; `content` — прямоугольник содержимого
/// в пикселях панели (`None`, если поля нет). Превью (Task 14) рисуется именно
/// по этим тайлам и по `desk`/`layout`, потому что bounding box холста не
/// показывает ни корпуса, ни мёртвый зазор.
#[derive(Debug, Clone)]
pub struct Built {
    pub canvas: RgbaImage,
    /// тайл каждой панели размером `fits[i].dst` — то, что реально видит экран
    pub patches: Vec<RgbaImage>,
    pub fits: Vec<PanelFit>,
    pub desk: Desk,
    pub layout: Layout,
    /// прямоугольник содержимого в пикселях панели; `None`, если поля нет
    pub content: Vec<Option<RectPx>>,
}

/// Рука, которой панель реально красится: ручной `--fill` перекрывает вердикт
/// порога, без override остаётся вердикт (решение 103).
///
/// Одна формула на `tiles` и на штамп в `build`: отчёт и растр обязаны
/// расходиться только вместе, иначе `--json` и таблица печатали бы вердикт
/// геометрии там, где красил флаг (на `--fill mirror` — `crossfade`).
fn painted_kind(override_kind: Option<FillKind>, verdict: FillKind) -> FillKind {
    override_kind.unwrap_or(verdict)
}

/// Ровно один проход пиксельной части с результатом, из которого рисуют
/// предпросмотр (R83, R84).
///
/// `build` не пересобирает план и не читает конфиг: `fits` уже посчитаны в
/// `render_core`, а `desk` и `layout` нужны потребителю превью, поэтому
/// возвращаются наружу вместо второго `plan_with_layout` внутри (иначе о
/// одном и том же живало бы две записи). Сигнатура отличается от брифовой
/// именно поэтому: вход — растр, а не `SourceImage` (тестам не нужен файл),
/// рука достройки и `SynthCtx` — те же, что у `compose`.
///
/// Тесты подают `SynthCtx::none()` (R69): ни один тест не должен зависеть от
/// внешнего бинаря.
pub fn build(
    src: &RgbaImage,
    layout: &Layout,
    fits: &[PanelFit],
    fill: Option<FillKind>,
    ctx: &SynthCtx<'_>,
) -> Result<Built, Error> {
    let t = tiles(src, fits, crate::renderer::canvas(layout), fill, ctx)?;
    // `fits` в отчёте — те же панели, но с проставленной применённой рукой:
    // `Report.fits` строится отсюда, и и таблица, и `--json` называют ровно
    // то, что красило пиксель (решение 103). `FillPlan.missing` и `gap_mm`
    // не трогаются: провал геометрии честен и при ручной руке.
    let mut fits = fits.to_vec();
    for f in &mut fits {
        f.fill.kind = painted_kind(fill, f.fill.kind);
    }
    Ok(Built {
        canvas: t.canvas,
        patches: t.patches,
        fits,
        desk: desk_geometry(layout)?,
        layout: layout.clone(),
        content: t.content,
    })
}

#[cfg(test)]
mod tests {
    #![allow(clippy::unwrap_used, clippy::expect_used)]

    use super::*;
    use crate::layout::Monitor;
    use crate::{plan_with_layout, Fill, Render};
    use image::Rgba;
    use std::collections::BTreeMap;

    /// M4: `compose` остаётся публичной, хотя ни один вызов в crate её больше
    /// не трогает. Непроверенный публичный API гниёт молча: этот тест держит
    /// равенство `compose(..) == build(..).canvas` на крошечной одноэкранной
    /// раскладке, чтобы две руки не разъехались при первой же правке `tiles`.
    #[test]
    fn compose_and_build_paint_the_same_canvas() {
        let layout = Layout {
            width: 10,
            height: 10,
            monitors: vec![Monitor {
                name: "M".to_string(),
                x: 0,
                y: 0,
                w: 10,
                h: 10,
                mm_w: 10.0,
                mm_h: 10.0,
                bezel_mm: 0.0,
            }],
            bezels: BTreeMap::new(),
        };
        let src = RgbaImage::from_pixel(10, 10, Rgba([255, 255, 255, 255]));
        let opts = Render { fill: Fill::Mirror, ..Render::authors_default() };
        let fits = plan_with_layout((src.width(), src.height()), &layout, &opts).expect("план");
        let ctx = SynthCtx::none();
        // Переопределение руки (`--fill`) передаётся обеим вызовами одинаково:
        // сравниваются именно два прохода, а не два режима достройки.
        let fill = opts.fill.kind_override();
        let composed =
            compose(&src, &fits, crate::renderer::canvas(&layout), fill, &ctx).expect("compose");
        let built = build(&src, &layout, &fits, fill, &ctx).expect("build");
        assert_eq!(composed.dimensions(), built.canvas.dimensions(), "габарит холста");
        assert!(
            composed.pixels().zip(built.canvas.pixels()).all(|(a, b)| a == b),
            "публичная проекция tiles разошлась с build по пикселям"
        );
    }
}
