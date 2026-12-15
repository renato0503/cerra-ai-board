from decimal import Decimal


def verify(observed, tolerance=Decimal("0.005"), materiality=Decimal("0.01")):
    if not 0 <= tolerance <= 1 or not 0 <= materiality <= 1:
        raise ValueError("Limites devem estar entre 0 e 1")
    findings = []

    def compare(label, a, b):
        delta = a["value"] - b["value"]
        relative = abs(delta) / max(abs(a["value"]), abs(b["value"]), Decimal("0.01"))
        if relative <= tolerance:
            return
        uncertain = a["uncertain"] or b["uncertain"]
        findings.append(
            dict(
                label=label,
                grade="🟡 Conferir leitura OCR"
                if uncertain
                else "🔴 Inconsistência confirmada",
                severity="Alta" if relative >= materiality else "Baixa",
                a=a,
                b=b,
                formula="A − B",
                difference=delta,
                relative=relative,
                explanation="Verificar arredondamento, reclassificação e revisão da base.",
                question="Que ajuste explica a diferença entre as duas evidências?",
            )
        )

    groups = {}
    for f in observed:
        groups.setdefault((f["field"], f["period"]), []).append(f)
    for (field, period), rows in groups.items():
        if period in {"valor", "realizado", "atual", "total", "saldo"}:
            continue
        for i, a in enumerate(rows):
            for b in rows[i + 1 :]:
                if a["path"] != b["path"] and (
                    a["sheet"] == b["sheet"]
                    or a["sheet"].startswith("Slide ")
                    or b["sheet"].startswith("Slide ")
                ):
                    compare(field + " • " + period, a, b)
    tables = {}
    for f in observed:
        tables.setdefault((f["path"], f["sheet"], f["period"]), []).append(f)
    for rows in tables.values():
        by_name = {f["field"]: f for f in rows}
        checks = [
            (
                "ativo_total",
                ["passivo_circulante", "passivo_nao_circulante", "patrimonio_liquido"],
            ),
            ("passivo_total", ["passivo_circulante", "passivo_nao_circulante"]),
        ]
        if (
            rows[-1]["field"] == "total"
            and all("total" not in r["field"] for r in rows[:-1])
            and len(rows) > 1
        ):
            checks.append(("total", [r["field"] for r in rows[:-1]]))
        for target, names in checks:
            if (
                len(by_name) != len(rows)
                or target not in by_name
                or any(n not in by_name for n in names)
            ):
                continue
            parts = [by_name[n] for n in names]
            compare(
                target,
                by_name[target],
                dict(
                    value=sum(p["value"] for p in parts),
                    uncertain=any(p["uncertain"] for p in parts),
                    source=" + ".join(f"{p['value']} ({p['source']})" for p in parts),
                ),
            )
    return findings
