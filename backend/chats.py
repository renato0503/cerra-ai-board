"""Per-vault persisted chat history (schema_version 1, local JSON)."""

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from . import vault

SCHEMA_VERSION = 1
CHAT_ID_RE = re.compile(r"^[a-f0-9]{32}$")
MAX_TITLE_LEN = 120


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _chat_file(root: Path, chat_id: str) -> Path:
    if not CHAT_ID_RE.match(chat_id or ""):
        raise ValueError("Identificador de conversa inválido")
    return vault.guarded(root, f".cerra/chats/{chat_id}.json")


def _clean_title(title: str) -> str:
    cleaned = " ".join((title or "").split())[:MAX_TITLE_LEN]
    return cleaned or "Nova conversa"


def list_chats(root: Path) -> list[dict]:
    folder = vault.guarded(root, ".cerra/chats")
    if not folder.is_dir():
        return []
    items = []
    with vault.LOCK:
        for entry in folder.iterdir():
            if (
                not entry.is_file()
                or vault.linked(entry)
                or entry.suffix.lower() != ".json"
                or not CHAT_ID_RE.match(entry.stem)
            ):
                continue
            try:
                data = json.loads(entry.read_text("utf8"))
            except (OSError, ValueError):
                continue
            items.append(
                {
                    "id": entry.stem,
                    "title": data.get("title") or "Nova conversa",
                    "updated_at": data.get("updated_at") or "",
                    "message_count": len(data.get("messages") or []),
                }
            )
    items.sort(key=lambda item: item["updated_at"], reverse=True)
    return items


def create_chat(root: Path, title: str = "Nova conversa") -> dict:
    chat_id = uuid4().hex
    now = _now()
    record = {
        "schema_version": SCHEMA_VERSION,
        "id": chat_id,
        "title": _clean_title(title),
        "created_at": now,
        "updated_at": now,
        "messages": [],
    }
    with vault.LOCK:
        vault.atomic(
            _chat_file(root, chat_id),
            json.dumps(record, ensure_ascii=False, indent=2),
        )
    return record


def get_chat(root: Path, chat_id: str) -> dict | None:
    path = _chat_file(root, chat_id)
    with vault.LOCK:
        if not path.is_file():
            return None
        return json.loads(path.read_text("utf8"))


def rename_chat(root: Path, chat_id: str, title: str) -> dict | None:
    path = _chat_file(root, chat_id)
    with vault.LOCK:
        if not path.is_file():
            return None
        record = json.loads(path.read_text("utf8"))
        record["title"] = _clean_title(title)
        record["updated_at"] = _now()
        vault.atomic(path, json.dumps(record, ensure_ascii=False, indent=2))
        return record


def delete_chat(root: Path, chat_id: str) -> bool:
    path = _chat_file(root, chat_id)
    with vault.LOCK:
        if not path.is_file():
            return False
        path.unlink()
        return True


def append_message(
    root: Path,
    chat_id: str,
    *,
    question: str,
    answer: str,
    mode: str,
    sources: list[dict],
    persona: str = "",
    persona_name: str = "",
    calculated=None,
    cancelled: bool = False,
) -> dict | None:
    path = _chat_file(root, chat_id)
    with vault.LOCK:
        if not path.is_file():
            return None
        record = json.loads(path.read_text("utf8"))
        now = _now()
        if not record.get("messages") and record.get("title") == "Nova conversa":
            record["title"] = _clean_title(question)
        record.setdefault("messages", []).append(
            {
                "timestamp": now,
                "question": question,
                "persona": persona,
                "persona_name": persona_name,
                "mode": mode,
                "text": answer,
                "sources": sources,
                "calculated": calculated,
                "cancelled": cancelled,
            }
        )
        record["updated_at"] = now
        vault.atomic(path, json.dumps(record, ensure_ascii=False, indent=2))
        return record
