"""Inventory native application files without treating package metadata as proof."""

import argparse
import hashlib
import json
import sys
from importlib import metadata
from pathlib import Path

NATIVE_SUFFIXES = {".dll", ".pyd", ".exe", ".onnx", ".so", ".dylib"}
APP = Path(__file__).resolve().parents[1]


def distribution_owners(distributions):
    owners = {}
    for dist in distributions:
        meta = dist.metadata
        owner = {
            "name": meta.get("Name", "unknown"),
            "version": dist.version,
            "license_declaration": meta.get("License-Expression")
            or meta.get("License")
            or "",
        }
        for item in dist.files or ():
            try:
                owners[Path(dist.locate_file(item)).resolve()] = owner
            except OSError:
                continue
    return owners


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def inventory(roots, owners=None):
    owners = owners if owners is not None else distribution_owners(metadata.distributions())
    components = []
    for label, root in roots:
        root = Path(root).resolve()
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if (
                path.suffix.lower() not in NATIVE_SUFFIXES
                or path.is_symlink()
                or not path.is_file()
            ):
                continue
            resolved = path.resolve()
            try:
                relative = resolved.relative_to(root).as_posix()
            except ValueError:
                continue
            owner = owners.get(resolved)
            components.append(
                {
                    "scope": label,
                    "path": relative,
                    "size_bytes": path.stat().st_size,
                    "sha256": sha256(path),
                    "distribution": owner,
                    "review_status": "manual-review-required",
                }
            )
    return sorted(components, key=lambda item: (item["scope"], item["path"].casefold()))


def default_roots():
    return [
        ("python-environment", Path(sys.prefix)),
        ("app/backend/models", APP / "backend" / "models"),
    ]


def report(roots, components):
    return {
        "schema_version": 1,
        "purpose": (
            "Inventory only. A Python distribution's license declaration does not "
            "establish the license of every native binary it contains."
        ),
        "roots": [{"scope": label} for label, _ in roots],
        "components": components,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        help="Save the local JSON inventory here; otherwise print it to stdout.",
    )
    parser.add_argument(
        "--summary",
        action="store_true",
        help="Print component counts instead of the full inventory.",
    )
    args = parser.parse_args(argv)
    roots = default_roots()
    components = inventory(roots)
    result = report(roots, components)
    if args.summary:
        print(
            json.dumps(
                {
                    "components": len(components),
                    "manual_review_required": len(components),
                    "unowned": sum(not item["distribution"] for item in components),
                },
                ensure_ascii=False,
            )
        )
    elif args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
        )
        print(f"Inventário local gravado em {args.output}")
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
