# E2: rotina em espelho para FTP/FTPS — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Levar a rotina ao storagebox da Hetzner como um espelho incremental da pasta de backup, seguro contra falhas de rede, com estado v2 e validação no ambiente de homologação antes de qualquer promoção.

**Architecture:** `DestinoRotinaConfig` ganha `tipo` (`local`/`ftp`). Um módulo novo, `espelho_ftp.py`, concentra validação de caminho, listagem remota (MLSD com fallback CWD/NLST), plano de diferença, envio por temporário + `RNTO`, remoções e poda — sempre atrás de uma sessão que reconecta e repete cada operação. `rotina.py` só decide qual transporte usar, grava o estado e reporta; credenciais continuam vindo do bloco `ftp` global via `ftp.obter_credenciais`.

**Tech Stack:** Python 3.14, stdlib `ftplib`, pytest com servidor FTP falso em memória, ruff, black, uv.

**Spec:** `docs/superpowers/specs/2026-12-13-e2-rotina-ftp-design.md`

## Global Constraints

- Python 3.14; executar tudo com `uv run`; nenhuma dependência nova (só stdlib).
- Interface e mensagens em português; commits em português, sem acentos, linha única, imperativo.
- Nenhum teste abre rede: servidor falso local, `monkeypatch` de `espelho_ftp.conectar`.
- Destino sem `tipo` continua local; nenhuma flag existente muda de nome ou é removida.
- `--check` continua offline e só para destinos locais; `--run` segue exigindo `--check` e `--destino`.
- Arquivo de estado v1 continua legível; o local passa a gravar v2 com `modo: "local"`.
- Versão continua `0.1.0`; nenhum push de `main` sem aprovação; produção intocada (validação só em `~/agebackup-teste` e `homolog/espelho`).
- Ao final de cada tarefa: `uv run pytest -q` e, no fim: `uv run ruff check src tests`, `uv run black --check src tests` limpos.

## Review Focus

- Fonte vazia com espelho cheio **não** pode esvaziar o servidor: aborta com erro e não apaga nada (teste na Task 3).
- Arquivo maior que 1 MiB (mais de um bloco do `ftplib`) precisa chegar íntegro ao destino (teste na Task 3).
- Nome com espaço, acento ou aspas (`"nota ção.txt"`) precisa sobreviver a `STOR`, `RNTO`, `DELE` e listagem (testes nas Tasks 3 e 4).
- Servidor sem `MLST`/`MLSD` no `FEAT` precisa sincronizar e podar pelo fallback `CWD` + `NLST` (testes nas Tasks 2 e 4).
- Servidor que recusa `RNTO` sobre arquivo existente: `DELE` + nova tentativa; se ainda falhar, sobra no máximo `.agebackup.tmp`, nunca destino truncado (teste na Task 4).
- Arquivo que muda de tamanho entre a varredura e o envio: destino reporta erro e não aplica remoções (teste na Task 3).

---

### Task 1: `tipo` no destino da rotina

**Files:**
- Modify: `src/agebackup/config.py:238-248` (`DestinoRotinaConfig`), `src/agebackup/config.py:355-373` (`_ajustar_rotina`)
- Test: `tests/test_config.py` (classe `TestConfig` no fim do arquivo)

**Interfaces:**
- Consumes: nada.
- Produces: `DestinoRotinaConfig.tipo: str = "local"`; `_ajustar_rotina` normaliza `tipo` com `strip().lower()` e usa `"local"` quando o campo está vazio ou não é `str`. Valores diferentes de `local`/`ftp` são preservados para a rotina recusá-los com mensagem própria.

- [ ] **Step 1: Escrever os testes que falham**

Acrescentar ao `tests/test_config.py`, dentro de `TestConfig`:

```python
def test_destino_sem_tipo_continua_local(self, tmp_path, monkeypatch):
    ...  # grava {"rotina": {"destinos": [{"nome": "nas", "caminho": "/mnt/nas"}]}}
    assert config_mod.load().rotina.destinos[0].tipo == "local"

def test_destino_ftp_preserva_tipo(self, tmp_path, monkeypatch):
    ...  # {"nome": "hetzner", "tipo": " FTP ", "caminho": "bkps-rotina"}
    assert config_mod.load().rotina.destinos[0].tipo == "ftp"

def test_tipo_desconhecido_e_preservado_para_recusa(self, tmp_path, monkeypatch):
    ...  # "tipo": "s3"
    assert config_mod.load().rotina.destinos[0].tipo == "s3"

def test_tipo_nao_texto_vira_local(self, tmp_path, monkeypatch):
    ...  # "tipo": 7
    assert config_mod.load().rotina.destinos[0].tipo == "local"
```

No `test_salva_e_carrega_rotina`, acrescentar um destino `tipo="ftp"` e incluir `destino.tipo` na tupla comparada.

- [ ] **Step 2: Rodar os testes e confirmar a falha**

Run: `uv run pytest tests/test_config.py -q`
Expected: FAIL com `TypeError`/`AttributeError` sobre `tipo` (o campo ainda não existe).

