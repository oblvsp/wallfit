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

    #[error("source is too small: need {need:.2}x upscale, --allow-upscale is {allow:.2}x")]
    SourceTooSmall { need: f64, allow: f64 },

    #[error(
        "icon zone unreadable: {pct:.2}% of pixels below {:.0}:1 \
         (min contrast {min_cr:.2}:1); try --shift back, --scrim auto, or --allow-icon-conflict",
        crate::quality::MIN_CONTRAST
    )]
    IconConflict { pct: f64, min_cr: f64 },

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
            Error::SourceTooSmall { .. } => 8,
            Error::IconConflict { .. } => 9,
        }
    }
}
