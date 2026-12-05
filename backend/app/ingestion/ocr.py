"""Optional Tesseract OCR support for scanned PDF pages."""

import io
import shutil
from typing import Any


def is_ocr_available() -> bool:
    """Check whether both pytesseract and the tesseract binary are available."""
    if shutil.which("tesseract") is None:
        return False
    try:
        import pytesseract  # noqa: F401
        from PIL import Image  # noqa: F401
        return True
    except ImportError:
        return False


def ocr_pdf_page(page: Any, dpi: int = 200) -> str:
    """Render a PyMuPDF page to an image and run Tesseract OCR."""
    if not is_ocr_available():
        raise RuntimeError(
            "OCR is enabled (ENABLE_OCR=true), but Tesseract OCR binary or pytesseract is unavailable."
        )
    import pytesseract
    from PIL import Image

    pix = page.get_pixmap(dpi=dpi)
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    text = pytesseract.image_to_string(img)
    return text.strip()
