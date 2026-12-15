import asyncio
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from uuid import uuid4

import pytest

from backend import main, ollama, vault


def test_cancel_interrupts_a_real_blocked_http_read(monkeypatch):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            payload = b'{"message":{"content":"partial"}}\n'
            self.wfile.write(f"{len(payload):X}\r\n".encode() + payload + b"\r\n")
            self.wfile.flush()
            self.server.request_received.set()
            self.server.release.wait(3)
            try:
                self.wfile.write(b"0\r\n\r\n")
            except OSError:
                pass

        def log_message(self, _format, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    server.request_received = Event()
    server.release = Event()
    server_thread = Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    original_open_connection = ollama.asyncio.open_connection

    async def open_local(host, _port):
        return await original_open_connection(host, server.server_port)

    monkeypatch.setattr(ollama.asyncio, "open_connection", open_local)
    cancellation = ollama.ChatCancellation()

    async def consume():
        output = []
        async for token in ollama.chat("local", [], 1024, cancellation):
            output.append(token)
            await asyncio.to_thread(cancellation.cancel)
        return output

    try:
        assert asyncio.run(consume()) == ["partial"]
        assert server.request_received.is_set()
        assert cancellation.is_set()
    finally:
        server.release.set()
        server.shutdown()
        server.server_close()
        server_thread.join(2)


def test_ollama_chat_reads_chunked_json_lines(monkeypatch):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            lines = [
                b'{"message":{"content":"Ola"},"done":false}\n',
                b'{"message":{"content":"!"},"done":true}\n',
            ]
            parts = [lines[0][:12], lines[0][12:], lines[1]]
            for part in parts:
                self.wfile.write(f"{len(part):X}\r\n".encode() + part + b"\r\n")
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()

        def log_message(self, _format, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    server_thread = Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    original_open_connection = ollama.asyncio.open_connection

    async def open_local(host, _port):
        return await original_open_connection(host, server.server_port)

    monkeypatch.setattr(ollama.asyncio, "open_connection", open_local)
    try:
        async def consume():
            return [
                token
                async for token in ollama.chat("local", [], 1024)
            ]

        assert asyncio.run(consume()) == ["Ola", "!"]
    finally:
        server.shutdown()
        server.server_close()
        server_thread.join(2)


def test_cancel_endpoint_is_scoped_to_vault_and_request(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "workspace", lambda _key: tmp_path)
    request_id = uuid4()
    identity = ("vault-one", request_id)
    cancellation = ollama.ChatCancellation()
    with main.CHAT_LOCK:
        main.ACTIVE_CHATS[identity] = cancellation
    try:
        assert main.cancel_chat("vault-two", request_id) == {"cancelled": False}
        assert not cancellation.is_set()
        assert main.cancel_chat("vault-one", request_id) == {"cancelled": True}
        assert cancellation.is_set()
    finally:
        main.release_chat(identity, cancellation)


def test_chat_setup_failure_releases_registered_cancellation(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "workspace", lambda _key: tmp_path)
    monkeypatch.setattr(
        main,
        "_chat_response",
        lambda *_args: (_ for _ in ()).throw(ValueError("setup failed")),
    )
    request = main.Question(paths=[], question="pergunta", model="local")
    identity = ("vault-test", request.request_id)

    with pytest.raises(ValueError, match="setup failed"):
        main.chat("vault-test", request)

    with main.CHAT_LOCK:
        assert identity not in main.ACTIVE_CHATS


def test_stream_marks_cancelled_response_and_discards_later_tokens(
    tmp_path, monkeypatch
):
    source = tmp_path / "ata.txt"
    source.write_text("Deliberação aprovada", encoding="utf8")
    vault.sync(tmp_path)
    monkeypatch.setattr(main, "workspace", lambda _key: tmp_path)
    monkeypatch.setattr(
        main,
        "records",
        lambda root: vault.read_json(vault.guarded(root, ".cerra/manifest.json")),
    )
    monkeypatch.setattr(
        main.ollama,
        "models",
        lambda: [{"name": "local", "capabilities": ["completion"], "context": 4096}],
    )
    monkeypatch.setattr(main.personas, "context", lambda _persona: ({}, []))

    async def generate(_model, _messages, _context, cancellation):
        yield "partial"
        cancellation.cancel()
        yield "discard"

    monkeypatch.setattr(main.ollama, "chat", generate)
    request = main.Question(
        paths=[source.name], question="O que foi aprovado?", model="local"
    )
    identity = ("vault-test", request.request_id)
    response = main.chat("vault-test", request)

    async def read_events():
        return [line async for line in response.body_iterator]

    events = [json.loads(line) for line in asyncio.run(read_events())]
    with main.CHAT_LOCK:
        assert identity not in main.ACTIVE_CHATS
    assert [event.get("token") for event in events if "token" in event] == ["partial"]
    assert events[-1] == {"cancelled": True}
