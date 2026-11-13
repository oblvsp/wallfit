use std::path::Path;

use image::{DynamicImage, ImageDecoder, ImageReader, Rgba, RgbaImage};

use crate::error::Error;
use crate::layout::Layout;

/// Входное фото в рабочем формате рендера: RGBA8 плюс размер, зачитанный
/// уже ПОСЛЕ применения EXIF-ориентации.
#[derive(Debug)]
pub struct SourceImage {
    pub data: RgbaImage,
    pub width: u32,
    pub height: u32,
}

/// Прочитать файл и привести его к «как он выглядит глазами».
///
/// `image::open`/`ImageReader::decode` (`io/image_reader_type.rs:311`) зовёт
/// `DynamicImage::from_decoder` и ориентацию НЕ применяет, поэтому tag
/// Orientation читаем с декодера и крутим сами: без этого фото с телефона
/// приедет повёрнутым на 90° и физическая непрерывность по швам поедет.
pub fn load_source(path: &Path) -> Result<SourceImage, Error> {
    let to_err = decode_err(path);
    let mut decoder = ImageReader::open(path)
        .map_err(Error::Io)?
        .with_guessed_format()
        .map_err(Error::Io)?
        .into_decoder()
        .map_err(&to_err)?;
    let orientation = decoder.orientation().map_err(&to_err)?;
    let mut img = DynamicImage::from_decoder(decoder).map_err(&to_err)?;
    img.apply_orientation(orientation);
    let data = img.to_rgba8();
    let (width, height) = data.dimensions();
    Ok(SourceImage { data, width, height })
}

fn decode_err(path: &Path) -> impl '_ + Fn(image::ImageError) -> Error {
    let path = path.to_path_buf();
    move |e| Error::ImageDecode { path: path.clone(), reason: e.to_string() }
}

/// Чёрный холст bounding box: мёртвые пиксели (например 1920x200 над DP-2)
/// не показывает ни один экран при `spanned`, поэтому белый/подмалёвка там —
/// только шум. `--preview` заштриховывает их явно (Task 14).
pub fn canvas(layout: &Layout) -> RgbaImage {
    RgbaImage::from_pixel(layout.width, layout.height, Rgba([0, 0, 0, 255]))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeMap;
    use std::path::PathBuf;

    fn fixture(name: &str) -> PathBuf {
        Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures").join(name)
    }

    #[test]
    fn reads_plain_png_dims() {
        let s = load_source(&fixture("1x1.png")).expect("loads");
        assert_eq!((s.width, s.height), (1, 1));
    }

    #[test]
    fn missing_file_is_io_not_decode() {
        let e = load_source(Path::new("/nonexistent/a.jpg")).expect_err("must fail");
        assert_eq!(e.rc(), 6, "{e}");
        assert!(matches!(e, Error::Io(_)), "ожидался Error::Io, пришёл другой вариант: {e}");
    }

    #[test]
    fn garbage_bytes_are_image_decode_not_panic() {
        let tmp = std::env::temp_dir().join(format!("wallfit-garbage-{}.png", std::process::id()));
        std::fs::write(&tmp, b"not an image at all").expect("write");
        let e = load_source(&tmp).expect_err("must fail");
        assert_eq!(e.rc(), 5, "{e}");
        assert!(matches!(e, Error::ImageDecode { .. }));
        std::fs::remove_file(&tmp).ok();
    }

    #[test]
    fn exif_orientation_is_applied_before_geometry() {
        // 2x1 с EXIF Orientation=6 (Rotate90) обязан стать 1x2
        let s = load_source(&fixture("exif_6_2x1.jpg")).expect("loads");
        assert_eq!((s.width, s.height), (1, 2), "EXIF не применён: {:?}", (s.width, s.height));
        // Размера мало: он не отличает Rotate90 от Rotate270. При
        // Orientation=6 правый, красный, столбец уходит ВНИЗ, поэтому
        // сравниваем каналы (JPEG потерян, байты не равны). Замеры на
        // фикстуре: (0,0) = [91, 0, 0, 255], (0,1) = [189, 30, 24, 255].
        let top = s.data.get_pixel(0, 0).0;
        let bottom = s.data.get_pixel(0, 1).0;
        assert!(bottom[0] > top[0] && bottom[1] >= top[1] && bottom[2] >= top[2],
            "красный обязан расти сверху вниз (Rotate90): top {top:?}, bottom {bottom:?}");
    }

    #[test]
    fn jpeg_without_exif_keeps_the_stored_dims_and_order() {
        // Тот же 2x1, но без APP1/EXIF вовсе: orientation() даёт NoTransforms,
        // значит ни размера, ни порядка пикселей менять нельзя. Ловит
        // unconditional rotate90, который здесь даёт (1, 2) вместо (2, 1).
        let s = load_source(&fixture("plain_2x1.jpg")).expect("loads");
        assert_eq!((s.width, s.height), (2, 1), "без EXIF крутить нечем: {:?}", (s.width, s.height));
        let left = s.data.get_pixel(0, 0).0;
        let right = s.data.get_pixel(1, 0).0;
        assert!(right[0] > left[0] && right[1] >= left[1] && right[2] >= left[2],
            "красный обязан расти слева направо: left {left:?}, right {right:?}");
    }

    #[test]
    fn canvas_is_bbox_black() {
        let l = Layout { width: 2944, height: 1280, monitors: vec![], bezels: BTreeMap::new() };
        let c = canvas(&l);
        assert_eq!((c.width(), c.height()), (2944, 1280));
        assert_eq!(c.get_pixel(1500, 100), &image::Rgba([0, 0, 0, 255]));
        assert!(c.pixels().all(|p| *p == Rgba([0, 0, 0, 255])), "холст не целиком чёрный");
    }
}
