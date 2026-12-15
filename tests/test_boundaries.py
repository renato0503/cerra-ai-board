from backend import vault
from backend.reading_checks import warnings


def test_online_file_not_opened(tmp_path, monkeypatch):
    doc = tmp_path / "apenas-online.pdf"
    doc.touch()
    original = vault.attributes
    monkeypatch.setattr(
        vault, "attributes", lambda p: vault.ONLINE if p == doc else original(p)
    )
    monkeypatch.setattr(
        vault, "convert", lambda *args: (_ for _ in ()).throw(AssertionError())
    )
    assert vault.sync(tmp_path)[doc.name] == {"error": "somente online"}


def test_long_paths_and_isolation(tmp_path, monkeypatch):
    monkeypatch.setattr(vault, "REGISTRY", tmp_path / "config" / "workspaces.json")
    company = tmp_path / "Conselho"
    company.mkdir()
    vault.register(str(company))
    root = vault.workspace_path(str(company))
    folder = root
    for i in range(7):
        folder = folder / ("Conselho-consultivo-reuniao-trimestral" + str(i))
    folder.mkdir(parents=True)
    (folder / "ata.txt").write_text("deliberação", encoding="utf8")
    assert len(next(iter(vault.sync(root)))) > 260
    import pytest

    with pytest.raises(ValueError):
        vault.register(str(company / "Conselho-consultivo-reuniao-trimestral0"))


def test_reading_checks():
    assert (
        warnings(["04.252.011/0001-10 · 29/02/2024", "Item R$ 12,00", "Total R$ 12,00"])
        == []
    )
    issues = warnings(
        [
            "04.252.011/0001-11 · 31/02/2024",
            "Item R$ 12,00",
            "Total R$ 13,00",
            "R$ ilegível",
        ]
    )
    assert len(issues) == 4
