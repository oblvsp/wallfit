use std::path::PathBuf;

#[derive(Debug, thiserror::Error)]
pub enum Error {
    #[error("invalid config {path}: {reason}")]
    ConfigInvalid { path: PathBuf, reason: String },

    #[error("bezel {value} mm for `{name}` is out of range [0, 40]")]
    BezelOutOfRange { name: String, value: f64 },

    #[error("physical geometry unavailable: {reason}")]
    GeometryUnavailable { reason: String },

    #[error("`xrandr` not found and no --monitors given")]
    XrandrMissing,

    #[error("cannot decode `{path}`: {reason}")]
    ImageDecode { path: PathBuf, reason: String },

    #[error("cannot encode `{path}`: {reason}")]
    ImageEncode { path: PathBuf, reason: String },

    #[error("source is too small: need {need:.6}x upscale limited by {limited_by}, --allow-upscale is {allow:.6}x")]
    SourceTooSmall {
        need: f64,
        allow: f64,
        /// Сторона стола (`width` / `height`) или флаг `--mm-per-px`, если
        /// масштаб задан явно: при явном `need` не зависит от сторон источника,
        /// и называть ось было бы выдумкой.
        ///
        /// Шесть знаков после запятой, а не два и не четыре: на пороге
        /// `--allow-upscale 1.00` источник 4563×2010 даёт `need` 1.000037, и
        /// короткое форматирование печатало бы «need 1.00x … allow 1.00x» —
        /// то же самопротиворечие, из-за которой текст правили (замер
        /// 28.11 14:43, `refusal-4563x2010-allow1.txt`).
        limited_by: &'static str,
    },

    #[error(
        "framing leaves {gap_mm:.1} mm of the desk outside the photo; {}",
        if .min_mm_per_px.is_finite() {
            format!("use --mm-per-px >= {:.6}", .min_mm_per_px)
        } else {
            "no --mm-per-px covers the desk at this --focus/--shift".to_string()
        }
    )]
    FrameNotCovered { gap_mm: f64, min_mm_per_px: f64 },

    #[error(transparent)]
    Io(#[from] std::io::Error),
}

impl Error {
    /// Код возврата по таблице §8 спеки.
    pub fn rc(&self) -> i32 {
        match self {
            Error::ConfigInvalid { .. } | Error::BezelOutOfRange { .. } => 3,
            Error::GeometryUnavailable { .. } => 4,
            Error::ImageDecode { .. } | Error::ImageEncode { .. } => 5,
            Error::Io(_) => 6,
            Error::XrandrMissing => 7,
            Error::SourceTooSmall { .. } | Error::FrameNotCovered { .. } => 8,
        }
    }
}