- [ ] **Step 3: Implementar o campo e a normalização**

Em `DestinoRotinaConfig`, adicionar `tipo: str = "local"` e documentar no docstring que `local` aponta para pasta/unidade montada e `ftp` para a pasta remota do bloco `ftp`.

Em `_ajustar_rotina`, depois de `caminho`:

```python
tipo = item.get("tipo")
tipo = tipo.strip().lower() if isinstance(tipo, str) and tipo.strip() else "local"
```

e passar `tipo=tipo` na construção de `DestinoRotinaConfig`.

- [ ] **Step 4: Rodar os testes e confirmar que passam**

Run: `uv run pytest tests/test_config.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/agebackup/config.py tests/test_config.py
git commit -m "feat: adiciona tipo aos destinos da rotina"
```

---

### Task 2: `espelho_ftp` — caminho, sessão com retry e listagem remota

**Files:**
- Create: `src/agebackup/espelho_ftp.py`
- Create: `tests/test_espelho_ftp.py` (servidor falso no topo do módulo)
- Modify: nada

**Interfaces:**
- Consumes: `ftp.conectar`, `ftp.CredenciaisFtp`, `falhas.RETRY_DELAY` (2.0 s).
- Produces:
  - `NOME_TEMPORARIO = ".agebackup.tmp"`, `TENTATIVAS = 3`.
  - `validar_caminho(caminho: str) -> str` — devolve `"a/b"` normalizado; levanta `ValueError` para vazio, absoluto, `.`/`..` ou componente vazio.
  - `conectar` — reexportado de `agebackup.ftp` no topo do módulo (`from agebackup.ftp import conectar`), para `monkeypatch` nos testes.
  - `class _Sessao` — `__init__(credenciais)`, `executar(acao)`, `fechar()`; conecta sob demanda e, em `ftplib.all_errors`/`OSError`, espera `RETRY_DELAY`, reconecta e repete até 3 tentativas; persistindo, relança a última exceção.
  - `listar_remoto(ftp, raiz_abs: str) -> tuple[dict[str, int], set[str]]` — arquivos `{caminho_relativo: tamanho}` e pastas relativas; usa `MLSD` recursivo quando `MLST` aparece em `ftp.feat()`, senão `CWD` + `NLST` + `SIZE`; raiz inexistente devolve `({}, set())` (o `MKD` acontece no envio).

- [ ] **Step 1: Escrever o servidor falso e os testes que falham**

No topo de `tests/test_espelho_ftp.py`:

```python
class _Servidor:
    """FTP falso em memória: árvore de pastas e arquivos, com FEAT opcional."""

    def __init__(self, arvore: dict[str, bytes] | None = None, mlst: bool = True):
        self.arquivos = dict(arvore or {})
        self.pastas = {"/"}
        self.mlst = mlst
        self.comandos: list[str] = []

    # métodos exigidos: feat, mlsd, nlst, cwd, pwd, size, mkd, delete,
    # rename, storbinary, quit, close; registram em self.comandos.
```

O fake resolve caminhos absolutos (`/homolog/espelho/sub/a.txt`), cria pastas-pai no `STOR` e devolve `error_perm` quando o alvo não existe. `feat()` devolve `"211-Features:\n MLST\n211 End"` quando `self.mlst`, e `"211 no features"` caso contrário.

Testes:

```python
def test_caminho_normaliza_barras_e_espacos():
    assert espelho_ftp.validar_caminho(" homolog/espelho/ ") == "homolog/espelho"
    assert espelho_ftp.validar_caminho("a//b") == "a/b"

@pytest.mark.parametrize("invalido", ["", "/", "/abs", "a/../b", ".", "a/./b"])
def test_caminho_invalido_e_recusado(invalido):
    with pytest.raises(ValueError):
        espelho_ftp.validar_caminho(invalido)

def test_lista_com_mlsd(monkeypatch):
    servidor = _Servidor({"/r/sub/a.txt": b"a", "/r/b.txt": b"bb"}, mlst=True)
    monkeypatch.setattr(espelho_ftp, "conectar", lambda *a, **k: servidor)
    ...  # lista raiz "/r"
    assert arquivos == {"sub/a.txt": 1, "b.txt": 2}
    assert pastas == {"sub"}

def test_lista_sem_mlsd_usa_cwd_e_nlst(monkeypatch):
    ...  # mlst=False, mesma árvore: mesmo resultado

def test_raiz_inexistente_devolve_vazio(monkeypatch):
    ...  # árvore sem "/nao-existe"

def test_sessao_reconecta_e_repete(monkeypatch):
    monkeypatch.setattr(espelho_ftp, "RETRY_DELAY", 0)
    ...  # acao levanta ftplib.error_temp nas duas primeiras chamadas
    assert conexoes == 3

def test_sessao_desiste_apos_tres_falhas(monkeypatch):
    ...  # error_temp sempre; pytest.raises(ftplib.error_temp); conexoes == 3
```

- [ ] **Step 2: Rodar e confirmar a falha**

