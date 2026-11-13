//! Однопроходный конвейер рендера: одна интерполяция на панель.
//!
//! Апстрим (`engine.py:1107`) интерполировал дважды — пред-ресемпл всего
//! фотографии до `q = desk_scale()` пикселей/мм и затем `crop(box).resize(…,
//! BICUBIC)` на каждой панели. Здесь `panel_fits` уже отдаёт честные
//! миллиметровые окна, поэтому между `src` и `dst` стоит ровно один фильтр:
//! `imageops::crop_imm` по целочисленной версии `fill.present` +
//! `imageops::resize` ровно по размеру `content_rect` (при нулевом поле это и
//! есть весь `dst`) + вставка в `dst` через `renderer::paste_panel`, а не через
//! `imageops::overlay`: второй делает альфа-композицию с холстом, то есть
//! подмешивает чёрную подложку под
//! полупрозрачные пиксели фото, а панель обязана лежать непрозрачно и ровно
//! в свой `RectPx`.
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
//! поэтому поле не проходит ресемпл вторично.

use image::imageops::FilterType;
use image::RgbaImage;

use crate::error::Error;
use crate::fill;
use crate::fit::{FillKind, PanelFit};
use crate::geom::RectPx;
use crate::renderer::paste_panel;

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
/// есть `GeometryUnavailable` (rc 4), а не чёрный холст.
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
/// Пустой крой (`present` непустой, но округлённый до нуля колонок) остаётся
/// чёрным, как постановил Task 10: достраивать поле нечем, и `panel_patch`
/// возвращает непрозрачную чёрную панель целиком, не вызывая ни `resize`, ни
/// `extend` (R55). Раздувать размер содержимого до единицы здесь нельзя:
/// `resize` на пустом входе отдаёт прозрачный буфер, а не паникует.
pub fn panel_patch(src: &RgbaImage, fit: &PanelFit, kind: FillKind) -> Result<RgbaImage, Error> {
    let content = content_rect(fit).ok_or_else(|| Error::GeometryUnavailable {
        reason: format!(
            "panel {} needs source rect {:?}, which lies entirely outside the {}x{} image",
            fit.name,
            fit.src,
            src.width(),
            src.height()
        ),
    })?;
    let mut patch = RgbaImage::from_pixel(fit.dst.w, fit.dst.h, image::Rgba([0, 0, 0, 255]));
    let present = crop_src(src, fit);
    if present.width() == 0 || present.height() == 0 {
        return Ok(patch);
    }
    if content.w > 0 && content.h > 0 {
        let scaled = image::imageops::resize(&present, content.w, content.h, FilterType::Lanczos3);
        image::imageops::overlay(&mut patch, &scaled, i64::from(content.x), i64::from(content.y));
    }
    if kind != FillKind::None {
        fill::extend(&mut patch, content, kind);
    }
    Ok(patch)
}

/// Собирает холст: по одной интерполяции на панель, в порядке `fits`.
///
/// `fill` переопределяет вердикт `panel_fits` (`--fill`), `None` — рука из
/// плана. Панели пишутся по порядку `fits`, поэтому на пересечении последняя
/// перекрывает предыдущую. Проверки покрытия здесь нет намеренно:
/// пересечение панелей — ошибка раскладки, и ловит её Task 15.
pub fn compose(
    src: &RgbaImage,
    fits: &[PanelFit],
    mut canvas: RgbaImage,
    fill: Option<FillKind>,
) -> Result<RgbaImage, Error> {
    for fit in fits {
        let kind = fill.unwrap_or(fit.fill.kind);
        let patch = panel_patch(src, fit, kind)?;
        paste_panel(&mut canvas, &patch, fit.dst);
    }
    Ok(canvas)
}
