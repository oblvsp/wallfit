//! Полоса под иконки и два преобладающих цвета кадра (R165).
//!
//! Толщина задаётся в миллиметрах, поэтому пикселей в ней — свойство ПАНЕЛИ,
//! а не масштаба кадра: `dst.h / panel_h_mm` для данной панели постоянно,
//! пока постоянно её разрешение. При 40 мм это 128 px на DP-2 (1080/336 =
//! 3.2143 px/мм) и 150 px на HDMI-0 (1280/340 = 3.7647 px/мм). Если бы
//! толщина считалась от `mm_per_px` кадра, полоса менялась бы на каждом зуме,
//! и предпросмотр редактора разошёлся бы с записанным файлом.
//!
//! Цвета считаются по ВСЕМУ исходному кадру, до кроя: иначе пара «прыгала» бы
//! при каждом перетаскивании, а ручная правка hex в интерфейсе превратилась бы
//! в гонку с самим собой. Отсчёты берутся по фиксированной сетке
//! `k = ceil(w*h / SAMPLE_TARGET)`, и браузер повторяет её дословно — те же
//! индексы, тот же порядок. Равенство ОТВЕТА на этом измерено живым прогоном
//! на пяти 8-битных кадрах (PNG 3.7 и 31.6 Мпикс, JPEG 17.9 и 24.1 Мпикс):
//! hex страницы и пиксель полосы в файле совпали байт в байт. На 16-битном
//! PNG ответ может разойтись вплоть до другой корзины — не из-за гистограммы,
//! а из-за того, что декодер `image` сводит 16 бит к 8 иначе, чем браузер и
//! PIL (опыт: их пиксели совпали байт в байт, и расчёт по байтам файла дал
//! ответ страницы). Отсюда и требование к редактору: он печатает в команду
//! РАЗРЕШЁННЫЕ hex'ы, чтобы файл соответствовал экрану.

use image::{Rgba, RgbaImage};

use crate::render::Built;

/// Ширина полосы по умолчанию, мм (пункт 4: «физическая ширина — 40 мм»).
pub const DEFAULT_BAND_MM: f64 = 40.0;
/// Толщина линии между полосой и изображением, мм.
pub const DEFAULT_EDGE_MM: f64 = 2.0;
/// Верхний предел ширины полосы: больше панели она физически бессмысленна
/// и раньше переполняла `dst.y + band_px` (FIND-002).
pub const MAX_BAND_MM: f64 = 100.0;
/// Сколько отсчётов берёт сетка: при большем кадре шаг растёт, при меньшем
/// остаётся 1, так что цена анализа не зависит от разрешения кадра.
pub const SAMPLE_TARGET: u64 = 65_536;
/// Минимальное расстояние между ЦЕНТРАМИ корзин, чтобы вторая считалась
/// ОТЛИЧНОЙ от первой, в единицах 0..=255. Арифметика порога: шаг корзины по
/// одному каналу — 16, по трём сразу — 27.7, так что под 96 не попадают ни
/// соседний оттенок, ни соседняя ступень того же градиента; второй цвет
/// обязан быть другой частью палитры, а не шумом вокруг первого.
pub const MIN_DISTANCE: f64 = 96.0;

/// Настройки полосы: ширины в мм плюс два переопределения цвета.
///
/// `None` в цвете означает «auto» — посчитать по кадру. `width_mm = 0`
/// выключает полосу целиком, и растр обязан остаться байт в байт тем же, что
/// без полосы: это единственный способ сказать «не рисуй» без нового флага.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Band {
    pub width_mm: f64,
    pub edge_mm: f64,
    pub fill: Option<[u8; 3]>,
    pub edge: Option<[u8; 3]>,
}

impl Band {
    /// Как по умолчанию в CLI: 40 мм, 2 мм, оба цвета auto.
    pub fn auto() -> Self {
        Self { width_mm: DEFAULT_BAND_MM, edge_mm: DEFAULT_EDGE_MM, fill: None, edge: None }
    }

    /// Полосы нет. Нужно тестам, которые сверяют растр с прежним: у них не
    /// должно быть другого способа получить кадр без полосы.
    pub fn disabled() -> Self {
        Self { width_mm: 0.0, edge_mm: 0.0, fill: None, edge: None }
    }
}

impl Default for Band {
    fn default() -> Self {
        Self::auto()
    }
}

/// Посчитанная пара цветов.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Colors {
    pub fill: [u8; 3],
    pub edge: [u8; 3],
    /// Ложь — если отличающейся корзины не нашлось вовсе (плоский кадр). Тогда
    /// `edge == fill`, и это обязано быть сказано словами, а не спрятано:
    /// «второй преобладающий цвет» на монохромном фото не существует.
    pub distinct: bool,
}