Run: `uv run pytest tests/test_espelho_ftp.py -q`
Expected: FAIL com `ModuleNotFoundError: No module named 'agebackup.espelho_ftp'`.

- [ ] **Step 3: Implementar caminho, sessão e listagem**

`validar_caminho` remove espaços das pontas (recusando o que ficar vazio), recusa começar com `/`, colapsa barras repetidas, recusa qualquer componente `"."` ou `".."` e devolve os componentes unidos por `/`.

`_Sessao`: guardar `credenciais`, `ftp=None`, `tentativas=0`; em `executar`, chamar `conectar` quando `ftp is None`, rodar a ação, e no `except (ftplib.all_errors, OSError)` fechar a conexão, `time.sleep(RETRY_DELAY)` e tentar de novo até `TENTATIVAS`; `fechar()` faz `quit()` com `close()` de reserva.

`_tem_mlst(ftp)`: procura `"MLST"` em `ftp.feat()`; falha de `feat` conta como sem MLST.

`listar_remoto`: caminha a árvore a partir de `raiz_abs`, montando caminhos relativos com `/`; ignora `cdir`/`pdir`; no fallback, entra em cada pasta com `cwd`, lê `nlst()`, testa diretório com `cwd(nome)`, mede arquivo com `size(nome)` e volta com `cwd("..")`, restaurando `cwd(raiz_abs)` no fim.

- [ ] **Step 4: Rodar e confirmar que passam**

Run: `uv run pytest tests/test_espelho_ftp.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/agebackup/espelho_ftp.py tests/test_espelho_ftp.py
git commit -m "feat: cria espelho ftp com sessao e listagem remota"
```

---

### Task 3: plano de diferença e envio com temporário

**Files:**
- Modify: `src/agebackup/espelho_ftp.py`
- Modify: `tests/test_espelho_ftp.py` (estender `_Servidor` com `mkd`/`storbinary`/`rename` funcionais)

**Interfaces:**
- Consumes: `rotina.Fonte` apenas em `TYPE_CHECKING` (evita ciclo; em runtime o objeto é duck-typed com `.arquivos: dict[str, tuple[int, int]]` e `.pastas: list[str]`); `ftp.BLOCO` (1 MiB).
- Produces:
  - `ResultadoEspelho` (dataclass): `enviados`, `bytes`, `ignorados`, `removidos`, `pastas_removidas`, `temporarios_limpos`, `planejados`, `planejados_bytes`, `planejados_removidos`, `exemplos: list[str]`, `conflitos: list[str]`, `erro: str`.
  - `sincronizar(fonte: Path, dados, caminho_remoto: str, credenciais: CredenciaisFtp, *, dry_run: bool = False, reenviar_tudo: bool = False, progresso=None) -> ResultadoEspelho`.
  - `_Plano` (interno): `enviar: list[tuple[str, int]]`, `ignorar: int`, `apagar: list[str]`, `podar: set[str]`, `conflitos: list[str]`, `bytes: int`; produzido por `_planejar(arquivos, pastas, remoto_arquivos, remoto_pastas, reenviar_tudo)`.
  - `_remoto(raiz: str, rel: str) -> str` — `"/" + raiz + "/" + rel`; `_garantir_arvore(ftp, raiz, pastas)` — `MKD` de cada nível, ignorando "já existe".
  - `_enviar_arquivo(ftp, origem: Path, raiz: str, rel: str, tamanho: int) -> None` — `STOR <remoto>.agebackup.tmp`, confere `size` do temporário contra `tamanho`, `RNFR`/`RNTO` para o nome final (se o servidor recusar sobrescrever, `DELE` no final e repete o rename uma vez); em erro apaga o temporário e relança.

- [ ] **Step 1: Escrever os testes que falham**

