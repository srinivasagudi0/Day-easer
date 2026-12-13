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

    if output_path.exists():
        raise FileExistsError("Output already exists")

    with Image.open(source) as image:
        if output_format in ["jpg", "bmp"]:
            image = image.convert("RGB")

        image.save(output_path)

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

    subprocess.run([
        "ffmpeg",
        "-n",
        "-i", str(source),
        str(output_path)
    ], check=True)
    return str(output_path)

path = Path(__file__).parent / "a.avif"
result = convert_image(str(path), "jpg")
print(result)