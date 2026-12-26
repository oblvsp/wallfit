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

/// Одно фото -> холст раскладки.
fn fit(f: cli::Fit) -> Result<(), Error> {
    let layout =
        cli::resolve_layout(f.monitors.as_ref(), f.config.as_ref(), f.bezels.as_deref())?;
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
    let mm_per_px = f
        .mm_per_px
        .as_deref()
        .map(|text| cli::parse_f64_flag("--mm-per-px", text))
        .transpose()?;
    let allow_upscale = cli::parse_f64_flag("--allow-upscale", &f.allow_upscale)?;
    let preview_px_per_mm = cli::parse_f64_flag("--preview-px-per-mm", &f.preview_px_per_mm)?;
    cli::check_number("allow-upscale", allow_upscale, false)?;
    // Полосу (R165) разбираем мы, а не clap: см. док флага `band_mm`.
    let band_mm = cli::parse_band_mm(&f.band_mm)?;
    let band_fill = f
        .band_color
        .as_deref()
        .map(|text| cli::parse_hex("--band-color", text))
        .transpose()?;
    let band_edge = f
        .band_edge_color
        .as_deref()
        .map(|text| cli::parse_hex("--band-edge-color", text))
        .transpose()?;
    if f.preview.is_some() {
        // Масштаб листа проверяется только когда лист вообще рисуется:
        // `FitArgs.preview_px_per_mm` без `--preview` не читается.
        cli::check_preview_px_per_mm(preview_px_per_mm)?;
    }
    let args = FitArgs {
        input: f.input,
        out: f.out,
        preview: f.preview,
        preview_px_per_mm,
        opts: Render {
            // Боевой путь geometry берёт из `layout` выше, а не отсюда:
            // `Render.monitors` — путь тестовой фикстуры и только (см. док
            // поля в `src/lib.rs`).
            monitors: f.monitors.clone().unwrap_or_default(),
            anchor,
            shift_mm: shift.unwrap_or((0.0, 0.0)),
            mm_per_px,
            allow_upscale,
            band: wallfit::band::Band {
                width_mm: band_mm,
                edge_mm: wallfit::band::DEFAULT_EDGE_MM,
                fill: band_fill,
                edge: band_edge,
            },
        },
    };
    let rep = wallfit::fit_file(&args, &layout)?;
    let out = std::io::stdout();
    let mut handle = out.lock();
    if f.json {
        cli::print_json(&rep, &mut handle)?;
    } else {
        cli::print_table(&rep, &mut handle)?;
    }
    Ok(())
}
