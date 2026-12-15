"""Convert documents in memory. Archive member names are never filesystem paths."""

import csv
import io
import re
import zipfile
from collections.abc import Iterable, Iterator
from contextlib import closing
from pathlib import Path

import pypdfium2 as pdfium
import xlrd
from docx import Document
from docx.table import Table
from openpyxl import load_workbook
from PIL import Image
from pptx import Presentation

from .ocr import recognize
from .reading_checks import warnings

FORMATS = {
    ".pdf",
    ".xlsx",
    ".xls",
    ".csv",
    ".docx",
    ".pptx",
    ".zip",
    ".png",
    ".jpg",
    ".jpeg",
    ".tif",
    ".tiff",
    ".bmp",
    ".txt",
    ".md",
}


def cell(value: object) -> str:
    return "" if value is None else str(value).replace("|", r"\|").replace("\n", " ")


def sheet(name: str, rows: Iterable[Iterable[object]]) -> Iterator[tuple[str, str]]:
    data = [(i, list(map(cell, row))) for i, row in enumerate(rows, 1)]
    cols = sorted(
        {j for _, row in data for j, value in enumerate(row) if value.strip()}
    )
    lines = []
    for i, row in data:
        if any(v.strip() for v in row):
            values = [row[j] if j < len(row) else "" for j in cols]
            lines.append("| " + " | ".join([f"[Aba: {name} | L. {i}]", *values]) + " |")
            if len(lines) == 1:
                lines.append("| " + " | ".join(["---"] * (len(cols) + 1)) + " |")
    if lines:
        yield f"Aba: {name}", "\n".join(lines)


def ocr(image: Image.Image, page: int) -> tuple[str, str]:
    lines = list(recognize(image))
    score = min((confidence for _, confidence in lines), default=0)
    body = "\n".join(
        ("⚠️ " if confidence < 0.97 or re.search(r"\d", value) else "") + value
        for value, confidence in lines
    )
    for issue in warnings(value for value, _ in lines):
        body += "\n⚠️ " + issue
    return f"p. {page} - OCR • {score:.0%}", body or "⚠️ Página ilegível"


class ConversionCancelled(Exception):
    """Raised when document conversion is cancelled by the user."""


def _check_cancel(cancel) -> None:
    if cancel is not None and cancel.is_set():
        raise ConversionCancelled("Atualização cancelada pelo usuário.")


def convert(
    name: str, data: bytes, *, on_page=None, cancel=None
) -> Iterator[tuple[str, str]]:
    _check_cancel(cancel)
    ext = Path(name).suffix.lower()
    src = io.BytesIO(data)
    if ext == ".pdf":
        with pdfium.PdfDocument(data) as doc:
            total_pages = len(doc)
            for i, page in enumerate(doc, 1):
                _check_cancel(cancel)
                if on_page is not None:
                    on_page(i, total_pages)
                with closing(page.get_textpage()) as tp:
                    text = tp.get_text_bounded()
                clean = sum(c.isalnum() for c in text) >= 8 and not any(
                    char == "�" or "\ue000" <= char <= "\uf8ff" for char in text
                )
                if clean:
                    yield f"p. {i}", text
                area = page.get_width() * page.get_height()
                scans = (
                    obj.get_bounds()
                    for obj in page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE])
                )
                if not clean or any(
                    (r - l) * (t - b) > area * 0.35 for l, b, r, t in scans
                ):
                    _check_cancel(cancel)
                    yield ocr(page.render(scale=2).to_pil(), i)
    elif ext == ".xlsx":
        book = load_workbook(src, read_only=True, data_only=True)
        try:
            for ws in book:
                _check_cancel(cancel)
                yield from sheet(ws.title, ws.values)
        finally:
            book.close()
    elif ext == ".xls":
        for ws in xlrd.open_workbook(file_contents=data).sheets():
            _check_cancel(cancel)
            yield from sheet(ws.name, (ws.row_values(i) for i in range(ws.nrows)))
    elif ext == ".csv":
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252")
        try:
            dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        yield from sheet("CSV", csv.reader(io.StringIO(text), dialect))
    elif ext == ".docx":
        for i, block in enumerate(Document(src).iter_inner_content(), 1):
            _check_cancel(cancel)
            if isinstance(block, Table):
                yield from sheet(
                    f"Tabela {i}", ([c.text for c in r.cells] for r in block.rows)
                )
            elif block.text.strip():
                yield f"Parágrafo {i}", block.text
    elif ext == ".pptx":
        slides = list(Presentation(src).slides)
        total_slides = len(slides)
        for i, slide in enumerate(slides, 1):
            _check_cancel(cancel)
            if on_page is not None:
                on_page(i, total_slides)
            lines = []
            for shape in slide.shapes:
                if shape.has_text_frame:
                    lines.append(shape.text)
                if shape.has_table:
                    lines.extend(
                        " | ".join(c.text for c in row.cells)
                        for row in shape.table.rows
                    )
            yield f"Slide {i}", "\n".join(lines)
    elif ext == ".zip":
        with zipfile.ZipFile(src) as archive:
            if sum(z.file_size for z in archive.infolist()) > 256 * 1024**2:
                raise ValueError("ZIP excede 256 MiB descompactados")
            for item in archive.infolist():
                _check_cancel(cancel)
                if Path(item.filename).suffix.lower() in FORMATS - {".zip"}:
                    for marker, body in convert(
                        item.filename, archive.read(item), cancel=cancel
                    ):
                        yield f"{Path(name).name} > {item.filename} | {marker}", body
    elif ext in {".md", ".txt"}:
        yield "Texto", data.decode("utf-8-sig")
    else:
        with Image.open(src) as img:
            frames = img.n_frames if hasattr(img, "n_frames") else 1
            for i in range(frames):
                _check_cancel(cancel)
                if on_page is not None:
                    on_page(i + 1, frames)
                img.seek(i)
                yield ocr(img, i + 1)
