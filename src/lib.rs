#![cfg_attr(test, allow(clippy::unwrap_used, clippy::expect_used))]

pub mod config;
pub mod desk;
pub mod error;
pub mod fit;
pub mod geom;
pub mod layout;
pub mod renderer;

pub fn version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}
