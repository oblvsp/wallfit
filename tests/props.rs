//! Спека §9: геометрия проверяется свойствами над произвольной раскладкой, а
//! не перебором кейсов. `cargo-fuzz` требует nightly и в списке зависимостей
//! его нет, поэтому размыкателем случайных входов служит `proptest`.
//!
//! Генератор заведомо шире живого `xrandr`: он даёт и битые миллиметры (inf,
//! NaN, ноль, отрицательные, субнормальные), и экраны, не образующие ряд, и
//! рамку до 40 мм. Живой `xrandr` такого не печатает, но `--monitors` (Task 5)
//! читает файл как есть, инвариант обязан держать любой вход, а не только
//! правдоподобный.
//!
//! Прогон воспроизводим: seed зафиксирован (`config`). Расширить выборку —
//! поднять `CASES` или поменять `SEED`.

#![allow(clippy::unwrap_used, clippy::expect_used)]

use proptest::collection::vec;
use proptest::prelude::*;
use proptest::strategy::{Just, SBoxedStrategy};
use proptest::test_runner::{Config, RngAlgorithm, RngSeed};
use std::collections::BTreeMap;
use wallfit::desk::{desk_geometry, px_per_mm, Desk};
use wallfit::error::Error;
use wallfit::fit::{desk_fit, panel_fits, Anchor};
use wallfit::layout::{panel_mm, Layout, Monitor};

/// Кейсов на свойство (спека §9).
const CASES: u32 = 512;
/// Фиксированный seed: падение обязано воспроизводиться той же командой, что
/// и нашло его, иначе свойство нельзя ни починить, ни принять.
const SEED: u64 = 0x5741_4c46_4954_0016;
/// Мониторы ставятся не от нуля, а с запасом: свойство 3 двигает раскладку на
/// `+-SHIFT`, и после сдвига канвас-координата обязана остаться неотрицательной —
/// иначе `desk_geometry` отвергнет оба входа (`Error::GeometryUnavailable` на
/// отрицательном offset), и сравнение превратится в сравнение двух отказов.
const SHIFT: i32 = 3_000;
/// Источник для свойств, которым нужно окно: заведомо крупнее любой панели
/// генератора, чтобы дверь `--allow-upscale` не отсекала сравнение.
const SRC: (u32, u32) = (2000, 2000);
/// Граница «годные мм» для свойства 1: сторона не тоньше микрона. Ниже
/// начинается зона схлопвания габарита (defect 1 этой задачи): при рамке 40 мм
/// и четырёх мониторах курсор доходит до ~8 кмм, а разрешение f64 там
/// ~1.8e-12 мм, так что микрон оставляет шесть порядков запаса. Стол на таких
/// мм либо строится, либо честно отказывает rc 4 — направление здесь не
/// утверждается, утверждается только отсутствие мусорных чисел.
const MM_FLOOR: f64 = 1e-6;
/// Сырой монитор до пересчёта мм: `(x, y, px_w, px_h, mm_w, mm_h)` — ровно то,
/// что отдаёт стратегия и разбирает `build`.
type Raw = (i32, i32, u32, u32, f64, f64);
/// Мм-прямоугольник панели вместе с именем: `(имя, left, top, w, h)`.
type PanelMm = (String, f64, f64, f64, f64);
/// Мм-проекция стола: `(left, top, width, height, панели)`. На ней сравнивает
/// свойство 3: `dst` у `Desk` хранит абсолютные координаты канваса, поэтому
/// сравнение целого `Desk` после трансляции заведомо ложно.
type MmProjection = (f64, f64, f64, f64, Vec<PanelMm>);

fn config() -> Config {
    Config {
        cases: CASES,
        rng_algorithm: RngAlgorithm::ChaCha,
        rng_seed: RngSeed::Fixed(SEED),
        // persistence по умолчанию пишет `.proptest-regressions` рядом с
        // исходником, а для integration-теста каталог не находит и печатает
        // предупреждение в каждый прогон. При фиксированном seed падение и без
        // файла воспроизводится тем же прогоном, а минимизированный вход по
        // правилам плана переезжает в юнит с числами (см. Task 16, defect 1)
        failure_persistence: None,
        ..Config::default()
    }
}

