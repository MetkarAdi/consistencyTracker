"""Extract text from uploaded document bytes."""
from io import BytesIO
from pathlib import Path
import os
import shutil
import pymupdf
from docx import Document
from PIL import Image
import pytesseract

MAX_BYTES = 20 * 1024 * 1024
OCR_TIMEOUT_SECONDS = 60

# Windows installers may place Tesseract outside the running process's PATH.
if os.name == "nt" and not shutil.which("tesseract"):
    executable = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tesseract-OCR" / "tesseract.exe"
    if executable.is_file():
        pytesseract.pytesseract.tesseract_cmd = str(executable)


def extract_text(filename: str, content: bytes) -> str:
    if len(content) > MAX_BYTES:
        raise ValueError("Document exceeds 20 MiB")
    suffix = Path(filename).suffix.lower()
    stream = BytesIO(content)
    if suffix == ".txt":
        return content.decode("utf-8-sig")
    if suffix == ".docx":
        doc = Document(stream)
        return "\n".join([p.text for p in doc.paragraphs] +
                         ["\t".join(c.text for c in row.cells) for t in doc.tables for row in t.rows])
    if suffix == ".pdf":
        pages = []
        with pymupdf.open(stream=content, filetype="pdf") as pdf:
            for page in pdf:
                text = page.get_text()
                if not text.strip():
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
                    text = pytesseract.image_to_string(
                        Image.frombytes("RGB", (pix.width, pix.height), pix.samples), timeout=OCR_TIMEOUT_SECONDS)
                pages.append(text)
        return "\n".join(pages)
    if suffix in (".png", ".jpg", ".jpeg", ".webp", ".tiff"):
        with Image.open(stream) as image:
            return pytesseract.image_to_string(image, timeout=OCR_TIMEOUT_SECONDS)
    raise ValueError("Unsupported document format")
