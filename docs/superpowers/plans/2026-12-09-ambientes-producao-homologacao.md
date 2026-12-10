# Ambientes (producao + homologacao) - Plano de Implementacao

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Registrar a producao atual e compilar `bda394c` em um ambiente local de homologacao isolado.

**Architecture:** Um script de build (`packaging/build-homolog.sh`) extrai o codigo com `git archive` e chama o PyInstaller do `.venv` sem instalar nada. Dois documentos (`docs/ambientes.md`, `docs/ambientes.json`) registram producao e homologacao. Uma tag anotada marca o commit de producao.

**Tech Stack:** bash, git, uv/PyInstaller 6.22.3, python (json), markdown.

**Spec:** `docs/superpowers/specs/2026-12-09-ambientes-producao-homologacao-design.md`

## Global Constraints

- Nao instalar software/pacotes; usar `uv run --no-sync` e o PyInstaller ja no `.venv`.
- Nao alterar cron, `/home/isaac/bkps`, `agebackup.json` de producao, FTP nem `dist/`.
- Compilar a partir de `git archive bda394c` (arvore limpa), nao do working tree.
- Nao commitar as 38 alteracoes preexistentes do working tree; commitar apenas `docs/ambientes.md`, `docs/ambientes.json`, `packaging/build-homolog.sh` (e este plano/spec se desejado pelo fluxo).
- Push apenas da tag; nao fazer push da branch `main`.
- Texto/commit em portugues sem acentos.

## Review Focus

- O script pode compilar o working tree por engano (deve usar `git archive` + `pathex` do `src/` extraido).
- O `agebackup.json` de homologacao nao pode conter credenciais ou destino de producao.
- O build nao pode sobrescrever `dist/` nem rodar download/FTP.
- A tag deve apontar para `bda394c`, nao para HEAD futuro.

---

### Task 1: Registrar ambientes (documentos)

**Files:**
- Create: `docs/ambientes.md`
- Create: `docs/ambientes.json`

- [ ] **Step 1: Escrever `docs/ambientes.json`**

Campos por ambiente: `nome`, `host`, `commit`, `describe`, `tag`, `execucao` (como roda), `config`, `destino_backup`, `artefatos`, `observacoes`. Producao: commit `bda394c`, cron `0 22 * * * /home/isaac/projetos/agebackup/atualizar.sh`, config `/home/isaac/projetos/agebackup/agebackup.json`, destino `/home/isaac/bkps`, artefato local `dist/` = build `2f2dc6e` (marcar como defasado). Homologacao: ref `bda394c`, path `~/agebackup-homolog`, sem cron, sem credenciais.

- [ ] **Step 2: Escrever `docs/ambientes.md`**

Texto curto com as mesmas informacoes, secao "Producao (atual)" e "Homologacao (local)", e o comando de rebuild.

- [ ] **Step 3: Validar JSON**

Run: `python -m json.tool docs/ambientes.json >/dev/null && echo OK`
Expected: `OK`

### Task 2: Script de build de homologacao

**Files:**
- Create: `packaging/build-homolog.sh`

- [ ] **Step 1: Criar o script**

Assinatura: `build-homolog.sh [ref] [destino]` (padroes `bda394c`, `$HOME/agebackup-homolog`). Passos: `mkdir -p "$DEST/src" "$DEST/build"`; extrair `git archive --format=tar "$REF" | tar -x -C "$DEST/src"` (limpar `src` antes); para cada spec em `src/packaging/*.spec` rodar `uv run --no-sync pyinstaller --noconfirm --clean --distpath "$DEST" --workpath "$DEST/build" "$spec"` a partir de `$DEST/src`; gerar `"$DEST/SHA256SUMS"` com `sha256sum` dos 5 binarios; gerar `"$DEST/BUILD.md"` com ref, commit completo, data UTC, comando e hashes. `set -euo pipefail`.

- [ ] **Step 2: Tornar executavel e checar sintaxe**

