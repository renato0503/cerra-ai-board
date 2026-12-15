"""Run a local, content-redacted OCR benchmark from a reviewed CSV manifest."""

import argparse
import csv
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.convert import convert

IMAGE_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}
NUMBER = re.compile(r"(?<!\w)(?:r\$\s*)?[-(]?\d[\d.,/%-]*(?:\))?", re.IGNORECASE)
WARNING_ONLY = {
    "CNPJ com dígito verificador divergente",
    "Data fora do calendário",
    "Formato monetário a conferir",
    "Conferir a soma dos itens monetários anteriores ao total",
    "Página ilegível",
}


def normalized(text):
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def edit_distance(left, right):
    if len(left) < len(right):
        left, right = right, left
    previous = list(range(len(right) + 1))
    for row, left_item in enumerate(left, 1):
        current = [row]
        for col, right_item in enumerate(right, 1):
            current.append(
                min(
                    current[-1] + 1,
                    previous[col] + 1,
                    previous[col - 1] + (left_item != right_item),
                )
            )
        previous = current
    return previous[-1]


def numeric_tokens(text):
    return [normalized(match.group()) for match in NUMBER.finditer(text)]


def recognized_lines(text):
    lines = []
    warning_present = False
    unreadable = False
    for line in text.splitlines():
        value = line.strip()
        flagged = value.startswith("⚠️")
        if flagged:
            warning_present = True
            value = value.removeprefix("⚠️").strip()
        if value == "Página ilegível":
            unreadable = True
        if value in WARNING_ONLY or not value:
            continue
        lines.append((value, flagged))
    return lines, warning_present, unreadable


def score(expected, actual):
    expected_lines = [(line, False) for line in expected.splitlines()]
    actual_lines, warning_present, unreadable = recognized_lines(actual)
    expected_text = normalized(" ".join(line for line, _ in expected_lines))
    actual_text = normalized(" ".join(line for line, _ in actual_lines))
    expected_words = expected_text.split()
    actual_words = actual_text.split()
    expected_numbers = [
        (line_number, token)
        for line_number, (line, _) in enumerate(expected_lines)
        for token in numeric_tokens(line)
    ]
    actual_numbers = [
        (line_number, token)
        for line_number, (line, _) in enumerate(actual_lines)
        for token in numeric_tokens(line)
    ]
    mismatches = unflagged_mismatches = 0
    for index in range(max(len(expected_numbers), len(actual_numbers))):
        expected_number = expected_numbers[index] if index < len(expected_numbers) else None
        actual_number = actual_numbers[index] if index < len(actual_numbers) else None
        if expected_number and actual_number and expected_number[1] == actual_number[1]:
            continue
        mismatches += 1
        line_number = (
            actual_number[0]
            if actual_number
            else expected_number[0]
            if expected_number
            else 0
        )
        flagged = actual_lines[line_number][1] if line_number < len(actual_lines) else unreadable
        if not flagged:
            unflagged_mismatches += 1
    return {
        "characters": len(expected_text),
        "character_errors": edit_distance(expected_text, actual_text),
        "words": len(expected_words),
        "word_errors": edit_distance(expected_words, actual_words),
        "expected_numbers": len(expected_numbers),
        "actual_numbers": len(actual_numbers),
        "numeric_mismatches": mismatches,
        "unflagged_numeric_mismatches": unflagged_mismatches,
        "uncertain": warning_present,
    }


def safe_input(root, relative):
    root = Path(root).resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("Amostra ausente ou fora da pasta do corpus")
    if path.suffix.lower() not in IMAGE_SUFFIXES:
        raise ValueError("O corpus de OCR aceita somente PDF e imagens")
    return path


def read_manifest(path):
    with Path(path).open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"path", "marker", "expected"}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise ValueError("CSV precisa das colunas path, marker e expected")
        rows = list(reader)
    if not rows:
        raise ValueError("O manifesto do benchmark está vazio")
    if any(not row["path"] or not row["marker"] or not row["expected"] for row in rows):
        raise ValueError("Cada amostra precisa de path, marker e expected não vazios")
    return rows


def benchmark(root, rows):
    converted = {}
    results = []
    for sample_number, row in enumerate(rows, 1):
        sample_id = row.get("sample_id") or f"sample-{sample_number:03d}"
        try:
            path = safe_input(root, row["path"])
            cache_key = str(path)
            if cache_key not in converted:
                converted[cache_key] = list(convert(path.name, path.read_bytes()))
            matches = [
                (marker, text)
                for marker, text in converted[cache_key]
                if marker == row["marker"]
                or marker.startswith(row["marker"] + " -")
                or marker.startswith(row["marker"] + " •")
            ]
            if len(matches) != 1:
                results.append(
                    {
                        "sample_id": sample_id,
                        "marker": row["marker"],
                        "status": "marker-not-unique",
                    }
                )
                continue
            marker, actual = matches[0]
            results.append(
                {
                    "sample_id": sample_id,
                    "marker": marker,
                    "status": "measured",
                    **score(row["expected"], actual),
                }
            )
        except Exception as exc:
            results.append(
                {
                    "sample_id": sample_id,
                    "marker": row["marker"],
                    "status": "failed",
                    "error": type(exc).__name__,
                }
            )
    return {
        "schema_version": 1,
        "privacy": "Report omits recognized and expected text; keep the corpus local.",
        "samples": results,
        "summary": summarize(results),
    }


def summarize(results):
    measured = [row for row in results if row["status"] == "measured"]
    characters = sum(row["characters"] for row in measured)
    words = sum(row["words"] for row in measured)
    expected_numbers = sum(row["expected_numbers"] for row in measured)
    actual_numbers = sum(row["actual_numbers"] for row in measured)
    mismatches = sum(row["numeric_mismatches"] for row in measured)
    unflagged = sum(row["unflagged_numeric_mismatches"] for row in measured)
    return {
        "sample_count": len(results),
        "measured_count": len(measured),
        "failed_count": len(results) - len(measured),
        "character_error_rate": (
            sum(row["character_errors"] for row in measured) / characters
            if characters
            else None
        ),
        "word_error_rate": (
            sum(row["word_errors"] for row in measured) / words if words else None
        ),
        "expected_number_count": expected_numbers,
        "actual_number_count": actual_numbers,
        "numeric_mismatch_count": mismatches,
        "unflagged_numeric_mismatch_count": unflagged,
        "numeric_exact_match_rate": (
            1 - mismatches / max(expected_numbers, actual_numbers)
            if max(expected_numbers, actual_numbers)
            else None
        ),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="Pasta local do corpus")
    parser.add_argument("--manifest", required=True, type=Path, help="CSV local de ground truth")
    parser.add_argument("--output", type=Path, help="JSON de métricas, sem conteúdo reconhecido")
    args = parser.parse_args(argv)
    result = benchmark(args.root, read_manifest(args.manifest))
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf8")
        print(f"Benchmark local gravado em {args.output}")
    else:
        print(rendered, end="")
    return int(result["summary"]["failed_count"] > 0)


if __name__ == "__main__":
    sys.exit(main())
