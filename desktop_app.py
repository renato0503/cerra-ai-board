"""Cerra.AI Board — Janela Nativa Desktop (Windows Edge WebView2 via pywebview)."""

import ctypes
import io
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import uvicorn
import webview

ROOT = Path(__file__).resolve().parent
ICON = ROOT / "assets" / "cerra_board.ico"
LOG_PATH = Path.home() / ".cerra_board" / "desktop.log"


def _redirect_stdio_for_pythonw() -> None:
    """When launched via pythonw.exe (no console), stdout/stderr are None and uvicorn expects streams."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        if LOG_PATH.exists() and LOG_PATH.stat().st_size > 2 * 1024 * 1024:
            LOG_PATH.unlink()
        stream = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
    except OSError:
        stream = io.StringIO()
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def _set_windows_app_id() -> None:
    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "CerraAI.Board.Desktop.1"
            )
        except Exception:
            pass


def _ensure_ollama_running() -> None:
    """Start local Ollama silently if installed and not already listening on 127.0.0.1:11434."""
    try:
        with socket.create_connection(("127.0.0.1", 11434), timeout=0.25):
            return
    except OSError:
        pass
    exe = shutil.which("ollama")
    if not exe and os.name == "nt":
        candidate = (
            Path(os.environ.get("LOCALAPPDATA", ""))
            / "Programs"
            / "Ollama"
            / "ollama.exe"
        )
        if candidate.is_file():
            exe = str(candidate)
    if not exe:
        return
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        subprocess.Popen(
            [exe, "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
    except OSError:
        pass


class Picker:
    def __init__(self):
        self._window = None

    def folder(self):
        result = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        return result[0] if result else ""


def main():
    os.chdir(ROOT)
    _redirect_stdio_for_pythonw()
    _set_windows_app_id()
    _ensure_ollama_running()

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(
                "backend.main:app",
                host="127.0.0.1",
                port=port,
                log_level="warning",
                log_config=None,
            )
        )
        worker = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        worker.start()
        try:
            while not server.started:
                if not worker.is_alive():
                    raise RuntimeError("Servidor local indisponível")
                time.sleep(0.05)
            picker = Picker()
            picker._window = webview.create_window(
                "Cerra.AI Board",
                f"http://127.0.0.1:{port}",
                js_api=picker,
                width=1360,
                height=860,
                min_size=(960, 640),
                background_color="#163f36",
            )
            start_kwargs = {
                "gui": "edgechromium",
                "private_mode": True,
                "debug": False,
            }
            if ICON.is_file():
                start_kwargs["icon"] = str(ICON)
            webview.start(**start_kwargs)
        finally:
            server.should_exit = True
            worker.join(timeout=8)


if __name__ == "__main__":
    main()
