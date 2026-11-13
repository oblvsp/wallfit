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
fn bad_monitors_file_is_config_code_3() {
    let stderr = wallfit()
        .args(["fit", "-i", "tests/fixtures/1x1.png", "--monitors", "tests/fixtures/broken.json"])
        .assert()
        .code(3)
        .get_output()
        .stderr
        .clone();
    // rc=3 дают и ConfigInvalid, и BezelOutOfRange: по одному коду не понять,
    // что отвергнут именно битый JSON. Сообщение ConfigInvalid начинается с пути.
    assert!(
        String::from_utf8_lossy(&stderr).contains("invalid config tests/fixtures/broken.json"),
        "stderr: {stderr:?}"
    );
}

// Порядок проверок сцены `fit` (спека §8): раскладка читается раньше входа,
// поэтому битая раскладка даёт rc=3 даже когда `-i` указывает в никуда. Эта
// пара к `missing_input_is_io_code_6` и закрепляет порядок: по отдельности
// каждый из двух тестов проходит и при переставленных `metadata(&input)` /
// `read_monitors` в `run()`, а обещанный rc=3 молча стал бы rc=6.
#[test]
fn bad_monitors_file_outranks_missing_input() {
    let stderr = wallfit()
        .args([
            "fit",
            "-i",
            "/nonexistent/photo.jpg",
            "--monitors",
            "tests/fixtures/broken.json",
        ])
        .assert()
        .code(3)
        .get_output()
        .stderr
        .clone();
    assert!(
        String::from_utf8_lossy(&stderr).contains("invalid config tests/fixtures/broken.json"),
        "stderr: {stderr:?}"
    );
}

// Позитивный контроль к rc-тестам сцены `fit`: валидная раскладка и
// существующий вход обязаны дать 0, иначе rc=3 и rc=6 зелёные на том, что
// `fit` вообще ничего не читает.
#[test]
fn valid_monitors_and_existing_input_exit_zero() {
    wallfit()
        .args(["fit", "-i", "tests/fixtures/1x1.png", "--monitors", "tests/fixtures/layout.json"])
        .assert()
        .code(0);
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
