"""End-to-end client journey simulation over real loopback HTTP (uvicorn)."""

import io
import json
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import uvicorn
from docx import Document
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation

from backend import main, ollama, personas, reports, vault


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _serialize(obj) -> bytes:
    buf = io.BytesIO()
    obj.save(buf)
    return buf.getvalue()


def _create_board_pack(root: Path) -> None:
    fund = root / "00_Fundacional"
    nov = root / "2026-11_Reuniao"
    fund.mkdir(parents=True)
    nov.mkdir(parents=True)

    # 1. Contrato Social (.docx)
    doc = Document()
    doc.add_paragraph(
        "Cláusula 7.2: Investimentos de CAPEX acima de R$ 5 milhões exigem aprovação do conselho."
    )
    doc.save(fund / "Contrato_Social.docx")

    # 2. DRE Consolidado (.xlsx)
    wb = Workbook()
    ws = wb.active
    ws.title = "Consolidado"
    ws.append(["Conta", "Nov/2026"])
    ws.append(["Receita Líquida", 10000000])
    ws.append(["Lucro Bruto", 4200000])
    ws.append(["EBITDA", 1800000])
    ws.append(["Lucro Líquido", 950000])
    ws.append(["Ativo Circulante", 6000000])
    ws.append(["Passivo Circulante", 3000000])
    wb.save(nov / "DRE_Nov2026.xlsx")

    # 3. Board Pack (.pptx)
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = "Fechamento Novembro 2026 — Margens Preservadas"
    prs.save(nov / "Board_Pack.pptx")

    # 4. Ata escaneada (PDF-imagem para acionar OCR real)
    img = Image.new("RGB", (680, 110), "white")
    ImageDraw.Draw(img).text(
        (12, 16),
        "Ata Outubro 2026 Receita 1250",
        font=ImageFont.truetype("arial.ttf", 34),
        fill="black",
    )
    img.save(nov / "Ata_Out2026.pdf", format="PDF", resolution=144)

    # 5. Anexos (.zip)
    anexo = Document()
    anexo.add_paragraph("Plano de redução de frete com meta para dezembro.")
    with zipfile.ZipFile(nov / "Anexos.zip", "w") as zf:
        zf.writestr("logistica.docx", _serialize(anexo))


def _http(base: str, path: str, *, payload=None, local_header: bool = True):
    headers = {"Origin": base}
    if local_header:
        headers["X-Cerra"] = "local"
    data = None
    method = "GET"
    if payload is not None:
        method = "POST"
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers), err.read()


