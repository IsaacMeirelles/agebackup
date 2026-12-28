# Login no navegador (setup sem gcloud) — Plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A opção 1 do `agebackup-setup` abre o navegador e faz login OAuth da conta Google sem depender da gcloud CLI, guardando a credencial cifrada no `agebackup.json`.

**Architecture:** Novo fluxo OAuth installed-app em `config.py` (`login_navegador`) usando `google_auth_oauthlib` (já dependência, já bundled no exe, só stdlib `wsgiref`). O assistente passa a usá-lo no lugar de `gcloud auth application-default login`; o JSON `authorized_user` vai cifrado para `account.adc_json_criptografado` (leitura já existente em `build_credentials`).

**Tech Stack:** Python 3.14, `google-auth-oauthlib` 1.5.0 (`InstalledAppFlow.from_client_config` + `run_local_server(port=0)`), `crypto_ftp.criptografar/descriptografar`, pytest.

**Spec:** `docs/superpowers/specs/2026-12-28-login-navegador-design.md`

## Global Constraints

- Nenhuma dependência nova; nenhum arquivo de dados novo; specs do PyInstaller intocados (`hiddenimports` já lista `google_auth_oauthlib.flow`).
- GUI intocada (não objetivo).
- Mensagens de interface em PT-BR (com acentos); commits em PT imperativo, sem acentos, single-line, direto na `main`, push no fim de cada task.
- Suíte verde no Linux e no Windows (CI matrix); `ruff` e `black` limpos.
- `OAUTH_CLIENT_ID`/`OAUTH_CLIENT_SECRET` ficam vazios até o operador fornecer; o comportamento sem eles é mensagem clara (apontando para a opção 2), nunca traceback.
- Tag/release (`v0.3.2`) somente com permissão explícita do operador.

## Review Focus

1. **Login abandonado/fluxo quebrado** (usuário fecha o navegador, porta bloqueada): precisa virar `ConfigError` com mensagem PT e voltar ao menu de método — Task 1 (`test_falha_do_fluxo_vira_configerror`) + Task 2 (`test_falha_no_login_volta_ao_menu`).
2. **Reuso de ADC existente não pode apagar a credencial cifrada** (respondeu "não" ao "fazer login novamente?"): o wizard deve preservar `adc_json_criptografado` quando não houve login novo — Task 2 (`test_adc_existente_reaproveitada_preserva_credencial_cifrada`).
3. **Cliente OAuth ausente deve ser pedido e gravado, não recusado**: sem constantes e sem cliente salvo, o assistente pergunta com instruções de criação e persiste `oauth_client_id/secret` no `agebackup.json` junto com o login bem-sucedido — Task 2 (`test_cliente_oauth_solicitado_e_gravado_no_config`); `login_navegador` chamada diretamente sem nenhum cliente continua levantando `ConfigError` — Task 1 (`test_cliente_oauth_ausente_vira_configerror`).
4. **Cliente salvo não pode pedir de novo**: execuções seguintes com `oauth_client_id/secret` gravados logam sem perguntar — Task 2 (`test_cliente_salvo_nao_pergunta_novamente`).
5. **Cliente digitado errado**: falha de login com cliente do usuário oferece "digitar outro cliente" e retenta — Task 2 (`test_cliente_errado_permite_tentar_outra_vez`).
6. **JSON gravado sem token de curta duração**: `login_navegador` remove a chave `token` antes de devolver — Task 1 (`test_sucesso_devolve_json_sem_token_de_curta_duracao`).
7. **Escopos completos no consentimento**: readonly + 3 de reconstrução + cloud-platform — Task 1 (`test_pedidos_todos_os_escopos`).

---

### Task 1: `login_navegador` em `config.py`

**Files:**
- Modify: `src/agebackup/config.py` (constantes perto de `AUTH_ADC`; função depois de `login()`, ~linha 675)
- Test: `tests/test_login_navegador.py` (novo)

**Interfaces:**
- Produces: `OAUTH_CLIENT_ID: str`, `OAUTH_CLIENT_SECRET: str` (constantes, vazias), e `login_navegador(scopes: list[str] | None = None, client_id: str | None = None, client_secret: str | None = None) -> dict` — devolve o JSON `authorized_user` como dict (com `refresh_token`, `client_id`, `client_secret`, `token_uri`, `scopes`; sem `token`); `client_id`/`client_secret` explícitos têm prioridade sobre as constantes; nada disponível → `ConfigError` com mensagem PT; qualquer falha do fluxo → `ConfigError`.

