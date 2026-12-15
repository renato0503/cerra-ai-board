import ctypes
import hashlib
import json
import os
import stat
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock

from .convert import ConversionCancelled, FORMATS, convert

LOCK = RLock()
ONLINE = 0x1000 | 0x40000 | 0x400000
REGISTRY = Path.home() / ".cerra_board" / "workspaces.json"


def attributes(path):
    return getattr(path.lstat(), "st_file_attributes", 0)


def linked(path):
    return path.is_symlink() or attributes(path) & stat.FILE_ATTRIBUTE_REPARSE_POINT


def guarded(root: Path, rel: str | Path) -> Path:
    path = root / rel
    if not path.is_relative_to(root) or ".." in path.parts:
        raise ValueError("Caminho fora do cofre")
    for part in (path, *path.parents):
        if part == root.parent:
            break
        if part.is_symlink() or (part.exists() and linked(part)):
            raise ValueError("Atalho ou junção bloqueado")
    return path


def atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        tmp = Path(file.name)
    try:
        tmp.write_text(value, encoding="utf8", newline="\n")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def read_json(path):
    return json.loads(path.read_text("utf8")) if path.exists() else {}


def register(location: str) -> str:
    raw = Path(location)
    if not raw.is_absolute() or str(raw).startswith("\\\\"):
        raise ValueError("Selecione uma pasta local existente")
    if os.name == "nt" and ctypes.windll.kernel32.GetDriveTypeW(str(raw.anchor)) == 4:
        raise ValueError("Selecione uma unidade local")
    guarded(Path(raw.anchor), raw.relative_to(raw.anchor))
    if not raw.is_dir():
        raise ValueError("Pasta não encontrada")
    root = raw.resolve()
    reserved = os.environ.get("CERRA_RESERVED_PATH", "").strip()
    if reserved:
        production = Path(reserved).resolve()
        if root.is_relative_to(production) or production.is_relative_to(root):
            raise ValueError("Pasta reservada")
    if ".cerra" in [p.casefold() for p in root.parts]:
        raise ValueError("Pasta reservada")
    key = hashlib.sha256(os.fsencode(os.path.normcase(root))).hexdigest()[:24]
    with LOCK:
        registry = read_json(REGISTRY)
        for other in map(Path, registry.values()):
            if other != root and (
                other.is_relative_to(root) or root.is_relative_to(other)
            ):
                raise ValueError("A pasta se sobrepõe a outro cofre")
        registry[key] = str(root)
        atomic(REGISTRY, json.dumps(registry, ensure_ascii=False))
    return key


def scan(root):
    pending = [root]
    while pending:
        for item in sorted(pending.pop().iterdir()):
            name = item.name.lower()
            if (
                name in {".cerra", ".ds_store", "thumbs.db", "desktop.ini"}
                or name.startswith("~$")
                or name.endswith((".tmp", ".crdownload", ".part"))
            ):
                continue
            if attributes(item) & ONLINE:
                yield item, "somente online"
            elif linked(item) or name.endswith(".lnk"):
                yield item, "ignorado: atalho"
            elif item.is_dir():
                pending.append(item)
            elif item.is_file():
                yield (
                    item,
                    "" if item.suffix.lower() in FORMATS else "formato não suportado",
                )


def workspace_path(location):
    root = Path(location)
    guarded(Path(root.anchor), root.relative_to(root.anchor))
    if os.name == "nt":
        return Path("\\\\?\\" + str(root))
    return root


def canonical(root, rel):
    return guarded(root, ".cerra/docs_md/" + rel + ".md")


