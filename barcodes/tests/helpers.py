from io import BytesIO

import barcode
from barcode.writer import ImageWriter
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageDraw, ImageFont


def font(size, bold=False):
    try:
        return ImageFont.truetype("arialbd.ttf" if bold else "arial.ttf", size)
    except OSError:
        return ImageFont.load_default(size)


def box_photo(code="4006381333931", lines=("PHILIPS", "LED Bulb 9W B22 Cool Day Light", "Model: 929002", "MRP Rs. 199")):
    """A fake product box: printed text and (optionally) an EAN-13 barcode, slightly tilted."""
    image = Image.new("RGB", (1400, 1000), "white")
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(lines):
        draw.text((80, 60 + i * 80), line, font=font(64 if i == 0 else 44, bold=i == 0), fill="black")
    if code:
        bars = barcode.get("ean13", code, writer=ImageWriter()).render({"module_width": 0.4, "module_height": 18, "dpi": 200})
        image.paste(bars, (80, 420))
    image = image.rotate(3, expand=True, fillcolor="white")
    buffer = BytesIO()
    image.save(buffer, "JPEG", quality=88)
    return SimpleUploadedFile("box.jpg", buffer.getvalue(), content_type="image/jpeg")