```python
def _dados(tmp_path):
    return rotina.varrer_fonte(tmp_path)

def test_envia_novos_e_cria_pastas_vazias(tmp_path, monkeypatch):
    ...  # fonte: a.txt, sub/b.txt e pasta "vazia"
    # servidor vazio, mlst=True
    resultado = espelho_ftp.sincronizar(tmp_path, _dados(tmp_path), "r", _credenciais(), progresso=lambda *a: None)
    assert resultado.enviados == 2 and resultado.erro == ""
    assert sorted(servidor.arquivos) == ["/r/a.txt", "/r/sub/b.txt"]
    assert "/r/vazia" in servidor.pastas
    assert any(c.startswith("STOR /r/a.txt.agebackup.tmp") for c in servidor.comandos)

def test_ignora_mesmo_tamanho(tmp_path, monkeypatch):
    ...  # servidor já tem "/r/a.txt" com o mesmo tamanho
    assert resultado.enviados == 0 and resultado.ignorados == 1

def test_reenvia_tudo_com_flag(tmp_path, monkeypatch):
    ...  # mesmo tamanho, reenviar_tudo=True: enviados == 1

def test_envia_quando_tamanho_difere(tmp_path, monkeypatch):
    ...  # servidor com "/r/a.txt" de tamanho diferente

def test_dry_run_nao_escreve_nada(tmp_path, monkeypatch):
    ...  # dry_run=True
    assert resultado.planejados == 2 and resultado.planejados_bytes == 3
    assert resultado.enviados == 0
    assert not any(
        c.startswith(("STOR", "MKD", "DELE", "RNFR"))
        for c in servidor.comandos
    )

def test_conflito_de_tipo_aborta_sem_escrever(tmp_path, monkeypatch):
    ...  # fonte tem pasta "x"; servidor tem arquivo "/r/x"
    assert "x" in resultado.conflitos and resultado.erro
    assert servidor.arquivos == {"/r/x": b"antigo"}

def test_fonte_vazia_nao_esvazia_o_espelho(tmp_path, monkeypatch):
    ...  # servidor com "/r/a.txt", fonte vazia
    assert "fonte vazia" in resultado.erro
    assert resultado.removidos == 0

def test_arquivo_maior_que_um_bloco_chega_inteiro(tmp_path, monkeypatch):
    conteudo = b"x" * (ftp.BLOCO + 123)
    ...  # STOR real no fake; assert servidor.arquivos["/r/grande.bin"] == conteudo

def test_nome_com_espaco_e_acento(tmp_path, monkeypatch):
    ...  # "nota ção.txt"

def test_arquivo_encolhe_durante_o_envio_e_falha(tmp_path, monkeypatch):
    ...  # fake storbinary grava menos bytes que o tamanho varrido
    assert resultado.erro and resultado.removidos == 0
    assert not any(n.endswith(".agebackup.tmp") for n in servidor.arquivos)

def test_progresso_a_cada_250_arquivos(tmp_path, monkeypatch, capsys):
    ...  # 250 arquivos pequenos
    assert "250 arquivo(s)" in capsys.readouterr().out

def test_progresso_por_volume(tmp_path, monkeypatch, capsys):
    ...  # monkeypatch espelho_ftp.LIMITE_PROGRESSO = 10; um arquivo de 12 bytes
    assert "12 B" in capsys.readouterr().out or "arquivo(s)" in capsys.readouterr().out

def test_cria_a_raiz_remota_quando_ausente(tmp_path, monkeypatch):
    ...  # servidor sem "/r"
    assert "/r" in servidor.pastas

def test_nome_remoto_invalido_e_ignorado_e_nao_apagado():
    plano = espelho_ftp._planejar(
        {"a.txt": (1, 0)}, [], {"../fora.txt": 1}, set(), False
    )
    assert plano.apagar == []
```

- [ ] **Step 2: Rodar e confirmar a falha**

Run: `uv run pytest tests/test_espelho_ftp.py -q`
Expected: FAIL com `AttributeError: module ... has no attribute 'sincronizar'`.

- [ ] **Step 3: Implementar plano e envio**

`sincronizar`: validar caminho (erro → `resultado.erro` e retorno); abrir `_Sessao`; garantir a raiz com `_garantir_arvore` (exceto em dry-run); listar; montar `_Plano`; com qualquer conflito, devolver erro citando até 5 caminhos; em dry-run preencher `planejados`, `planejados_bytes`, `exemplos` (até 10) e retornar. Depois: limpar temporários (Task 4), criar pastas, enviar na ordem da varredura (`for rel, (tamanho, _) in dados.arquivos.items()`), somar bytes e chamar `progresso` a cada 250 arquivos ou 64 MiB (`LIMITE_PROGRESSO = 64 * 1024 * 1024`), e só então remoções (Task 4). Falha de envio: preencher `erro`, fechar a sessão e retornar **sem remoções**.

`_planejar`: `apagar` = remoto ausente da fonte; `podar` = pasta remota sem correspondência na fonte (descendentes incluídos); `conflitos` quando o tipo diverge (arquivo×pasta). `enviar` quando ausente, tamanho diferente ou `reenviar_tudo`. Ignorar nomes remotos com `/` ou `..` vindos da listagem, contando-os em `exemplos` com aviso (nunca entram em `apagar`).

- [ ] **Step 4: Rodar e confirmar que passam**

Run: `uv run pytest tests/test_espelho_ftp.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/agebackup/espelho_ftp.py tests/test_espelho_ftp.py
git commit -m "feat: planeja e envia arquivos para o espelho ftp"
```

---

### Task 4: limpeza de temporários, remoções e poda

**Files:**
- Modify: `src/agebackup/espelho_ftp.py`
- Modify: `tests/test_espelho_ftp.py`

**Interfaces:**
- Consumes: `_Plano`, `_Sessao`, `_remoto` da Task 3.
- Produces:
  - `_limpar_temporarios(ftp, raiz: str, remoto_arquivos: dict[str, int]) -> int` — `DELE` em nomes terminados por `NOME_TEMPORARIO`.
  - `_apagar_arquivos(ftp, raiz: str, caminhos: list[str]) -> int` — `DELE` em cada um; erro conta como falha do destino.
  - `_podar_pastas(ftp, raiz: str, pastas: set[str]) -> int` — `RMD` da mais funda para a mais rasa; pasta não vazia é ignorada.
  - `sincronizar` passa a preencher `temporarios_limpos`, `removidos` e `pastas_removidas`, nessa ordem (limpeza antes dos envios; remoções só depois).