def sync(
    root: Path,
    progress=None,
    *,
    on_page=None,
    cancel=None,
    retry_failed: bool = False,
) -> dict:
    with LOCK:
        manifest = guarded(root, ".cerra/manifest.json")
        old = read_json(manifest)
        seen = {}
        processed = 0
        cancelled = False
        hashes = {
            (v["sha256"], Path(k).suffix.lower()): k
            for k, v in old.items()
            if "sha256" in v and not v.get("error")
        }
        items = list(scan(root))
        total = len(items)
        if on_page is not None:
            on_page(0, total, "", 0, 0)
        for src, error in items:
            if cancel is not None and cancel.is_set():
                cancelled = True
                break
            rel = src.relative_to(root).as_posix()
            previous = old.get(rel, {})
            if retry_failed and not previous.get("error"):
                if previous:
                    seen[rel] = previous
                processed += 1
                if progress is not None:
                    progress(processed, rel, False)
                if on_page is not None:
                    on_page(processed, total, rel, 0, 0)
                continue
            try:
                if error:
                    raise ValueError(error)
                dest = canonical(root, rel)
                info = src.stat()
                stamp = [info.st_size, info.st_mtime_ns]
                if previous.get("stamp") == stamp and dest.is_file():
                    seen[rel] = previous
                    processed += 1
                    if progress is not None:
                        progress(processed, rel, False)
                    if on_page is not None:
                        on_page(processed, total, rel, 0, 0)
                    continue
                data = src.read_bytes()
                if stamp != [src.stat().st_size, src.stat().st_mtime_ns]:
                    raise ValueError("Arquivo em alteração")
                digest = hashlib.sha256(data).hexdigest()
                match = hashes.get((digest, src.suffix.lower()))
                if match and canonical(root, match).exists() and match not in seen:
                    blocks = list(passages(root, match, old[match]))
                    if src.suffix.lower() == ".zip":
                        blocks = [
                            (
                                m.replace(
                                    Path(match).name + " > ", src.name + " > ", 1
                                ),
                                b,
                            )
                            for m, b in blocks
                        ]
                else:
                    if on_page is not None or cancel is not None:
                        page_cb = (
                            (
                                lambda p, n, _proc=processed, _rel=rel: on_page(
                                    _proc, total, _rel, p, n
                                )
                            )
                            if on_page is not None
                            else None
                        )
                        blocks = list(
                            convert(src.name, data, on_page=page_cb, cancel=cancel)
                        )
                    else:
                        blocks = list(convert(src.name, data))
                metadata = {
                    "arquivo_original": src.name,
                    "pasta": src.parent.relative_to(root).as_posix(),
                    "origem": rel,
                    "tipo": src.suffix.lower(),
                    "sha256": digest,
                    "ultima_modificacao": datetime.fromtimestamp(
                        info.st_mtime, timezone.utc
                    ).isoformat(),
                }
                content = (
                    "---\n"
                    + "".join(
                        f"{k}: {json.dumps(v, ensure_ascii=False)}\n"
                        for k, v in metadata.items()
                    )
                    + "---\n"
                )
                offsets = []
                ocr_pages = 0
                has_warning = False
                for marker, body in blocks:
                    if "- OCR" in marker:
                        ocr_pages += 1
                    if "⚠️" in body:
                        has_warning = True
                    content += f"\n[{marker}]\n"
                    offsets.append([marker, len(content), len(body)])
                    content += body + "\n"
                atomic(dest, content)
                marker, excerpt = blocks[0] if blocks else ("", "")
                summary = marker + " · " + " ".join(excerpt.split())[:160]
                record = {
                    "stamp": stamp,
                    "sha256": digest,
                    "blocks": offsets,
                    "summary": summary,
                }
                if ocr_pages:
                    record["ocr_pages"] = ocr_pages
                if has_warning:
                    record["has_warning"] = True
                seen[rel] = record
            except ConversionCancelled:
                cancelled = True
                break
            except Exception as exc:  # noqa: BLE001 - isolate third-party parser failures per document
                seen[rel] = {"error": str(exc) or type(exc).__name__}
            processed += 1
            if progress is not None:
                progress(processed, rel, bool(seen[rel].get("error")))
            if on_page is not None:
                on_page(processed, total, rel, 0, 0)
        if cancelled:
            for rel, previous in old.items():
                if rel not in seen:
                    seen[rel] = previous
        atomic(manifest, json.dumps(seen, ensure_ascii=False, indent=2))
        if not cancelled:
            for rel, previous in old.items():
                if previous.get("sha256") and (
                    rel not in seen or seen[rel].get("error")
                ):
                    canonical(root, rel).unlink(missing_ok=True)
        old_hashes = {record.get("sha256") for record in old.values()}
        new_hashes = {record.get("sha256") for record in seen.values()}
        if old_hashes - new_hashes:
            guarded(root, ".cerra/embeddings.sqlite").unlink(missing_ok=True)
        descriptions = []
        for rel, record in seen.items():
            summary = record.get("error") or record.get("summary", "")
            descriptions.append(f"- {rel} — {summary}")
        atomic(
            guarded(root, ".cerra/_mapa_da_pasta.md"),
            "# Documentos\n\n" + "\n".join(descriptions),
        )
        return seen


