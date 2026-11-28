"""Create two raster-only scan/photo PDFs from the detailed text-based sources."""
from io import BytesIO
from pathlib import Path
import random

import fitz
from PIL import Image, ImageEnhance, ImageFilter, ImageOps
from make_sample_pdfs import invoice_pdf

ROOT = Path(__file__).parent
SAMPLES = ROOT / "sample_invoices"


def rasterize(source: Path, target: Path, angle: float, blur: float, photo_finish: bool, style="color"):
    with fitz.open(source) as doc:
        page = doc[0]
        pix = page.get_pixmap(matrix=fitz.Matrix(2.2, 2.2), alpha=False)
        image = Image.open(BytesIO(pix.tobytes("png"))).convert("RGB")
    image = image.rotate(angle, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=(246, 244, 237) if photo_finish else "white")
    if blur:
        image = image.filter(ImageFilter.GaussianBlur(blur))
    if style == "gray":
        image = ImageOps.grayscale(image).convert("RGB")
        image = ImageEnhance.Contrast(image).enhance(0.82)
    elif style == "bw":
        gray = ImageOps.grayscale(image)
        image = gray.point(lambda pixel: 255 if pixel > 172 else 0).convert("RGB")
    elif style == "blur":
        image = ImageOps.grayscale(image).convert("RGB")
        image = ImageEnhance.Contrast(image).enhance(0.48)
        image = image.filter(ImageFilter.GaussianBlur(max(blur, 1.8)))
    elif style == "color":
        # Warm paper tint plus uneven color/contrast resembles a phone photo.
        r, g, b = image.split()
        image = Image.merge("RGB", (ImageEnhance.Brightness(r).enhance(1.02),
                                     ImageEnhance.Brightness(g).enhance(1.0),
                                     ImageEnhance.Brightness(b).enhance(0.94)))
    elif style == "cool":
        # Cool copier cast with slightly uneven blue channel.
        r, g, b = image.split()
        image = Image.merge("RGB", (ImageEnhance.Brightness(r).enhance(0.93),
                                     ImageEnhance.Brightness(g).enhance(0.98),
                                     ImageEnhance.Brightness(b).enhance(1.08)))
    if photo_finish:
        image = ImageEnhance.Color(image).enhance(0.72)
        image = ImageEnhance.Contrast(image).enhance(0.91)
        # Subtle paper/camera noise keeps text legible while making this an image-only edge case.
        pixels = image.load()
        randomizer = random.Random(241)
        for _ in range((image.width * image.height) // 90):
            x = randomizer.randrange(image.width)
            y = randomizer.randrange(image.height)
            r, g, b = pixels[x, y]
            delta = randomizer.choice((-12, -8, 8, 12))
            pixels[x, y] = (max(0, min(255, r + delta)), max(0, min(255, g + delta)), max(0, min(255, b + delta)))
    encoded = BytesIO()
    image.save(encoded, format="JPEG", quality=78 if photo_finish else 88, optimize=True)
    result = fitz.open()
    output_page = result.new_page(width=612, height=792)
    output_page.insert_image(output_page.rect, stream=encoded.getvalue())
    result.save(target, garbage=4, deflate=True)
    result.close()


if __name__ == "__main__":
    source_fixture = SAMPLES / "photo_scan_source.txt"
    source_pdf = ROOT / "tmp" / "photo_scan_source.pdf"
    source_pdf.parent.mkdir(parents=True, exist_ok=True)
    source_pdf.write_bytes(invoice_pdf(source_fixture.read_text(encoding="utf-8")))
    rasterize(source_pdf, SAMPLES / "photo_blurry_scan.pdf", angle=-1.9, blur=0.65, photo_finish=True)
    scan_cases = {
        "development_extra_22": ("color", -1.2, 0.15),
        "development_extra_23": ("cool", 1.0, 0.35),
        "development_extra_24": ("bw", -0.4, 0.0),
        "development_extra_25": ("blur", 2.1, 1.4),
    }
    for stem, (style, angle, blur) in scan_cases.items():
        path = SAMPLES / f"{stem}.pdf"
        if path.exists():
            rasterize(path, path, angle=angle, blur=blur, photo_finish=(style == "color"), style=style)
            print(f"Created {path.name} ({style} image-only scan)")
    print("Created photo_blurry_scan.pdf (raster-only, rotated photo-style invoice)")