- [ ] **Step 1: Escrever os testes que falham**

```python
def test_apaga_remotos_ausentes_e_poda_pastas(tmp_path, monkeypatch):
    ...  # servidor: /r/a.txt, /r/antigo/b.txt
    # fonte: só a.txt
    assert resultado.removidos == 1 and resultado.pastas_removidas >= 1
    assert set(servidor.arquivos) == {"/r/a.txt"}

def test_falha_de_envio_cancela_remocoes(tmp_path, monkeypatch):
    ...  # fontes a.txt (ok) e b.txt (STOR levanta OSError)
    # servidor tem /r/antigo.txt
    assert resultado.erro and resultado.removidos == 0
    assert "/r/antigo.txt" in servidor.arquivos
    assert "/r/a.txt" in servidor.arquivos  # o que subiu ficou válido

def test_temporarios_de_runs_anteriores_sao_limpos(tmp_path, monkeypatch):
    ...  # servidor: /r/a.txt.agebackup.tmp
    assert resultado.temporarios_limpos == 1
    assert "/r/a.txt.agebackup.tmp" not in servidor.arquivos

def test_rnto_sobre_existente_recusado_apaga_e_renomeia(tmp_path, monkeypatch):
    ...  # servidor: /r/a.txt com tamanho diferente; rename para nome existente falha 1x
    assert resultado.enviados == 1 and servidor.arquivos["/r/a.txt"] == b"novo"

def test_falha_persistente_no_rename_remove_o_temporario(tmp_path, monkeypatch):
    ...  # rename sempre error_perm
    assert resultado.erro
    assert "/r/a.txt" in servidor.arquivos  # alvo antigo intacto
    assert not any(n.endswith(".agebackup.tmp") for n in servidor.arquivos)

def test_error_perm_ao_apagar_vira_erro_do_destino(tmp_path, monkeypatch):
    ...  # DELE levanta error_perm
    assert resultado.erro and resultado.removidos == 0
```

- [ ] **Step 2: Rodar e confirmar a falha**

Run: `uv run pytest tests/test_espelho_ftp.py -q`
Expected: FAIL nos novos testes (`removidos`/`temporarios_limpos` continuam 0 ou temporário permanece).

- [ ] **Step 3: Implementar limpeza, remoções e poda**

Em `sincronizar`, antes de criar pastas: `resultado.temporarios_limpos = _limpar_temporarios(...)`. Depois de todos os envios sem erro: `resultado.removidos = _apagar_arquivos(...)` e `resultado.pastas_removidas = _podar_pastas(...)`. As três operações passam por `sessao.executar`. `_podar_pastas` ordena por profundidade decrescente e ignora `error_perm` de "não vazio"; qualquer outro erro preenche `resultado.erro` sem interromper os demais.

- [ ] **Step 4: Rodar e confirmar que passam**

Run: `uv run pytest tests/test_espelho_ftp.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/agebackup/espelho_ftp.py tests/test_espelho_ftp.py
git commit -m "feat: remove e poda o espelho ftp apos os envios"
```

---

### Task 5: integração na rotina, estado v2 e status/check

**Files:**
- Modify: `src/agebackup/rotina.py:337-395` (`carregar_estado`/`salvar_estado`), `src/agebackup/rotina.py:448-577` (`executar_rotina`), `src/agebackup/rotina.py:579-631` (`_status`), `src/agebackup/rotina.py:638-677` (`_check`)
- Test: `tests/test_rotina.py`

**Interfaces:**
- Consumes: `espelho_ftp.sincronizar`, `espelho_ftp.validar_caminho`, `espelho_ftp.ResultadoEspelho`; `config.ftp.tem_dados()`; `ftp.obter_credenciais(config)`; `config.envio.pasta_remota`, `config.ftp.pasta_remota`.
- Produces:
  - `HISTORICO_ESPELHO = 50`.
  - `validar_destinos_ftp(destinos: list[DestinoRotinaConfig], config: Config) -> str` — recusa tipo desconhecido, pasta remota inválida/vazia, pasta igual à do envio (ou sobreposta a ela, ou ano `^\d{4}$` quando o envio usa a raiz) e dois destinos FTP com a mesma pasta normalizada.
  - `_conflita_com_envio(espelho: str, base: str) -> bool`.
  - `salvar_estado_espelho(fonte: Path, nome_destino: str, pasta_remota: str, registro: dict) -> Path` — grava `{"versao": 2, "modo": "ftp", ...}`, mantém os 50 runs mais recentes.
  - `carregar_estado` aceita `versao` 1 e 2; `salvar_estado` local grava `{"versao": 2, "modo": "local", ...}`.
  - `executar_rotina` bifurca por `destino_cfg.tipo`; em FTP, `--full` vira `reenviar_tudo=True`; falha em um destino não interrompe os demais.

- [ ] **Step 1: Atualizar o teste de estado local e escrever os testes novos**

Em `test_grava_estado_com_contadores`: `assert estado["versao"] == 2` e `assert estado["modo"] == "local"`.

