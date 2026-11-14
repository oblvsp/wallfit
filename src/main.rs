//! Точка входа: argv -> коды возврата §8. Вся логика в библиотеке, здесь
//! только разбор флагов, порядок проверок и печать (спека §7).
//!
//! Порядок проверок — часть контракта, а не косметика: сначала раскладка
//! (`cli::resolve_layout`), потом вход (`wallfit::fit_file`). Битый
//! `--monitors` обязан дать rc 3 даже тогда, когда `-i` указывает в
//! никуда, а `xrandr` без `--monitors` — rc 7 раньше любого декодирования.

use clap::Parser;

use wallfit::cli::{self, Cli, Cmd};
use wallfit::error::Error;
use wallfit::{FitArgs, Render};

fn main() {
    let code = match run(Cli::parse()) {
        Ok(()) => 0,
        Err(err) => {
            eprintln!("wallfit: {err}");
            err.rc()
        }
    };
    std::process::exit(code);
}

fn run(cli: Cli) -> Result<(), Error> {
    match cli.cmd {
        Cmd::Probe(p) => probe(p),
        Cmd::Fit(f) => fit(*f),
    }
}

/// `xrandr -> Layout`, картинку не создаёт.
///
/// Физическая геометрия проверяется ДО записи `-o`: §8 обещает rc 4, когда
/// `xrandr` отдал 0x0 мм, а без этого вызова проба напечатала бы раскладку,
/// из которой `fit` всё равно не соберёт стол, и по пути `-o` лёг бы файл,
/// который этот же инструмент отвергает.
fn probe(p: cli::Probe) -> Result<(), Error> {
    let layout =
        cli::resolve_layout(p.monitors.as_ref(), p.config.as_ref(), p.bezels.as_deref())?;
    let desk = wallfit::desk::desk_geometry(&layout)?;
    if let Some(path) = &p.out {
        wallfit::config::write_monitors(&layout, path)?;
    }
    let out = std::io::stdout();
    let mut handle = out.lock();
    if p.json {
        cli::print_probe_json(&layout, &desk, &mut handle)?;
    } else {
        cli::print_probe(&layout, &mut handle)?;
    }
    Ok(())
}

/// Одно фото -> холст раскладки с приёмкой зоны иконок.
fn fit(f: cli::Fit) -> Result<(), Error> {
    let layout =
        cli::resolve_layout(f.monitors.as_ref(), f.config.as_ref(), f.bezels.as_deref())?;
    // Хост зоны проверяется сразу по раскладке: неизвестная панель — rc 3 до
    // того, как мы вообще посмотрели на входной файл.
    let icon_zone = cli::icon_zone_of(&layout, f.icon_zone.as_deref())?;
    // Значения `--focus`/`--shift` разбираем мы, а не clap (решение 102):
    // приставленный `value_parser` переписывал наш `ConfigInvalid` в
    // usage-ошибку, и битая форма флага уходила с rc 2 вместо rc 3.
    let focus = f
        .focus
        .as_deref()
        .map(|text| cli::parse_pair("--focus", text))
        .transpose()?;
    let shift = f
        .shift
        .as_deref()
        .map(|text| cli::parse_pair("--shift", text))
        .transpose()?;
    let anchor = cli::anchor_of(focus, f.gravity.as_deref())?;
    cli::check_number("threshold-mm", f.threshold_mm, false)?;
    if f.preview.is_some() {
        // Масштаб листа проверяется только когда лист вообще рисуется:
        // `FitArgs.preview_px_per_mm` без `--preview` не читается.
        cli::check_number("preview-px-per-mm", f.preview_px_per_mm, true)?;
    }
    let args = FitArgs {
        input: f.input,
        out: f.out,
        preview: f.preview,
        preview_px_per_mm: f.preview_px_per_mm,
        opts: Render {
            // Боевой путь geometry берёт из `layout` выше, а не отсюда:
            // `Render.monitors` — путь тестовой фикстуры и только (см. док
            // поля в `src/lib.rs`).
            monitors: f.monitors.clone().unwrap_or_default(),
            anchor,
            shift_mm: shift.unwrap_or((0.0, 0.0)),
            threshold_mm: f.threshold_mm,
            allow_upscale: f.allow_upscale,
            fill: f.fill,
            synthesizer: f.synthesizer,
            seed: f.seed,
            threads: f.threads,
        },
        scrim: f.scrim,
        icon_zone,
        allow_icon_conflict: f.allow_icon_conflict,
    };
    let rep = wallfit::fit_file(&args, &layout)?;
    let out = std::io::stdout();
    let mut handle = out.lock();
    if f.json {
        cli::print_json(&rep, &mut handle)?;
    } else {
        cli::print_table(&rep, &mut handle)?;
    }
    // Спецификация §7: `--allow-icon-conflict` не отменяет замер, а понижает
    // rc 9 до предупреждения в stderr при rc 0. Замер уже сделан в
    // `fit_file`, поэтому сюда попадает ровно тот же вердикт, что дал бы
    // отказ. Порог печатается из `quality::MIN_CONTRAST` (решение 106):
    // второй источник числа `3:1` разошёлся бы с отказом молча.
    if f.allow_icon_conflict && !rep.conflict.is_legible() {
        eprintln!(
            "wallfit: warning: icon zone unreadable: {:.2}% of pixels below {:.0}:1 \
             (min contrast {:.2}:1); written anyway because of --allow-icon-conflict",
            rep.conflict.pct(),
            wallfit::quality::MIN_CONTRAST,
            rep.conflict.min_cr
        );
    }
    Ok(())
}