/// мм-сторона, которую `desk_geometry` обязана принять: конечная и
/// положительная. Это дословное повторение предусловия `invalid_mm` (Task 6),
/// а не ещё одна формула плотности — свойство сверяет вывод с предусловием.
fn mm_usable(mm: f64) -> bool {
    mm.is_finite() && mm > 0.0
}

/// Годные мм: 220 мм (нетбук) .. 2000 мм (стена).
fn mm_valid() -> SBoxedStrategy<f64> {
    (220.0f64..2000.0).sboxed()
}

/// Сырые мм из вводимого externally файла: в основном правдоподобные, но и
/// битые. `serde_json` насыщает `1e999` до inf, `-m 0` и `null` проходят как
/// ноль и NaN — все три ветки `--monitors` должны кончаться отказом rc 4.
fn mm_raw() -> SBoxedStrategy<f64> {
    prop_oneof![
        8 => mm_valid(),
        1 => Just(f64::NAN).sboxed(),
        1 => Just(f64::INFINITY).sboxed(),
        1 => Just(0.0).sboxed(),
        1 => Just(-1e-9).sboxed(),
        // субнормальный масштаб: обратный множитель `1.0 / mm_per_px`
        // перестаёт быть конечным (R32 в `desk_fit`)
        1 => (1e-300f64..1e-100).sboxed(),
    ]
    .sboxed()
}

/// Один монитор: смещение канваса с запасом `SHIFT`, сторона канваса 1..8000
/// px и обе мм-стороны из данного генератора.
fn monitor(mm: SBoxedStrategy<f64>) -> SBoxedStrategy<Raw> {
    (
        SHIFT..SHIFT + 20_000,
        SHIFT..SHIFT + 20_000,
        1u32..8_000u32,
        1u32..8_000u32,
        mm.clone(),
        mm,
    )
        .sboxed()
}

/// Раскладка из 1..4 мониторов. `mm` уже пройдёт через `panel_mm`, как
/// xrandr-путь (Task 4) — иначе свойства проверяли бы геометрию на миллиметрах,
/// которых ни один источник не выдаёт. Рамка кладётся и в `Monitor.bezel_mm`,
/// и в карту `Layout.bezels` согласованно, как это делает `apply_bezels`.
fn build(raw: Vec<Raw>, bezel: f64) -> Layout {
    let monitors = raw
        .into_iter()
        .enumerate()
        .map(|(i, (x, y, w, h, mm_w, mm_h))| {
            let (mm_w, mm_h) = panel_mm(w, h, mm_w, mm_h);
            Monitor {
                name: format!("M{i}"),
                x,
                y,
                w,
                h,
                mm_w,
                mm_h,
                bezel_mm: bezel,
                top_mm: None,
            }
        })
        .collect::<Vec<_>>();
    // габарит канваса — bounding box, как в `layout_from_lines`. Сама
    // `desk_geometry` его не читает, но пустым он быть не обязан: ноль сюда
    // прийти не может, x и w положительны.
    let width = monitors
        .iter()
        .map(|m| i64::from(m.x) + i64::from(m.w))
        .max()
        .unwrap_or(1) as u32;
    let height = monitors
        .iter()
        .map(|m| i64::from(m.y) + i64::from(m.h))
        .max()
        .unwrap_or(1) as u32;
    let mut bezels = BTreeMap::new();
    bezels.insert("*".to_string(), bezel);
    Layout {
        width,
        height,
        monitors,
        bezels,
    }
}

fn layout_valid(bezel: f64) -> SBoxedStrategy<Layout> {
    vec(monitor(mm_valid()), 1..5)
        .prop_map(move |raw| build(raw, bezel))
        .sboxed()
}

fn layout_any(bezel: f64) -> SBoxedStrategy<Layout> {
    vec(monitor(mm_raw()), 1..5)
        .prop_map(move |raw| build(raw, bezel))
        .sboxed()
}

