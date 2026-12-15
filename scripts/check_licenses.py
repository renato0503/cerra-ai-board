"""Audit direct and transitive Python distributions in the active interpreter."""

import re
import sys
from hashlib import file_digest
from importlib import metadata
from pathlib import Path

ALLOWED = {
    "MIT",
    "MIT-0",
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "ISC",
    "Zlib",
    "PSF-2.0",
    "HPND",
    "Unlicense",
    "CC0-1.0",
    "0BSD",
    "MIT-CMU",
}
LEGACY = {
    ("clr_loader", "0.3.1"): "MIT",
    ("pywebview", "6.2.1"): "BSD-3-Clause",
    ("colorama", "0.4.6"): "BSD-3-Clause",
    ("xlrd", "2.0.2"): "BSD-3-Clause",
    ("pypdfium2", "5.15.2"): "Apache-2.0 OR BSD-3-Clause",
}
BLOCK = re.compile(
    r"\b(?:[AL]?GPL|SSPL|LGPL|MPL|EPL|OpenRAIL|CC-BY-NC|non.commercial|community license|general public license)",
    re.IGNORECASE,
)


def approved(name, version, declaration):
    if name.lower() in {
        "pymupdf",
        "pymupdf4llm",
        "ocrmypdf",
        "ghostscript",
        "marker-pdf",
        "surya-ocr",
        "mineru",
        "docxtpl",
    }:
        return False
    if BLOCK.search(declaration):
        return False
    value = LEGACY.get((name.lower(), version), declaration.strip())
    value = {"Apache 2.0": "Apache-2.0", "MIT License": "MIT"}.get(value, value)
    parts = re.split(r"\s+(?:AND|OR)\s+", value.replace("(", "").replace(")", ""))
    return all(part in ALLOWED for part in parts)


def audit():
    failed = []
    for dist in sorted(
        metadata.distributions(), key=lambda d: d.metadata["Name"].lower()
    ):
        meta = dist.metadata
        name = meta["Name"]
        value = meta.get("License-Expression") or meta.get("License") or ""
        classifiers = " ".join(
            c for c in meta.get_all("Classifier", []) if c.startswith("License")
        )
        passed = approved(name, dist.version, value) and not BLOCK.search(classifiers)
        print(f"{'OK' if passed else 'REVISAR'} {name} {dist.version} {value[:80]}")
        if not passed:
            failed.append(name)
    weights = (
        Path(__file__).resolve().parents[1]
        / "backend/models/ch_PP-OCRv4_rec_infer.onnx"
    )
    with weights.open("rb") as stream:
        if (
            file_digest(stream, "sha256").hexdigest()
            != "48fc40f24f6d2a207a2b1091d3437eb3cc3eb6b676dc3ef9c37384005483683b"
        ):
            failed.append("PP-OCRv4: pesos diferentes do artefato verificado")
    print(
        "; ".join(failed)
        if failed
        else "Distribuições Python e identidade dos pesos OCR aprovadas."
    )
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(audit())