Run: `chmod +x packaging/build-homolog.sh && bash -n packaging/build-homolog.sh && echo OK`
Expected: `OK`

### Task 3: Compilar a homologacao

**Files:**
- Create: `~/agebackup-homolog/` (fora do repo)

- [ ] **Step 1: Executar o build**

Run: `./packaging/build-homolog.sh bda394c "$HOME/agebackup-homolog"`
Expected: termina com os 5 binarios listados.

- [ ] **Step 2: Verificar os binarios**

Run: `for b in agebackup-gui agebackup-backup agebackup-setup agebackup-compactar agebackup-enviar; do "$HOME/agebackup-homolog/$b" --help >/tmp/${b}.out 2>&1 && echo "OK $b" || echo "FALHA $b"; done`
Expected: `OK` para os 5.

- [ ] **Step 3: Confirmar hashes**

Run: `cd ~/agebackup-homolog && sha256sum -c SHA256SUMS`
Expected: 5 linhas `OK`.

### Task 4: Config de homologacao isolada

**Files:**
- Create: `~/agebackup-homolog/agebackup.json`
- Create: `~/agebackup-homolog/dados/` (vazio)

- [ ] **Step 1: Gerar config de teste sem credenciais**

Criar com python (sem instalar nada): `Config()` + `backup.destination="$HOME/agebackup-homolog/dados"`, `backup.folder_id=""`, `backup.include_shared_drives=false`, `compactacao.destino="$HOME/agebackup-homolog/dados/compactados"`, `compactacao.prefixo="HOMOLOG"`, `logs.directory="logs"` (dentro do destino), `account.ask_reuse=false`, demais vazios. Gravar como JSON em `~/agebackup-homolog/agebackup.json` com permissao 600.

- [ ] **Step 2: Verificar isolamento**

Run: `python - <<'PY'\nimport json,os\nc=json.load(open(os.path.expanduser('~/agebackup-homolog/agebackup.json')))\nassert '/home/isaac/bkps' not in json.dumps(c)\nassert c['ftp']['senha_criptografada']==''\nassert c['account']['service_account_json_criptografado']==''\nassert c['account']['adc_json_criptografado']==''\nassert c['account']['service_account_key_path']==''\nprint('OK')\nPY`
Expected: `OK`

### Task 5: Commitar registro e publicar a tag de producao

**Files:**
- Stage: `docs/ambientes.md`, `docs/ambientes.json`, `packaging/build-homolog.sh`, `docs/superpowers/specs/2026-12-09-ambientes-producao-homologacao-design.md`, `docs/superpowers/plans/2026-12-09-ambientes-producao-homologacao.md`

- [ ] **Step 1: Conferir staging (apenas os arquivos do plano)**

Run: `git status -sb` e `git add -n <arquivos>` — garantir que nenhuma alteracao preexistente entra.

- [ ] **Step 2: Commit local**

Run: `git add docs/ambientes.md docs/ambientes.json packaging/build-homolog.sh docs/superpowers/specs/2026-12-09-ambientes-producao-homologacao-design.md docs/superpowers/plans/2026-12-09-ambientes-producao-homologacao.md && git commit -m "Registra ambientes de producao e homologacao"`

- [ ] **Step 3: Criar tag de producao em bda394c e publicar so a tag**

Run: `git tag -a producao-2026-12 bda394c -m "producao 2026-12" && git push origin refs/tags/producao-2026-12`
Expected: tag criada no remoto apontando para `bda394c` (confirmar com `git ls-remote --tags origin | grep producao-2026-12`). NAO fazer `git push` da branch.

- [ ] **Step 4: Verificacao final**

Run: `git show --name-only --oneline HEAD; echo ---; git ls-remote --tags origin | grep producao-2026-12; echo ---; echo "cron:"; crontab -l | grep agebackup; echo "---"; echo "bkps:"; ls -ld /home/isaac/bkps | awk '{print $1,$3,$4,$NF}'`
Expected: commit so com os arquivos do registro; tag no remoto; cron e bkps inalterados.
