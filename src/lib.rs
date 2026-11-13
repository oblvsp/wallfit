#![cfg_attr(test, allow(clippy::unwrap_used, clippy::expect_used))]

pub mod error;

pub fn version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}
