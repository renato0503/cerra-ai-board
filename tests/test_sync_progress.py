import json
from threading import Event

from PIL import Image, ImageDraw, ImageFont

from backend import main, vault


def test_sync_endpoint_exposes_ephemeral_progress_without_content(
    tmp_path, monkeypatch
):
    (tmp_path / "ata.txt").write_text("deliberacao sigilosa", encoding="utf8")
    (tmp_path / "foto.unsupported").write_text("conteudo", encoding="utf8")
    monkeypatch.setattr(main, "workspace", lambda key: tmp_path)

    result = main.synchronize("progresso-test")
    status = main.sync_status("progresso-test")

    assert result["summary"].endswith("1/2 prontos")
    assert result["cancelled"] is False
    assert status == {
        "state": "complete",
        "processed": 2,
        "total": 2,
        "current": "",
        "page": 0,
        "pages": 0,
        "failed": True,
        "cancelled": False,
    }
    assert "deliberacao sigilosa" not in json.dumps(status)


def test_sync_cancel_checkpoints_and_resumes_without_reconverting(
    tmp_path, monkeypatch
):
    (tmp_path / "01_ata.txt").write_text("Primeira ata", encoding="utf8")
    (tmp_path / "02_dre.txt").write_text("Segunda dre", encoding="utf8")
    cancel = Event()
    converted = []
    real_convert = vault.convert

    def tracked_convert(name, data, **kwargs):
        converted.append(name)
        blocks = list(real_convert(name, data, **kwargs))
        if name == "01_ata.txt":
            cancel.set()
        return iter(blocks)

    monkeypatch.setattr(vault, "convert", tracked_convert)
    first = vault.sync(tmp_path, cancel=cancel)
    assert set(first) == {"01_ata.txt"}
    assert converted == ["01_ata.txt"]
    assert vault.canonical(tmp_path, "01_ata.txt").is_file()

    # Resume: must NOT reconvert 01_ata.txt, only 02_dre.txt
    converted.clear()
    second = vault.sync(tmp_path)
    assert set(second) == {"01_ata.txt", "02_dre.txt"}
    assert converted == ["02_dre.txt"]


def test_sync_reports_per_page_progress_and_ocr_meta(tmp_path, monkeypatch):
    frames = []
    for label in ("Receita 1250", "Lucro 340"):
        img = Image.new("RGB", (500, 90), "white")
        ImageDraw.Draw(img).text(
            (10, 10),
            label,
            font=ImageFont.truetype("arial.ttf", 34),
            fill="black",
        )
        frames.append(img)
    tiff_path = tmp_path / "balancete.tiff"
    frames[0].save(tiff_path, save_all=True, append_images=frames[1:])

    page_events = []
    records = vault.sync(
        tmp_path,
        on_page=lambda proc, total, cur, p, n: page_events.append((cur, p, n)),
    )
    assert ("balancete.tiff", 1, 2) in page_events
    assert ("balancete.tiff", 2, 2) in page_events
    assert records["balancete.tiff"]["ocr_pages"] == 2
    assert records["balancete.tiff"]["has_warning"] is True

    monkeypatch.setattr(main, "workspace", lambda key: tmp_path)
    meta = main.files_meta("ocr-meta-test")
    assert meta["balancete.tiff"] == {
        "error": "",
        "ocr_pages": 2,
        "has_warning": True,
    }


def test_sync_retry_failed_only_retries_failed_documents(tmp_path, monkeypatch):
    (tmp_path / "01_ok.txt").write_text("ok", encoding="utf8")
    (tmp_path / "02_flaky.txt").write_text("flaky", encoding="utf8")
    real_convert = vault.convert
    calls = []
    fail_once = {"flag": True}

    def flaky_convert(name, data, **kwargs):
        calls.append(name)
        if name == "02_flaky.txt" and fail_once["flag"]:
            fail_once["flag"] = False
            raise ValueError("Arquivo em uso")
        return real_convert(name, data, **kwargs)

    monkeypatch.setattr(vault, "convert", flaky_convert)
    first = vault.sync(tmp_path)
    assert not first["01_ok.txt"].get("error")
    assert first["02_flaky.txt"]["error"] == "Arquivo em uso"

    calls.clear()
    second = vault.sync(tmp_path, retry_failed=True)
    assert calls == ["02_flaky.txt"]
    assert not second["02_flaky.txt"].get("error")
    assert not second["01_ok.txt"].get("error")


def test_cancel_sync_endpoint_returns_false_when_idle(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "workspace", lambda key: tmp_path)
    assert main.cancel_sync("idle-vault") == {"cancelled": False}