/// Стол на годных мм обязан построиться: отказ здесь — дефект геометрии, а не
/// шум генератора. Панику proptest перехватывает, минимизирует вход и печатает
/// его вместе с сообщением, поэтому терять диагностику не нужно.
fn desk_of(layout: &Layout) -> Desk {
    desk_geometry(layout).unwrap_or_else(|e| panic!("desk_geometry отказал на годном входе: {e}"))
}

/// Окно на годном столе обязано построиться: потолок апскейла заведомо
/// недостижим, поэтому любой отказ — дефект.
///
/// Масштаб берётся ВДВОЕ крупнее cover-числа, а не `None`: при cover-масштабе
/// окно равно источнику по лимитирующей оси, и любой ненулевой `--shift`
/// выводит стол за кадр, то есть с 15.11 честно отказывает rc 8. Удвоенный
/// масштаб оставляет по каждой оси не меньше половины источника запаса (для
/// `SRC` это 1000 px = не менее одного габарита стола в миллиметрах), и
/// сдвиги свойств в десятки миллиметров остаются внутри фотографии.
fn window_of(desk: &Desk, anchor: Anchor, shift_mm: (f64, f64)) -> wallfit::fit::Window {
    let mm_per_px =
        2.0 * (desk.width_mm / f64::from(SRC.0)).max(desk.height_mm / f64::from(SRC.1));
    desk_fit(SRC, desk, anchor, shift_mm, 1e12, Some(mm_per_px))
        .unwrap_or_else(|e| panic!("desk_fit отказал на годном столе: {e}"))
}

/// Всё, что не меняется при трансляции раскладки: мм-проекция стола и
/// прямоугольник источника каждой панели. `Desk` целиком сравнивать нельзя —
/// `dst` хранит абсолютные канвас-координаты, их читает блит (Task 10).
fn mm_projection(desk: &Desk) -> MmProjection {
    (
        desk.left_mm,
        desk.top_mm,
        desk.width_mm,
        desk.height_mm,
        desk.panels
            .iter()
            .map(|p| {
                (
                    p.name.clone(),
                    p.left_mm,
                    p.top_mm,
                    p.width_mm,
                    p.height_mm,
                )
            })
            .collect(),
    )
}