Novos testes em `tests/test_rotina.py` (novo `class TestFtp`, com helper local que monta `Config`, define `config.ftp.host/usuario/tls` e `config.ftp.senha_criptografada = ""`):

```python
def _config_ftp(fonte, destinos, *, pasta_envio=""):
    config = Config()
    config.backup.destination = str(fonte)
    config.rotina.destinos = destinos
    config.ftp.host, config.ftp.usuario, config.ftp.senha_criptografada = "x", "u", ""
    config.ftp.pasta_remota = pasta_envio
    return config

def test_ftp_sincroniza_e_grava_estado(tmp_path, monkeypatch):
    ...  # monkeypatch espelho_ftp.sincronizar devolvendo ResultadoEspelho(enviados=2, bytes=10, ignorados=1, removidos=1)
    assert codigo == 0
    estado = rotina.carregar_estado(fonte, "hetzner")
    assert estado["versao"] == 2 and estado["modo"] == "ftp"
    assert estado["runs"][-1]["tipo"] == "espelho"
    assert estado["runs"][-1]["enviados"] == 2

def test_ftp_sem_bloco_global_falha(tmp_path, monkeypatch, capsys):
    ...  # config.ftp.host vazio; sincronizar explode se chamado
    assert codigo == 1 and "FTP nao configurado" in capsys.readouterr().err

def test_erro_no_ftp_nao_impede_destino_local(tmp_path, monkeypatch):
    ...  # destinos: ftp (erro) + local; snapshot local existe; codigo == 1

def test_full_mapeia_reenviar_tudo(tmp_path, monkeypatch):
    ...  # captura kwargs; rotina.main? melhor chamar executar_rotina(config, "full")
    assert capturado["reenviar_tudo"] is True

def test_dry_run_ftp_nao_grava_estado(tmp_path, monkeypatch, capsys):
    ...  # dry_run=True; "Simulacao" no stdout; estado ausente

def test_pasta_remota_sobreposta_ao_envio_e_recusada(tmp_path, monkeypatch, capsys):
    ...  # pasta_envio="homolog/envio"; destinos "homolog/envio/x", "homolog", "2026"
    assert codigo == 1; sincronizar nunca chamado

def test_dois_destinos_ftp_com_mesma_pasta_sao_recusados(tmp_path, monkeypatch, capsys):
    assert codigo == 1 and "mesma pasta remota" in capsys.readouterr().err

def test_tipo_desconhecido_e_recusado(tmp_path, monkeypatch, capsys):
    ...  # tipo="s3"
    assert codigo == 1 and "tipo de destino" in capsys.readouterr().err

def test_caminho_remoto_invalido_e_recusado(tmp_path, monkeypatch, capsys):
    ...  # caminho="a/../b"
    assert codigo == 1 and "pasta remota" in capsys.readouterr().err

def test_status_ftp_mostra_ultima_sincronizacao(tmp_path, monkeypatch, capsys):
    ...  # grava estado espelho e roda --status
    assert "espelho" in saida and "2026-" in saida

def test_status_ftp_nunca_sincronizado(tmp_path, monkeypatch, capsys):
    assert "nunca sincronizado" in saida

def test_check_ignora_destino_ftp_sem_filtro(tmp_path, monkeypatch, capsys):
    ...  # destino local com snapshot + destino ftp
    assert rotina.main(["--check"]) == 0
    assert "FTP" in capsys.readouterr().err  # aviso de ignorado

def test_check_com_destino_ftp_recusa(tmp_path, monkeypatch, capsys):
    assert rotina.main(["--check", "--destino", "hetzner"]) == 1

def test_estado_v1_continua_legivel(tmp_path):
    ...  # grava {"versao": 1, "runs": [...]} e assert carregar_estado != {}
```

- [ ] **Step 2: Rodar e confirmar a falha**

Run: `uv run pytest tests/test_rotina.py -q`
Expected: FAIL (assert de versão 1, `tipo` ignorado, sem saída ftp).

- [ ] **Step 3: Implementar estado v2 e as validações**

`carregar_estado`: aceitar `dados.get("versao") in (1, 2)`. `salvar_estado`: incluir `"versao": 2, "modo": "local"`. `salvar_estado_espelho`: ler o estado anterior, manter os runs (somente dicts com `id`), anexar o registro, cortar `[-HISTORICO_ESPELHO:]`, gravar atômico e devolver o caminho.

`validar_destinos_ftp`: normalizar com `espelho_ftp.validar_caminho` (capturando `ValueError` para a mensagem "pasta remota invalida: ..."), chamar `_conflita_com_envio` comparando com `config.envio.pasta_remota or config.ftp.pasta_remota`, e detectar pasta repetida. Mensagens exatas (uma linha): `destino {nome!r}: tipo de destino desconhecido ({tipo!r})`, `destino {nome!r}: pasta remota invalida: {caminho}`, `destino {nome!r}: a pasta remota nao pode se sobrepor a pasta do envio ({base}/{caminho})`, `destinos FTP com a mesma pasta remota: {a!r} e {b!r}`.

