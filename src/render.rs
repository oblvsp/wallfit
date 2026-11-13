//! Однопроходный конвейер рендера: одна интерполяция на панель.
//!
//! Апстрим (`engine.py:1107`) интерполировал дважды — пред-ресемпл всего
//! фотографии до `q = desk_scale()` пикселей/мм и затем `crop(box).resize(…,
//! BICUBIC)` на каждой панели. Здесь `panel_fits` уже отдаёт честные
//! миллиметровые окна, поэтому между `src` и `dst` стоит ровно один фильтр:
//! `imageops::crop_imm` по целочисленной версии `fill.present` +
//! `imageops::resize` ровно по размеру `dst` + вставка в `dst` через
//! `renderer::paste_panel`, а не через `imageops::overlay`: overlay делает
//! альфа-композицию с холстом, то есть подмешивает чёрную подложку под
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

use image::imageops::FilterType;
use image::RgbaImage;

use crate::fit::PanelFit;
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
/// `missing` здесь пока не достраивается (Task 11): при непустом поле патч
/// короче панели, и `compose` растянет его на весь `dst`.
fn crop_src(src: &RgbaImage, fit: &PanelFit) -> RgbaImage {
    let (sw, sh) = (src.width(), src.height());
    let p = &fit.fill.present;
    let x = p.x.max(0.0).min(f64::from(sw)).floor() as u32;
    let y = p.y.max(0.0).min(f64::from(sh)).floor() as u32;
    let w = p.w.max(0.0).min(f64::from(sw - x)).round().max(1.0) as u32;
    let h = p.h.max(0.0).min(f64::from(sh - y)).round().max(1.0) as u32;
    image::imageops::crop_imm(src, x, y, w, h).to_image()
}

/// Собирает холст: по одной интерполяции на панель, в порядке `fits`.
pub fn compose(src: &RgbaImage, fits: &[PanelFit], mut canvas: RgbaImage) -> RgbaImage {
    for fit in fits {
        let patch = crop_src(src, fit);
        let scaled = image::imageops::resize(&patch, fit.dst.w, fit.dst.h, FilterType::Lanczos3);
        paste_panel(&mut canvas, &scaled, fit.dst);
    }
    canvas
}
