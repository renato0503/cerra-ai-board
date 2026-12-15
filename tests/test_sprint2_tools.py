import hashlib
import html
import json
from importlib import metadata

from backend import main
from backend.licensing import is_notice_file, notices_for
from scripts.audit_native_components import inventory, report
from scripts.bench_ocr import benchmark, score, summarize


def test_native_inventory_hashes_and_requires_manual_review(tmp_path):
    native = tmp_path / "engine.dll"
    native.write_bytes(b"native fixture")
    (tmp_path / "readme.txt").write_text("not native", encoding="utf8")
    owners = {
        native.resolve(): {
            "name": "sample-runtime",
            "version": "1.0",
            "license_declaration": "MIT",
        }
    }

    (item,) = inventory([("fixture", tmp_path)], owners)

    assert item["sha256"] == hashlib.sha256(b"native fixture").hexdigest()
    assert item["distribution"]["name"] == "sample-runtime"
    assert item["review_status"] == "manual-review-required"
    assert "does not" in report([], [item])["purpose"]


def test_license_page_includes_nested_component_notices():
    distribution = metadata.distribution("pypdfium2")
    notices = notices_for(distribution)
    names = {path.rsplit("/", 1)[-1] for path, _ in notices}

    assert "Apache-2.0.txt" in names
    assert "BSD-3-Clause.txt" in names
    assert "CC-BY-4.0.txt" in names
    assert is_notice_file("package/licenses/subcomponent/custom-name.txt")
    assert not is_notice_file("package/data/custom-name.txt")
    page = main.licenses()
    assert "pypdfium2 5.15.2" in page
    apache_notice = next(text for path, text in notices if path.endswith("Apache-2.0.txt"))
    assert html.escape(apache_notice) in page


def test_ocr_score_counts_unflagged_numeric_errors_and_redacts_text():
    result = score("Receita R$ 1.250,00", "Receita R$ 1.280,00")
    assert result["numeric_mismatches"] == 1
    assert result["unflagged_numeric_mismatches"] == 1
    assert result["character_errors"] > 0

    flagged = score("Receita R$ 1.250,00", "⚠️ Receita R$ 1.280,00")
    assert flagged["numeric_mismatches"] == 1
    assert flagged["unflagged_numeric_mismatches"] == 0
    assert "Receita" not in json.dumps(
        summarize([{"status": "measured", **flagged}]), ensure_ascii=False
    )

    mixed = score(
        "Receita 100\nEBITDA 50",
        "⚠️ Receita 90\nEBITDA 40",
    )
    assert mixed["numeric_mismatches"] == 2
    assert mixed["unflagged_numeric_mismatches"] == 1


def test_ocr_benchmark_records_metrics_without_recognized_text(tmp_path, monkeypatch):
    sample = tmp_path / "pagina.png"
    sample.write_bytes(b"fixture")
    monkeypatch.setattr(
        "scripts.bench_ocr.convert",
        lambda name, data: [("p. 1 - OCR • 99%", "Receita 1.250,00")],
    )

    result = benchmark(
        tmp_path,
        [{"path": "pagina.png", "marker": "p. 1", "expected": "Receita 1.250,00"}],
    )

    assert result["summary"]["numeric_mismatch_count"] == 0
    assert result["summary"]["character_error_rate"] == 0
    assert "Receita" not in json.dumps(result, ensure_ascii=False)
    assert "pagina.png" not in json.dumps(result, ensure_ascii=False)


def test_ocr_benchmark_rejects_paths_outside_corpus(tmp_path):
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (tmp_path / "fora.png").write_bytes(b"fixture")

    result = benchmark(
        corpus,
        [{"path": "../fora.png", "marker": "p. 1", "expected": "texto"}],
    )

    assert result["samples"][0]["status"] == "failed"
    assert result["samples"][0]["error"] == "ValueError"
    assert str(tmp_path) not in json.dumps(result, ensure_ascii=False)
