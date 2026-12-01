import io
import os
from pathlib import Path

import pymupdf

WINDOWS_DEFAULT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")


def ocr_text_from_pdf(pdf_path, dpi=200):
    try:
        import pytesseract
        from PIL import Image
    except ImportError as e:
        raise RuntimeError("OCR needs: pip install pytesseract pillow (and the Tesseract app)") from e

    cmd = os.getenv("TESSERACT_CMD")
    if cmd:
        pytesseract.pytesseract.tesseract_cmd = cmd
    elif WINDOWS_DEFAULT.exists():
        pytesseract.pytesseract.tesseract_cmd = str(WINDOWS_DEFAULT)

    doc = pymupdf.open(pdf_path)
    pages = []
    try:
        for page in doc:
            pix = page.get_pixmap(dpi=dpi)
            image = Image.open(io.BytesIO(pix.tobytes("png")))
            pages.append(pytesseract.image_to_string(image))
    except pytesseract.TesseractNotFoundError as e:
        raise RuntimeError("Tesseract is not installed or not on PATH (set TESSERACT_CMD)") from e
    finally:
        doc.close()
    return "\n".join(pages)
