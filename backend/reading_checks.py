"""Conservative checks of OCR transcriptions, without correcting source values."""

import re
from datetime import date
from decimal import Decimal

CNPJ = re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b")
MONEY = re.compile(r"R\$\s*(-?(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2})(?!\d)")


def valid_cnpj(value):
    digits = [int(x) for x in value if x.isdigit()]
    if len(set(digits)) == 1:
        return False
    for n in (12, 13):
        weights = list(range(n - 7, 1, -1)) + list(range(9, 1, -1))
        rest = sum(d * w for d, w in zip(digits[:n], weights)) % 11
        if digits[n] != (0 if rest < 2 else 11 - rest):
            return False
    return True


def warnings(lines):
    details = []
    amounts = []
    for text in lines:
        if any(not valid_cnpj(v) for v in CNPJ.findall(text)):
            details.append("CNPJ com dígito verificador divergente")
        for day, month, year in re.findall(r"\b(\d{2})/(\d{2})/(\d{4})\b", text):
            try:
                date(int(year), int(month), int(day))
            except ValueError:
                details.append("Data fora do calendário")
        values = MONEY.findall(text)
        if "R$" in text and not values:
            details.append("Formato monetário a conferir")
        if len(values) == 1:
            value = Decimal(values[0].replace(".", "").replace(",", "."))
            if re.match(r"^\s*total\b", text, re.IGNORECASE):
                if amounts and sum(amounts) != value:
                    details.append(
                        "Conferir a soma dos itens monetários anteriores ao total"
                    )
                amounts.clear()
            else:
                amounts.append(value)
        elif values or not text.strip():
            amounts.clear()
    return list(dict.fromkeys(details))
