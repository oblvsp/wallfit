//! Однопроходный конвейер рендера: одна интерполяция на панель.
//!
//! Апстрим (`engine.py:1107`) интерполировал дважды — пред-ресемпл всего
//! фотографии до `q = desk_scale()` пикселей/мм и затем `crop(box).resize(…,
//! BICUBIC)` на каждой панели. Здесь `panel_fits` уже отдаёт честные
//! миллиметровые окна, поэтому между `src` и `dst` стоит ровно один фильтр:
//! `imageops::crop_imm` по целочисленной версии окна панели +
//! `imageops::resize` ровно по размеру `fit.dst`. Дальше работают ДВА разных
//! вызова, и путать их нельзя: `crop_src` берёт из фото столбцы и строки этой
//! панели, `renderer::paste_panel` копирует уже готовый тайл в холст как есть,
//! без альфа-композиции, и именно поэтому прозрачный тайл оставил бы в холсте
//! дыры (мутация D Task 10), а панель обязана лежать непрозрачно и ровно в
//! свой `RectPx`.
//!
//! Выбран `imageops::resize` (`imageops/sample.rs:964`), а не
//! `DynamicImage::resize` (`images/dynimage.rs:875`): второй масштабирует
//! «внутри» указанного прямоугольника, сохраняя пропорции, и на анаморфных
//! осях портретной панели 1024x1280 на 270x340 мм (3.793 x 3.765 px/мм) молча
//! добавил бы letterbox внутри панели, то есть снова разъехал бы шов в
//! миллиметрах. Первый работает точно
//! по указанным размерам и принимает `&ImageBuffer`, а не `DynamicImage`.
//!
//! `crop_imm` (`imageops/mod.rs:56`) за границы не паникует, а усекает через
//! `crop_dimms`, поэтому усечение делаем сами до вызова: `crop_src` зажимает
//! начало в `[0, sw] x [0, sh]`, а ширину и высоту — в оставшийся остаток
//! источника. Без этого `crop_imm` молча укоротил бы патч, а `resize`
//! растянул бы его на всю панель, то есть сдвинул бы шов в миллиметрах.
//!
//! Достройки поля здесь больше нет (R156): `desk_fit` отказывает кадрированию,
//! при котором стол не накрывается фото (rc 8), поэтому окно каждой панели
//! лежит внутри источника с точностью до половины пикселя, и рисовать в дырах
//! нечем — ни crossfade, ни патч-синтеза, ни зеркала.

use image::imageops::FilterType;
use image::RgbaImage;

use crate::desk::{desk_geometry, Desk};
use crate::error::Error;
use crate::fit::PanelFit;
use crate::geom::RectF64;
use crate::layout::Layout;
use crate::renderer::paste_panel;

/// Реальная часть окна панели в пикселях источника -> точный crop, усечённый
/// до границ источника.
///
/// Счёт идёт по пересечению `fit.src` с кадром: `--focus` вне `[0,1]` и
/// крайний `--shift` уже отвергнуты `desk_fit` (rc 8), но само окно считается
/// через `floor` начала и `round` размера, поэтому его край обязано расходиться
/// с границей кадра на единицы ulp и до половины пикселя. Без усечения
/// `crop_imm` молча укоротил бы патч, а `resize` растянул бы его на всю
/// панель, то есть сдвинул бы шов в миллиметрах.
///
/// Начало берётся вниз (`floor`), размер — округлением: вместе это даёт до
/// ~1.5 px погрешности на позицию и ширину окна, поэтому тест непрерывности
/// проверяет диапазон, а не ровно 379.
///
/// Округление размера не доводится до единицы. Пропорция `present` меньше
/// половины пикселя означает ровно ноль колонок: патч шириной в 1 px
/// растянулся бы на всю панель (одна колонка источника вместо честного
/// вырожденного окна), а `resize` на пустом входе возвращает прозрачный буфер
/// (`sample.rs:974-982` через `buffer_with_dimensions`, `buffer.rs:1249`), а не
/// паникует. Вырожденный крой остаётся пустым изображением, и `panel_patch`
/// на такой панели пишет только чёрную подложку.
fn crop_src(src: &RgbaImage, fit: &PanelFit) -> RgbaImage {
    let (sw, sh) = (src.width(), src.height());
    let frame = RectF64::new(0.0, 0.0, f64::from(sw), f64::from(sh));
    let p = fit.src.intersection(&frame);
    let x = p.x.max(0.0).min(f64::from(sw)).floor() as u32;
    let y = p.y.max(0.0).min(f64::from(sh)).floor() as u32;
    let w = p.w.max(0.0).min(f64::from(sw - x)).round() as u32;
    let h = p.h.max(0.0).min(f64::from(sh - y)).round() as u32;
    if w == 0 || h == 0 {
        return RgbaImage::new(0, 0);
    }
    image::imageops::crop_imm(src, x, y, w, h).to_image()
}

