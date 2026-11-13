use clap::{Parser, Subcommand};
use std::path::PathBuf;
use wallfit::error::Error;

#[derive(Parser)]
#[command(name = "wallfit", version, about = "multi-monitor wallpaper from one image, continuous in millimetres")]
struct Cli {
    #[command(subcommand)]
    cmd: Option<Cmd>,
}

#[derive(Subcommand)]
enum Cmd {
    /// read the layout, write no image
    Probe {
        #[arg(long)]
        json: bool,
        #[arg(short, long)]
        out: Option<PathBuf>,
    },
    /// render one image onto the layout
    Fit {
        #[arg(short, long)]
        input: PathBuf,
        #[arg(short, long, default_value = "wallfit.png")]
        out: PathBuf,
        #[arg(long)]
        monitors: Option<PathBuf>,
    },
}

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
        // Сначала раскладка, потом вход: битый `--monitors` обязан дать rc=3
        // (спека §8), а не спрятаться за отсутствующим `-i` с rc=6.
        Some(Cmd::Fit {
            input, monitors, ..
        }) => {
            if let Some(path) = &monitors {
                wallfit::config::read_monitors(path)?;
            }
            std::fs::metadata(&input)?;
            Ok(())
        }
        // Раскладку читаем, но печатаем и сохраняем её в Task 15: здесь важен
        // сам код возврата — 7 (`xrandr` нет) и 4 (нет геометрии). `bezels` из
        // чужого конфига в CLI подключает Task 15 (`bezels_from_config`).
        Some(Cmd::Probe { .. }) => {
            wallfit::layout::detect(&std::collections::BTreeMap::new())?;
            Ok(())
        }
        None => Ok(()),
    }
}
