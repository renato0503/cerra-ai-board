"""Fixed formulas operating on Decimal values and traceable inputs."""

import ast
import operator
import re
import unicodedata
from decimal import Decimal, InvalidOperation

# metric, formula, unit, expected document
BLOCKS = {
    "Rentabilidade e margens": [
        ("Margem " + label, f"{field}/receita_liquida", "%", "DRE")
        for label, field in [
            ("bruta", "lucro_bruto"),
            ("EBITDA", "ebitda"),
            ("operacional", "ebit"),
            ("líquida", "lucro_liquido"),
        ]
    ]
    + [
        ("ROE", "lucro_liquido/pl_medio", "%", "Balanço Patrimonial"),
        ("ROA", "lucro_liquido/ativo_medio", "%", "Balanço Patrimonial"),
    ],
    "Crescimento e plano": [
        (
            "Crescimento da receita " + label,
            f"(receita_liquida-{field})/{field}",
            "%",
            "DRE comparativa",
        )
        for label, field in [
            ("vs. anterior", "receita_anterior"),
            ("vs. ano anterior", "receita_ano_anterior"),
        ]
    ]
    + [
        (
            f"{f} vs. orçamento ({u})",
            f"({f}-{f}_orcado)" + (f"/{f}_orcado" if u == "%" else ""),
            u,
            "Orçamento",
        )
        for f in ["receita_liquida", "ebitda", "lucro_liquido", "caixa"]
        for u in ["R$", "%"]
    ],
    "Liquidez": [
        ("Corrente", "ativo_circulante/passivo_circulante", "x", "Balanço Patrimonial"),
        (
            "Seca",
            "(ativo_circulante-estoques)/passivo_circulante",
            "x",
            "Balanço Patrimonial",
        ),
        ("Imediata", "disponibilidades/passivo_circulante", "x", "Balanço Patrimonial"),
        (
            "Geral",
            "(ativo_circulante+realizavel_lp)/(passivo_circulante+exigivel_lp)",
            "x",
            "Balanço Patrimonial",
        ),
    ],
    "Endividamento e covenants": [
        (
            "Dívida líquida / EBITDA",
            "(divida_bruta-caixa)/ebitda_12m",
            "x",
            "Mapa de endividamento e DRE 12 meses",
        ),
        (
            "Endividamento geral",
            "(passivo_circulante+passivo_nao_circulante)/ativo_total",
            "%",
            "Balanço Patrimonial",
        ),
        ("Dívida / PL", "divida_bruta/patrimonio_liquido", "x", "Balanço Patrimonial"),
        (
            "Composição da dívida",
            "divida_curto_prazo/divida_bruta",
            "%",
            "Mapa de endividamento",
        ),
        ("Cobertura de juros", "ebitda/despesas_financeiras", "x", "DRE"),
    ],
    "Capital de giro e ciclos": [
        ("PMR", "contas_a_receber/receita_bruta*dias_periodo", "dias", "Balanço e DRE"),
        ("PME", "estoques/cmv*dias_periodo", "dias", "Balanço e DRE"),
        ("PMP", "fornecedores/compras*dias_periodo", "dias", "Mapa de compras"),
        (
            "Ciclo financeiro",
            "contas_a_receber/receita_bruta*dias_periodo+estoques/cmv*dias_periodo-fornecedores/compras*dias_periodo",
            "dias",
            "Balanço, DRE e compras",
        ),
        (
            "Necessidade de capital de giro",
            "contas_a_receber+estoques-fornecedores",
            "R$",
            "Balanço Patrimonial",
        ),
    ],
    "Caixa": [
        ("Caixa operacional", "fco", "R$", "DFC"),
        ("Conversão de caixa", "fco/ebitda", "%", "DFC e DRE"),
        ("Fluxo de caixa livre", "fco-capex", "R$", "DFC"),
        ("Saldo de caixa", "caixa", "R$", "Balanço Patrimonial"),
        (
            "Cobertura de caixa",
            "caixa/saidas_medias_mensais",
            "meses",
            "Fluxo de caixa mensal",
        ),
    ],
}
OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}