- [ ] **Step 4: Implementar o ramo FTP em `executar_rotina`**

Antes do laço: `erro_ftp = validar_destinos_ftp(destinos, config)`; se houver, imprimir e retornar 1 (nada é escrito). Dentro do laço, se `tipo == "ftp"`: checar `config.ftp.tem_dados()` (senão "FTP nao configurado no agebackup.json"); obter credenciais com `ftp.obter_credenciais(config)`; chamar `espelho_ftp.sincronizar(fonte, dados, caminho, credenciais, dry_run=dry_run, reenviar_tudo=(tipo == "full"), progresso=...)`; imprimir `\n  {nome}: {caminho}` e, conforme o caso, `    simulacao: {planejados} a enviar ({planejados_bytes}), {planejados_removidos} a remover` (dry-run) ou `    enviados: {n} arquivo(s) ({bytes}), ignorados: {i}, removidos: {r}`; em `resultado.erro`, imprimir em stderr e marcar `falhou`; em sucesso e sem dry-run, salvar o estado espelho com `registro = {"id": f"{momento:%Y-%m-%dT%H%M%S}", "tipo": "espelho", "inicio": momento.astimezone().isoformat(timespec="seconds"), "fim": _agora(), "enviados": ..., "bytes": ..., "ignorados": ..., "removidos": ..., "pastas_removidas": ...}` (falha ao salvar vira aviso e `falhou = True`, como no local) e `continue`. Destinos locais mantêm o código atual.

- [ ] **Step 5: Implementar `_status` e `_check` para FTP**

`_status`: para destino FTP, imprimir `  {nome} ({situacao}): ftp:{caminho}` e ler o estado (sem rede): vazio → `    (nunca sincronizado)`; senão `    {n} sincronizacao(oes); ultima: {id}` e `    ultima: {enviados} enviado(s) ({bytes}), {removidos} removido(s)`. Destinos locais seguem como hoje; `manter` só afeta o cabeçalho atual.

`_check`: montar a lista de destinos; se `nome_destino` filtra um FTP → erro `destino {nome!r}: FTP nao tem check; use a rotina com --full para reenviar` e 1. Sem filtro, ignorar FTP com aviso em stderr `  {nome}: destino FTP nao tem check; ignorado` e seguir com os locais. Se sobrar só FTP (ou nenhum local), retornar 0 com a mensagem de aviso.

- [ ] **Step 6: Rodar a suíte e confirmar**