- [ ] **Step 1: escrever os testes que falham**

`tests/test_login_navegador.py` — quatro testes:

```python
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
        monkeypatch.setattr(
            "google_auth_oauthlib.flow.InstalledAppFlow", _FlowFake
        )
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
        monkeypatch.setattr(
            "google_auth_oauthlib.flow.InstalledAppFlow", _FlowFake
        )
        dados = config_mod.login_navegador(
            [config_mod.READONLY_SCOPE],
            client_id="cid-usuario",
            client_secret="csec-usuario",
        )
        assert dados["refresh_token"] == "refresh-longo"

    def test_pedidos_todos_os_escopos(self, monkeypatch):
        _com_cliente(monkeypatch)
        monkeypatch.setattr(
            "google_auth_oauthlib.flow.InstalledAppFlow", _FlowFake
        )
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
        monkeypatch.setattr(
            "google_auth_oauthlib.flow.InstalledAppFlow", _FlowFake
        )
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

        monkeypatch.setattr(
            "google_auth_oauthlib.flow.InstalledAppFlow", _FlowQuebrado
        )
        with pytest.raises(ConfigError, match="login no navegador falhou"):
            config_mod.login_navegador()
```

- [ ] **Step 2: rodar e conferir que falham**

Run: `uv run python -m pytest -q tests/test_login_navegador.py`
Expected: 6 FAIL (`AttributeError: ... has no attribute 'OAUTH_CLIENT_ID'`)

- [ ] **Step 3: implementar em `src/agebackup/config.py`**

Constantes junto de `AUTH_ADC`:

```python
# Cliente OAuth "Desktop app" do projeto (console do GCP). O secret de um app
# instalado é público por definição (documentação do Google). Enquanto vazio,
# o assistente pergunta ao usuário e grava em account.oauth_client_id/secret.
OAUTH_CLIENT_ID = ""
OAUTH_CLIENT_SECRET = ""
```

Função `login_navegador` depois de `login()`:

- Assinatura: `def login_navegador(scopes: list[str] | None = None, client_id: str | None = None, client_secret: str | None = None) -> dict:`
- Resolução do cliente: `cid = client_id or OAUTH_CLIENT_ID`; `csec = client_secret or OAUTH_CLIENT_SECRET`; sem os dois → `raise ConfigError("Login no navegador indisponível: cliente OAuth não configurado.")`
- `scope_list` igual a `login()`: `list(scopes or [READONLY_SCOPE])` + `CLOUD_PLATFORM_SCOPE` se ausente.
- Import local `from google_auth_oauthlib.flow import InstalledAppFlow` (padrão do arquivo).
- Client config: `{"installed": {"client_id": cid, "client_secret": csec, "auth_uri": "https://accounts.google.com/o/oauth2/auth", "token_uri": "https://oauth2.googleapis.com/token", "redirect_uris": ["http://localhost"]}}`.
- `run_local_server(port=0, timeout_seconds=600, authorization_prompt_message="Abra este endereco no navegador para autorizar o AgeBackup:\n  {url}", success_message="Autorizado. Pode fechar esta aba.")`
- Qualquer exceção do fluxo: `raise ConfigError(f"O login no navegador falhou: {describe_error(error)}") from error`.
- Sucesso: `dados = json.loads(credenciais.to_json())`; `dados.pop("token", None)`; `return dados`.

- [ ] **Step 4: rodar o arquivo e a suíte**

Run: `uv run python -m pytest -q tests/test_login_navegador.py && uv run python -m pytest -q`
Expected: 6 passed; suíte completa verde (nenhum teste existente usa `login_navegador` ainda).

- [ ] **Step 5: commit**

```bash
git add src/agebackup/config.py tests/test_login_navegador.py
git commit -m "feat: adiciona login OAuth no navegador no config"
git push origin main
```

---

### Task 2: assistente usa o login no navegador (pede e grava o cliente OAuth)

**Files:**
- Modify: `src/agebackup/setup.py` (`AuthForm`, `configurar_conta`, `_configurar_adc`, `_autenticar`, `_resumo_conta`, `wizard`)
- Modify: `src/agebackup/config.py` (`AccountConfig`: campos `oauth_client_id`/`oauth_client_secret`)
- Test: `tests/test_setup.py` (novos testes + ajuste dos mocks existentes)

