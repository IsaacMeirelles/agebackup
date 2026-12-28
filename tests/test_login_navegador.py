"""Testes do login OAuth no navegador (login_navegador)."""

import json

import pytest

from agebackup import config as config_mod
from agebackup.config import ConfigError

CREDENCIAL = json.dumps(
    {
        "token": "access-curto",
        "refresh_token": "refresh-longo",
        "token_uri": "https://oauth2.googleapis.com/token",
        "client_id": "cid",
        "client_secret": "csec",
        "scopes": ["s1"],
        "account": "",
    }
)


class _FlowFake:
    """Substitui InstalledAppFlow; captura escopos e kwargs."""

    ultima = None

    def __init__(self, client_config, scopes):
        self.client_config = client_config
        self.scopes = scopes
        _FlowFake.ultima = self

    @classmethod
    def from_client_config(cls, client_config, scopes):
        return cls(client_config, scopes)

    def run_local_server(self, **kwargs):
        self.kwargs = kwargs
        return type("Cred", (), {"to_json": lambda self_: CREDENCIAL})()


def _com_cliente(monkeypatch):
    monkeypatch.setattr(config_mod, "OAUTH_CLIENT_ID", "cid")
    monkeypatch.setattr(config_mod, "OAUTH_CLIENT_SECRET", "csec")


class TestLoginNavegador:
    def test_cliente_oauth_ausente_vira_configerror(self, monkeypatch):
        monkeypatch.setattr(config_mod, "OAUTH_CLIENT_ID", "")
        monkeypatch.setattr(config_mod, "OAUTH_CLIENT_SECRET", "")
        with pytest.raises(ConfigError, match="cliente OAuth"):
            config_mod.login_navegador()

    def test_cliente_por_parametro_substitui_constantes(self, monkeypatch):
        _com_cliente(monkeypatch)
        monkeypatch.setattr("google_auth_oauthlib.flow.InstalledAppFlow", _FlowFake)
        config_mod.login_navegador(
            [config_mod.READONLY_SCOPE],
            client_id="cid-usuario",
            client_secret="csec-usuario",
        )
        installed = _FlowFake.ultima.client_config["installed"]
        assert installed["client_id"] == "cid-usuario"
        assert installed["client_secret"] == "csec-usuario"

    def test_cliente_do_parametro_funciona_com_constantes_vazias(self, monkeypatch):
        monkeypatch.setattr(config_mod, "OAUTH_CLIENT_ID", "")
        monkeypatch.setattr(config_mod, "OAUTH_CLIENT_SECRET", "")
        monkeypatch.setattr("google_auth_oauthlib.flow.InstalledAppFlow", _FlowFake)
        dados = config_mod.login_navegador(
            [config_mod.READONLY_SCOPE],
            client_id="cid-usuario",
            client_secret="csec-usuario",
        )
        assert dados["refresh_token"] == "refresh-longo"

    def test_pedidos_todos_os_escopos(self, monkeypatch):
        _com_cliente(monkeypatch)
        monkeypatch.setattr("google_auth_oauthlib.flow.InstalledAppFlow", _FlowFake)
        config_mod.login_navegador([config_mod.READONLY_SCOPE])
        esperados = {
            config_mod.READONLY_SCOPE,
            *config_mod.SCOPES_RECONSTRUCAO,
            config_mod.CLOUD_PLATFORM_SCOPE,
        }
        assert set(_FlowFake.ultima.scopes) == esperados
        assert _FlowFake.ultima.client_config["installed"]["client_id"] == "cid"

    def test_sucesso_devolve_json_sem_token_de_curta_duracao(self, monkeypatch):
        _com_cliente(monkeypatch)
        monkeypatch.setattr("google_auth_oauthlib.flow.InstalledAppFlow", _FlowFake)
        dados = config_mod.login_navegador([config_mod.READONLY_SCOPE])
        assert dados["refresh_token"] == "refresh-longo"
        assert "token" not in dados
        assert _FlowFake.ultima.kwargs["port"] == 0
        assert "{url}" in _FlowFake.ultima.kwargs["authorization_prompt_message"]

    def test_falha_do_fluxo_vira_configerror_com_mensagem_pt(self, monkeypatch):
        _com_cliente(monkeypatch)

        class _FlowQuebrado(_FlowFake):
            def run_local_server(self, **kwargs):
                raise OSError("conexao reset")

        monkeypatch.setattr("google_auth_oauthlib.flow.InstalledAppFlow", _FlowQuebrado)
        with pytest.raises(ConfigError, match="login no navegador falhou"):
            config_mod.login_navegador()
