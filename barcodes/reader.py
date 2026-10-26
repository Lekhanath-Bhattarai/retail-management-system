"""Read barcodes and printed text from a photo, on the server (works offline).

- Barcodes: zxing-cpp (EAN-13, UPC, Code 128, QR, ...). Works on photos from any phone,
  so a barcode can be read even where there is no scanner or the browser cannot scan.
- Text: RapidOCR (ONNX models bundled with the library). Used to search by photo when
  the photo has no barcode.

Both are optional: if a library is missing, reading simply returns nothing for that part.
This module does not need Django.
"""

import logging
import re
import threading
from dataclasses import dataclass, field
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

log = logging.getLogger(__name__)

OCR_MAX_SIDE = 1600       # text is readable at this size and OCR stays around 1-2 s
MIN_CONFIDENCE = 0.6
RETAIL_FORMATS = ("EAN13", "EAN8", "UPCA", "UPCE")
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 50_000_000  # ~50 megapixels: larger is refused (protects the server's memory)
ACCEPTED_FORMATS = {"JPEG", "PNG", "WEBP", "GIF", "BMP", "TIFF", "MPO"}  # MPO = some phone JPEGs

_ocr_engine = None
_ocr_lock = threading.Lock()  # one OCR at a time keeps memory use predictable


class PhotoError(ValueError):
    """The upload is not a photo we can read. The message is safe to show to the user."""


@dataclass
class Reading:
    barcodes: list = field(default_factory=list)   # [(format, text)]
    lines: list = field(default_factory=list)      # text lines, top to bottom
    ocr_available: bool = True

    @property
    def barcode(self):
        """Best barcode for a product: retail codes first."""
        for kind, text in self.barcodes:
            if kind in RETAIL_FORMATS:
                return text
        return self.barcodes[0][1] if self.barcodes else ""

    @property
    def words(self):
        return [w for line in self.lines for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9\-\.]*", line)]


def open_image(uploaded):
    """An upright RGB image from an uploaded file (or any file-like object / path)."""
    size = getattr(uploaded, "size", None)
    if size is not None and size > MAX_UPLOAD_BYTES:
        raise PhotoError(f"The photo is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
    try:
        image = Image.open(uploaded)
        if image.format not in ACCEPTED_FORMATS:
            raise PhotoError("Use a JPEG, PNG or WebP photo.")
        if image.width * image.height > MAX_PIXELS:
            raise PhotoError("The photo has too many pixels. Use a smaller photo.")
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise PhotoError("This file is not a photo the system can read. Use a JPEG, PNG or WebP photo.")
    return ImageOps.exif_transpose(image).convert("RGB")  # phone photos are often stored sideways


def read_barcodes(image):
    try:
        import zxingcpp
    except ImportError:
        return []
    try:
        return [(r.format.name, r.text) for r in zxingcpp.read_barcodes(image.convert("RGB")) if r.text]
    except Exception:
        log.exception("Barcode reading failed")
        return []


def _engine():
    global _ocr_engine
    if _ocr_engine is None:
        from rapidocr_onnxruntime import RapidOCR

        _ocr_engine = RapidOCR()
    return _ocr_engine


def read_text(image):
    """Text lines (top to bottom), or None if OCR is not installed."""
    try:
        engine = _engine()
    except ImportError:
        return None
    small = image.convert("RGB")
    small.thumbnail((OCR_MAX_SIDE, OCR_MAX_SIDE))
    buffer = BytesIO()
    small.save(buffer, "JPEG", quality=92)
    try:
        with _ocr_lock:
            result, _elapse = engine(buffer.getvalue())
    except Exception:
        log.exception("Text reading failed")
        return []
    found = [(box[0][1], box[0][0], text.strip()) for box, text, score in (result or [])
             if score >= MIN_CONFIDENCE and text.strip()]
    return [text for _y, _x, text in sorted(found)]


def read_photo(uploaded, want_text=True):
    """Barcodes and text lines from an uploaded photo.

    want_text: True = always read text; "auto" = only if no barcode was found (faster
    for searching); False = barcodes only.
    Raises PhotoError if the file is not a usable image.
    """
    image = open_image(uploaded)
    reading = Reading(barcodes=read_barcodes(image))
    if want_text is True or (want_text == "auto" and not reading.barcodes):
        lines = read_text(image)
        if lines is None:
            reading.ocr_available = False
        else:
            reading.lines = lines
    return reading
