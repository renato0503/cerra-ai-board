import asyncio
from io import BytesIO

import pypdfium2
import pytest
from fastapi import HTTPException
from PIL import Image
from starlette.requests import Request
from starlette.responses import Response

from backend import main


def test_local_pdf_preview_renders_only_unchanged_manifest_page(tmp_path, monkeypatch):
    root = tmp_path / "cofre"
    root.mkdir()
    original = root / "ata.pdf"
    buffer = BytesIO()
    with pypdfium2.PdfDocument.new() as document:
        page = document.new_page(595, 842)
        pypdfium2.raw.FPDFPage_GenerateContent(page)
        page.close()
        document.save(buffer)
    original.write_bytes(buffer.getvalue())
    info = original.stat()
    monkeypatch.setattr(main, "workspace", lambda key: root)
    monkeypatch.setattr(
        main,
        "records",
        lambda path: {"ata.pdf": {"stamp": [info.st_size, info.st_mtime_ns]}},
    )

    response = main.preview_page("cofre", "ata.pdf", 1)

    assert response.media_type == "image/png"
    with Image.open(BytesIO(response.body)) as rendered:
        assert rendered.format == "PNG"
        assert rendered.size[0] > 0 and rendered.size[1] > 0
    with pytest.raises(HTTPException, match="Página não encontrada"):
        main.preview_page("cofre", "ata.pdf", 2)


def test_local_pdf_preview_rejects_stale_and_unlisted_files(tmp_path, monkeypatch):
    root = tmp_path / "cofre"
    root.mkdir()
    original = root / "ata.pdf"
    original.write_bytes(b"nao precisa abrir")
    monkeypatch.setattr(main, "workspace", lambda key: root)
    monkeypatch.setattr(
        main,
        "records",
        lambda path: {"ata.pdf": {"stamp": [1, 1]}},
    )

    with pytest.raises(ValueError, match="Atualize o cofre"):
        main.preview_page("cofre", "ata.pdf", 1)
    with pytest.raises(HTTPException, match="Página original indisponível"):
        main.preview_page("cofre", "../fora.pdf", 1)


def test_local_raster_and_multipage_tiff_preview(tmp_path, monkeypatch):
    root = tmp_path / "cofre"
    root.mkdir()
    image_path = root / "scan.png"
    tiff_path = root / "anexo.tiff"
    Image.new("RGB", (40, 30), "white").save(image_path)
    first = Image.new("RGB", (40, 30), "white")
    second = Image.new("RGB", (40, 30), "red")
    first.save(tiff_path, format="TIFF", save_all=True, append_images=[second])
    first.close()
    second.close()
    image_info = image_path.stat()
    tiff_info = tiff_path.stat()
    monkeypatch.setattr(main, "workspace", lambda key: root)
    monkeypatch.setattr(
        main,
        "records",
        lambda path: {
            "scan.png": {"stamp": [image_info.st_size, image_info.st_mtime_ns]},
            "anexo.tiff": {"stamp": [tiff_info.st_size, tiff_info.st_mtime_ns]},
        },
    )

    image_response = main.preview_page("cofre", "scan.png", 1)
    tiff_response = main.preview_page("cofre", "anexo.tiff", 2)

    assert image_response.media_type == tiff_response.media_type == "image/png"
    with Image.open(BytesIO(tiff_response.body)) as rendered:
        assert rendered.getpixel((20, 15)) == (255, 0, 0)
    with pytest.raises(HTTPException, match="Página não encontrada na imagem"):
        main.preview_page("cofre", "scan.png", 2)


def test_pdf_preview_get_requires_local_request_marker():
    async def downstream(request):
        return Response("ok")

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/cofre/preview",
        "headers": [(b"host", b"127.0.0.1:8765")],
        "query_string": b"",
        "server": ("127.0.0.1", 8765),
        "client": ("127.0.0.1", 12345),
        "scheme": "http",
        "http_version": "1.1",
    }

    denied = asyncio.run(main.local_only(Request(scope), downstream))
    assert denied.status_code == 403
    scope["headers"].append((b"x-cerra", b"local"))
    allowed = asyncio.run(main.local_only(Request(scope), downstream))
    assert allowed.status_code == 200
    scope["method"] = "POST"
    scope["path"] = "/api/cofre/chat/00000000-0000-0000-0000-000000000001/cancel"
    scope["headers"] = [(b"host", b"127.0.0.1:8765")]
    denied_cancel = asyncio.run(main.local_only(Request(scope), downstream))
    assert denied_cancel.status_code == 403
    scope["headers"].append((b"x-cerra", b"local"))
    allowed_cancel = asyncio.run(main.local_only(Request(scope), downstream))
    assert allowed_cancel.status_code == 200
