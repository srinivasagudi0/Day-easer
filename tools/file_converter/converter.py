from PIL import Image
from pillow_heif import register_heif_opener
from pathlib import Path
import subprocess

register_heif_opener()

def convert_image(input_path, output_format):
    source = Path(input_path)
    output_format = output_format.lower()

    if output_format not in ["png", "jpg", "webp", "bmp"]:
        raise ValueError("Unsupported format")

    output_path = source.with_name(
        f"{source.stem}_converted.{output_format}"
    )

    with Image.open(source) as image:
        if output_format in ["jpg", "bmp"]:
            image = image.convert("RGB")

        image.save(output_path, format="JPEG" if output_format == "jpg" else output_format.upper())

    return str(output_path)

def convert_media(input_path, output_format):
    source = Path(input_path)
    output_format = output_format.lower()

    supported = ["mp3", "wav", "m4a", "mp4", "mov", "webm"]

    if output_format not in supported:
        raise ValueError("Unsupported format")

    output_path = source.with_name(
        f"{source.stem}_converted.{output_format}"
    )

    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(source), str(output_path)],
            check=True, capture_output=True, text=True
        )
    except FileNotFoundError as error:
        raise RuntimeError("ffmpeg is not installed on the server") from error
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or "").splitlines()
        raise RuntimeError(detail[-1] if detail else "Media conversion failed") from error
    return str(output_path)
