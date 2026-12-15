"""Suíte opt-in contra a API real do Google Drive.

Não roda na suíte padrão. Execute explicitamente com credenciais configuradas:

    uv run python -m pytest -m real -q

Os testes são somente leitura e pulam com mensagem clara quando não há
credenciais/configuração utilizável neste ambiente.
"""

from __future__ import annotations

import pytest

from agebackup import config as config_mod
from agebackup import drive as drive_mod

pytestmark = pytest.mark.real


def _service_ou_pula():
    config = config_mod.load()
    if config is None:
        pytest.skip("configuração do AgeBackup ausente (rode o setup com credenciais)")
    try:
        credentials = config_mod.build_credentials(config)
    except (drive_mod.DriveError, OSError, ValueError, RuntimeError) as exc:
        pytest.skip(f"credenciais indisponíveis: {exc}")
    try:
        return drive_mod.get_service(credentials)
    except (drive_mod.DriveError, OSError, ValueError, RuntimeError) as exc:
        pytest.skip(f"não foi possível criar cliente do Drive: {exc}")


def test_real_api_about_retorna_usuario():
    service = _service_ou_pula()
    about = service.about().get(fields="user(emailAddress,displayName)").execute()
    usuario = about.get("user", {})
    assert isinstance(usuario, dict)
    # Em contas válidas o e-mail vem preenchido; aceita displayName como fallback.
    assert usuario.get("emailAddress") or usuario.get("displayName")


def test_real_api_listagem_retorna_entradas_validas():
    service = _service_ou_pula()
    resposta = (
        service.files()
        .list(
            pageSize=1,
            fields="files(id,name,mimeType,trashed)",
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        )
        .execute()
    )
    arquivos = resposta.get("files", [])
    assert isinstance(arquivos, list)
    for item in arquivos:
        assert item.get("id")
        assert "name" in item
        assert "mimeType" in item
