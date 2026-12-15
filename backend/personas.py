import base64
import hashlib
import http.client
import ipaddress
import json
import re
import socket
import ssl
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urljoin
from uuid import uuid4

from fastapi import APIRouter
from lxml import html
from pydantic import BaseModel, Field

from . import vault
from .convert import convert, FORMATS

router = APIRouter(prefix="/api/library")
DEFAULTS = [
    (
        "financeiro",
        "Financeiro (Contador / CFO)",
        ["Financeiro", "Contador"],
        "Interprete margens, caixa e covenants usando o painel calculado pelo app.",
    ),
    (
        "operacoes",
        "Engenheiro / Operações",
        ["Engenheiro"],
        "Avalie capacidade, execução, prazos e riscos do CAPEX.",
    ),
    (
        "ti",
        "Especialista de TI & Dados",
        ["TI"],
        "Examine qualidade de dados, dependências tecnológicas e governança de TI.",
    ),
    (
        "juridico",
        "Jurídico / Societário",
        ["Jurídico"],
        "Identifique cláusulas e artigos aplicáveis, distinguindo texto vigente e revogado.",
    ),
    (
        "rh",
        "RH / Cultura & Sucessão",
        ["RH"],
        "Avalie sucessão, cultura e dependência de pessoas-chave.",
    ),
    (
        "auditor",
        "Auditor de Consistência",
        ["Auditor", "Consistência"],
        "Para narrativa, plausibilidade e lógica, apresente ponto a esclarecer com evidências A e B, explicações inocentes e pergunta não-reativa. Somente o motor confirma divergências.",
    ),
    (
        "nexialista",
        "Nexialista 5P™",
        ["Nexialista", "5P"],
        "Consolide convergências e divergências sob Propósito, Pessoas, Processos, Performance e Perpetuidade.",
    ),
]


class Persona(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    aliases: list[str] = Field(min_length=1, max_length=8)
    description: str = Field(default="", max_length=600)
    instructions: str = Field(max_length=3000)
    starters: list[str] = Field(default_factory=list, max_length=10)
    references_only: bool = False


def dbpath():
    return vault.REGISTRY.parent / "personas" / "library.json"


def load():
    path = dbpath()
    if path.exists():
        return vault.read_json(path)
    db = {"strict": False, "personas": {}}
    for key, name, aliases, instructions in DEFAULTS:
        db["personas"][key] = {
            **Persona(
                name=name,
                aliases=aliases,
                instructions=instructions,
                description=instructions,
                starters=[f"@{aliases[0]} analise os documentos selecionados"],
            ).model_dump(),
            "refs": [],
        }
    persist(db)
    return db


def persist(db):
    vault.atomic(dbpath(), json.dumps(db, ensure_ascii=False, indent=2))


@router.get("")
def library():
    with vault.LOCK:
        db = load()
        return {
            "strict": db["strict"],
            "personas": {
                k: {
                    **p,
                    "refs": [
                        {key: r[key] for key in ("name", "url", "date", "id")}
                        for r in p["refs"]
                    ],
                }
                for k, p in db["personas"].items()
            },
        }


@router.post("/save")
def save(persona: Persona, id: str = ""):
    with vault.LOCK:
        db = load()
        if id and id not in db["personas"]:
            raise ValueError("Persona desconhecida")
        aliases = [a.strip().lstrip("@") for a in persona.aliases]
        used = {
            a.casefold()
            for k, p in db["personas"].items()
            if k != id
            for a in p["aliases"]
        }
        if any(not re.fullmatch(r"\w+", a) or a.casefold() in used for a in aliases):
            raise ValueError("Apelido inválido ou já utilizado")
        key = id or uuid4().hex
        db["personas"][key] = {
            **persona.model_dump(),
            "aliases": aliases,
            "refs": db["personas"].get(key, {}).get("refs", []),
        }
        persist(db)
        return {"id": key}


@router.post("/delete")
def delete(id: str):
    with vault.LOCK:
        db = load()
        if not db["personas"].pop(id, None):
            raise ValueError("Persona desconhecida")
        persist(db)


@router.post("/strict")
def strict(enabled: bool):
    with vault.LOCK:
        db = load()
        db["strict"] = enabled
        persist(db)


def access(url, status):
    path = dbpath().parent / "internet.jsonl"
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("a", encoding="utf8") as log:
        log.write(
            json.dumps(
                {
                    "data": datetime.now(timezone.utc).isoformat(),
                    "url": url,
                    "resultado": status,
                },
                ensure_ascii=False,
            )
            + "\n"
        )


@router.get("/access")
def accesses():
    path = dbpath().parent / "internet.jsonl"
    return (
        [json.loads(line) for line in path.read_text("utf8").splitlines()]
        if path.exists()
        else []
    )


def download(url):
    for _ in range(5):
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 443)
        ):
            raise ValueError("Use um endereço HTTPS público")
        access(url, "tentativa manual")
        addresses = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
        if not addresses or any(
            not ipaddress.ip_address(a[4][0]).is_global for a in addresses
        ):
            raise ValueError("Endereço privado bloqueado")
        conn = http.client.HTTPSConnection(parsed.hostname, timeout=12)
        try:
            with socket.create_connection((addresses[0][4][0], 443), timeout=12) as raw:
                conn.sock = ssl.create_default_context().wrap_socket(
                    raw, server_hostname=parsed.hostname
                )
                conn.request(
                    "GET",
                    (parsed.path or "/") + ("?" + parsed.query if parsed.query else ""),
                    headers={"Accept": "text/html,application/pdf"},
                )
                res = conn.getresponse()
                access(url, str(res.status))
                if res.status in (301, 302, 303, 307, 308):
                    url = urljoin(url, res.getheader("Location", ""))
                    continue
                if res.status != 200:
                    raise ValueError(f"Captura retornou HTTP {res.status}")
                data = res.read(8 * 1024**2 + 1)
                if len(data) > 8 * 1024**2:
                    raise ValueError("Página excede 8 MiB")
                return data, url
        finally:
            conn.close()
    raise ValueError("Redirecionamentos em excesso")