**Interfaces:**
- Consumes: `config_mod.login_navegador(scopes, client_id, client_secret) -> dict` (Task 1), `config_mod.OAUTH_CLIENT_ID/OAUTH_CLIENT_SECRET`, `config_mod.adc_present()`, `config_mod.adc_info()`, `config_mod.in_wsl()`, `crypto_ftp.criptografar(texto) -> str`.
- Produces: `AccountConfig.oauth_client_id: str = ""` e `oauth_client_secret: str = ""` (texto plano; secret de app instalado é público); `AuthForm.adc_json: str` e `AuthForm.oauth_client_id/secret: str` (vazios quando builtin/reuso); `_configurar_adc(form) -> AuthForm | None` (None = falhou, menu é re-exibido).

- [ ] **Step 1: escrever os testes que falham**

Em `tests/test_setup.py`:

1. `_configurar_conta` (helper existente): trocar o mock `mock.patch.object(config_mod, "login", lambda *a, **k: True)` por `mock.patch.object(config_mod, "login_navegador", lambda *a, **k: {"refresh_token": "r", "client_id": "cid", "client_secret": "csec", "token_uri": "u", "scopes": []})`, e `adc_present` continua `lambda: True`. O mesmo no helper `_rodar` de `TestWizardDesligaPerguntaDeReuso`. Nos helpers e nos testes de wizard que fazem login, patchear também `config_mod.OAUTH_CLIENT_ID`/`OAUTH_CLIENT_SECRET` para `"cid-builtin"`/`"csec-builtin"` (helper `_cliente_builtin(monkeypatch)`) — sem isso, com as constantes vazias o assistente pediria o cliente ao usuário e as sequências de entrada mudariam. Nos testes que exercitam cifragem, patchear `crypto_ftp._caminho_chave` para `tmp_path / "chave.key"` (padrão de `tests/test_crypto_ftp.py`; o fixture `home_isolado` não cobre o `config_paths`).

2. Testes novos (classe `TestLoginNavegador`):

- `test_login_no_navegador_preenche_adc_json` (com `_cliente_builtin`): `configurar_conta(None)` com entradas `["1"]`, mocks `login_navegador` devolvendo o dict acima e `adc_present` False → `form.auth_method == AUTH_ADC` e `form.adc_json` contém `"refresh_token"`; a saída contém "Login no navegador (conta Google)".
- `test_falha_no_login_volta_ao_menu` (com `_cliente_builtin`): `login_navegador` levanta `ConfigError("Falha na conexão")`; `adc_present` False; chave SA válida em `tmp_path` (`{"type": "service_account", "client_email": "x@y.iam"}`); entradas `["1", "2", str(chave)]` (cliente builtin não oferece "digitar outro") → termina com `auth_method == AUTH_SERVICE_ACCOUNT`; a saída contém "ERRO", "1) Login no navegador" (menu re-exibido) e "Escolha outro metodo".
- `test_adc_existente_reaproveitada_preserva_credencial_cifrada` (wizard): salva via `config_mod.save` uma `Config` com `account.adc_json_criptografado="XPTO"`, `auth_method` adc, `ask_reuse=True`, `email="u@e.com"` e `backup.destination=str(tmp_path)`; mocks `verify_connection` → `(True, "Conectado como u@e.com", "u@e.com")`, `adc_present` → True, `adc_info` → `{"email": "u@e.com"}`, `status` → fake como `_status_fake()` (com `config_exists=True`); `login_navegador` mockado com contagem de chamadas; entradas `["s", "1", "n", "", "", "n", "", "n", "", "", "", "", "s"]` (usar existente → método 1 → "não" ao re-login → 3 respostas do backup → pasta logs → não alterar retenção → 4 respostas da compactação → manter pergunta de reuso) → `login_navegador` **não** foi chamado e `config_mod.load().account.adc_json_criptografado == "XPTO"`.
- `test_relogin_substitui_credencial_cifrada` (wizard, com `_cliente_builtin` + patch de `crypto_ftp._caminho_chave`): mesmo setup, mas entradas `["s", "1", "s", "", "", "n", "", "n", "", "", "", "", "s"]` ("sim" ao re-login) com `login_navegador` devolvendo `{"refresh_token": "r", "client_id": "cid", "client_secret": "csec", "token_uri": "u", "scopes": []}` → salvo `adc_json_criptografado != "XPTO"` e `json.loads(crypto_ftp.descriptografar(salvo.account.adc_json_criptografado))["refresh_token"] == "r"`.
- `test_menu_mostra_login_no_navegador` (com `_cliente_builtin`): saída de `configurar_conta(None)` com entradas `["1"]` não contém "nao esta instalada" (não menciona gcloud como requisito).
- `test_cliente_oauth_solicitado_e_gravado_no_config` (wizard): sem `_cliente_builtin` (constantes vazias), sem cliente salvo; `login_navegador` mockado capturando `client_id`/`client_secret` recebidos; entradas `["1", "cid-usuario", "csec-usuario", "", "", "n", "", "n", "", "", "", "", "s"]` (método 1 → prompt do Client ID → prompt do Client secret → login → 3 respostas do backup → logs → compactação → reuso) → `login_navegador` foi chamado com `client_id="cid-usuario"` e `client_secret="csec-usuario"`; a saída contém as instruções de criação ("console.cloud.google.com" e "App para computador"); `config_mod.load().account.oauth_client_id == "cid-usuario"` e `oauth_client_secret == "csec-usuario"`.
- `test_cliente_salvo_nao_pergunta_novamente` (com `configurar_conta`): constantes vazias; config salva com `oauth_client_id="cid-salvo"`, `oauth_client_secret="csec-salvo"`; `adc_present` False; `login_navegador` mockado capturando args; entradas `["1"]` → saída **não** contém "Client ID:" e `login_navegador` chamado com `client_id="cid-salvo"`.
- `test_cliente_errado_permite_tentar_outra_vez`: constantes vazias, sem cliente salvo; `login_navegador` com `side_effect=[ConfigError("invalid_client"), {"refresh_token": "r", "client_id": "cid", "client_secret": "csec", "token_uri": "u", "scopes": []}]`; `adc_present` False; entradas `["1", "cid", "csec", "s", "cid2", "csec2"]` (método 1 → cliente → falha → "s" ao digitar outro → novo cliente → sucesso) → `form.adc_json` contém `"refresh_token"` e a saída contém "Digitar outro cliente".