/// Миллиметры -> пиксели по вертикальной плотности панели.
///
/// `floor`, потому что лишняя строка — это уже честные доли миллиметра сверху
/// заданной ширины, а недостающая — внутри, и иконная строка от этого не
/// поедёт. Непустой вход не схлопывается в ноль: доли миллиметра дают ровно
/// одну строку, иначе цвет 2 пропадал бы молча. Ноль, отрицательное число,
/// `nan`, нулевая высота панели и разрешение 0 px не рисуют ничего — каждая из
/// этих веток есть в тесте, а любое неконечное значение (`inf`) падает в ту же
/// ветку, что и `nan`, потому что `floor` от него — не число пикселей.
pub fn thickness_px(mm: f64, panel_px: u32, panel_mm: f64) -> u32 {
    if !mm.is_finite() || mm <= 0.0 || panel_px == 0 || !panel_mm.is_finite() || panel_mm <= 0.0 {
        return 0;
    }
    let px = (mm * f64::from(panel_px) / panel_mm).floor();
    if px < 1.0 {
        1
    } else if px > f64::from(u32::MAX) {
        u32::MAX
    } else {
        px as u32
    }
}

/// Корзина 4 бита на канал: `(r << 8) | (g << 4) | b`, всего 4096.
fn bin(p: &Rgba<u8>) -> usize {
    usize::from(
        ((u16::from(p[0]) >> 4) << 8) | ((u16::from(p[1]) >> 4) << 4) | (u16::from(p[2]) >> 4),
    )
}

/// Центр корзины — её середина, 8..=248 на канал.
fn center(idx: usize) -> [f64; 3] {
    [
        f64::from(((idx >> 8) as u32) * 16 + 8),
        f64::from(((idx >> 4) & 15) as u32) * 16.0 + 8.0,
        f64::from((idx & 15) as u32) * 16.0 + 8.0,
    ]
}