Run: `uv run pytest tests/test_rotina.py tests/test_espelho_ftp.py -q`
Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add src/agebackup/rotina.py tests/test_rotina.py
git commit -m "feat: integra destinos ftp na rotina com estado versao 2"
```

---

### Task 6: documentação e validação no homolog

**Files:**
- Modify: `README.md:205-215` (tabela do roadmap), `REQUISITOS.md:1184-1290` (seção 8c), `USERGUIDE.md:1183-1250` (seção da rotina), `packaging/README.md` (tabela de binários/limitações)
- Modify: `~/agebackup-teste/agebackup.json` (fora do git: ativar o destino FTP do homolog)
- Test: nenhum arquivo de teste novo; validação manual registrada no fim do commit

**Interfaces:**
- Consumes: binário `agebackup-rotina` gerado por `packaging/build-homolog.sh` a partir do `HEAD`; config de teste com `rotina.destinos = [{nome: "hetzner-homolog", tipo: "ftp", caminho: "homolog/espelho", ativo: true}]` e bloco `ftp` da produção; pasta remota `homolog/espelho` (já criada).

- [ ] **Step 1: Atualizar a documentação**

- `README.md`: marcar E2 como concluída e descrever o espelho em uma frase (envia só o que mudou, sem histórico no FTP; histórico segue nos `.tar.gz`).
- `REQUISITOS.md` (8c): acrescentar `tipo` (`local`/`ftp`), o exemplo com `bkps-rotina`, a semântica do espelho (comparação por tamanho, remoções só após envios, temporário + rename, `--full` reenvia tudo, `--check` não cobre FTP, restauração copiando a árvore remota), as validações de pasta exclusiva/sobreposição e o estado v2 (50 runs).
- `USERGUIDE.md`: passo a passo do destino FTP, com o aviso de que a senha vem do bloco `ftp` e de que a pasta remota é apagada/sincronizada — não usar pasta compartilhada com outros arquivos.
- `packaging/README.md`: uma linha dizendo que `agebackup-rotina` também alcança FTP/FTPS; nada muda no processo de build.

- [ ] **Step 2: Rodar a suíte completa e o lint**

Run: `uv run pytest -q && uv run ruff check src tests && uv run black --check src tests`
Expected: tudo PASS/limpo; anotar o total de testes para o Step 6.

- [ ] **Step 3: Gerar o build de homologação**

Run: `./packaging/build-homolog.sh`
Expected: 6 binários regravados em `~/agebackup-teste` (o script usa `git archive` do `HEAD`, então as tarefas anteriores precisam estar commitadas), `SHA256SUMS` conferido e `~/agebackup-teste/agebackup-rotina --version` imprimindo `agebackup-rotina 0.1.0`.

- [ ] **Step 4: Ativar o destino no homolog e semear a fonte**

Editar `~/agebackup-teste/agebackup.json` (fora do git) trocando `"ativo": false` por `true` no destino `hetzner-homolog`; criar uma árvore sintética em `~/agebackup-teste/dados` (`nota.txt`, `sub/relatorio.txt`, `vazia/`) e confirmar que `~/agebackup-teste/dados/.agebackup-rotina/` não existe.

- [ ] **Step 5: Validar o ciclo no servidor**

Com o binário do Step 3, a partir de `~/agebackup-teste`:

```bash
./agebackup-rotina --dry-run --destino hetzner-homolog   # plano sem escrever
./agebackup-rotina --full --destino hetzner-homolog      # primeira sincronizacao
./agebackup-rotina --destino hetzner-homolog             # nada a enviar
# alterar nota.txt, remover sub/relatorio.txt e rodar de novo
./agebackup-rotina --destino hetzner-homolog             # envia 1, remove 1
./agebackup-rotina --full --destino hetzner-homolog      # reenvia tudo
./agebackup-rotina --status --destino hetzner-homolog
```

Conferir no servidor (script com `ftp.ler_credenciais`/`ftp.conectar` apontando para `homolog/espelho`) que a árvore reflete a fonte, sem `.agebackup.tmp` remanescente, e que `--status` mostra a última sincronização. A produção (`~/agebackup-producao`) não é tocada.

- [ ] **Step 6: Registrar e commitar**

Acrescentar ao fim desta seção/planilha o resultado (data, total de testes, saída resumida dos comandos) e commitar apenas os arquivos versionados:

```bash
git add README.md REQUISITOS.md USERGUIDE.md packaging/README.md docs/superpowers/plans/2026-12-13-e2-rotina-ftp.md
git commit -m "docs: documenta a rotina em espelho ftp e valida no homolog"
```

## Registro da validação no homolog (2026-12-14)

- Suíte: `uv run pytest -q` → **627 passed**; `uv run ruff check src tests` e
  `uv run black --check src tests` limpos.
- Build: `./packaging/build-homolog.sh HEAD ~/agebackup-teste` a partir do
  commit `fe16b24`; seis binários regravados, `sha256sum -c SHA256SUMS` OK,
  `./agebackup-rotina --version` → `agebackup-rotina 0.1.0`.
- Destino ativado em `~/agebackup-teste/agebackup.json` (`hetzner-homolog`,
  `homolog/espelho`); fonte sintética semeada em `~/agebackup-teste/dados`
  (`nota.txt`, `sub/relatorio.txt`, `vazia/`).

| Comando (em `~/agebackup-teste`) | Resultado |
| --- | --- |
| `--dry-run --destino hetzner-homolog` | 2 a enviar (51B), 0 a remover |
| `--full --destino hetzner-homolog` | enviados 2 (51B), removidos 0 |
| `--destino hetzner-homolog` (binário anterior) | enviados 2, ignorados 0 — bug |
| `--destino hetzner-homolog` (binário corrigido) | enviados 0, ignorados 2 |
| alterar `nota.txt`, remover `sub/relatorio.txt`, `--destino ...` | enviados 1 (34B), removidos 1 |
| remover `sub/` local vazia, `--destino ...` | pasta remota `sub` podada |
| `--full --destino hetzner-homolog` | enviados 1 (34B) |
| `--status --destino hetzner-homolog` | 6 sincronizações; última `2026-12-14T164246` (espelho) |

- Bug encontrado e corrigido em `fe16b24`: o Python 3.14 removeu `FTP.feat()`;
  sem `feat`, a listagem caía no fallback `NLST`+`SIZE`, e o Storage Box recusa
  `SIZE` em modo ASCII (além de resolver nomes relativos na raiz).
  `listar_remoto` engolia o erro e devolvia lista vazia, reenviando tudo.
  Agora detecta MLSD sem `feat`, tenta MLSD antes do fallback e o fallback usa
  `TYPE I` com caminho absoluto no `SIZE`. Dois testes de regressão cobrem os
  dois caminhos (`TestListagemRealista`).
- Conferência no servidor: `homolog/espelho` com apenas `nota.txt` (conteúdo
  revisado) e `vazia/`; nenhum `.agebackup.tmp` ou `.agebackup.old` restante.
- Produção intacta: `~/agebackup-producao/agebackup.json` sem bloco `rotina`,
  `ftp.pasta_remota` vazio, `.agebackup-ftp.key` idêntica à do homolog e
  rollback `.anterior-*` presente.

---

## Verificação final

- [x] `uv run pytest -q` verde (627 testes).
- [x] `uv run ruff check src tests` e `uv run black --check src tests` limpos.
- [x] `git status` limpo; `main` não publicada sem aprovação.
- [x] Produção intacta: `~/agebackup-producao/agebackup.json` e `.agebackup-ftp.key` com o mesmo conteúdo de antes; apenas o ambiente de teste aponta para `homolog/espelho`.
