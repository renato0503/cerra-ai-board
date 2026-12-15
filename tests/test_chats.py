import asyncio
import json

import pytest
from fastapi import HTTPException

from backend import chats, main, ollama, vault


def test_chat_crud_and_vault_isolation(tmp_path, monkeypatch):
    vault_a = tmp_path / "empresa_a"
    vault_b = tmp_path / "empresa_b"
    vault_a.mkdir()
    vault_b.mkdir()
    mapping = {"va": vault_a, "vb": vault_b}
    monkeypatch.setattr(main, "workspace", lambda key: mapping[key])

    created = main.create_vault_chat("va")
    assert created["schema_version"] == 1
    chat_id = created["id"]

    assert len(main.list_vault_chats("va")["chats"]) == 1
    assert main.list_vault_chats("vb")["chats"] == []

    # Isolation: Vault B cannot read, rename, or delete Vault A's chat
    with pytest.raises(HTTPException) as exc:
        main.get_vault_chat("vb", chat_id)
    assert exc.value.status_code == 404

    with pytest.raises(HTTPException):
        main.rename_vault_chat("vb", chat_id, main.ChatTitle(title="Invasao"))

    with pytest.raises(HTTPException):
        main.delete_vault_output("vb", main.OutputName(file="x.md"))

    renamed = main.rename_vault_chat("va", chat_id, main.ChatTitle(title="CAPEX 2027"))
    assert renamed["title"] == "CAPEX 2027"
    assert main.get_vault_chat("va", chat_id)["title"] == "CAPEX 2027"

    assert main.delete_vault_chat("va", chat_id) == {"ok": True}
    assert main.list_vault_chats("va")["chats"] == []


def test_chat_id_rejects_traversal(tmp_path):
    for bad in ("../segredo", "abc", "1234567890abcdef1234567890abcdef.json", ""):
        with pytest.raises(ValueError):
            chats.get_chat(tmp_path, bad)


def test_chat_stream_persists_turn_and_rejects_foreign_chat_id(tmp_path, monkeypatch):
    vault_a = tmp_path / "empresa_a"
    vault_b = tmp_path / "empresa_b"
    vault_a.mkdir()
    vault_b.mkdir()
    (vault_a / "ata.txt").write_text("Margem EBITDA em 18%.", encoding="utf8")
    vault.sync(vault_a)

    mapping = {"va": vault_a, "vb": vault_b}
    monkeypatch.setattr(main, "workspace", lambda key: mapping[key])
    monkeypatch.setattr(
        ollama,
        "models",
        lambda: [{"name": "local-test", "capabilities": ["completion"], "context": 8192}],
    )

    async def fake_chat(model, messages, context, cancel=None):
        yield "Margem EBITDA "
        yield "confirmada [F1]."

    monkeypatch.setattr(ollama, "chat", fake_chat)

    created = main.create_vault_chat("va")
    chat_id = created["id"]

    async def run_stream():
        response = main.chat(
            "va",
            main.Question(
                paths=["ata.txt"],
                question="Qual a margem EBITDA?",
                model="local-test",
                chat_id=chat_id,
            ),
        )
        chunks = []
        async for chunk in response.body_iterator:
            chunks.append(chunk)
        return "".join(chunks)

    raw = asyncio.run(run_stream())
    events = [json.loads(line) for line in raw.splitlines() if line.strip()]
    assert any(e.get("token") == "Margem EBITDA " for e in events)

    saved = main.get_vault_chat("va", chat_id)
    assert saved["title"] == "Qual a margem EBITDA?"
    assert len(saved["messages"]) == 1
    assert saved["messages"][0]["text"] == "Margem EBITDA confirmada [F1]."
    assert saved["messages"][0]["cancelled"] is False
    assert saved["messages"][0]["sources"][0]["path"] == "ata.txt"

    # Trying to chat in va with a chat_id belonging to vb fails with 404
    vb_chat = main.create_vault_chat("vb")["id"]
    with pytest.raises(HTTPException) as exc:
        main.chat(
            "va",
            main.Question(
                paths=["ata.txt"],
                question="Teste isolamento",
                model="local-test",
                chat_id=vb_chat,
            ),
        )
    assert exc.value.status_code == 404