- [ ] **Step 2: rodar e conferir que falham**

Run: `uv run python -m pytest -q tests/test_setup.py`
Expected: novos FAIL (`AuthForm has no attribute 'adc_json'` / saída sem "Login no navegador"); existentes que mockavam `login` podem falhar — é esperado, o próximo step conserta.

- [ ] **Step 3: implementar**

Em `src/agebackup/config.py`:
- `AccountConfig`: campos `oauth_client_id: str = ""` e `oauth_client_secret: str = ""` (docstring: cliente OAuth "Desktop app" fornecido pelo usuário no assistente; secret de app instalado é público por definição — documentação do Google).

Em `src/agebackup/setup.py`:
- Import: acrescentar `from agebackup import crypto_ftp` aos imports do módulo.
- `AuthForm`: novos campos `adc_json: str = ""`, `oauth_client_id: str = ""`, `oauth_client_secret: str = ""` (docstring: JSON `authorized_user` do login no navegador e o cliente OAuth usado quando não é o embutido; vazios quando reaproveita credencial existente).
- `_resumo_conta`: `metodo = "ADC (conta Google)"`.
- Nova `_obter_cliente_oauth(form, anterior) -> tuple[str, str, str]`: devolve `(client_id, client_secret, origem)` com `origem` em `{"builtin", "config", "usuario"}` — precedência: `config_mod.OAUTH_CLIENT_ID` e `OAUTH_CLIENT_SECRET` não vazios → builtin; senão `anterior.account.oauth_client_id/secret` (ou os já digitados em `form.oauth_client_*`) não vazios → config; senão imprime as instruções de criação ("Crie um cliente OAuth em console.cloud.google.com → APIs e Serviços → Credenciais → ID do cliente OAuth → tipo 'App para computador'" e o aviso "não verificado") e pede `_perguntar("  Client ID")` + `_perguntar("  Client secret")` → origem `"usuario"`.
- `_autenticar(form, anterior) -> str | None`: reimplementar — mantém os prints de escopos e o aviso "não verificado"; texto WSL vira "WSL detectado: se o navegador nao abrir sozinho, copie o endereco exibido abaixo para o navegador do Windows."; laço: obtém o cliente via `_obter_cliente_oauth` e chama `config_mod.login_navegador([READONLY_SCOPE, *config_mod.SCOPES_RECONSTRUCAO], cid, csec)`; em `ConfigError`: imprime `\n  ERRO: {error}` + dica "o metodo 2 (Service Account) nao depende de navegador."; se `origem != "builtin"` e `_perguntar_bool("  Digitar outro cliente OAuth e tentar de novo?", False)` → repete pedindo o cliente de novo; senão devolve `None`. Sucesso: guarda o cliente usado no `form` quando `origem != "builtin"` e devolve `json.dumps(dados)`. Sem `SystemExit`.
- `_configurar_adc(form, anterior) -> AuthForm | None`: sem menção a gcloud; se `adc_present()`, mostra a conta e pergunta "Fazer login novamente?" (padrão False) — recusa devolve o form reusing (email de `adc_info()`, `adc_json` fica vazio); aceite (ou sem credencial) chama `_autenticar(form, anterior)`; `None` → devolve `None`; senão `form.adc_json = texto` e devolve o form.
- `configurar_conta`: mover o bloco "Metodo de autenticao:" para dentro do laço `while True:` (imprime a cada iteração); textos: `"1) Login no navegador (conta Google)"`, `"2) Service Account    - chave em JSON, sem navegador"`; escolha 1: `resultado = _configurar_adc(form, anterior)`; se `resultado is None`, imprime `\n  Escolha outro metodo ou tente de novo.` e `continue`; escolha 2: `return _configurar_service_account(form)`; escolha 3 (só se válida): manter como hoje; texto final do laço: `"    Responda com 1, 2 ou 3."`.
- `wizard()`: no ramo ADC (não service account), trocar `config.account.adc_json_criptografado = ""` por: se `auth.adc_json` não vazio → `config.account.adc_json_criptografado = crypto_ftp.criptografar(auth.adc_json)`; senão preserva (comentário: reuso não pode apagar credencial válida). Logo em seguida: se `auth.oauth_client_id` não vazio → `config.account.oauth_client_id = auth.oauth_client_id` e `config.account.oauth_client_secret = auth.oauth_client_secret` (armazenar o cliente digitado; builtin e reuso não alteram o gravado).

