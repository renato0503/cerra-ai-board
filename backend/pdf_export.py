"""Paginated PDF rendering using the same PDFium runtime as ingestion."""

import ctypes
import textwrap

import pypdfium2 as pdfium


def render(buf, title, date, rows, theme):
    raw = pdfium.raw
    pages = [[]]
    y = 788

    def paragraph(text, size, color, gap):
        nonlocal y
        if not text.strip():
            y -= gap
            return
        for line in textwrap.wrap(text, width=max(18, int(500 / (size * 0.64)))) or [
            ""
        ]:
            if y < 62:
                pages.append([])
                y = 788
            pages[-1].append((line, size, color, y))
            y -= size * 1.45
        y -= gap

    paragraph(title, theme["titulo"], theme["primaria"], 8)
    paragraph(date, 10, theme["texto"], 10)
    for section, value, source in rows:
        paragraph(section, 14, theme["primaria"], 3)
        paragraph(value, theme["corpo"], theme["texto"], 3)
        paragraph(source, 9, theme["texto"], 9)
    with pdfium.PdfDocument.new() as doc:
        for i, lines in enumerate(pages, 1):
            page = doc.new_page(595, 842)
            for text, size, color, ypos in [
                *lines,
                (f"{i} / {len(pages)}", 9, theme["texto"], 30),
            ]:
                obj = raw.FPDFPageObj_NewTextObj(doc, b"Helvetica", size)
                encoded = text.encode("utf-16le") + b"\0\0"
                chars = (ctypes.c_ushort * (len(encoded) // 2)).from_buffer_copy(
                    encoded
                )
                if not raw.FPDFText_SetText(obj, chars):
                    raw.FPDFPageObj_Destroy(obj)
                    raise ValueError("Texto incompatível com o PDF")
                raw.FPDFPageObj_SetFillColor(obj, *bytes.fromhex(color), 255)
                raw.FPDFPageObj_Transform(obj, 1, 0, 0, 1, 46, ypos)
                raw.FPDFPage_InsertObject(page, obj)
            if not raw.FPDFPage_GenerateContent(page):
                raise ValueError("Erro ao renderizar página")
            page.close()
        doc.save(buf)
