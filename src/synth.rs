//! Обёртка над внешним `texture-synthesis`.
//!
//! Интеграция subprocess, а не крейтом: `texture-synthesis` сидит на `image`
//! 0.23.x, вторая несовместимая версия растров в одной сборке (спека §6).
//! Маску `--inpaint` не передаём: на 0.8.3 замерено, что известные пиксели в
//! выход не переносятся (3/128 при маске `white = известно`, 0/128 при
//! инверсной), поэтому синтезируем только bbox поля, примером служит
//! содержимое панели, а реальное содержимое возвращает себе сам `wallfit`.
//!
//! Порядок argv повторяет справку 0.8.3: глобальные опции стоят ДО
//! подкоманды `generate`, пример — позиционный аргумент после неё.

use std::os::unix::fs::{DirBuilderExt, PermissionsExt};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::atomic::{AtomicU32, Ordering};

use image::{ImageFormat, RgbaImage};

use crate::error::Error;

/// Замер этой машины: панель 1024x1280 за 94.73 с при `--threads 1`
/// (13 836 px/с). На шести потоках тот же прогон дал 17.22 с, то есть 92 %
/// линейного ускорения, — второй константы в коде нет намеренно: цифра
/// используется только в предупреждении о длительности, и если она начнёт
/// врать на другом железе, её надо перемерить, а не подгонять коэффициент.
pub const MEASURED_PX_PER_SEC: f64 = 13_836.0;

/// Настройки одного вызова синтезатора.
///
/// `threads` по умолчанию — 1: `--help` прямо говорит, что 100 %
/// детерминированный выход только у одного потока, поэтому ускорение обязано
/// быть явным флагом, а не сюрпризом.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct SynthConfig {
    pub seed: u64,
    pub threads: usize,
}

impl Default for SynthConfig {
    fn default() -> Self {
        Self { seed: 0, threads: 1 }
    }
}

/// Аргументы вызова: `--out … --out-size … --in-size … --seed … --threads …
/// --no-progress generate …` (спека §6, блок «Вызов»).
pub fn build_args(
    in_size: (u32, u32),
    out_size: (u32, u32),
    example: &Path,
    out: &Path,
    cfg: SynthConfig,
) -> Vec<String> {
    let mut args: Vec<String> = Vec::from([
        "--out".to_string(),
        out.display().to_string(),
        "--out-size".to_string(),
        format!("{}x{}", out_size.0, out_size.1),
        "--in-size".to_string(),
        format!("{}x{}", in_size.0, in_size.1),
        "--seed".to_string(),
        cfg.seed.to_string(),
        "--threads".to_string(),
        cfg.threads.to_string(),
        "--no-progress".to_string(),
        "generate".to_string(),
    ]);
    args.push(example.display().to_string());
    args
}

fn is_executable(p: &Path) -> bool {
    std::fs::metadata(p)
        .map(|m| m.is_file() && m.permissions().mode() & 0o111 != 0)
        .unwrap_or(false)
}

/// Первый исполняемый `name` по списку каталогов. Не сам путь: каталог или
/// файл без битов исполнения не считаются (`discover` обязан провалиться на
/// crossfade, а не попытаться запустить текст).
pub fn find_bin(dirs: &[PathBuf], name: &str) -> Option<PathBuf> {
    dirs.iter().map(|d| d.join(name)).find(|p| is_executable(p))
}

/// `--synthesizer` важнее `PATH`; при отсутствии — `None`, и вызывающий
/// падает на crossfade с предупреждением (rc 0, спека §8).
pub fn discover(override_bin: Option<&Path>) -> Option<PathBuf> {
    if let Some(p) = override_bin {
        return if is_executable(p) { Some(p.to_path_buf()) } else { None };
    }
    let path = std::env::var_os("PATH")?;
    let dirs: Vec<PathBuf> = std::env::split_paths(&path).collect();
    find_bin(&dirs, "texture-synthesis")
}

/// Номер вызова внутри процесса: два параллельных рендера одного процесса не
/// должны делить каталог (тот же довод, что у pid-метки фикстур, R46).
static WORK_SEQ: AtomicU32 = AtomicU32::new(0);

