import base64
from decimal import Decimal as D
from io import BytesIO

import pypdfium2
import pytest
from openpyxl import load_workbook

from backend import personas, reports, vault
from backend.engines.financial import calculate, observations
from backend.engines.consistency import verify


def test_personas_references_and_strict(tmp_path, monkeypatch):
    monkeypatch.setattr(vault, "REGISTRY", tmp_path / "workspaces.json")
    assert len(personas.library()["personas"]) == 7
    ident = personas.save(
        personas.Persona(
            name="Teste", aliases=["Teste"], instructions="Conferir referências"
        )
    )["id"]
    page = '<meta charset="utf-8"><p>Art. 4º Norma.</p><p><del>Texto anterior</del></p>'
    personas.capture(
        ident,
        personas.Reference(
            name="Lei.html", content=base64.b64encode(page.encode()).decode()
        ),
    )
    p, refs = personas.context(ident)
    assert (
        p["name"] == "Teste"
        and "Art. 4º" in refs[0]["marker"]
        and "[REVOGADO]" in refs[1]["text"]
    )
    monkeypatch.setattr(personas, "download", lambda url: (page.encode(), url))
    personas.capture(ident, personas.Reference(url="https://example.org/lei"))
    ref = personas.library()["personas"][ident]["refs"][-1]["id"]
    monkeypatch.setattr(
        personas, "download", lambda url: (page.replace("Norma", "Nova").encode(), url)
    )
    personas.capture(ident, personas.Reference(ref=ref))
    assert (
        len(list((personas.dbpath().parent / ident / ref).glob("*/capture.json"))) == 2
    )
    personas.strict(True)
    with pytest.raises(ValueError, match="Estrito"):
        personas.capture(ident, personas.Reference(ref=ref))
    personas.delete(ident)
    assert ident not in personas.library()["personas"]


def test_finance():
    vals = {
        "receita_liquida": 100,
        "lucro_bruto": 30,
        "receita_anterior": 80,
        "ativo_circulante": 10,
        "passivo_circulante": 5,
        "divida_bruta": 150,
        "caixa": 30,
        "ebitda_12m": 40,
        "limite_divida_liquida_ebitda": 2,
        "contas_a_receber": 10,
        "estoques": 20,
        "fornecedores": 15,
        "fco": 22,
        "capex": 12,
        "ebitda": 0,
    }
    facts = {
        k: dict(value=D(v), source="DRE • L. 3", uncertain=k == "lucro_bruto")
        for k, v in vals.items()
    }
    rows = {r["label"]: r for r in calculate(facts)}
    for label, value in [
        ("Margem bruta", 30),
        ("Crescimento da receita vs. anterior", 25),
        ("Corrente", 2),
        ("Dívida líquida / EBITDA", 3),
        ("Necessidade de capital de giro", 15),
        ("Fluxo de caixa livre", 10),
    ]:
        assert rows[label]["value"] == value and rows[label]["inputs"]
    assert rows["Margem bruta"]["uncertain"]
    assert rows["Dívida líquida / EBITDA"]["covenant"] == "acima do limite"
    assert "denominador zero" in rows["Conversão de caixa"]["status"]
    assert "falta" in rows["ROE"]["status"]


def test_presentation_vs_dre():
    sources = [
        dict(
            path="DRE.xlsx",
            marker="Aba: DRE",
            text="| [Aba: DRE | L. 1] | Conta | Nov 2026 BRL |\\n| [Aba: DRE | L. 2] | Receita líquida | 100 |".replace(
                "\\n", "\n"
            ),
        ),
        dict(
            path="Resumo.pptx",
            marker="Slide 2",
            text="Conta | Nov 2026 BRL\nReceita líquida | 99",
        ),
    ]
    values = observations(sources)
    (row,) = verify(values)
    assert row["difference"] == 1 and "confirmada" in row["grade"]
    assert not verify(values, D(".02"))
    values[0]["uncertain"] = True
    assert "OCR" in verify(values)[0]["grade"]


@pytest.mark.parametrize("template", reports.SCHEMAS)
def test_template_formats(template, tmp_path):
    schema = reports.SCHEMAS[template]
    section = schema["properties"]["items"]["items"]["properties"]["section"]["enum"][0]
    content = reports.Content(
        items=[reports.Item(section=section, text="Decisão do conselho", source=1)]
    )
    sources = [{"path": "Ata.docx", "marker": "Parágrafo 2"}]
    for fmt in schema["x-formats"]:
        file = (
            tmp_path
            / ".cerra/outputs"
            / reports.export(tmp_path, template, fmt, content, sources, [])
        )
        assert file.stat().st_size > 0
        if fmt == "pdf":
            with pypdfium2.PdfDocument(file) as pdf:
                assert "Decisão" in pdf[0].get_textpage().get_text_bounded()
        if fmt == "xlsx":
            book = load_workbook(BytesIO(file.read_bytes()))
            assert book.active["B2"].value == "Decisão do conselho"
            if template == "financeiro":
                assert "Memória de Cálculo" in book.sheetnames
    with pytest.raises(ValueError):
        reports.checked(template, content, [])