/// Тайл панели размером ровно `fit.dst`: одна интерполяция её окна.
///
/// Промах панели за источник больше не ошибка (R63): при пустом крое тайл
/// остаётся непрозрачно чёрным целиком, как постановил Task 10, и вызывающий
/// выходит, не трогая `resize`. Достраивать поле нечем, а весь рендер убивает
/// только `build`, когда ни у одной панели не осталось ни одной колонки и ни
/// одной строки содержимого.
fn panel_patch(crop: &RgbaImage, fit: &PanelFit) -> RgbaImage {
    if crop.width() == 0 || crop.height() == 0 {
        return RgbaImage::from_pixel(fit.dst.w, fit.dst.h, image::Rgba([0, 0, 0, 255]));
    }
    image::imageops::resize(crop, fit.dst.w, fit.dst.h, FilterType::Lanczos3)
}

/// Что отдал один пиксельный проход: холст и тайлы панелей. Вектор тайлов
/// параллелен `fits` по индексу панели.
///
/// Приватный, а не часть API: единственный потребитель — `build`.
struct Tiles {
    canvas: RgbaImage,
    patches: Vec<RgbaImage>,
}

/// Собирает холст: по одной интерполяции на панель, в порядке `fits`.
///
/// Единственный владелец цикла вставки (R83): второй копии этого цикла в
/// crate нет ни в одном из путей. Панели пишутся по порядку `fits`, поэтому на
/// пересечении последняя перекрывает предыдущую. Проверки покрытия здесь нет
/// намеренно: пересечение панелей — ошибка раскладки, и ловит её Task 15.
///
/// `GeometryUnavailable` (rc 4) — тогда и только тогда, когда ни у одной
/// панели не осталось ни одной колонки и ни одной строки содержимого (R63,
/// defect 1 фикс-раунда 2): считается непустота того же кроя, который
/// `panel_patch` кладёт в тайл, а не только геометрии окна. Промах одной
/// панели при живой второй рендерится полностью: мёртвая остаётся непрозрачно
/// чёрной. Иначе `--shift` наружу убивал бы рендер на половине стола, а rc 4
/// по §8 строка 4 зарезервирован за отказом физической геометрии. Но и
/// обратная ошибка запрещена: если у всех панелей крой округляется до нуля
/// колонок, инструмент выдал бы сплошное чёрное поле с rc 0 и без сообщения.
fn tiles(src: &RgbaImage, fits: &[PanelFit], mut canvas: RgbaImage) -> Result<Tiles, Error> {
    let crops: Vec<RgbaImage> = fits.iter().map(|f| crop_src(src, f)).collect();
    if crops.iter().all(|c| c.width() == 0 || c.height() == 0) {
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
    for (fit, crop) in fits.iter().zip(crops) {
        let patch = panel_patch(&crop, fit);
        paste_panel(&mut canvas, &patch, fit.dst);
        patches.push(patch);
    }
    Ok(Tiles { canvas, patches })
}

/// Ровно один проход пиксельной части с результатом, из которого рисуют
/// предпросмотр (R83, R84).
///
/// `build` не пересобирает план и не читает конфиг: `fits` уже посчитаны в
/// `render_core`, а `desk` и `layout` нужны потребителю превью, поэтому
/// возвращаются наружу вместо второго `plan_with_layout` внутри (иначе о
/// одном и том же живало бы две записи).
///
/// `patches[i]` — тайл размером ровно `fits[i].dst`, то есть буквально то,
/// что видит экран, а не усреднённый по холсту пиксель. Превью (Task 14)
/// рисуется именно по этим тайлам и по `desk`/`layout`, потому что bounding
/// box холста не показывает ни корпуса, ни мёртвый зазор.
#[derive(Debug, Clone)]
pub struct Built {
    pub canvas: RgbaImage,
    /// тайл каждой панели размером `fits[i].dst` — то, что реально видит экран
    pub patches: Vec<RgbaImage>,
    pub fits: Vec<PanelFit>,
    pub desk: Desk,
    pub layout: Layout,
}

pub fn build(
    src: &RgbaImage,
    layout: &Layout,
    fits: &[PanelFit],
) -> Result<Built, Error> {
    let desk = desk_geometry(layout)?;
    build_with_desk(src, layout, fits, desk)
}

/// То же, что `build`, но с уже посчитанным столом (FIND-009).
pub(crate) fn build_with_desk(
    src: &RgbaImage,
    layout: &Layout,
    fits: &[PanelFit],
    desk: Desk,
) -> Result<Built, Error> {
    // Потолок холста до аллокации (FIND-001): путь в обход config::validate
    // (библиотека/редактор) иначе просит `RgbaImage::from_pixel` десятки
    // гигабайт и падает OOM вместо rc 4.
    if layout.width > crate::config::MAX_CANVAS_SIDE
        || layout.height > crate::config::MAX_CANVAS_SIDE
        || u64::from(layout.width) * u64::from(layout.height)
            > crate::config::MAX_CANVAS_PIXELS
    {
        return Err(Error::GeometryUnavailable {
            reason: format!(
                "canvas {}x{} exceeds limit (side <= {}, area <= {} px)",
                layout.width,
                layout.height,
                crate::config::MAX_CANVAS_SIDE,
                crate::config::MAX_CANVAS_PIXELS
            ),
        });
    }
    let t = tiles(src, fits, crate::renderer::canvas(layout))?;
    Ok(Built {
        canvas: t.canvas,
        patches: t.patches,
        fits: fits.to_vec(),
        desk,
        layout: layout.clone(),
    })
}

#[cfg(test)]
mod tests {
    #![allow(clippy::unwrap_used, clippy::expect_used)]

    use super::*;
    use crate::fit::{desk_fit, panel_fits, Anchor};

    fn layout() -> Layout {
        Layout {
            width: 2944,
            height: 1280,
            monitors: vec![
                crate::layout::Monitor {
                    name: "HDMI-0".into(),
                    x: 0,
                    y: 0,
                    w: 1024,
                    h: 1280,
                    mm_w: 270.0,
                    mm_h: 340.0,
                    bezel_mm: 20.0,
                    top_mm: None,
                },
                crate::layout::Monitor {
                    name: "DP-2".into(),
                    x: 1024,
                    y: 200,
                    w: 1920,
                    h: 1080,
                    mm_w: 598.0,
                    mm_h: 336.0,
                    bezel_mm: 5.0,
                    top_mm: None,
                },
            ],
            bezels: std::collections::BTreeMap::new(),
        }
    }

    /// Чёрный тайл вырожденной панели обязан быть непрозрачным: `paste_panel`
    /// копирует его в холст как есть, и прозрачная подложка оставила бы в
    /// холсте дыры вместо картинки (мутация D Task 10).
    #[test]
    fn a_degenerate_crop_gives_an_opaque_black_tile() {
        let l = layout();
        let desk = desk_geometry(&l).expect("стол");
        let fit = &panel_fits(
            &desk_fit((8930, 3400), &desk, Anchor::TopLeft, (0.0, 0.0), 9.0, None).expect("окно"),
            &desk,
        )[0];
        let patch = panel_patch(&RgbaImage::new(0, 0), fit);
        assert_eq!((patch.width(), patch.height()), (fit.dst.w, fit.dst.h));
        assert_eq!(patch.get_pixel(0, 0).0, [0, 0, 0, 255], "подложка непрозрачна");
    }

    /// Крой панели при законном кадрировании обязан совпадать с её окном
    /// пиксель в пиксель: любое усечение здесь сдвигает шов в миллиметрах.
    #[test]
    fn a_legal_frame_crops_the_panel_without_truncation() {
        let l = layout();
        let desk = desk_geometry(&l).expect("стол");
        let src = RgbaImage::from_pixel(8930, 3400, image::Rgba([7, 7, 7, 255]));
        let win = desk_fit((8930, 3400), &desk, Anchor::TopLeft, (0.0, 0.0), 9.0, None).expect("окно");
        for fit in panel_fits(&win, &desk) {
            let crop = crop_src(&src, &fit);
            assert!((f64::from(crop.width()) - fit.src.w).abs() < 1.0, "{:?} -> {}", fit.src, crop.width());
            assert!((f64::from(crop.height()) - fit.src.h).abs() < 1.0, "{:?} -> {}", fit.src, crop.height());
        }
    }
}