- [ ] **Step 4: rodar a suíte completa + lint**

Run: `uv run python -m pytest -q && uv run ruff check src tests && uv run black --check src tests`
Expected: tudo verde (inclui os testes de wizard existentes com mocks atualizados).

- [ ] **Step 5: commit**

```bash
git add src/agebackup/config.py src/agebackup/setup.py tests/test_setup.py
git commit -m "feat: assistente entra com conta Google pelo navegador"
git push origin main
```

---

### Task 3: documentação

**Files:**
- Modify: `README.md` (parágrafo da limitação Windows, ~linhas 85-93; seção de uso)
- Modify: `USERGUIDE.md` (Passo 1, ~linhas 146-176)

**Interfaces:**
- Nenhuma de código; descreve o comportamento das Tasks 1-2.

- [ ] **Step 1: README**

Trocar o parágrafo "O `agebackup-setup` no Windows não encontra o ADC do gcloud nativo (...) use **service account** (chave JSON) ou **ADC já cifrado** no `agebackup.json` — os dois já funcionam." por: a opção 1 abre o navegador em qualquer sistema (Windows, Linux, WSL) e guarda a credencial cifrada no `agebackup.json`; sem gcloud. Na primeira execução, se o binário não trouxer um cliente OAuth embutido, o assistente pede o `client_id`/`client_secret` (tipo "App para computador", criado no console do GCP) e grava no `agebackup.json` para não perguntar de novo. Manter a recomendação de service account para servidores sem navegador. Ajustar a frase do WSL se houver menção a `--no-launch-browser`.

- [ ] **Step 2: USERGUIDE**

Na tabela do Passo 1, a linha "**ADC via gcloud**" vira "**Login no navegador**" ("abre o navegador para autorizar; no WSL copie a URL exibida"). Manter a seção do gcloud manual como alternativa; ajustar a nota WSL (o assistente imprime a URL; copie para o navegador do Windows).

- [ ] **Step 3: verificação**

Run: `grep -niE "via gcloud|nao encontra o adc|no-launch-browser" README.md USERGUIDE.md`
Expected: apenas menções remanescentes intencionais (alternativa manual do gcloud no USERGUIDE).

- [ ] **Step 4: commit**

```bash
git add README.md USERGUIDE.md
git commit -m "docs: login no navegador dispensa gcloud no setup"
git push origin main
```

---

## Notas de execução

- Ordem obrigatória: Task 1 → Task 2 → Task 3 (2 consome 1; 3 descreve 1+2).
- Ao final das 3 tasks: reportar ao operador para decidir tag `v0.3.2` (fluxo igual ao v0.3.1).
- Enviar `client_id`/`client_secret` para as constantes embutidas virou **opcional**: sem elas, o assistente pergunta ao usuário na primeira execução e grava (requisito do operador, 2026-12-28).
- CI no push valida Linux+Windows automaticamente (matrix já existe).
