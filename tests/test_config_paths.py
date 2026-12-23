"""Testes da migração da configuração legada."""

import json
import stat
import sys

import pytest

from agebackup import config_paths


@pytest.mark.skipif(
    sys.platform == "win32", reason="permissoes POSIX nao se aplicam no Windows"
)
def test_migracao_e_atomica_e_restrita(tmp_path, monkeypatch):
    legado_dir = tmp_path / "legado"
    legado_dir.mkdir()
    legado = legado_dir / "config.json"
    legado.write_text(json.dumps({"account": {"auth_method": "adc"}}))

    monkeypatch.setattr(config_paths, "get_config_dir", lambda: tmp_path / "app")
    monkeypatch.setattr(config_paths, "get_legacy_config_path", lambda: legado)

    atual = config_paths.migrar_se_necessario()

    assert atual == tmp_path / "app" / "agebackup.json"
    assert atual.exists()
    assert json.loads(atual.read_text()) == {"account": {"auth_method": "adc"}}
    assert stat.S_IMODE(atual.stat().st_mode) == 0o600
    assert not list((tmp_path / "app").glob("*.tmp"))


def test_migracao_respeita_config_ja_existente(tmp_path, monkeypatch):
    app = tmp_path / "app"
    app.mkdir()
    atual = app / "agebackup.json"
    atual.write_text("{}")

    monkeypatch.setattr(config_paths, "get_config_dir", lambda: app)

    assert config_paths.migrar_se_necessario() == atual
    assert atual.read_text() == "{}"
