import asyncio
import http.client
import json
import re
from contextlib import contextmanager
from functools import lru_cache
from threading import Event, Lock


class ChatCancellation:
    def __init__(self):
        self._event = Event()
        self._lock = Lock()
        self._loop = None
        self._writer = None

    def is_set(self):
        return self._event.is_set()

    def attach(self, loop, writer):
        with self._lock:
            if self.is_set():
                loop.call_soon_threadsafe(writer.close)
                return
            self._loop = loop
            self._writer = writer

    def detach(self, writer):
        with self._lock:
            if self._writer is writer:
                self._loop = None
                self._writer = None

    def cancel(self):
        self._event.set()
        with self._lock:
            loop, writer = self._loop, self._writer
        if loop is not None and writer is not None:
            try:
                loop.call_soon_threadsafe(writer.close)
            except RuntimeError:
                if not loop.is_closed():
                    raise


@contextmanager
def request(endpoint, payload=None, timeout=90, cancellation=None):
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=timeout)
    try:
        if cancellation is not None:
            cancellation.send(conn, endpoint, payload)
        else:
            conn.request(
                "POST" if payload is not None else "GET",
                "/api/" + endpoint,
                None if payload is None else json.dumps(payload),
                {"Content-Type": "application/json"},
            )
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"Ollama retornou HTTP {response.status}")
        yield response
    finally:
        if cancellation is not None:
            cancellation.detach(conn)
        conn.close()


@lru_cache(maxsize=128)
def describe(name, digest):
    with request("show", {"model": name}, timeout=15) as response:
        return json.load(response)


def models():
    with request("tags", timeout=3) as response:
        tags = json.load(response)["models"]
    available = []
    for tag in tags:
        name = tag["name"]
        if "cloud" in name.lower() or tag.get("remote_model"):
            continue
        info = describe(name, tag["digest"])
        license = (info.get("license") or "").strip()
        if (
            info.get("remote_model")
            or info.get("remote_host")
            or not re.match(
                r"^(?:Apache License\s+Version 2\.0|Apache-2\.0$|MIT(?: License)?(?:\s|$))",
                license,
                re.IGNORECASE,
            )
        ):
            continue
        caps = info.get("capabilities", [])
        config = info.get("model_info", {})
        length = config.get(
            str(config.get("general.architecture")) + ".context_length", 4096
        )
        available.append(
            {
                "name": name,
                "digest": tag["digest"],
                "capabilities": caps,
                "context": min(16384, int(length)),
            }
        )
    return sorted(available, key=lambda m: m["name"] != "qwen2.5:1.5b")


def embed(model, text):
    with request("embeddings", {"model": model, "prompt": text}) as response:
        return json.load(response)["embedding"]


async def response_chunks(reader, headers):
    if "chunked" in headers.get("transfer-encoding", "").lower():
        while True:
            line = await asyncio.wait_for(reader.readline(), timeout=90)
            size = int(line.split(b";", 1)[0], 16)
            if size == 0:
                while await asyncio.wait_for(reader.readline(), timeout=90) not in (
                    b"\r\n",
                    b"\n",
                    b"",
                ):
                    pass
                return
            chunk = await asyncio.wait_for(reader.readexactly(size), timeout=90)
            await asyncio.wait_for(reader.readexactly(2), timeout=90)
            yield chunk
    elif "content-length" in headers:
        remaining = int(headers["content-length"])
        while remaining:
            chunk = await asyncio.wait_for(
                reader.read(min(4096, remaining)), timeout=90
            )
            if not chunk:
                raise ValueError("Ollama interrompeu a resposta")
            remaining -= len(chunk)
            yield chunk
    else:
        while chunk := await asyncio.wait_for(reader.read(4096), timeout=90):
            yield chunk


async def chat(model, messages, context, cancellation=None):
    if cancellation is not None and cancellation.is_set():
        return
    payload = json.dumps(
        {
            "model": model,
            "messages": messages,
            "stream": True,
            "options": {"num_ctx": context, "num_predict": 768, "temperature": 0.15},
        }
    ).encode()
    reader, writer = await asyncio.open_connection("127.0.0.1", 11434)
    if cancellation is not None:
        cancellation.attach(asyncio.get_running_loop(), writer)
    try:
        if cancellation is not None and cancellation.is_set():
            return
        writer.write(
            b"POST /api/chat HTTP/1.1\r\n"
            b"Host: 127.0.0.1:11434\r\n"
            b"Content-Type: application/json\r\n"
            b"Connection: close\r\n"
            + f"Content-Length: {len(payload)}\r\n\r\n".encode()
            + payload
        )
        await writer.drain()
        status = await asyncio.wait_for(reader.readline(), timeout=90)
        if not status:
            raise ValueError("Ollama interrompeu a resposta")
        try:
            status_code = int(status.split()[1])
        except (IndexError, ValueError) as exc:
            raise ValueError("Resposta HTTP inválida do Ollama") from exc
        headers = {}
        while line := await asyncio.wait_for(reader.readline(), timeout=90):
            if line in (b"\r\n", b"\n"):
                break
            name, value = line.decode("latin1").split(":", 1)
            headers[name.lower()] = value.strip()
        if status_code != 200:
            raise ValueError(f"Ollama retornou HTTP {status_code}")

        pending = b""
        async for chunk in response_chunks(reader, headers):
            if cancellation is not None and cancellation.is_set():
                return
            pending += chunk
            lines = pending.split(b"\n")
            pending = lines.pop()
            for line in lines:
                part = json.loads(line)
                if part.get("error"):
                    raise ValueError(part["error"])
                content = part.get("message", {}).get("content", "")
                if content:
                    yield content
                if part.get("done"):
                    return
        if pending:
            part = json.loads(pending)
            if part.get("error"):
                raise ValueError(part["error"])
            content = part.get("message", {}).get("content", "")
            if content:
                yield content
            if part.get("done"):
                return
        if cancellation is not None and cancellation.is_set():
            return
        raise ValueError("Ollama interrompeu a resposta")
    except (
        OSError,
        ValueError,
        asyncio.IncompleteReadError,
        asyncio.TimeoutError,
    ):
        if cancellation is not None and cancellation.is_set():
            return
        raise
    finally:
        if cancellation is not None:
            cancellation.detach(writer)
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            if cancellation is None or not cancellation.is_set():
                raise
