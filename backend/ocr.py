"""Recognize local page images with the bundled RapidOCR weights and Windows ML."""

import base64
import json
import os
import subprocess
from itertools import groupby, pairwise
from pathlib import Path

from PIL import Image, ImageOps

HERE = Path(__file__).parent


def projection(frame):
    ink = frame.point(lambda value: 255 if value < 170 else 0)
    return list(ink.resize((1, ink.height), Image.Resampling.BOX).get_flattened_data())


def recognize(image):
    frame = ImageOps.autocontrast(ImageOps.exif_transpose(image).convert("L"))
    preview = frame.copy()
    preview.thumbnail((900, 900))

    def alignment(angle):
        candidate = preview.rotate(angle, expand=True, fillcolor=255)
        rows = projection(candidate)
        return candidate.width**2 * sum((a - b) ** 2 for a, b in pairwise(rows))

    angle = max([0, -1, 1, -2, 2, -3, 3, 90, -90], key=alignment)
    frame = frame.rotate(angle, expand=True, fillcolor=255)
    spans = groupby(enumerate(projection(frame)), key=lambda row: bool(row[1]))
    inputs = []
    for has_ink, group in spans:
        if not has_ink:
            continue
        rows = [i for i, _ in group]
        if len(rows) < 3:
            continue
        line = frame.crop((0, rows[0], frame.width, rows[-1] + 1))
        box = ImageOps.invert(line).point(lambda v: 255 if v > 84 else 0).getbbox()
        if box:
            line = ImageOps.expand(line.crop(box), border=2, fill=255)
            width = min(3200, max(8, round(line.width * 48 / line.height)))
            inputs.append(
                base64.b64encode(line.resize((width, 48)).tobytes()).decode("ascii")
            )
    if inputs:
        powershell = (
            Path(os.environ["SystemRoot"])
            / "System32/WindowsPowerShell/v1.0/powershell.exe"
        )
        result = subprocess.run(
            [
                powershell,
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                HERE / "recognize.ps1",
            ],
            input=json.dumps(inputs),
            text=True,
            encoding="utf8",
            capture_output=True,
            check=False,
            timeout=240,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if result.returncode:
            raise ValueError(
                "Falha no reconhecimento local pelo Windows ML: " + result.stderr[-500:]
            )
        labels = json.loads((HERE / "models/characters.json").read_text("utf8"))
        for line in result.stdout.splitlines():
            item = json.loads(line)
            if item["ids"]:
                yield "".join(labels[i] for i in item["ids"]), item["confidence"]
