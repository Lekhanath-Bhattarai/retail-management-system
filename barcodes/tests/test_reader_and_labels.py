"""Reading barcodes and text from photos, and drawing label barcodes. No database needed."""

from django.core.files.uploadedfile import SimpleUploadedFile
from django.template import Context, Template
from django.test import SimpleTestCase, override_settings

from barcodes import reader
from barcodes.labels import barcode_svg, bar_pattern, is_valid_ean13, symbology

from .helpers import box_photo


class ReadPhotoTests(SimpleTestCase):
    def test_barcode_and_text_are_read(self):
        reading = reader.read_photo(box_photo())
        self.assertEqual(reading.barcode, "4006381333931")
        self.assertEqual(reading.barcodes[0][0], "EAN13")
        self.assertTrue(any("9W" in line for line in reading.lines))

    def test_barcode_only_skips_text(self):
        reading = reader.read_photo(box_photo(), want_text=False)
        self.assertEqual(reading.barcode, "4006381333931")
        self.assertEqual(reading.lines, [])

    def test_auto_reads_text_only_without_barcode(self):
        self.assertEqual(reader.read_photo(box_photo(), want_text="auto").lines, [])
        self.assertTrue(reader.read_photo(box_photo(code=None), want_text="auto").lines)

    def test_not_an_image(self):
        with self.assertRaises(reader.PhotoError):
            reader.read_photo(SimpleUploadedFile("x.jpg", b"not an image"))

    def test_too_large(self):
        upload = SimpleUploadedFile("x.jpg", b"0" * 10)
        upload.size = reader.MAX_UPLOAD_BYTES + 1
        with self.assertRaisesMessage(reader.PhotoError, "larger than"):
            reader.read_photo(upload)


class LabelTests(SimpleTestCase):
    def test_symbology(self):
        self.assertTrue(is_valid_ean13("4006381333931"))
        self.assertFalse(is_valid_ean13("4006381333932"))
        self.assertEqual(symbology("4006381333931"), "ean13")
        self.assertEqual(symbology("DEMO-SW1"), "code128")

    def test_svg_is_produced_or_none(self):
        svg = barcode_svg("DEMO-SW1")
        self.assertIn("<svg", svg)
        self.assertIn('aria-label="Barcode DEMO-SW1"', svg)
        self.assertIsNone(barcode_svg("ΩΩΩ"))

    def test_value_is_escaped(self):
        self.assertIn("Barcode A&lt;B", barcode_svg("A<B"))

    def test_printed_label_scans_back(self):
        """Round trip: draw the label barcode as an image and read it with the photo reader."""
        from PIL import Image

        for value in ["4006381333931", "DEMO-SW1"]:
            pattern = bar_pattern(value)
            row = [0 if bit == "1" else 255 for bit in "0" * 10 + pattern + "0" * 10]
            image = Image.new("L", (len(row), 1))
            image.putdata(row)
            image = image.resize((len(row) * 4, 120), Image.Resampling.NEAREST)
            self.assertEqual([text for _kind, text in reader.read_barcodes(image)], [value])

    @override_settings(BARCODES={"CURRENCY": "NPR"})
    def test_template_tags(self):
        html = Template("{% load barcode_tags %}{% barcode_svg code %}|{{ price|money }}").render(
            Context({"code": "4006381333931", "price": "1199.5"}))
        self.assertIn("<svg", html)
        self.assertTrue(html.endswith("|NPR 1,199.50"))
        self.assertEqual(Template("{% load barcode_tags %}{% barcode_svg '' %}").render(Context()), "")