proptest! {
    #![proptest_config(config())]

    /// 1. Ни одного NaN, `None` или переполнения на произвольной раскладке
    ///    (спека §9). Двустороннее утверждение: битые мм — обязательно отказ,
    ///    годные — обязательно конечные числа. Ослабление `invalid_mm` до
    ///    одного знака (урок Task 6) падает ровно здесь.
    #[test]
    fn geometry_never_leaks_nan_none_or_overflow(
        layout in layout_any(10.0),
        frac in -0.4f64..0.4,
    ) {
        let broken = layout
            .monitors
            .iter()
            .any(|m| !mm_usable(m.mm_w) || !mm_usable(m.mm_h));
        let thin = layout
            .monitors
            .iter()
            .any(|m| m.mm_w < MM_FLOOR || m.mm_h < MM_FLOOR);
        let desk = match desk_geometry(&layout) {
            Ok(d) => {
                prop_assert!(
                    !broken,
                    "стол построился при битых мм: {}x{} мм",
                    d.width_mm,
                    d.height_mm
                );
                d
            }
            Err(e) => {
                prop_assert!(
                    broken || thin,
                    "desk_geometry отверг мм крупнее микрона: {}x{}, {e}",
                    layout.width,
                    layout.height
                );
                prop_assert!(
                    matches!(e, Error::GeometryUnavailable { .. }),
                    "битые мм дали не GeometryUnavailable (rc 4): {e}"
                );
                return Ok(());
            }
        };
        prop_assert!(desk.width_mm > 0.0 && desk.height_mm > 0.0, "габарит стола не положительный");
        for p in &desk.panels {
            // «None» из спеки: плотность обязана существовать у каждой панели,
            // иначе `--preview` теряет экран молча.
            let k = px_per_mm(p);
            prop_assert!(k.is_some(), "px_per_mm отдал None для панели {}", p.name);
            let (kx, ky) = k.unwrap();
            prop_assert!(kx.is_finite() && ky.is_finite(), "бесконечная плотность {kx}x{ky}");
        }
        // Сдвиг задаётся долей запаса окна, а не миллиметром: при cover-масштабе
        // окно равно источнику по лимитирующей оси, и любой ненулевой сдвиг
        // с 15.11 — это отказ rc 8, а не арифметика. Поэтому окно берётся
        // вдвое крупнее cover-числа (запас не меньше 500 px по каждой оси), а
        // сдвиг не выходит из этого запаса.
        let mm_per_px = 2.0
            * (desk.width_mm / f64::from(SRC.0)).max(desk.height_mm / f64::from(SRC.1));
        let shift = frac * 400.0 * mm_per_px;
        // `desk_fit` на годном столе либо даёт конечное окно, либо отказывает
        // по одной из четырёх документированных причин; пятая — дефект.
        let win = match desk_fit(SRC, &desk, Anchor::Center, (shift, shift), 8.0, Some(mm_per_px)) {
            Ok(w) => w,
            Err(e) => {
                prop_assert!(
                    matches!(
                        e,
                        Error::SourceTooSmall { .. }
                            | Error::FrameNotCovered { .. }
                            | Error::GeometryUnavailable { .. }
                            | Error::ConfigInvalid { .. }
                    ),
                    "desk_fit вернул неожиданный отказ: {e}"
                );
                return Ok(());
            }
        };
        for (what, v) in [
            ("mm_per_px", win.mm_per_px),
            ("upscale", win.upscale),
            ("x_px", win.x_px),
            ("y_px", win.y_px),
            ("w_px", win.w_px),
            ("h_px", win.h_px),
        ] {
            prop_assert!(v.is_finite(), "{what} = {v} не конечное число");
        }
        for f in panel_fits(&win, &desk) {
            for (what, v) in [
                ("src.x", f.src.x),
                ("src.y", f.src.y),
                ("src.w", f.src.w),
                ("src.h", f.src.h),
                ("panel_mm.0", f.panel_mm.0),
                ("panel_mm.1", f.panel_mm.1),
            ] {
                prop_assert!(
                    v.is_finite(),
                    "{}: {what} = {v} не конечное число",
                    f.name
                );
            }
        }
    }

    /// 2. Пикселей на мм по оси = прямоугольник панели в холсте делить на её
    ///    мм (спека §9). Проверяет и согласованность осей: переставка `w`/`h`
    ///    в `px_per_mm` падает на панели, у которой аспект канваса не равен
    ///    аспекту мм.
    #[test]
    fn px_per_mm_matches_the_panel_rects(layout in layout_valid(5.0)) {
        let desk = desk_of(&layout);
        for p in &desk.panels {
            let (kx, ky) = px_per_mm(p).unwrap();
            prop_assert!(
                (kx * p.width_mm - f64::from(p.dst.w)).abs() <= 1.0,
                "{}: {kx} px/mm * {} мм != {} px",
                p.name,
                p.width_mm,
                p.dst.w
            );
            prop_assert!(
                (ky * p.height_mm - f64::from(p.dst.h)).abs() <= 1.0,
                "{}: {ky} px/mm * {} мм != {} px",
                p.name,
                p.height_mm,
                p.dst.h
            );
        }
    }

    /// 3. Сдвиг всей раскладки не меняет ни один прямоугольник источника:
    ///    нормализация к origin (Task 4) и относительные `left_mm`/`top_mm`
    ///    (Task 6) обязаны это гарантировать. Меняется только `dst` — ровно на
    ///    величину сдвига, потому что это координата канваса, а не стола.
    #[test]
    fn translating_the_layout_changes_no_source_rect(
        layout in layout_valid(20.0),
        dx in -SHIFT..SHIFT,
        dy in -SHIFT..SHIFT,
    ) {
        let mut moved = layout.clone();
        for m in &mut moved.monitors {
            m.x += dx;
            m.y += dy;
        }
        // Канвас едет вместе с панелями: bounding box смещается ровно на
        // (dx, dy). Без этого «сдвинутая раскладка» была бы экраном, на
        // котором панель висит за правым краем, и дверь холста (R166)
        // отвергла бы её rc 4 — сравнение двух отказов вместо свойства.
        let shift = |v: u32, d: i32| -> u32 { (i64::from(v) + i64::from(d)).max(1) as u32 };
        moved.width = shift(layout.width, dx);
        moved.height = shift(layout.height, dy);
        let a = desk_of(&layout);
        let b = desk_of(&moved);
        prop_assert_eq!(
            mm_projection(&a),
            mm_projection(&b),
            "сдвиг {}x{} меняет мм-геометрию стола",
            dx,
            dy
        );
        prop_assert_eq!(a.panels.len(), b.panels.len(), "разное число панелей — zip сравнил бы их молча");
        let anchor = Anchor::Focus(0.37, 0.61);
        let shift = (13.5, -7.25);
        let wa = window_of(&a, anchor, shift);
        let wb = window_of(&b, anchor, shift);
        for (x, y) in a.panels.iter().zip(&b.panels) {
            prop_assert_eq!(i64::from(y.dst.x) - i64::from(x.dst.x), i64::from(dx), "{}: dst.x сдвинулся не на {}", x.name, dx);
            prop_assert_eq!(i64::from(y.dst.y) - i64::from(x.dst.y), i64::from(dy), "{}: dst.y сдвинулся не на {}", x.name, dy);
            prop_assert_eq!(x.dst.w, y.dst.w);
            prop_assert_eq!(x.dst.h, y.dst.h);
        }
        let fa = panel_fits(&wa, &a);
        let fb = panel_fits(&wb, &b);
        prop_assert_eq!(fa.len(), fb.len());
        for (x, y) in fa.iter().zip(&fb) {
            prop_assert_eq!(
                (x.src.x, x.src.y, x.src.w, x.src.h, x.panel_mm),
                (y.src.x, y.src.y, y.src.w, y.src.h, y.panel_mm),
                "{}: сдвиг раскладки поменял прямоугольник источника",
                x.name
            );
        }
        // и само окно одинаково: оно живёт в пикселях источника, а не канваса
        prop_assert_eq!(
            (wa.x_px, wa.y_px, wa.w_px, wa.h_px, wa.mm_per_px, wa.upscale),
            (wb.x_px, wb.y_px, wb.w_px, wb.h_px, wb.mm_per_px, wb.upscale)
        );
    }

    /// 4. Рост рамки не добавляет видимых миллиметров: стол обязан вырасти
    ///    ровно на удвоенный прирост рамки в каждом зазоре, а панель — остаться
    ///    того же физического размера на том же месте канваса.
    #[test]
    fn bigger_bezels_widen_the_desk_not_the_panels(layout in layout_valid(0.0)) {
        let small = desk_of(&layout);
        const MORE: f64 = 15.0;
        let mut fattened = layout.clone();
        for m in &mut fattened.monitors {
            m.bezel_mm += MORE;
        }
        // рамку толстим и в поле, и в карте: `desk_geometry` (Task 6) читает
        // `Monitor.bezel_mm`, а `apply_bezels` (Task 15) держит согласованно
        // оба. Свойство обязана интересовать физика зазора, а не то, из какого
        // именно хранилища взята рамка, — иначе оно сломалось бы при безобидной
        // смене источника
        if let Some(b) = fattened.bezels.get_mut("*") {
            *b += MORE;
        }
        let big = desk_of(&fattened);
        prop_assert_eq!(small.panels.len(), big.panels.len(), "разное число панелей — zip сравнил бы их молча");
        let n = small.panels.len();
        for (x, y) in small.panels.iter().zip(&big.panels) {
            prop_assert_eq!(
                (x.width_mm, x.height_mm, x.dst),
                (y.width_mm, y.height_mm, y.dst),
                "{}: рамка тронула видимые мм или место панели",
                x.name
            );
        }
        // зазор между соседями по обходу = bezel_i + bezel_(i+1)
        for i in 0..n.saturating_sub(1) {
            let gap = |d: &Desk| d.panels[i + 1].left_mm - (d.panels[i].left_mm + d.panels[i].width_mm);
            prop_assert!(
                gap(&small).abs() <= 1e-9,
                "при рамке 0 мм зазор вышел {} мм",
                gap(&small)
            );
            prop_assert!(
                (gap(&big) - 2.0 * MORE).abs() <= 1e-9,
                "рамка +{MORE} мм с каждой стороны обязана дать зазор {} мм, вышло {} мм",
                2.0 * MORE,
                gap(&big)
            );
        }
        let grown = if n == 1 { 0.0 } else { 2.0 * MORE * (n - 1) as f64 };
        prop_assert!(
            (big.width_mm - small.width_mm - grown).abs() <= 1e-9,
            "стол вырос на {} мм, ожидалось {grown} мм при {n} панелях",
            big.width_mm - small.width_mm
        );
        prop_assert_eq!(small.height_mm, big.height_mm, "рамка добавила мм по вертикали");
    }

    /// 5. `panel_mm` идемпотентен и никогда не выдумывает размер: результат —
    ///    одна из исходных сторон, либо исходная пара, либо повёрнутая.
    ///    Пограничный случай (оба отношения сторон в допуске) здесь тривиален,
    ///    он покрыт юнитом Task 3 на 1024x1280 @ 340x270; свойство проверяет
    ///    только отсутствие расхождения после второго прогона.
    #[test]
    fn panel_mm_is_idempotent(
        w in 1u32..8192,
        h in 1u32..8192,
        mmw in 1.0f64..2000.0,
        mmh in 1.0f64..2000.0,
    ) {
        let once = panel_mm(w, h, mmw, mmh);
        let twice = panel_mm(w, h, once.0, once.1);
        prop_assert_eq!(
            once,
            twice,
            "второй прогон panel_mm({}x{}) повернул {}x{} ещё раз",
            w,
            h,
            once.0,
            once.1
        );
        prop_assert!(
            once == (mmw, mmh) || once == (mmh, mmw),
            "panel_mm вернул {:?}, чего среди ({}, {}) нет", once, mmw, mmh
        );
        prop_assert!(
            once.0 > 0.0 && once.1 > 0.0,
            "panel_mm на положительных мм вернул {:?}", once
        );
    }

    /// 6. Кадрирование, которое прошло `desk_fit`, накрывает стол целиком:
    ///    окно каждой панели лежит и внутри окна, и внутри источника с допуском
    ///    в половину пикселя. До 15.11 за этот же край отвечал вердикт
    ///    достройки (`FillKind`): выезд за кадр был легален и дорисовывался.
    ///    Теперь права на выезд нет ни у одной панели, и ослабление отказа
    ///    `FrameNotCovered` (rc 8) падает ровно здесь.
    #[test]
    fn an_accepted_window_never_puts_a_panel_outside_the_source(
        layout in layout_valid(10.0),
        frac in -0.2f64..0.2,
    ) {
        let desk = desk_of(&layout);
        // Сдвиг — доля габарита стола: при удвоенном cover-масштабе (см.
        // `window_of`) запас по каждой оси не меньше самого габарита, поэтому
        // такая пара не может выйти за кадр и обязана дойти до проверок.
        let win = window_of(&desk, Anchor::Focus(0.5, 0.5), (frac * desk.width_mm, frac * desk.height_mm));
        let tol = 0.5 * win.mm_per_px;
        for f in panel_fits(&win, &desk) {
            prop_assert!(
                f.src.x >= win.x_px - tol && f.src.y >= win.y_px - tol
                    && f.src.right() <= win.x_px + win.w_px + tol
                    && f.src.bottom() <= win.y_px + win.h_px + tol,
                "{}: окно панели {:?} вышло за кадрирование {:?}",
                f.name,
                f.src,
                win.rect()
            );
            prop_assert!(
                f.src.x >= -tol && f.src.y >= -tol
                    && f.src.right() <= f64::from(SRC.0) + tol
                    && f.src.bottom() <= f64::from(SRC.1) + tol,
                "{}: окно панели {:?} вышло за источник {}x{}",
                f.name,
                f.src,
                SRC.0,
                SRC.1
            );
        }
    }
}
