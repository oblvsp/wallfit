#![allow(clippy::unwrap_used, clippy::expect_used)]

use assert_cmd::Command;

fn wallfit() -> Command {
    Command::cargo_bin("wallfit").expect("binary builds")
}

#[test]
fn version_exits_zero_without_any_io() {
    wallfit().arg("--version").assert().success().code(0);
}

#[test]
fn help_exits_zero() {
    wallfit().arg("--help").assert().success().code(0);
}

#[test]
fn unknown_flag_is_usage_code_2() {
    wallfit().arg("--nonsense").assert().code(2);
}

#[test]
fn missing_input_is_io_code_6() {
    wallfit()
        .args(["fit", "-i", "/nonexistent/photo.jpg", "--monitors", "tests/fixtures/layout.json"])
        .assert()
        .code(6);
}

#[test]
#[ignore = "wired in Task 5 (config parsing)"]
fn bad_monitors_file_is_config_code_3() {
    wallfit()
        .args(["fit", "-i", "tests/fixtures/1x1.png", "--monitors", "tests/fixtures/broken.json"])
        .assert()
        .code(3);
}

#[test]
fn xrandr_missing_without_monitors_exits_7() {
    let tmp = std::env::temp_dir().join("wallfit-empty-bin");
    std::fs::create_dir_all(&tmp).expect("tmp");
    wallfit()
        .arg("probe")
        .env("PATH", &tmp)
        .assert()
        .code(7);
}
