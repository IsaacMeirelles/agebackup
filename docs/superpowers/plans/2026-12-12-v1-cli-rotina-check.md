# v1.0: CLIs estritas, rotina empacotada e check de snapshot — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fechar o "v1.0 utilizável" com CLIs que rejeitam flags inválidas, `--version` nos cinco comandos, CI, o binário `agebackup-rotina` e `agebackup-rotina --check`.

**Architecture:** Um módulo `argumentos.py` centraliza o parser estrito e a versão; cada CLI mantém sua ajuda curada em português e valida com `argparse`. O relatório do `--check` do backup é extraído para `verificacao.exibir()`, que a rotina reutiliza sobre a raiz de um snapshot. O empacotamento copia o padrão do `agebackup-backup`.

**Tech Stack:** Python 3.14, uv, pytest, ruff, black, PyInstaller, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-12-v1-cli-rotina-check-design.md`

## Global Constraints

- Python 3.14; toda execução via `uv run`; nada é instalado na máquina.
- Interface e mensagens em português; commits em português, sem acentos, linha única, imperativo.
- Nenhuma flag existente pode ser removida ou renomeada — em especial `--sem-logs`, `-v/--verbose`, `--dry-run`, `--conferir`, `--arquivo`, `--credenciais`, `--destino`, `--manter`, `--prefixo`.
- Os quatro CLIs antigos preservam o texto de `_ajuda()` (os testes fixam `Uso: agebackup-...`); a rotina mantém o help automático do argparse.
- `--version` imprime `prog 0.1.0` e sai com 0; flag desconhecida, valor faltante ou ações exclusivas saem com 2.
- `main()` continua aceitando ser chamada nos testes; onde ainda não houver, ganha `argv: list[str] | None = None`.
- `--check` da rotina é somente leitura e não usa rede.
- Não alterar o formato do manifesto, do estado da rotina ou dos snapshots; não fazer bump de versão, tag ou push de `main`.
- Ao final: `uv run ruff check src tests`, `uv run black --check src tests` e `uv run python -m pytest -q` limpos.

## Review Focus

- `--run` com caminho (`../../x`, `/etc`, `a/b`) não pode fazer o `--check` sair do destino: erro de uso 2.
- Flag desconhecida ou digitada errada em comando com efeito (`--dryrun`) não pode executar nada: sai 2 antes de carregar config ou tocar no Drive.
- Snapshot sem `.agebackup-manifest.json` (ou destino vazio) não pode gerar traceback: mensagem clara e código 1.
- `--sem-logs` continua aceito pelo `agebackup-enviar`; o teste estrutural compara flags da ajuda com o parser.
- `--status --destino NOME` mostra destino inativo e falha (1) para nome desconhecido, sem quebrar o `--status` sem filtro.

---

### Task 1: Versão e parser compartilhado

**Files:**
- Create: `src/agebackup/argumentos.py`
- Modify: `src/agebackup/__init__.py` (topo, antes dos imports de submódulos)
- Test: `tests/test_argumentos.py`, `tests/test_version.py`

**Interfaces:**
- Consumes: nada.
- Produces:
  - `agebackup.__version__: str` (`"0.1.0"`), definido **antes** dos imports de `compactacao`/etc.
  - `argumentos.Parser(argparse.ArgumentParser)` com `error()` em português.
  - `argumentos.criar(prog: str, *, auto_help: bool = False) -> Parser`.
  - `argumentos.adicionar_versao(parser: Parser) -> None`.
  - `argumentos.inteiro(texto: str) -> int`.

- [ ] **Step 1: Escrever os testes que falham**

`tests/test_version.py`:

```python
"""A versao exposta pelo pacote bate com o pyproject.toml."""

import tomllib
from pathlib import Path

from agebackup import __version__


def test_versao_bate_com_pyproject():
    raiz = Path(__file__).resolve().parents[1]
    dados = tomllib.loads((raiz / "pyproject.toml").read_text(encoding="utf-8"))
    assert __version__ == dados["project"]["version"]
```

`tests/test_argumentos.py`:

```python
"""Testes do parser compartilhado dos comandos."""

import argparse

import pytest

from agebackup import argumentos


def test_flag_desconhecida_sai_dois_com_mensagem_em_portugues(capsys):
    parser = argumentos.criar("teste")

    with pytest.raises(SystemExit) as erro:
        parser.parse_args(["--nada"])

    assert erro.value.code == 2
    saida = capsys.readouterr().err
    assert "erro de uso" in saida
    assert "--nada" in saida


def test_abreviacao_desligada():
    parser = argumentos.criar("teste")
    parser.add_argument("--status", action="store_true")

    with pytest.raises(SystemExit) as erro:
        parser.parse_args(["--stat"])

    assert erro.value.code == 2


def test_version_imprime_prog_e_versao(capsys):
    parser = argumentos.criar("teste")
    argumentos.adicionar_versao(parser)

    with pytest.raises(SystemExit) as erro:
        parser.parse_args(["--version"])

    assert erro.value.code == 0
    assert capsys.readouterr().out.strip() == "teste 0.1.0"


def test_inteiro_aceita_numero():
    assert argumentos.inteiro("7") == 7


def test_inteiro_invalido_vira_erro_de_tipo():
    with pytest.raises(argparse.ArgumentTypeError):
        argumentos.inteiro("muitos")
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `uv run python -m pytest tests/test_argumentos.py tests/test_version.py -q`
Expected: FAIL com `ImportError`/`AttributeError` (`argumentos` e `__version__` ainda não existem).

- [ ] **Step 3: Implementar**

Em `src/agebackup/__init__.py`, a primeira linha depois do docstring deve ser:

```python
__version__ = "0.1.0"
```

Criar `src/agebackup/argumentos.py`:

```python
"""Parser compartilhado dos comandos de linha do AgeBackup.

Mantém a ajuda curada em português (quando ``auto_help=False``) e transforma
erro de uso do argparse em mensagem curta com código 2.
"""

from __future__ import annotations

import argparse
import sys
from typing import NoReturn

from agebackup import __version__


class Parser(argparse.ArgumentParser):
    """ArgumentParser com erro de uso curto e em português."""

    def error(self, message: str) -> NoReturn:
        if message.startswith("unrecognized arguments:"):
            message = "argumento desconhecido:" + message[len("unrecognized arguments:") :]
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: erro de uso: {message}\n")


def criar(prog: str, *, auto_help: bool = False) -> Parser:
    """Cria o parser estrito; ``auto_help=True`` só para a rotina."""
    return Parser(prog=prog, add_help=auto_help, allow_abbrev=False)


def adicionar_versao(parser: Parser) -> None:
    """Adiciona ``--version`` lendo a constante do pacote."""
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
        help="mostra a versao e sai",
    )


def inteiro(texto: str) -> int:
    """Tipo de ``--manter``; erro vira erro de uso do argparse."""
    try:
        return int(texto)
    except ValueError as erro:
        raise argparse.ArgumentTypeError(
            f"espera um numero inteiro: {texto!r}"
        ) from erro
```

- [ ] **Step 4: Rodar e ver passar**

Run: `uv run python -m pytest tests/test_argumentos.py tests/test_version.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/agebackup/__init__.py src/agebackup/argumentos.py tests/test_argumentos.py tests/test_version.py
git commit -m "Adiciona versao e parser compartilhado dos comandos"
```

---

### Task 2: CLI do backup estrito

**Files:**
- Modify: `src/agebackup/cli.py` (imports, `_ajuda`, `main`)
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: `argumentos.criar`, `argumentos.adicionar_versao` (Task 1).
- Produces: `cli._parser() -> argumentos.Parser`; `cli.main(argv: list[str] | None = None) -> int`.

- [ ] **Step 1: Escrever os testes que falham**

Adicionar `import pytest` e `from agebackup import __version__` em `tests/test_cli.py`, e uma classe:

```python
class TestParserEstrito:
    def test_flag_desconhecida_nao_executa_backup(self, monkeypatch):
        chamou = {"sim": False}
        monkeypatch.setattr(
            cli,
            "executar_backup",
            lambda *a, **k: chamou.__setitem__("sim", True),
        )

        with pytest.raises(SystemExit) as erro:
            cli.main(["--dryrun"])

        assert erro.value.code == 2
        assert chamou["sim"] is False

    def test_acao_exclusiva_sai_dois(self):
        with pytest.raises(SystemExit) as erro:
            cli.main(["--check", "--falhas"])

        assert erro.value.code == 2

    def test_version(self, capsys):
        with pytest.raises(SystemExit) as erro:
            cli.main(["--version"])

        assert erro.value.code == 0
        assert capsys.readouterr().out.strip() == f"agebackup-backup {__version__}"
```

Em `TestAjuda`, acrescentar:

```python
    def test_ajuda_mostra_version(self, capsys):
        assert cli.main(["--help"]) == 0
        assert "--version" in capsys.readouterr().out
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `uv run python -m pytest tests/test_cli.py -q`
Expected: FAIL — `cli.main` não aceita `argv`, flag desconhecida é ignorada.

- [ ] **Step 3: Implementar**

Em `cli.py`:
- importar `argumentos` e trocar `verificar` por `verificar, exibir` **somente na Task 8** (aqui manter `verificar`).
- adicionar a linha `"    --version      Mostra a versao e sai\n"` antes de `-h, --help` em `_ajuda()`.
- criar:

```python
def _parser() -> argumentos.Parser:
    """Flags do comando; a ajuda continua sendo a curada de `_ajuda`."""
    parser = argumentos.criar("agebackup-backup")
    grupo = parser.add_mutually_exclusive_group()
    grupo.add_argument("--check", action="store_true")
    grupo.add_argument("--falhas", action="store_true")
    grupo.add_argument("--listar-grandes", action="store_true")
    grupo.add_argument("--reconstruir-grandes", action="store_true")
    grupo.add_argument("--logs", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")
    argumentos.adicionar_versao(parser)
    return parser
```

- reescrever `main` para:

```python
def main(argv: list[str] | None = None) -> int:
    brutos = list(sys.argv[1:] if argv is None else argv)
    if "-h" in brutos or "--help" in brutos:
        return _ajuda()
    args = _parser().parse_args(brutos)

    if args.check:
        return _check()
    if args.falhas:
        ...
    if args.listar_grandes:
        ...
    if args.reconstruir_grandes:
        return _reconstruir_grandes()
    if args.logs:
        return mostrar_logs()
    ...
    dry_run = args.dry_run
    verbose = args.verbose
```

Manter a ordem e os corpos atuais dos despachos (`--falhas`, `--listar-grandes`, `--logs`, etc.), apenas trocando a condição para os atributos.

- [ ] **Step 4: Rodar e ver passar**

Run: `uv run python -m pytest tests/test_cli.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/agebackup/cli.py tests/test_cli.py
git commit -m "Torna o comando de backup estrito e adiciona version"
```

---

### Task 3: CLI do setup estrito

**Files:**
- Modify: `src/agebackup/setup.py`
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: `argumentos` (Task 1).
- Produces: `setup._parser() -> argumentos.Parser`; `setup.main(argv: list[str] | None = None) -> int`; `setup._main(argv: list[str] | None = None) -> int`.

- [ ] **Step 1: Escrever os testes que falham**

Acrescentar em `TestParserEstrito` de `tests/test_cli.py`:

```python
    def test_setup_flag_desconhecida_sai_dois(self):
        with pytest.raises(SystemExit) as erro:
            setup.main(["--teste"])

        assert erro.value.code == 2

    def test_setup_acoes_exclusivas_saem_dois(self):
        with pytest.raises(SystemExit) as erro:
            setup.main(["--status", "--logs"])

        assert erro.value.code == 2

    def test_setup_version(self, capsys):
        with pytest.raises(SystemExit) as erro:
            setup.main(["--version"])

        assert erro.value.code == 0
        assert capsys.readouterr().out.strip() == f"agebackup-setup {__version__}"
```

Em `TestAjuda`, acrescentar `assert "--version" in ...` ao teste do setup.

- [ ] **Step 2: Rodar e ver falhar**

Run: `uv run python -m pytest tests/test_cli.py -q`
Expected: FAIL — `setup.main` não aceita `argv`.

- [ ] **Step 3: Implementar**

Em `setup.py`:
- importar `argumentos`.
- adicionar a linha `"    --version      Mostra a versao e sai\n"` em `_ajuda()`.
- criar `_parser()` com um grupo exclusivo `--status`, `--test`, `--logs`, `--compactacao`, `--reset` (`action="store_true"`), mais `argumentos.adicionar_versao`.
- `main(argv=None)` continua tratando `ConfigError` e chama `_main(argv)`.
- `_main(argv=None)` faz o pré-check de `-h/--help`, `parse_args` e despacha por atributos, sem mudar os corpos.

- [ ] **Step 4: Rodar e ver passar**

Run: `uv run python -m pytest tests/test_cli.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/agebackup/setup.py tests/test_cli.py
git commit -m "Torna o setup estrito e adiciona version"
```

---

### Task 4: CLI da compactação estrita

**Files:**
- Modify: `src/agebackup/compactacao.py` (`_ajuda`, `main`, remover `_valor`)
- Test: `tests/test_compactacao.py`

**Interfaces:**
- Consumes: `argumentos` (Task 1).
- Produces: `compactacao._parser() -> argumentos.Parser`; `main(argv: list[str] | None = None)` inalterado em assinatura.

- [ ] **Step 1: Escrever/ajustar os testes**

Em `tests/test_compactacao.py`, no `TestMain`, substituir `test_manter_invalido_avisa` por:

```python
    def _sem_config(self, monkeypatch):
        def explode():
            raise AssertionError("config nao deveria ser lida")

        monkeypatch.setattr(compactacao, "carregar_configuracao", explode)

    def test_manter_invalido_e_erro_de_uso(self, monkeypatch, capsys):
        self._sem_config(monkeypatch)

        with pytest.raises(SystemExit) as erro:
            compactacao.main(["--manter", "muitos"])

        assert erro.value.code == 2
        assert "--manter" in capsys.readouterr().err

    def test_flag_desconhecida_nao_carrega_config(self, monkeypatch):
        self._sem_config(monkeypatch)

        with pytest.raises(SystemExit) as erro:
            compactacao.main(["--fullx"])

        assert erro.value.code == 2

    def test_listar_nao_combina_com_tipo(self, monkeypatch):
        self._sem_config(monkeypatch)

        with pytest.raises(SystemExit) as erro:
            compactacao.main(["--listar", "--full"])

        assert erro.value.code == 2

    def test_version(self, monkeypatch, capsys):
        self._sem_config(monkeypatch)

        with pytest.raises(SystemExit) as erro:
            compactacao.main(["--version"])

        assert erro.value.code == 0
        assert capsys.readouterr().out.strip() == "agebackup-compactar 0.1.0"
```

O guarda `_sem_config` impede que a fase vermelha carregue a configuração real da máquina.

Adicionar `assert "--version" in ...` ao `test_help_nao_executa`.

- [ ] **Step 2: Rodar e ver falhar**

Run: `uv run python -m pytest tests/test_compactacao.py -q`
Expected: FAIL — `--manter muitos` retorna 1; `--fullx` é ignorado.

- [ ] **Step 3: Implementar**

- Em `_ajuda()`, adicionar `"    --version      Mostra a versao e sai\n"`.
- Criar `_parser()` com um grupo exclusivo contendo `--listar`, `--full` e `--incremental`:

```python
def _parser() -> argumentos.Parser:
    parser = argumentos.criar("agebackup-compactar")
    grupo = parser.add_mutually_exclusive_group()
    grupo.add_argument("--listar", action="store_true")
    grupo.add_argument("--full", dest="tipo", action="store_const", const="full")
    grupo.add_argument(
        "--incremental", dest="tipo", action="store_const", const="incremental"
    )
    parser.add_argument("--destino")
    parser.add_argument("--manter", type=argumentos.inteiro)
    parser.add_argument("--prefixo")
    parser.add_argument("--dry-run", action="store_true")
    argumentos.adicionar_versao(parser)
    return parser
```

- No `main`, após o pré-check de help: `args = _parser().parse_args(...)`.
- Trocar `extra = _valor(args, "--destino")` por `args.destino`.
- Trocar `manter_texto` por `args.manter` (sem `try/int`, pois o argparse já validou; manter o `max/min`).
- Trocar `prefixo_texto` por `args.prefixo`.
- Trocar `"--full" in args` por `args.tipo == "full"` e `"--incremental" in args` por `args.tipo == "incremental"`.
- Trocar `dry_run = "--dry-run" in args` por `args.dry_run`.
- Remover `_valor` (ficou sem uso).

- [ ] **Step 4: Rodar e ver passar**

Run: `uv run python -m pytest tests/test_compactacao.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/agebackup/compactacao.py tests/test_compactacao.py
git commit -m "Torna a compactacao estrita e adiciona version"
```

---

### Task 5: CLI do envio estrito (com `--sem-logs`)

**Files:**
- Modify: `src/agebackup/ftp.py` (`main`, `_titulo_ajuda`, remover `_valor`)
- Test: `tests/test_ftp.py`

**Interfaces:**
- Consumes: `argumentos` (Task 1).
- Produces: `ftp._parser() -> argumentos.Parser`; `ftp.main(argv: list[str] | None = None)` mantido.

- [ ] **Step 1: Escrever os testes que falham**

Criar `class TestMain:` em `tests/test_ftp.py`:

```python
class TestMain:
    def _sem_config(self, monkeypatch):
        def explode(*a, **k):
            raise AssertionError("config nao deveria ser lida")

        monkeypatch.setattr("agebackup.backup.carregar_configuracao", explode)

    def test_help_nao_carrega_config(self, monkeypatch, capsys):
        self._sem_config(monkeypatch)

        assert ftp.main(["--help"]) == 0
        assert "Uso: agebackup-enviar" in capsys.readouterr().out

    def test_version(self, monkeypatch, capsys):
        self._sem_config(monkeypatch)

        with pytest.raises(SystemExit) as erro:
            ftp.main(["--version"])

        assert erro.value.code == 0
        assert capsys.readouterr().out.strip() == "agebackup-enviar 0.1.0"

    def test_flag_desconhecida_sai_dois_antes_da_config(self, monkeypatch):
        self._sem_config(monkeypatch)

        with pytest.raises(SystemExit) as erro:
            ftp.main(["--sem-log"])

        assert erro.value.code == 2

    def test_manter_invalido_e_erro_de_uso(self, monkeypatch, capsys):
        self._sem_config(monkeypatch)

        with pytest.raises(SystemExit) as erro:
            ftp.main(["--manter", "muitos"])

        assert erro.value.code == 2
        assert "--manter" in capsys.readouterr().err

    def test_sem_logs_esta_no_parser(self):
        opcoes = {
            opcao
            for acao in ftp._parser()._actions
            for opcao in acao.option_strings
        }

        assert "--sem-logs" in opcoes
```

O guarda `_sem_config` impede que a fase vermelha carregue a configuração real
e chegue a conectar no servidor.

(`import pytest` e `from agebackup import ftp` já devem existir; ajustar se preciso.)

- [ ] **Step 2: Rodar e ver falhar**

Run: `uv run python -m pytest tests/test_ftp.py -q`
Expected: FAIL — `ftp._parser` não existe e flags são lidas na mão.

- [ ] **Step 3: Implementar**

- Em `_titulo_ajuda()`, adicionar `"    --version             Mostra a versao e sai\n"`.
- Criar:

```python
def _parser() -> argumentos.Parser:
    parser = argumentos.criar("agebackup-enviar")
    parser.add_argument("--arquivo")
    parser.add_argument("--credenciais")
    parser.add_argument("--manter", type=argumentos.inteiro)
    parser.add_argument("--sem-verificacao", action="store_true")
    parser.add_argument("--verificar-sha256", action="store_true")
    parser.add_argument("--sem-logs", action="store_true")
    parser.add_argument("--conferir")
    parser.add_argument("--dry-run", action="store_true")
    argumentos.adicionar_versao(parser)
    return parser
```

- No `main`: pré-check de help, `args = _parser().parse_args(...)`, e substituir:
  - `extra_credenciais = args.credenciais`
  - `dry_run = args.dry_run`
  - `verificacao = not args.sem_verificacao`
  - `sha256_completo = args.verificar_sha256`
  - `manter` usa `args.manter` quando não for `None` (sem `try/int`; manter `max(0, ...)`).
  - `arquivo_texto = args.arquivo or args.conferir`
  - remover o bloco `if "--conferir" in args and arquivo_texto is None` (o argparse já exige valor).
  - trocar as três ocorrências de `"--sem-logs" not in args` por `not args.sem_logs`.
- Remover `_valor` (ficou sem uso).

- [ ] **Step 4: Rodar e ver passar**

Run: `uv run python -m pytest tests/test_ftp.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/agebackup/ftp.py tests/test_ftp.py
git commit -m "Torna o envio estrito e adiciona version"
```

---

### Task 6: Teste estrutural das flags da ajuda

**Files:**
- Modify: `tests/test_argumentos.py`

**Interfaces:**
- Consumes: `_ajuda()` de `cli`, `setup`, `compactacao`, `ftp`; `_parser()` dos cinco módulos.
- Produces: garantia de que nenhuma flag documentada fica fora do parser e vice-versa.

- [ ] **Step 1: Escrever o teste que falha**

Adicionar:

```python
import re

from agebackup import cli, compactacao, ftp, setup

CURADOS = [cli, setup, compactacao, ftp]


@pytest.mark.parametrize("modulo", CURADOS)
def test_flags_da_ajuda_e_do_parser_sao_as_mesmas(modulo, capsys):
    modulo._ajuda()
    texto = capsys.readouterr().out
    citadas = set(re.findall(r"--[a-z][a-z0-9-]*", texto)) - {"--help"}
    opcoes = {
        opcao
        for acao in modulo._parser()._actions
        for opcao in acao.option_strings
        if opcao.startswith("--")
    } - {"--help"}

    assert citadas <= opcoes, f"ajuda cita e parser nao aceita: {citadas - opcoes}"
    assert opcoes - {"--version"} <= citadas, (
        f"parser aceita e ajuda nao cita: {opcoes - citadas - {'--version'}}"
    )
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `uv run python -m pytest tests/test_argumentos.py -q`
Expected: FAIL — `ftp._parser` ainda não existe.

- [ ] **Step 3: Implementar**

Nada além do teste; as Tasks 2–5 já criaram `_parser()` e a linha `--version` nas ajudas. Se o teste apontar flag citada e ausente, corrija o parser antes de seguir.

- [ ] **Step 4: Rodar e ver passar**

Run: `uv run python -m pytest tests/test_argumentos.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add tests/test_argumentos.py
git commit -m "Testa que ajuda e parser listam as mesmas flags"
```

---

### Task 7: CI no GitHub Actions

**Files:**
- Create: `.github/workflows/ci.yml`

**Interfaces:**
- Consumes: suíte e ferramentas já presentes no grupo `dev`.
- Produces: job de CI em push/PR.

- [ ] **Step 1: Criar o workflow**

```yaml
name: CI

on:
  push:
  pull_request:
  workflow_dispatch:

permissions:
  contents: read

concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: true

jobs:
  testes:
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - name: Checkout
        uses: actions/checkout@v4

      - name: Instalar uv
        uses: astral-sh/setup-uv@v6
        with:
          version: "latest"

      - name: Instalar dependências
        run: uv sync --group dev

      - name: Ruff
        run: uv run ruff check src tests

      - name: Black
        run: uv run black --check src tests

      - name: Pytest
        run: uv run python -m pytest -q
```

- [ ] **Step 2: Verificar sintaxe/indentação**

Run: `git diff --check && sed -n '1,60p' .github/workflows/ci.yml`
Expected: sem erros de whitespace; YAML com a mesma indentação de `release.yml`.

- [ ] **Step 3: Commit**

```bash
git add .github/workflows/ci.yml
git commit -m "Adiciona CI com ruff black e pytest"
```

---

### Task 8: Relatório compartilhado da conferência

**Files:**
- Modify: `src/agebackup/verificacao.py` (novo `exibir`, constante de limite)
- Modify: `src/agebackup/cli.py` (`_check` usa `exibir`; remove `LIMITE_CHECK_MOSTRADOS`)
- Test: `tests/test_verificacao.py`

**Interfaces:**
- Consumes: `ResultadoCheck`, `verificar` (existentes).
- Produces: `verificacao.exibir(resultado: ResultadoCheck, destino: Path, *, rotulo: str = "Destino") -> int` — imprime o relatório e devolve 0 (ok) ou 1 (problemas).

- [ ] **Step 1: Escrever os testes que falham**

Em `tests/test_verificacao.py`, importar `exibir` e adicionar:

```python
def test_exibir_ok(tmp_path, capsys):
    _preparar(tmp_path, {"doc.txt": _registro()}, {"doc.txt": b"abcd"})

    codigo = exibir(verificar(tmp_path), tmp_path)

    assert codigo == 0
    saida = capsys.readouterr().out
    assert f"Destino    : {tmp_path}" in saida
    assert "Manifesto  : ok" in saida
    assert "OK: 1 arquivo(s) conferido(s)." in saida


def test_exibir_faltando_lista_e_retorna_um(tmp_path, capsys):
    _preparar(tmp_path, {"doc.txt": _registro()}, {})

    codigo = exibir(verificar(tmp_path), tmp_path)

    assert codigo == 1
    saida = capsys.readouterr().out
    assert "Faltando no disco (1):" in saida
    assert "doc.txt" in saida
    assert "ERRO" in saida


def test_exibir_temporario_e_aviso(tmp_path, capsys):
    _preparar(tmp_path, {"doc.txt": _registro()}, {"doc.txt": b"abcd"})
    (tmp_path / "parcial.tmp").write_bytes(b"x")

    codigo = exibir(verificar(tmp_path), tmp_path)

    assert codigo == 0
    saida = capsys.readouterr().out
    assert "Temporarios residuais (1):" in saida
    assert "ERRO" not in saida


def test_exibir_respeita_rotulo(tmp_path, capsys):
    _preparar(tmp_path, {"doc.txt": _registro()}, {"doc.txt": b"abcd"})

    exibir(verificar(tmp_path), tmp_path, rotulo="Snapshot")

    assert "Snapshot   :" in capsys.readouterr().out
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `uv run python -m pytest tests/test_verificacao.py -q`
Expected: FAIL — `exibir` não existe.

- [ ] **Step 3: Implementar**

Em `verificacao.py`, mover o limite de itens para uma constante `LIMITE_MOSTRADOS = 10` e adicionar `exibir` copiando **exatamente** o corpo atual de `cli._check` (do `_titulo`/`Destino` até o retorno), com estas adaptações:
- assinatura `exibir(resultado, destino, *, rotulo="Destino")`;
- linha do destino: `print(f"  {rotulo:<11}: {destino}")`;
- retorno `0`/`1` no fim.

Em `cli.py`:
- remover `LIMITE_CHECK_MOSTRADOS`;
- importar `exibir`;
- `_check()` fica:

```python
def _check() -> int:
    try:
        config = carregar_configuracao()
    except ConfigError as error:
        print(f"  {error}", file=sys.stderr)
        return 1

    destino = Path(config.backup.destination).expanduser()
    _titulo("Verificacao do backup")
    return exibir(verificar(destino), destino)
```

- [ ] **Step 4: Rodar e ver passar**

Run: `uv run python -m pytest tests/test_verificacao.py tests/test_cli.py -q`
Expected: PASS (os testes antigos de `_check` continuam passando).

- [ ] **Step 5: Commit**

```bash
git add src/agebackup/verificacao.py src/agebackup/cli.py tests/test_verificacao.py
git commit -m "Extrai o relatorio de verificacao para a verificacao offline"
```

---

### Task 9: `agebackup-rotina --check`

**Files:**
- Modify: `src/agebackup/rotina.py` (imports, `_destinos_ativos`, `_status`, `_check`, `main`)
- Test: `tests/test_rotina.py`

**Interfaces:**
- Consumes: `verificacao.verificar`, `verificacao.exibir` (Task 8); `argumentos` (Task 1).
- Produces:
  - `rotina._parser() -> argumentos.Parser`
  - `rotina._destinos_ativos(config, nome: str) -> tuple[list[DestinoRotinaConfig], str]`
  - `rotina._status(config, nome_destino: str = "") -> int`
  - `rotina.verificar_snapshot(run_dir: Path) -> ResultadoCheck`
  - `rotina._check(config, run_id: str, nome_destino: str) -> int`

- [ ] **Step 1: Escrever os testes que falham**

Em `tests/test_rotina.py`, importar:
- `from agebackup import manifest as manifest_mod`
- `from agebackup.verificacao import ResultadoCheck`

e adicionar um helper e a classe:

```python
def _fonte_com_manifesto(base: Path, arquivos: dict[str, bytes]) -> None:
    """Cria a fonte como o backup real: arquivos + manifesto coerente."""
    _criar(base, arquivos)
    registros = {
        nome: manifest_mod.Registro(
            drive_id=f"F{indice}",
            nome=Path(nome).name,
            tamanho=len(conteudo),
            modificado="2026-01-01T10:00:00Z",
            baixado_em="2026-01-01T10:00:00Z",
        )
        for indice, (nome, conteudo) in enumerate(arquivos.items())
    }
    manifest_mod.salvar(base, registros)


class TestCheck:
    def test_verificar_snapshot_delega(self, tmp_path, monkeypatch):
        chamado = {}
        monkeypatch.setattr(
            rotina,
            "verificar",
            lambda caminho: chamado.setdefault("caminho", caminho)
            or ResultadoCheck(),
        )

        resultado = rotina.verificar_snapshot(tmp_path)

        assert chamado["caminho"] == tmp_path
        assert isinstance(resultado, ResultadoCheck)

    def _snapshot(self, tmp_path):
        fonte, destino = tmp_path / "fonte", tmp_path / "destino"
        destino.mkdir()
        _fonte_com_manifesto(fonte, {"a.txt": b"abc"})
        config = _config(fonte, [("nas", destino)])
        return fonte, destino, config

    def test_snapshot_integro_retorna_zero(
        self, tmp_path, monkeypatch, capsys
    ):
        _, _, config = self._snapshot(tmp_path)
        monkeypatch.setattr(rotina, "carregar_configuracao", lambda: config)
        assert rotina.main(["--full"]) == 0

        assert rotina.main(["--check"]) == 0

        saida = capsys.readouterr().out
        assert "Rotina - check" in saida
        assert "OK: " in saida

    def test_arquivo_faltando_retorna_um(self, tmp_path, monkeypatch, capsys):
        _, destino, config = self._snapshot(tmp_path)
        monkeypatch.setattr(rotina, "carregar_configuracao", lambda: config)
        rotina.main(["--full"])
        (_ultimo(destino, "full") / "a.txt").unlink()

        assert rotina.main(["--check"]) == 1
        assert "Faltando no disco (1):" in capsys.readouterr().out

    def test_tamanho_divergente_retorna_um(self, tmp_path, monkeypatch):
        _, destino, config = self._snapshot(tmp_path)
        monkeypatch.setattr(rotina, "carregar_configuracao", lambda: config)
        rotina.main(["--full"])
        (_ultimo(destino, "full") / "a.txt").write_bytes(b"abcde")

        assert rotina.main(["--check"]) == 1

    def test_temporario_e_aviso(self, tmp_path, monkeypatch, capsys):
        _, destino, config = self._snapshot(tmp_path)
        monkeypatch.setattr(rotina, "carregar_configuracao", lambda: config)
        rotina.main(["--full"])
        (_ultimo(destino, "full") / "parcial.tmp").write_bytes(b"x")

        assert rotina.main(["--check"]) == 0
        saida = capsys.readouterr().out
        assert "Temporarios residuais (1):" in saida

    def test_run_escolhe_o_snapshot(self, tmp_path, monkeypatch, capsys):
        _, destino, config = self._snapshot(tmp_path)
        monkeypatch.setattr(rotina, "carregar_configuracao", lambda: config)
        rotina.main(["--full"])
        run_id = _ultimo(destino, "full").name

        assert rotina.main(["--check", "--destino", "nas", "--run", run_id]) == 0
        assert run_id in capsys.readouterr().out

    def test_run_inexistente_retorna_um(self, tmp_path, monkeypatch):
        _, _, config = self._snapshot(tmp_path)
        monkeypatch.setattr(rotina, "carregar_configuracao", lambda: config)
        rotina.main(["--full"])

        assert (
            rotina.main(
                ["--check", "--destino", "nas", "--run", "2026-01-01T000000-full"]
            )
            == 1
        )

    def test_run_sem_destino_e_erro_de_uso(self, tmp_path, monkeypatch):
        _, _, config = self._snapshot(tmp_path)
        monkeypatch.setattr(rotina, "carregar_configuracao", lambda: config)

        with pytest.raises(SystemExit) as erro:
            rotina.main(["--check", "--run", "2026-01-01T000000-full"])

        assert erro.value.code == 2

    def test_run_com_caminho_e_erro_de_uso(self, tmp_path, monkeypatch):
        _, _, config = self._snapshot(tmp_path)
        monkeypatch.setattr(rotina, "carregar_configuracao", lambda: config)

        with pytest.raises(SystemExit) as erro:
            rotina.main(["--check", "--destino", "nas", "--run", "../../x"])

        assert erro.value.code == 2

    def test_snapshot_sem_manifesto_retorna_um(
        self, tmp_path, monkeypatch, capsys
    ):
        _, destino, config = self._snapshot(tmp_path)
        monkeypatch.setattr(rotina, "carregar_configuracao", lambda: config)
        (destino / "2026-01-01T000000-full").mkdir()

        assert rotina.main(["--check"]) == 1
        saida = capsys.readouterr().out
        assert "ausente ou ilegivel" in saida
        assert "ERRO" in saida

    def test_destino_sem_snapshot_retorna_um(self, tmp_path, monkeypatch):
        _, _, config = self._snapshot(tmp_path)
        monkeypatch.setattr(rotina, "carregar_configuracao", lambda: config)

        assert rotina.main(["--check"]) == 1

    def test_sem_destinos_retorna_um(self, tmp_path, monkeypatch):
        config = _config(tmp_path / "fonte", [])
        monkeypatch.setattr(rotina, "carregar_configuracao", lambda: config)

        assert rotina.main(["--check"]) == 1

    def test_destino_inativo_e_ignorado(self, tmp_path, monkeypatch):
        _, destino, config = self._snapshot(tmp_path)
        monkeypatch.setattr(rotina, "carregar_configuracao", lambda: config)
        rotina.main(["--full"])
        config.rotina.destinos[0].ativo = False

        assert rotina.main(["--check", "--destino", "nas"]) == 1

    def test_status_filtra_destino(self, tmp_path, monkeypatch, capsys):
        fonte, destino = tmp_path / "fonte", tmp_path / "destino"
        outro = tmp_path / "outro"
        destino.mkdir()
        outro.mkdir()
        _fonte_com_manifesto(fonte, {"a.txt": b"abc"})
        config = _config(fonte, [("nas", destino), ("usb", outro)])
        monkeypatch.setattr(rotina, "carregar_configuracao", lambda: config)

        assert rotina.main(["--status", "--destino", "nas"]) == 0

        saida = capsys.readouterr().out
        assert "nas (ativo)" in saida
        assert "usb" not in saida

    def test_status_destino_inativo_aparece(self, tmp_path, monkeypatch, capsys):
        config = _config(tmp_path / "fonte", [("nas", tmp_path / "destino")])
        config.rotina.destinos[0].ativo = False
        monkeypatch.setattr(rotina, "carregar_configuracao", lambda: config)

        assert rotina.main(["--status", "--destino", "nas"]) == 0
        assert "nas (inativo)" in capsys.readouterr().out

    def test_status_destino_desconhecido_retorna_um(
        self, tmp_path, monkeypatch
    ):
        config = _config(tmp_path / "fonte", [("nas", tmp_path / "destino")])
        monkeypatch.setattr(rotina, "carregar_configuracao", lambda: config)

        assert rotina.main(["--status", "--destino", "x"]) == 1

    def test_check_com_tipo_e_erro_de_uso(self, tmp_path, monkeypatch):
        _, _, config = self._snapshot(tmp_path)
        monkeypatch.setattr(rotina, "carregar_configuracao", lambda: config)

        with pytest.raises(SystemExit) as erro:
            rotina.main(["--check", "--full"])

        assert erro.value.code == 2

    def test_version(self, tmp_path, monkeypatch, capsys):
        _, _, config = self._snapshot(tmp_path)
        monkeypatch.setattr(rotina, "carregar_configuracao", lambda: config)

        with pytest.raises(SystemExit) as erro:
            rotina.main(["--version"])

        assert erro.value.code == 0
        assert capsys.readouterr().out.strip() == "agebackup-rotina 0.1.0"
```

No `TestCli`, acrescentar:

```python
    def test_help_lista_check_e_version(self, capsys):
        with pytest.raises(SystemExit) as erro:
            rotina.main(["--help"])

        assert erro.value.code == 0
        texto = capsys.readouterr().out
        assert "--check" in texto
        assert "--version" in texto
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `uv run python -m pytest tests/test_rotina.py -q`
Expected: FAIL — `--check` e `--run` inexistentes, `--status --destino` ignora o filtro.

- [ ] **Step 3: Implementar**

Imports: `from agebackup import argumentos`, `from agebackup.verificacao import exibir, verificar`.

**Helper de seleção** (extraído do `executar_rotina`, mensagens idênticas):

```python
def _destinos_ativos(
    config: Config, nome_destino: str
) -> tuple[list[DestinoRotinaConfig], str]:
    """Destinos ativos (filtrados por nome); devolve erro quando não sobra nenhum."""
    destinos = [destino for destino in config.rotina.destinos if destino.ativo]
    duplicado = _validar_destinos(destinos)
    if duplicado:
        return [], duplicado
    if nome_destino:
        destinos = [destino for destino in destinos if destino.nome == nome_destino]
        if not destinos:
            return [], f"nenhum destino ativo com o nome {nome_destino!r}"
    elif not destinos:
        return [], (
            "nenhum destino de rotina configurado.\n"
            '  Adicione a chave "rotina" ao agebackup.json (veja o REQUISITOS.md).'
        )
    return destinos, ""
```

`executar_rotina` passa a usar:

```python
destinos, erro = _destinos_ativos(config, nome_destino)
if erro:
    print(f"  ERRO: {erro}", file=sys.stderr)
    return 1
```

**`_status`** ganha `nome_destino: str = ""`; quando não vazio, filtra `config.rotina.destinos` por nome **antes** do teste de vazio:
- nome desconhecido: `print(f"  ERRO: nenhum destino com o nome {nome_destino!r}", file=sys.stderr); return 1`;
- lista filtrada vazia sem filtro: mantém o comportamento atual (0).

**`_check`**:

```python
def verificar_snapshot(run_dir: Path) -> ResultadoCheck:
    """Confere o snapshot contra o manifesto que ele mesmo carrega."""
    return verificar(run_dir)


def _check(config: Config, run_id: str = "", nome_destino: str = "") -> int:
    destinos, erro = _destinos_ativos(config, nome_destino)
    if erro:
        print(f"  ERRO: {erro}", file=sys.stderr)
        return 1

    _titulo("Rotina - check")
    falhou = False
    for destino_cfg in destinos:
        caminho = Path(destino_cfg.caminho).expanduser()
        nome = destino_cfg.nome or str(caminho)
        if not caminho.is_dir():
            print(f"  ERRO: destino inacessivel: {caminho}", file=sys.stderr)
            falhou = True
            continue

        runs = _runs(caminho)
        if run_id:
            alvo = next((c for rid, _, c in runs if rid == run_id), None)
            if alvo is None:
                print(
                    f"  ERRO: snapshot {run_id!r} nao encontrado em {caminho}",
                    file=sys.stderr,
                )
                falhou = True
                continue
        elif runs:
            alvo = runs[-1][2]
        else:
            print(f"  ERRO: nenhum snapshot em {caminho}", file=sys.stderr)
            falhou = True
            continue

        print(f"\n  Destino  : {nome} ({caminho})")
        codigo = exibir(verificar_snapshot(alvo), alvo, rotulo="Snapshot")
        falhou = falhou or codigo != 0

    return 1 if falhou else 0
```

**CLI** (`main`):
- `parser = argumentos.criar("agebackup-rotina", auto_help=True)`; em seguida
  `parser.description = "Copia o backup local para destinos secundarios, em snapshots."` e
  `parser.set_defaults(tipo="incremental")` (preserva o padrão atual).
- acrescentar `grupo.add_argument("--check", action="store_true", help="confere os snapshots (offline)")` (mesmo grupo de `--status`).
- acrescentar `parser.add_argument("--run", metavar="ID", default="", help="confere um snapshot especifico (exige --check e --destino)")`.
- `argumentos.adicionar_versao(parser)`.
- Depois de `parse_args` e antes de carregar a config:

```python
if args.run and not args.check:
    parser.error("--run exige --check")
if args.run and not args.destino:
    parser.error("--run exige --destino")
if args.run and not PADRAO_RUN.match(args.run):
    parser.error("--run espera um id de snapshot")
```

- Despacho: `if args.check: return _check(config, args.run, args.destino)`; `if args.status: return _status(config, args.destino)`; senão `executar_rotina` como hoje.

- [ ] **Step 4: Rodar e ver passar**

Run: `uv run python -m pytest tests/test_rotina.py tests/test_argumentos.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/agebackup/rotina.py tests/test_rotina.py
git commit -m "Adiciona rotina check para conferir snapshots"
```

---

### Task 10: Empacotamento da rotina nos builds e release

**Files:**
- Create: `packaging/entry_rotina.py`, `packaging/agebackup-rotina.spec`
- Modify: `packaging/build.sh`, `packaging/build-homolog.sh`, `.github/workflows/release.yml`

**Interfaces:**
- Consumes: `agebackup.rotina:main`.
- Produces: binário `agebackup-rotina` em `dist/`, no ambiente de teste e no release.

- [ ] **Step 1: Criar o entry**

`packaging/entry_rotina.py`: mesma estrutura de `entry_backup.py`, importando `from agebackup.rotina import main`.

- [ ] **Step 2: Criar o spec**

Copiar `packaging/agebackup-backup.spec` para `packaging/agebackup-rotina.spec` e trocar apenas:
- docstring para `agebackup-rotina`;
- `entry_backup.py` por `entry_rotina.py`;
- `name="agebackup-rotina"`.

Manter `datas` (pptx, docx, certifi, discovery docs) e `hiddenimports` idênticos.

- [ ] **Step 3: Atualizar os scripts**

`packaging/build.sh`:
- cabeçalho: acrescentar `dist/agebackup-rotina` na lista de saída;
- laço: acrescentar `packaging/agebackup-rotina.spec`;
- `ls -lh` final: acrescentar `dist/agebackup-rotina`.

`packaging/build-homolog.sh`:
- acrescentar `agebackup-rotina` ao array `binarios` (depois de `agebackup-enviar`).

`.github/workflows/release.yml`:
- `cp`: acrescentar `dist/agebackup-rotina`;
- `sha256sum`: acrescentar `agebackup-rotina`;
- `files:`: acrescentar `dist/agebackup-rotina`.

- [ ] **Step 4: Verificar**

Run:

```bash
bash -n packaging/build.sh packaging/build-homolog.sh
uv run python -m py_compile packaging/entry_rotina.py
grep -n "rotina" packaging/build.sh packaging/build-homolog.sh .github/workflows/release.yml
```

Expected: sem erro de sintaxe; as três ocorrências no release e os nomes nos scripts.

- [ ] **Step 5: Commit**

```bash
git add packaging/entry_rotina.py packaging/agebackup-rotina.spec packaging/build.sh packaging/build-homolog.sh .github/workflows/release.yml
git commit -m "Empacota a rotina e inclui o binario nos builds"
```

---

### Task 11: Documentação, suíte completa e build de validação

**Files:**
- Modify: `README.md`, `USERGUIDE.md`, `DEPLOY.md`, `REQUISITOS.md`, `packaging/README.md`, `docs/ambientes.md`
- Test: suíte inteira

**Interfaces:**
- Consumes: tudo das tasks anteriores.
- Produces: documentação coerente e binário da rotina validado no ambiente de teste.

- [ ] **Step 1: Atualizar a documentação**

- `README.md`:
  - "cinco executáveis" → "seis executáveis";
  - lista de `dist/` inclui `dist/agebackup-rotina`;
  - tabela de flags do backup: `--version`; tabela da rotina: `--check`, `--run ID`, `--version` e a nota de que `--destino` também filtra `--status`/`--check`;
  - roadmap: "Fases B e E1 concluídas" → "Fases A, B, E1 e E3 concluídas"; marcar A e E3 como concluídas com descrição no mesmo estilo de B/E1.
- `USERGUIDE.md`: bloco "Comandos" da rotina ganha `--check`, `--run` (com `--destino`) e `--version`; citar a conferência offline.
- `REQUISITOS.md`: seção 8c ganha `--check`/`--run` e `--version`; contagem de testes atualizada.
- `DEPLOY.md`: tabela de binários e listas de cópia/hash/instalação ganham `agebackup-rotina` (linha "Se usa a rotina").
- `packaging/README.md`: "cinco binários" → seis; incluir `agebackup-rotina.spec`/`entry_rotina.py` nas listas e no texto dos comandos.
- `docs/ambientes.md`: "5 executáveis"/"5 binários" → 6, citando a rotina.

- [ ] **Step 2: Rodar lint e suíte**

```bash
uv run ruff check src tests
uv run black --check src tests
uv run python -m pytest -q
```

Expected: tudo limpo; anotar o total de testes do pytest.

Se `black --check` ou `ruff` reclamarem, rodar `uv run black src tests` e corrigir os avisos do ruff antes de repetir os três comandos.

- [ ] **Step 3: Atualizar a contagem de testes**

Trocar `496` pelo total real em `README.md` (linha do pytest), `REQUISITOS.md` (duas ocorrências).

- [ ] **Step 4: Commit**

```bash
git add README.md USERGUIDE.md DEPLOY.md REQUISITOS.md packaging/README.md docs/ambientes.md \
        docs/superpowers/specs/2026-12-12-v1-cli-rotina-check-design.md \
        docs/superpowers/plans/2026-12-12-v1-cli-rotina-check.md
git commit -m "Documenta CLIs estritos rotina empacotada e check"
```

- [ ] **Step 5: Build validado no ambiente de teste**

```bash
./packaging/build-homolog.sh HEAD "$HOME/agebackup-teste"
```

Expected: seis binários em `~/agebackup-teste`, `SHA256SUMS` com seis linhas; a configuração existente (`agebackup.json`) é preservada.

- [ ] **Step 6: Validar o binário da rotina**

```bash
cd "$HOME/agebackup-teste"
sha256sum -c SHA256SUMS
./agebackup-rotina --version
./agebackup-rotina --help
./agebackup-rotina --status
./agebackup-rotina --check; echo "codigo=$?"
```

Expected:
- `--version` → `agebackup-rotina 0.1.0`;
- `--help` lista `--check`, `--run`, `--version`;
- `--status` roda sem traceback (o ambiente de teste não tem destinos de rotina configurados);
- `--check` sai 1 com "nenhum destino de rotina configurado" (sem traceback).

- [ ] **Step 7: Confirmar o estado do repositório**

```bash
git status --short
git log --oneline -12
```

Expected: árvore limpa (exceto os artefatos de diagrama já não rastreados) e os commits desta fase no topo.

---

## Ordem de execução

1. Tasks 1–5: parser e CLIs.
2. Task 6: teste estrutural.
3. Task 7: CI.
4. Task 8: relatório compartilhado.
5. Task 9: `--check` da rotina.
6. Task 10: empacotamento.
7. Task 11: documentação, suíte e build.

## Pendências fora deste plano

- Diagramas não rastreados (`docs/arquitetura.*`, `diagrams/`, `*.mmd`, `architecture-diagram.html`): decidir se entram no repositório.
- Publicar o commit `860da65` e esta fase: exige aprovação explícita (sem push de `main` sem pedido).
- Promover o build da rotina para `~/agebackup-producao` depois da validação em `~/agebackup-teste`.