def passages(root, rel, record):
    content = canonical(root, rel).read_bytes().decode("utf8")
    for marker, start, size in record["blocks"]:
        yield marker, content[start : start + size]


def reprocess_file(root: Path, rel: str) -> dict:
    with LOCK:
        src = guarded(root, rel)
        if not src.is_file():
            raise ValueError("Arquivo não encontrado no cofre")
        if attributes(src) & ONLINE:
            raise ValueError("Arquivo somente online")
        if src.suffix.lower() not in FORMATS:
            raise ValueError("Formato não suportado")
        manifest = guarded(root, ".cerra/manifest.json")
        seen = read_json(manifest)
        old_hash = seen.get(rel, {}).get("sha256")
        dest = canonical(root, rel)
        try:
            info = src.stat()
            stamp = [info.st_size, info.st_mtime_ns]
            data = src.read_bytes()
            if stamp != [src.stat().st_size, src.stat().st_mtime_ns]:
                raise ValueError("Arquivo em alteração")
            digest = hashlib.sha256(data).hexdigest()
            blocks = list(convert(src.name, data))
            metadata = {
                "arquivo_original": src.name,
                "pasta": src.parent.relative_to(root).as_posix(),
                "origem": rel,
                "tipo": src.suffix.lower(),
                "sha256": digest,
                "ultima_modificacao": datetime.fromtimestamp(
                    info.st_mtime, timezone.utc
                ).isoformat(),
            }
            content = (
                "---\n"
                + "".join(
                    f"{k}: {json.dumps(v, ensure_ascii=False)}\n"
                    for k, v in metadata.items()
                )
                + "---\n"
            )
            offsets = []
            ocr_pages = 0
            has_warning = False
            for marker, body in blocks:
                if "- OCR" in marker:
                    ocr_pages += 1
                if "⚠️" in body:
                    has_warning = True
                content += f"\n[{marker}]\n"
                offsets.append([marker, len(content), len(body)])
                content += body + "\n"
            atomic(dest, content)
            marker, excerpt = blocks[0] if blocks else ("", "")
            summary = marker + " · " + " ".join(excerpt.split())[:160]
            record = {
                "stamp": stamp,
                "sha256": digest,
                "blocks": offsets,
                "summary": summary,
            }
            if ocr_pages:
                record["ocr_pages"] = ocr_pages
            if has_warning:
                record["has_warning"] = True
            seen[rel] = record
        except Exception as exc:  # noqa: BLE001
            seen[rel] = {"error": str(exc) or type(exc).__name__}
            dest.unlink(missing_ok=True)
        atomic(manifest, json.dumps(seen, ensure_ascii=False, indent=2))
        if old_hash and old_hash != seen[rel].get("sha256"):
            guarded(root, ".cerra/embeddings.sqlite").unlink(missing_ok=True)
        descriptions = [
            f"- {p} — {rec.get('error') or rec.get('summary', '')}"
            for p, rec in seen.items()
        ]
        atomic(
            guarded(root, ".cerra/_mapa_da_pasta.md"),
            "# Documentos\n\n" + "\n".join(descriptions),
        )
        return seen