def test_full_client_journey_end_to_end(tmp_path, monkeypatch):
    # Isolate user profile state (workspaces registry & persona library) inside tmp_path
    monkeypatch.setattr(vault, "REGISTRY", tmp_path / "profile" / "workspaces.json")

    # Deterministic local Ollama stub so the test runs fast without external daemon
    monkeypatch.setattr(
        ollama,
        "models",
        lambda: [{"name": "local-board-8b", "capabilities": ["completion"], "context": 16384}],
    )

    async def fake_ollama_chat(model, messages, context, cancel=None):
        yield "Análise baseada nos documentos "
        yield "do conselho [F1]."

    monkeypatch.setattr(ollama, "chat", fake_ollama_chat)
    monkeypatch.setattr(
        reports,
        "generate",
        lambda template, model, sources, question: reports.Content(
            items=[
                reports.Item(
                    section="Síntese executiva",
                    text="EBITDA de novembro em R$ 1,8 milhão com liquidez corrente saudável.",
                    source=1,
                )
            ]
        ),
    )

    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    config = uvicorn.Config(main.app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    # Wait for server readiness
    deadline = time.time() + 8
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started

    try:
        # 1. Frontend assets, strict CSP & custom SVG icons
        status, headers, html_bytes = _http(base, "/", local_header=False)
        html = html_bytes.decode("utf-8")
        assert status == 200
        assert "default-src 'self'" in headers.get("content-security-policy", "")
        assert "<svg" in html
        assert "style=\"" not in html and "onclick=\"" not in html

        for asset in ("/style.css", "/app.js", "/board.js", "/licenses"):
            st, _, body = _http(base, asset, local_header=False)
            assert st == 200 and len(body) > 100
            if asset == "/style.css":
                assert "[hidden]" in body.decode("utf-8")

        # Verify every button in HTML has either type=submit, class=close, or a JS handler
        import re
        all_js = (
            (Path(main.FRONT) / "app.js").read_text("utf-8")
            + "\n"
            + (Path(main.FRONT) / "board.js").read_text("utf-8")
        )
        for bid in re.findall(r'<button[^>]*\bid="([^"]+)"', html):
            assert re.search(r'\$\("' + re.escape(bid) + r'"\)\s*\.\s*on', all_js), (
                f"Botão #{bid} sem handler JS!"
            )

        # Local-only security guard: POST without X-Cerra: local must be rejected (403)
        st, _, _ = _http(base, "/api/vaults", payload={"path": str(tmp_path)}, local_header=False)
        assert st == 403
        st, _, _ = _http(base, "/api/pick-folder", payload={}, local_header=False)
        assert st == 403

        # 2. Client onboards Empresa Alfa with realistic board pack
        alfa = tmp_path / "Empresa_Alfa"
        _create_board_pack(alfa)

        st, _, body = _http(base, "/api/vaults", payload={"path": str(alfa)})
        assert st == 200
        alfa_key = json.loads(body)["id"]

        st, _, body = _http(base, f"/api/{alfa_key}/sync", payload={})
        assert st == 200
        sync_res = json.loads(body)
        assert sync_res["cancelled"] is False
        assert "5/5 prontos" in sync_res["summary"]

        # Verify OCR & warning indicators exposed in /files/meta
        st, _, body = _http(base, f"/api/{alfa_key}/files/meta")
        assert st == 200
        meta = json.loads(body)
        assert meta["2026-11_Reuniao/Ata_Out2026.pdf"]["ocr_pages"] >= 1
        assert meta["2026-11_Reuniao/Ata_Out2026.pdf"]["has_warning"] is True

        # 3. Click-to-Verify: local PNG preview of scanned PDF page
        q = urllib.parse.urlencode({"path": "2026-11_Reuniao/Ata_Out2026.pdf", "page": "1"})
        st, _, png_bytes = _http(base, f"/api/{alfa_key}/preview?{q}", local_header=True)
        assert st == 200 and png_bytes.startswith(b"\x89PNG")
        st_no_hdr, _, _ = _http(base, f"/api/{alfa_key}/preview?{q}", local_header=False)
        assert st_no_hdr == 403

        # 4. Persisted conversation + multi-persona round (@Financeiro + @Auditor)
        st, _, body = _http(base, f"/api/{alfa_key}/chats", payload={"title": "Nova conversa"})
        assert st == 200
        chat_id = json.loads(body)["id"]
        all_paths = sorted(sync_res["files"].keys())

        for persona_id, prompt in (
            ("financeiro", "Faça o raio-x financeiro de novembro."),
            ("auditor", "Verifique consistência entre apresentação e DRE."),
        ):
            st, _, raw = _http(
                base,
                f"/api/{alfa_key}/chat",
                payload={
                    "paths": all_paths,
                    "question": prompt,
                    "model": "local-board-8b",
                    "chat_id": chat_id,
                    "persona": persona_id,
                },
            )
            assert st == 200
            events = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
            assert any("sources" in e for e in events)
            assert any("calculated" in e for e in events)
            assert any("token" in e for e in events)

        # Verify chat history persisted cleanly and can be renamed
        st, _, body = _http(base, f"/api/{alfa_key}/chats/{chat_id}")
        assert st == 200
        saved_chat = json.loads(body)
        assert len(saved_chat["messages"]) == 2
        assert saved_chat["messages"][0]["persona"] == "financeiro"
        assert saved_chat["messages"][1]["persona"] == "auditor"

        st, _, body = _http(
            base,
            f"/api/{alfa_key}/chats/{chat_id}/rename",
            payload={"title": "Fechamento Novembro 2026"},
        )
        assert st == 200 and json.loads(body)["title"] == "Fechamento Novembro 2026"

        # 5. Persona library & Strict Mode blocks external link capture
        st, _, body = _http(base, "/api/library")
        assert st == 200
        lib = json.loads(body)
        assert {"financeiro", "auditor", "nexialista", "juridico"}.issubset(lib["personas"])

        st, _, _ = _http(base, "/api/library/strict?enabled=true", payload={})
        assert st == 200
        st, _, _ = _http(
            base,
            "/api/library/reference?id=juridico",
            payload={"url": "https://www.planalto.gov.br/ccivil_03/leis/l6404consol.htm"},
        )
        assert st == 400

        # 6. Draft + multi-format export (.docx, .pdf, .md) + saved outputs management
        st, _, body = _http(
            base,
            f"/api/{alfa_key}/draft",
            payload={
                "template": "dossie",
                "paths": all_paths,
                "question": "Gere o dossiê pré-reunião de novembro.",
                "model": "local-board-8b",
            },
        )
        assert st == 200
        draft_res = json.loads(body)

        exported_files = []
        for fmt in ("docx", "pdf", "md"):
            st, _, body = _http(
                base,
                f"/api/{alfa_key}/export",
                payload={"draft": draft_res["id"], "format": fmt, "content": draft_res["content"]},
            )
            assert st == 200
            exported_files.append(json.loads(body)["file"])

        st, _, body = _http(base, f"/api/{alfa_key}/outputs")
        assert st == 200
        outputs = json.loads(body)["outputs"]
        assert len(outputs) == 3

        st, _, _ = _http(base, f"/api/{alfa_key}/outputs/delete", payload={"file": exported_files[0]})
        assert st == 200
        st, _, body = _http(base, f"/api/{alfa_key}/outputs")
        assert len(json.loads(body)["outputs"]) == 2

        # 7. Next month incremental sync + single-file reprocess + Empresa Beta isolation
        dez = alfa / "2026-12_Reuniao"
        dez.mkdir()
        (dez / "Nota_Dez2026.txt").write_text("Meta de margem mantida em 19%.", encoding="utf8")

        st, _, body = _http(base, f"/api/{alfa_key}/sync", payload={})
        assert st == 200
        assert "1 novos" in json.loads(body)["summary"]
        assert "6/6 prontos" in json.loads(body)["summary"]

        st, _, body = _http(
            base,
            f"/api/{alfa_key}/sync/file",
            payload={"path": "2026-11_Reuniao/DRE_Nov2026.xlsx"},
        )
        assert st == 200 and "reprocessado" in json.loads(body)["summary"]

        beta = tmp_path / "Empresa_Beta"
        beta.mkdir()
        (beta / "Resumo_Beta.txt").write_text("Empresa Beta confidencial.", encoding="utf8")
        st, _, body = _http(base, "/api/vaults", payload={"path": str(beta)})
        beta_key = json.loads(body)["id"]
        _http(base, f"/api/{beta_key}/sync", payload={})

        # Strict cross-vault isolation over HTTP
        st, _, body = _http(base, f"/api/{beta_key}/chats")
        assert json.loads(body)["chats"] == []
        st, _, body = _http(base, f"/api/{beta_key}/outputs")
        assert json.loads(body)["outputs"] == []
        st_cross, _, _ = _http(base, f"/api/{beta_key}/chats/{chat_id}")
        assert st_cross == 404
    finally:
        server.should_exit = True
        thread.join(timeout=5)