def parse_page(data):
    doc = html.fromstring(data)
    for item in doc.xpath("//script|//style|//form|//noscript|//nav"):
        item.drop_tree()
    for item in doc.xpath("//s|//strike|//del"):
        item.text = " [REVOGADO] " + (item.text or "")
    marker = "Página"
    blocks = []
    for node in doc.xpath("//p|//li|//h1|//h2|//h3|//article[not(.//p)]"):
        value = " ".join(node.text_content().split())
        match = re.match(r"Art(?:igo)?\.?\s*\d+[º°]?(?:-[A-Z])?", value, re.I)
        if match:
            marker = match.group()
        if value:
            blocks.append((marker, value))
    return blocks or [("Página", " ".join(doc.text_content().split()))]


class Reference(BaseModel):
    url: str = Field(default="", max_length=2048)
    name: str = Field(default="", max_length=180)
    content: str = Field(default="", max_length=12_000_000)
    ref: str = ""


@router.post("/reference")
def capture(id: str, data: Reference):
    with vault.LOCK:
        db = load()
        if id not in db["personas"]:
            raise ValueError("Persona desconhecida")
        refs = db["personas"][id]["refs"]
        old = next((r for r in refs if r["id"] == data.ref), None)
        if data.ref and not old:
            raise ValueError("Referência desconhecida")
        url = old["url"] if old else data.url
        name = old["name"] if old else data.name
        if url:
            if db["strict"]:
                raise ValueError("Modo Estrito está ativo")
            try:
                raw, final = download(url)
            except Exception as exc:
                access(url, "falha: " + type(exc).__name__)
                raise
        else:
            raw = base64.b64decode(data.content, validate=True)
            final = ""
        if not raw:
            raise ValueError("Referência vazia")
        name = name or urlsplit(final).hostname or "Referência"
        ext = Path(name).suffix.lower()
        if raw.startswith(b"%PDF"):
            ext = ".pdf"
        if ext == ".pdf" or (not url and ext in FORMATS):
            blocks = list(convert("referencia" + ext, raw))
        else:
            blocks = parse_page(raw)
        if not blocks:
            raise ValueError("Conteúdo ilegível")
        rid = old["id"] if old else uuid4().hex
        digest = hashlib.sha256(raw).hexdigest()
        folder = dbpath().parent / id / rid / digest
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "original.bin").write_bytes(raw)
        date = datetime.now().astimezone().strftime("%d/%m/%Y")
        entry = {
            "id": rid,
            "name": name,
            "url": url,
            "final": final,
            "date": date,
            "version": digest,
            "blocks": blocks,
        }
        vault.atomic(folder / "capture.json", json.dumps(entry, ensure_ascii=False))
        if old:
            refs[refs.index(old)] = entry
        else:
            refs.append(entry)
        persist(db)
        return {"name": name, "final": final, "date": date}


def context(id):
    if not id:
        return {}, []
    with vault.LOCK:
        persona = load()["personas"].get(id)
    if not persona:
        raise ValueError("Persona desconhecida")
    return persona, [
        {
            "kind": "reference",
            "path": r["name"],
            "marker": f"{marker} • capturado em {r['date']}",
            "text": body,
        }
        for r in persona["refs"]
        for marker, body in r["blocks"]
    ]