/// Временный каталог синтезатора. `tempfile` в списке зависимостей запрещён,
/// поэтому `std::fs`, имя с pid и счётчиком, режим 0700 сразу при создании
/// (`DirBuilder::mode`, а не `chmod` после `create_dir_all`: между ними
/// каталог был бы доступен посторонним), очистка в `Drop`.
pub struct WorkDir(PathBuf);

impl WorkDir {
    pub fn new(tag: &str) -> Result<Self, Error> {
        let path = std::env::temp_dir().join(format!(
            "wallfit-{tag}-{}-{}",
            std::process::id(),
            WORK_SEQ.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::DirBuilder::new()
            .mode(0o700)
            .create(&path)
            .map_err(Error::Io)?;
        Ok(Self(path))
    }

    pub fn path(&self) -> &Path {
        &self.0
    }
}

impl Drop for WorkDir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

/// Хвост stderr в сообщение об ошибке: у синтезатора речь обычно в последних
/// строках, а целиком лог тащить в предупреждение не стоит.
fn tail(bytes: &[u8]) -> String {
    let text = String::from_utf8_lossy(bytes);
    text.trim_end()
        .chars()
        .rev()
        .take(200)
        .collect::<Vec<char>>()
        .iter()
        .rev()
        .collect::<String>()
}

/// Одна генерация. Ошибки возвращаем как текст: у спеки §8 нет кода возврата
/// для синтезатора, а отсутствие результата — это штатный фолбэк, не сбой.
///
/// `work` обязана пережить чтение `out.png`: вызывающий держит [`WorkDir`]
/// до последней вставки пикселей.
pub fn synthesize(
    bin: &Path,
    example: &RgbaImage,
    out_size: (u32, u32),
    cfg: SynthConfig,
    work: &Path,
) -> Result<RgbaImage, String> {
    let example_path = work.join("example.png");
    let out_path = work.join("out.png");
    example
        .save_with_format(&example_path, ImageFormat::Png)
        .map_err(|e| format!("не записан пример: {e}"))?;
    // Пути в argv — относительные, потому что процессу ставится
    // `current_dir(work)`: так в лог не попадает машинно-зависимый префикс.
    let args = build_args(
        (example.width(), example.height()),
        out_size,
        Path::new("example.png"),
        Path::new("out.png"),
        cfg,
    );
    // `out.png` удаляется ДО запуска: рабочий каталог один на весь рендер, и
    // без этой строки синтезатор, который вышел 0 и файл не перезаписал,
    // отдавал бы картинку ПРЕДЫДУЩЕЙ панели. У двух одинаковых мониторов
    // размер полосы совпадает по построению, поэтому проверка размера тут
    // бесполезна. `let _ =` — отсутствующий файл не ошибка.
    let _ = std::fs::remove_file(&out_path);
    let spawned = Command::new(bin)
        .current_dir(work)
        .args(&args)
        .output()
        .map_err(|e| format!("не запущен {}: {e}", bin.display()))?;
    if !spawned.status.success() {
        return Err(format!(
            "exit {}: {}",
            spawned.status.code().map_or("?".to_string(), |c| c.to_string()),
            tail(&spawned.stderr)
        ));
    }
    let read = image::open(&out_path)
        .map_err(|e| format!("не прочитан out.png: {e}"))?
        .to_rgba8();
    if (read.width(), read.height()) != (out_size.0, out_size.1) {
        return Err(format!(
            "размер выхода {}x{}, а просили {}x{}",
            read.width(),
            read.height(),
            out_size.0,
            out_size.1
        ));
    }
    Ok(read)
}

/// Оценка длительности для предупреждения в stderr: площадь поля /
/// замеренная скорость, деление по потокам линейное (см. `MEASURED_PX_PER_SEC`).
pub fn eta_seconds(px: u64, threads: usize) -> u64 {
    let threads = threads.max(1) as f64;
    ((px as f64 / MEASURED_PX_PER_SEC) / threads).ceil() as u64
}