def normalized(value):
    return re.sub(
        r"\W+",
        "_",
        unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower(),
    ).strip("_")


def amount(raw):
    raw = raw.strip().replace("R$", "").strip()
    if raw.startswith("(") and raw.endswith(")"):
        raw = "-" + raw[1:-1]
    if "," in raw:
        raw = raw.replace(".", "").replace(",", ".")
    try:
        val = Decimal(raw)
    except InvalidOperation:
        return None
    return val if val.is_finite() else None


def observations(sources):
    values = []
    for s in sources:
        header = []
        for line in s["text"].splitlines():
            m = re.match(r"^\| \[Aba: (.*?) \| L\. (\d+)\] \| (.*?) \|$", line)
            if m:
                cells = m[3].split(" | ")
                sheet = m[1]
                location = f"Aba: {sheet} | L. {m[2]}"
            elif "Slide " in s["marker"] and " | " in line:
                cells = line.split(" | ")
                sheet = s["marker"]
                location = sheet
            else:
                continue
            if not header:
                header = cells
                continue
            for col, raw in enumerate(cells[1:], 1):
                val = amount(raw)
                if val is None or col >= len(header):
                    continue
                values.append(
                    dict(
                        field=normalized(cells[0]),
                        period=normalized(header[col]),
                        value=val,
                        source=f"{s['path']} • {location} • {header[col]}",
                        path=s["path"],
                        sheet=sheet,
                        uncertain="⚠️" in line or "OCR" in s["marker"],
                    )
                )
    return values


def calculate(facts):
    facts = dict(facts)
    if "ebitda" not in facts and all(
        k in facts for k in ("ebit", "depreciacao_amortizacao")
    ):
        a, b = facts["ebit"], facts["depreciacao_amortizacao"]
        facts["ebitda"] = {
            "value": a["value"] + b["value"],
            "source": "EBIT + depreciação/amortização: "
            + a["source"]
            + "; "
            + b["source"],
            "uncertain": a["uncertain"] or b["uncertain"],
        }
    results = []
    for block, metrics in BLOCKS.items():
        for label, formula, unit, document in metrics:
            node = ast.parse(formula, mode="eval").body
            names = sorted({n.id for n in ast.walk(node) if isinstance(n, ast.Name)})
            inputs = {k: facts[k] for k in names if k in facts}

            def evaluate(node):
                if isinstance(node, ast.Name):
                    return facts[node.id]["value"]
                return OPS[type(node.op)](evaluate(node.left), evaluate(node.right))

            missing = set(names) - inputs.keys()
            row = dict(
                block=block,
                label=label,
                formula=formula,
                unit=unit,
                inputs=inputs,
                uncertain=any(f["uncertain"] for f in inputs.values()),
            )
            if missing:
                row["status"] = (
                    "não calculável — falta "
                    + document
                    + " ("
                    + ", ".join(sorted(missing))
                    + ")"
                )
            else:
                try:
                    row["value"] = evaluate(node) * (100 if unit == "%" else 1)
                except (ZeroDivisionError, InvalidOperation):
                    row["status"] = "não calculável — denominador zero"
            if (
                label == "Dívida líquida / EBITDA"
                and "value" in row
                and "limite_divida_liquida_ebitda" in facts
            ):
                limit = facts["limite_divida_liquida_ebitda"]
                row["inputs"]["limite_contratual"] = limit
                row["uncertain"] |= limit["uncertain"]
                row["covenant"] = (
                    "conferir"
                    if row["uncertain"]
                    else (
                        "acima do limite"
                        if row["value"] > limit["value"]
                        else "dentro do limite"
                    )
                )
            results.append(row)
    return results


def panels(observed):
    periods = sorted({f["period"] for f in observed}) or ["período selecionado"]
    panels = {}
    for period in periods:
        groups = {}
        for f in observed:
            if f["period"] == period:
                groups.setdefault(f["field"], []).append(f)
        # Ambiguous readings cannot silently become inputs to a board indicator.
        facts = {k: v[0] for k, v in groups.items() if len(v) == 1}
        panels[period] = calculate(facts)
    return panels
