import pytest

from backend import main, reports, vault


def test_reprocess_single_file_forces_conversion_and_blocks_traversal(
    tmp_path, monkeypatch
):
    doc = tmp_path / "ata.txt"
    doc.write_text("Versao 1", encoding="utf8")
    vault.sync(tmp_path)

    calls = []
    real_convert = vault.convert

    def tracked(name, data, **kwargs):
        calls.append(name)
        return real_convert(name, data, **kwargs)

    monkeypatch.setattr(vault, "convert", tracked)
    monkeypatch.setattr(main, "workspace", lambda key: tmp_path)

    res = main.reprocess_single_file("reproc-vault", main.Location(path="ata.txt"))
    assert calls == ["ata.txt"]
    assert "ata.txt reprocessado" in res["summary"]
    assert res["files"]["ata.txt"] == ""

    with pytest.raises(ValueError):
        main.reprocess_single_file("reproc-vault", main.Location(path="../fora.txt"))


def test_outputs_list_delete_and_path_guards(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "workspace", lambda key: tmp_path)
    assert main.list_vault_outputs("out-vault") == {"outputs": []}

    content = reports.Content(
        items=[reports.Item(section="Síntese executiva", text="Resumo ok", source=1)]
    )
    sources = [{"path": "ata.txt", "marker": "Texto"}]
    created = reports.export(tmp_path, "dossie", "md", content, sources, [])

    listed = main.list_vault_outputs("out-vault")["outputs"]
    assert len(listed) == 1
    assert listed[0]["file"] == created
    assert listed[0]["format"] == "md"

    for bad in ("../fora.md", "sub/a.md", "script.exe", ""):
        with pytest.raises(ValueError):
            reports.output_path(tmp_path, bad)

    deleted = main.delete_vault_output("out-vault", main.OutputName(file=created))
    assert deleted == {"ok": True}
    assert main.list_vault_outputs("out-vault") == {"outputs": []}
