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
        Some(Cmd::Fit { input, .. }) => Err(Error::Io(std::io::Error::new(
            std::io::ErrorKind::NotFound,
            format!("no such file: {}", input.display()),
        ))),
        _ => Ok(()),
    }
}
