from pathlib import Path

PDF_MAGIC = b"%PDF-"


def sniff_ext_from_bytes(data: bytes) -> str | None:
    if data.startswith(PDF_MAGIC):
        return ".pdf"
    head = (data[:2048] or b"").lstrip().lower()
    if head.startswith(b"<!doctype html") or b"<html" in head:
        return ".html"
    return None


def is_pdf_file(path: str | Path) -> bool:
    try:
        with open(path, "rb") as f:
            head = f.read(1024) or b""
        head_stripped = head.lstrip(b"\xef\xbb\xbf \t\r\n\0")
        return head_stripped.startswith(PDF_MAGIC)
    except Exception:
        return False
