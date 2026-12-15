import io
import zipfile

from docx import Document
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation

from backend import vault
from backend.convert import convert
from backend.retrieval import chunks, select
from scripts.check_licenses import approved


def serialized(book):
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


def test_recursive_incremental(tmp_path, monkeypatch):
    folder = tmp_path / "ano" / "dezembro"
    folder.mkdir(parents=True)
    doc = folder / "Ata.txt"
    doc.write_text("Primeira reunião", encoding="utf8")
    (folder / "~$bloqueado.txt").touch()
    (folder / "Ata.tmp").touch()
    (tmp_path / "Ata.txt").write_text("Outro conselho", encoding="utf8")
    first = vault.sync(tmp_path)
    assert set(first) == {"ano/dezembro/Ata.txt", "Ata.txt"}

    def unexpected(*args):
        raise AssertionError("reconversão")

    with monkeypatch.context() as m:
        m.setattr(vault, "convert", unexpected)
        assert vault.sync(tmp_path) == first
        doc.rename(folder / "Ata final.txt")
        second = vault.sync(tmp_path)
        assert (
            second["ano/dezembro/Ata final.txt"]["sha256"]
            == first["ano/dezembro/Ata.txt"]["sha256"]
        )
    assert not vault.canonical(tmp_path, "ano/dezembro/Ata.txt").exists()
    (tmp_path / "Ata.txt").unlink()
    (folder / "Ata final.txt").write_text("Revisão", encoding="utf8")
    last = vault.sync(tmp_path)
    assert list(last) == ["ano/dezembro/Ata final.txt"]
    assert list(
        vault.passages(tmp_path, next(iter(last)), next(iter(last.values())))
    ) == [("Texto", "Revisão")]


def test_sync_reports_each_file_without_exposing_document_content(tmp_path):
    (tmp_path / "a.txt").write_text("conteudo confidencial", encoding="utf8")
    (tmp_path / "b.unsupported").write_text("outro conteudo", encoding="utf8")
    updates = []

    vault.sync(
        tmp_path,
        progress=lambda processed, current, failed: updates.append(
            (processed, current, failed)
        ),
    )

    assert updates == [(1, "a.txt", False), (2, "b.unsupported", True)]
    assert "conteudo confidencial" not in repr(updates)


def test_office_zip():
    doc = Document()
    doc.add_paragraph("Deliberação aprovada")
    book = Workbook()
    book.active.append(["Item", None, "Valor"])
    book.active.append([None])
    book.active.append(["Receita", None, 145])
    slide = Presentation()
    slide.slides.add_slide(slide.slide_layouts[0]).shapes.title.text = "Investimentos"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, obj in [("ata.docx", doc), ("dre.xlsx", book), ("pauta.pptx", slide)]:
            z.writestr("dez/" + name, serialized(obj))
    rows = dict(convert("pack.zip", buf.getvalue()))
    assert rows["pack.zip > dez/ata.docx | Parágrafo 1"] == "Deliberação aprovada"
    assert (
        "[Aba: Sheet | L. 3] | Receita | 145"
        in rows["pack.zip > dez/dre.xlsx | Aba: Sheet"]
    )
    assert rows["pack.zip > dez/pauta.pptx | Slide 1"].startswith("Investimentos")


def test_image_pdf_ocr():
    frame = Image.new("RGB", (650, 100), "white")
    ImageDraw.Draw(frame).text(
        (10, 10), "Receita 1250", font=ImageFont.truetype("arial.ttf", 38), fill="black"
    )
    buf = io.BytesIO()
    frame.save(buf, format="PDF", resolution=144)
    ((marker, body),) = convert("receita.pdf", buf.getvalue())
    assert marker.startswith("p. 1 - OCR")
    assert "⚠️" in body and "1250" in body


def test_native_pdf():
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 300] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    stream = b"BT /F1 14 Tf 20 160 Td (Receita consolidada) Tj ET"
    objects.append(
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream"
    )
    data = b"%PDF-1.4\n"
    offsets = []
    for n, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += f"{n} 0 obj\n".encode() + obj + b"\nendobj\n"
    start = len(data)
    data += b"xref\n0 6\n0000000000 65535 f \n"
    for off in offsets:
        data += f"{off:010} 00000 n \n".encode()
    data += f"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n{start}\n%%EOF".encode()
    assert list(convert("resultado.pdf", data)) == [("p. 1", "Receita consolidada")]


def test_hybrid_and_full_context(tmp_path):
    (tmp_path / ".cerra").mkdir()
    sources = [
        {"path": str(i), "marker": "Texto", "text": "caixa" if i == 1 else "outros"}
        for i in range(8)
    ]

    def embed(t):
        return [1, 0] if t == "caixa" else [0, 1]

    assert select(tmp_path, sources, "caixa", 9999) == ("Integral", sources)
    mode, hits = select(tmp_path, sources, "caixa", 150, ("local", embed))
    assert mode == "BM25 + embeddings" and hits == [sources[1]]
    table = "| total | 125 |\n" * 1000
    assert list(chunks(table)) == [table]


def test_license_policy():
    for value in ["MIT OR GPL-3.0", "SSPL", "unknown", "MPL-2.0", "CC-BY-NC-4.0"]:
        assert not approved("example", "1", value)
    assert approved("example", "1", "Apache-2.0 OR MIT")