fn far(a: [f64; 3], b: [f64; 3]) -> bool {
    let d = [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
    (d[0] * d[0] + d[1] * d[1] + d[2] * d[2]).sqrt() > MIN_DISTANCE
}

#[derive(Default, Clone, Copy)]
struct Bin {
    n: u64,
    r: u64,
    g: u64,
    b: u64,
}

/// Индекс самой населённой корзины из прошедших фильтр; при равенстве частот —
/// меньший индекс, чтобы исход не зависел от порядка обхода.
fn best(bins: &[Bin], allow: impl Fn(usize) -> bool) -> Option<usize> {
    let mut win: Option<usize> = None;
    for (idx, b) in bins.iter().enumerate() {
        if b.n == 0 || !allow(idx) {
            continue;
        }
        if win.is_none_or(|w| b.n > bins[w].n) {
            win = Some(idx);
        }
    }
    win
}

/// Средний цвет корзины по целым накопителям: корзина грубая (шаг 16), а
/// показывать надо настоящий цвет кадра, поэтому не центр корзины, а точное
/// среднее всех отсчётов, в неё попавших.
fn mean(b: &Bin) -> [u8; 3] {
    let div = |v: u64| (v / b.n) as u8;
    [div(b.r), div(b.g), div(b.b)]
}

/// Два преобладающих цвета кадра по фиксированной сетке отсчётов.
///
/// Первый — самая населённая корзина. Второй — самая населённая среди корзин,
/// центры которых отстоят от центра первого дальше `MIN_DISTANCE`; если такой
/// нет (плоский кадр), `edge` равен `fill`, а `distinct` говорит об этом
/// словами. `None` — только на пустом входе, а не на плоском.
pub fn dominant(img: &RgbaImage) -> Option<Colors> {
    let (w, h) = img.dimensions();
    let total = u64::from(w) * u64::from(h);
    if total == 0 {
        return None;
    }
    let k = total.div_ceil(SAMPLE_TARGET).max(1);
    let mut bins = vec![Bin::default(); 4096];
    let mut i = 0u64;
    while i < total {
        let p = img.get_pixel((i % u64::from(w)) as u32, (i / u64::from(w)) as u32);
        let b = &mut bins[bin(p)];
        b.n += 1;
        b.r += u64::from(p[0]);
        b.g += u64::from(p[1]);
        b.b += u64::from(p[2]);
        i += k;
    }
    let first = best(&bins, |_| true)?;
    let second = best(&bins, |idx| far(center(idx), center(first)));
    let edge = second.unwrap_or(first);
    Some(Colors { fill: mean(&bins[first]), edge: mean(&bins[edge]), distinct: second.is_some() })
}

/// Панель, на которую ложится полоса: самая широкая в миллиметрах.
///
/// Правило одно на обе реализации, без имени монитора в CLI. При равных мм
/// выигрывает первая в порядке раскладки — `max_by` в std отдаёт ПОСЛЕДНЮЮ, и
/// на симметричной раскладке это была бы монета, а не правило.
fn target(built: &Built) -> Option<usize> {
    let mut win: Option<usize> = None;
    for (i, f) in built.fits.iter().enumerate() {
        if win.is_none_or(|w| f.panel_mm.0 > built.fits[w].panel_mm.0) {
            win = Some(i);
        }
    }
    win
}

/// Нарисовать полосу поверх собранного кадра и поверх тайла той же панели.
///
/// Тайл правится вместе с холстом, потому что `--preview` собирается из тайлов
/// (R84): лист обязан показывать те же строки, что лёг на диск, иначе две
/// картинки одного прогона разойдутся.
///
/// Ничего не происходит, когда рисовать нечего: полоса выключена (`0 мм`),
/// панель не найдена либо кадр пуст и посчитать цвета невозможно. Паники нет ни
/// на одной ветке — сюда приходит пользовательский ввод, а не внутренний код.
pub fn paint(built: &mut Built, src: &RgbaImage, band: &Band) {
    if band.width_mm <= 0.0 {
        return;
    }
    let Some(i) = target(built) else { return };
    let (dst, panel_mm) = (built.fits[i].dst, built.fits[i].panel_mm);
    let band_px = thickness_px(band.width_mm, dst.h, panel_mm.1);
    let edge_px = thickness_px(band.edge_mm, dst.h, panel_mm.1);
    if band_px == 0 {
        return;
    }
    let Some(colors) = dominant(src) else { return };
    let fill = band.fill.unwrap_or(colors.fill);
    let edge = band.edge.unwrap_or(colors.edge);
    // Полоса и линия живут только внутри панели (FIND-002): без клампа
    // полоса шире панели закрашивала соседей и мёртвую зону, а
    // `dst.y + band_px` переполнял u32. saturating_add + min(bottom) + u64.
    let x1 = dst.x.saturating_add(dst.w);
    let panel_bottom = dst.y.saturating_add(dst.h);
    let y1 = dst.y.saturating_add(band_px).min(panel_bottom);
    fill_rows(&mut built.canvas, dst.x, dst.y, x1, y1, fill);
    let y2 = y1.saturating_add(edge_px).min(panel_bottom);
    fill_rows(&mut built.canvas, dst.x, y1, x1, y2, edge);
    if let Some(patch) = built.patches.get_mut(i) {
        fill_rows(patch, 0, 0, patch.width(), band_px.min(patch.height()), fill);
        fill_rows(
            patch,
            0,
            band_px,
            patch.width(),
            band_px.saturating_add(edge_px).min(patch.height()),
            edge,
        );
    }
}

/// Залить прямоугольник `[x0, x1) x [y0, y1)` сплошным цветом с усечением по
/// границам картинки. Одна функция на холст и тайл панели: полоса рисуется в
/// оба буфера по одинаковому правилу.
// `as_chunks_mut` из предложения clippy 1.100 нестабилен на 1.85 и работает на
// 1.90+ (замер зондом); тулчейнов 1.88–1.89 на машине нет, поэтому заявленный в
// README MSRV 1.88 им не проверяем — остаёмся на `chunks_exact_mut`.
#[allow(clippy::chunks_exact_to_as_chunks)]
fn fill_rows(img: &mut RgbaImage, x0: u32, y0: u32, x1: u32, y1: u32, color: [u8; 3]) {
    let (w, h) = img.dimensions();
    let x0 = x0.min(w);
    let x1 = x1.min(w);
    let y0 = y0.min(h);
    let y1 = y1.min(h);
    if x0 >= x1 || y0 >= y1 {
        return;
    }
    let px = [color[0], color[1], color[2], 255];
    let row_len = (x1 - x0) as usize * 4;
    let stride = w as usize * 4;
    let raw: &mut [u8] = &mut *img;
    for y in y0..y1 {
        let start = y as usize * stride + x0 as usize * 4;
        let row = &mut raw[start..start + row_len];
        for chunk in row.chunks_exact_mut(4) {
            chunk.copy_from_slice(&px);
        }
    }
}

#[cfg(test)]
mod tests {
    #![allow(clippy::unwrap_used, clippy::expect_used)]

    use super::*;

    #[test]
    fn center_of_a_bin_is_its_middle_not_its_floor() {
        // Корзина (1,1,1) = каналы 16..=31, центр 24 — на этом держится порог
        // MIN_DISTANCE: низ корзины занижал бы все расстояния.
        assert_eq!(center(0x111), [24.0, 24.0, 24.0]);
        assert_eq!(center(0), [8.0, 8.0, 8.0]);
        assert_eq!(center(0xFFF), [248.0, 248.0, 248.0]);
    }

    #[test]
    fn bin_maps_channels_to_four_bits_each() {
        assert_eq!(bin(&Rgba([0, 0, 0, 255])), 0);
        assert_eq!(bin(&Rgba([255, 255, 255, 255])), 0xFFF);
        assert_eq!(bin(&Rgba([200, 10, 10, 255])), 0xC00);
    }
}
