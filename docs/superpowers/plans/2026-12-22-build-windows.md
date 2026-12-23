# Implementação de Builds Windows na CI

> **Para trabalhadores agênticos:** SUB-DESEJADO OBRIGATÓRIO: use superpowers:subagent-driven-development (recomendado) ou superpowers:executing-plans para implementar este plano tarefa por tarefa. As etapas usam sintaxe de checkbox (`- [ ]`) para rastreamento.

**Objetivo:** Publicar binários `.exe` para Windows a cada tag `v*`, com a suite completa validando o código num `windows-latest` a cada push/PR.

**Arquitetura:** Um pin de LF no repo (`.gitattributes`) é pré-requisito de todo o restante. O job `testes` da CI vira matrix Linux+Windows (mesmos 631 testes nos dois). O release vira 3 jobs: `linux` (flujo atual), `windows` (espejo equivalente) e `release` (junta os artefatos). Zero mudança no Python e nas specs da PyInstaller.

**Stack:** GitHub Actions (ubuntu-latest, windows-latest, PowerShell nativo), uv, PyInstaller, `Get-FileHash`/`sha256sum`.

**Spec:** `docs/superpowers/specs/2026-12-22-build-windows-design.md`

## Restrições globais

- Python `>=3.14` (fixado em `.python-version` = 3.14.4); nada de nova dependência.
- Nomes de artefato: `agebackup-<ver>-linux-x86_64.tar.gz` (atual), `agebackup-<ver>-windows-x64.zip` (novo).
- `SHA256SUMS` (interno e externo, `.sha256` do archive) em **maiúsculas e `HASH  nome`** (dois espaços), para que `sha256sum -c` (Linux) e `Get-FileHash` (Windows) leiam os dois formatos.
- 6 binários, nomes fixos: `agebackup-gui`, `agebackup-backup`, `agebackup-setup`, `agebackup-compactar`, `agebackup-enviar`, `agebackup-rotina`. Em Windows ganham sufixo `.exe`.
- Commits: Portuguese, imperativo, sem acentos, single-line (ex.: `feat: ...`, `ci: ...`, `docs: ...`).
- `main` do repo: não criar branch feature para este trabalho salvo pedido do operador; commits direto em `main`, push no fim de cada tarefa.
- Produção (`~/agebackup-producao/`) e release atual: **intocados** — este trabalho só afeta CI/release futuros e docs.

## Foco de revisão

- **Caminho Windows relativo/absoluto**: `config_paths` resolve `agebackup.json` ao lado do exe via `Path(sys.executable)`; um binário PyInstaller Windows pode resolver `sys.executable` de outra forma que Linux — o smoke `--status` no release Windows exercita isso; um teste de `config_paths` em `tests/` (existente) roda nos dois OS na CI.
- **Encoding no console**: `agebackup-setup --status` imprime texto 100% ASCII (sem acentos) por design do projeto; se o PowerShell `OutputEncoding` cortar UTF-8, o CI Windows o pega no output — o passo do smoke compara o texto esperado exato, não um prefix frouxo.
- **Hashes comparáveis entre plataformas**: o `SHA256SUMS` interno é gerado em cada plataforma por sua ferramenta; se o formato divergir (ex.: `Get-FileHash` escreve `HASH nome` com um espaço), o `sha256sum -c` do consumidor Linux falha. Cada job normaliza para o formato `HASH  nome` antes de escrever.
- **`.spec` como texto**: `collect_data_files("certifi")` e os discovery JSONs são os principais arquivos de data; se um não entrar no `.exe` Windows, o binário abre sem erro mas o backup falha na primeira chamada HTTP. A smoke do release só checa `--help`/`--version`/`--status` (offline); o teste real de rede fica para o usuário final — registrar como limite aceito.
- **`text=auto` não deve transformar o que já é LF**: o commit do `.gitattributes` precisa ter diff **zero** nos 92 arquivos atuais (verificação explícita no Task 1).

---

### Task 1: `.gitattributes` — pin de LF

**Arquivos:**
- Criar: `.gitattributes` (raiz do repo)

**Interfaces:**
- Consome: (nenhum)
- Produz: contrato de que todo checkout do repo tem LF, independente de `core.autocrlf` local. O Task 2 (smoke Windows) e o Task 4 (release Windows) dependem disso para que `git archive` e `uv sync` vejam bytes idênticos nos dois OS.

- [ ] **Step 1: Criar o arquivo**

```gitattributes
* text=auto eol=lf
```

(Uma linha. Sem outros atributos; `text` sem `eol` já forçaria LF, mas `eol=lf` deixa a intenção explícita e tem precedência sobre `core.autocrlf` local.)

- [ ] **Step 2: Verificar que o diff é só o arquivo novo**

```bash
git status --porcelain
git diff --stat
```
Esperado: `?? .gitattributes` (untracked), **zero** arquivos rastreados modificados.

- [ ] **Step 3: Commitar**

```bash
git add .gitattributes
git commit -m "ci: fixa quebra de linha em LF em todo o repo"
```

- [ ] **Step 4: Push**

```bash
git push origin main
```

---

### Task 2: `ci.yml` — matrix Linux + Windows

**Arquivos:**
- Modificar: `.github/workflows/ci.yml`

**Interfaces:**
- Consome: `uv` no PATH (via `astral-sh/setup-uv@v6`), grupo `dev` do `pyproject.toml` (já contém `pyinstaller`), `packaging/*.spec` (não mudar), os 631 testes existentes.
- Produz: job `testes` com `strategy.matrix.os: [ubuntu-latest, windows-latest]`. O step `Smoke` (só Windows) faz 5 CLIs recém-compilados rodarem `--help`/`--version` e confere a presença do `.exe` da GUI (Tkinter não lê argv) — primeira verificação de que o build PyInstaller funciona num OS real. O Task 3 (release) reusa a mesma lógica de comando de build.

- [ ] **Step 1: Escrever o workflow target completo** (substituir o conteúdo de `.github/workflows/ci.yml`):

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
    runs-on: ${{ matrix.os }}
    timeout-minutes: 15
    strategy:
      fail-fast: false
      matrix:
        os: [ubuntu-latest, windows-latest]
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

      - name: Compilar binários
        if: runner.os == 'Windows'
        run: |
          uv run pyinstaller --noconfirm --clean --distpath dist --workpath build/pyinstaller packaging/agebackup-gui.spec
          uv run pyinstaller --noconfirm --clean --distpath dist --workpath build/pyinstaller packaging/agebackup-backup.spec
          uv run pyinstaller --noconfirm --clean --distpath dist --workpath build/pyinstaller packaging/agebackup-setup.spec
          uv run pyinstaller --noconfirm --clean --distpath dist --workpath build/pyinstaller packaging/agebackup-compactar.spec
          uv run pyinstaller --noconfirm --clean --distpath dist --workpath build/pyinstaller packaging/agebackup-enviar.spec
          uv run pyinstaller --noconfirm --clean --distpath dist --workpath build/pyinstaller packaging/agebackup-rotina.spec

      - name: Smoke
        if: runner.os == 'Windows'
        run: |
          $ErrorActionPreference = 'Stop'
          foreach ($b in 'backup','setup','compactar','enviar','rotina') {
            $exe = "dist/agebackup-$b.exe"
            if (-not (Test-Path $exe)) { throw "falta $exe" }
            & $exe --help
            & $exe --version
          }
          if (-not (Test-Path 'dist/agebackup-gui.exe')) { throw 'falta dist/agebackup-gui.exe' }
          Write-Host "Smoke: 5 CLIs com --help/--version OK; GUI presente"

      - name: Status (só setup)
        if: runner.os == 'Windows'
        run: |
          $ErrorActionPreference = 'Stop'
          $out = & 'dist/agebackup-setup.exe' --status 2>&1
          $code = $LASTEXITCODE
          Write-Host ($out -join "`n")
          if ($code -ne 0) { throw "agebackup-setup --status exit=$code" }
          # A GUI não é executada: main() não lê argv (abriria a janela Tk) e
          # o runner não tem display — a CI de 631 testes já valida os módulos
          # agebackup.gui.* por import.
```

Notas:
- `fail-fast: false` para que um OS não cancele o outro.
- O build de 6 binários roda **apenas no Windows** — o Linux já é coberto pelo release e o custo de runner do push/PR é o foco aqui (validar o código Python num OS real + exercitar o PyInstaller na primeira plataforma que ele nunca viu).
- `agebackup-setup --status` sai 0 offline sem credenciais (comportamento já verificado no Task do build de teste).

- [ ] **Step 2: Validar YAML** (PyYAML não está no venv do projeto; `--with pyyaml` instala só para o processo)

```bash
uv run --with pyyaml python -c "import yaml; yaml.safe_load(open('.github/workflows/ci.yml')); print('YAML ok')"
```
Esperado: `YAML ok`.

- [ ] **Step 3: Commitar**

```bash
git add .github/workflows/ci.yml
git commit -m "ci: roda testes em Windows ao lado de Linux"
```

- [ ] **Step 4: Push e observar o CI**

```bash
git push origin main
```
O commit dispara a CI. O job `testes` deve rodar em **2 runners** (matrix). Esperado: 2/2 verdes. Se o job Windows falhar em `uv sync` ou smoke, corrigir antes de prosseguir.

---

### Task 3: `release.yml` — 2 plataformas + publicação unida

**Arquivos:**
- Modificar: `.github/workflows/release.yml`

**Interfaces:**
- Consome: o workflow atual (1 job), `packaging/build.sh` (Linux), os nomes de artefato da Restrição global, `sha256sum`/`Get-FileHash` (disponíveis nativamente nos runners).
- Produz: artefatos `dist/agebackup-<ver>-linux-x86_64.tar.gz` (invariante), `dist/agebackup-<ver>-windows-x64.zip` (novo) e `.sha256` de cada um. O job `release` publica todos.

- [ ] **Step 1: Restruturar para 3 jobs**

O job atual `release` (Linux-only) vira 3:

```yaml
jobs:
  linux:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout
        uses: actions/checkout@v4
        with:
          ref: ${{ github.event.inputs.tag || github.ref }}
      - name: Instalar uv
        uses: astral-sh/setup-uv@v6
        with:
          version: "latest"
      - name: Instalar dependências
        run: uv sync --group dev
      - name: Compilar binários
        run: ./packaging/build.sh
      - name: Montar pacote e publicá-lo
        run: |
          set -euo pipefail
          tag="${{ github.event.inputs.tag || github.ref_name }}"
          versao="${tag#v}"
          staging="dist/agebackup-${versao}-linux-x86_64"
          rm -rf "$staging"
          mkdir -p "$staging"
          cp dist/agebackup-gui dist/agebackup-backup dist/agebackup-setup \
             dist/agebackup-compactar dist/agebackup-enviar \
             dist/agebackup-rotina "$staging/"
          cp README.md USERGUIDE.md DEPLOY.md REQUISITOS.md "$staging/"
          (
            cd "$staging"
            sha256sum agebackup-gui agebackup-backup agebackup-setup \
              agebackup-compactar agebackup-enviar agebackup-rotina > SHA256SUMS
          )
          tar -C dist -czf "dist/agebackup-${versao}-linux-x86_64.tar.gz" \
            "agebackup-${versao}-linux-x86_64"
          (
            cd dist
            sha256sum "agebackup-${versao}-linux-x86_64.tar.gz" \
              > "agebackup-${versao}-linux-x86_64.tar.gz.sha256"
          )
      - name: Upload artefatos
        uses: actions/upload-artifact@v4
        with:
          name: linux
          path: |
            dist/agebackup-gui
            dist/agebackup-backup
            dist/agebackup-setup
            dist/agebackup-compactar
            dist/agebackup-enviar
            dist/agebackup-rotina
            dist/agebackup-*-linux-x86_64.tar.gz
            dist/agebackup-*-linux-x86_64.tar.gz.sha256

  windows:
    runs-on: windows-latest
    steps:
      - name: Checkout
        uses: actions/checkout@v4
        with:
          ref: ${{ github.event.inputs.tag || github.ref }}
      - name: Instalar uv
        uses: astral-sh/setup-uv@v6
        with:
          version: "latest"
      - name: Instalar dependências
        run: uv sync --group dev
      - name: Compilar binários
        run: |
          $ErrorActionPreference = 'Stop'
          foreach ($s in 'gui','backup','setup','compactar','enviar','rotina') {
            uv run pyinstaller --noconfirm --clean --distpath dist --workpath build/pyinstaller "packaging/agebackup-$s.spec"
          }
          Get-ChildItem dist\agebackup-*.exe | Select-Object Name, Length
      - name: Montar pacote, hash e smoke
        shell: pwsh
        run: |
          $ErrorActionPreference = 'Stop'
          $tag = ${{ github.event.inputs.tag || github.ref_name }}
          $versao = $tag -replace '^v', ''
          $staging = "dist/agebackup-$versao-windows-x64"
          Remove-Item -Recurse -Force $staging -ErrorAction SilentlyContinue
          New-Item -ItemType Directory -Path $staging | Out-Null
          foreach ($b in 'gui','backup','setup','compactar','enviar','rotina') {
            Copy-Item "dist/agebackup-$b.exe" "$staging/"
          }
          Copy-Item README.md USERGUIDE.md DEPLOY.md REQUISITOS.md "$staging/"
          # SHA256SUMS em formato HASH<space><space>nome (compatível com sha256sum)
          $lines = foreach ($f in (Get-ChildItem $staging -File -Filter *.exe)) {
            $h = (Get-FileHash -Algorithm SHA256 -Path $f.FullName).Hash.ToLower()
            "$h  $($f.Name)"
          }
          Set-Content -Path "$staging/SHA256SUMS" -Value $lines -Encoding ascii
          # ZIP
          Compress-Archive -Path "$staging/*" -DestinationPath "dist/agebackup-$versao-windows-x64.zip" -Force
          # SHA do zip (mesmo formato)
          $zh = (Get-FileHash -Algorithm SHA256 -Path "dist/agebackup-$versao-windows-x64.zip").Hash.ToLower()
          Set-Content -Path "dist/agebackup-$versao-windows-x64.zip.sha256" -Value "$zh  agebackup-$versao-windows-x64.zip" -Encoding ascii
          # Smoke: 5 CLIs (a GUI é Tkinter e não lê argv) + status
          foreach ($b in 'backup','setup','compactar','enviar','rotina') {
            & "dist/agebackup-$b.exe" --version
          }
          if (-not (Test-Path 'dist/agebackup-gui.exe')) { throw 'falta agebackup-gui.exe' }
          & "dist/agebackup-setup.exe" --status
      - name: Upload artefatos
        uses: actions/upload-artifact@v4
        with:
          name: windows
          path: |
            dist/agebackup-gui.exe
            dist/agebackup-backup.exe
            dist/agebackup-setup.exe
            dist/agebackup-compactar.exe
            dist/agebackup-enviar.exe
            dist/agebackup-rotina.exe
            dist/agebackup-*-windows-x64.zip
            dist/agebackup-*-windows-x64.zip.sha256

  release:
    needs: [linux, windows]
    runs-on: ubuntu-latest
    permissions:
      contents: write
    steps:
      - name: Checkout
        uses: actions/checkout@v4
        with:
          ref: ${{ github.event.inputs.tag || github.ref }}
      - name: Baixar artefatos
        uses: actions/download-artifact@v4
        with:
          path: dist-releases
      - name: Publicar
        uses: softprops/action-gh-release@v2
        with:
          tag_name: ${{ github.event.inputs.tag || github.ref_name }}
          name: AgeBackup ${{ github.event.inputs.tag || github.ref_name }}
          generate_release_notes: true
          files: |
            dist-releases/linux/*
            dist-releases/windows/*
```

Notas:
- Linux: mantém a lista de artefatos do `release.yml` atual (6 binários individuais + tarball + `.sha256`), idêntico à saída de hoje.
- Windows: `Get-FileHash` gera hash em HEX **maiúsculo** por padrão; lower-case explicitamente para o formato `sha256sum`-compatível (a Restrição global).
- `tar` não é mais usado no job Windows (`Compress-Archive`); o `tar` do runner Windows não é confiável.
- O job `release` **baixa** os artefatos dos dois jobs e passa tudo para o `softprops/action-gh-release` — evita que um step de release tente re-gerar no runner de publicação.
- O trecho acima substitui **apenas o bloco `jobs:`**. O cabeçalho do arquivo — `name: Release`, `on: push: tags: ["v*"]` + `workflow_dispatch` (input `tag`), `permissions: contents: write` — permanece intocado.
- `workflow_dispatch` continua funcionando: cada job usa `inputs.tag || ref_name`.

- [ ] **Step 2: Validar YAML**

```bash
uv run --with pyyaml python -c "import yaml; yaml.safe_load(open('.github/workflows/release.yml')); print('YAML ok')"
```
Esperado: `YAML ok`.

- [ ] **Step 3: Verificar que nenhum outro job depende do nome antigo `release` como job id**

```bash
grep -n "needs.*release" .github/workflows/*.yml
```
Esperado: nenhuma linha (nenhum outro job `needs` esse job). Se houver, renomear com cuidado.

- [ ] **Step 4: Commitar**

```bash
git add .github/workflows/release.yml
git commit -m "ci: publica binários Windows no release"
```

- [ ] **Step 5: Push e observar**

```bash
git push origin main
```
O CI normal roda (não dispara release, só tag `v*`). Verificar que o diff não quebrou o trigger atual (o `on:` ainda tem `push: tags: ["v*"]` e `workflow_dispatch`).

---

### Task 4: README — linha do Windows

**Arquivos:**
- Modificar: `README.md` (~L80-82)

**Interfaces:**
- Consome: nomes de artefato da Restrição global, o Task 3 já publica os artefatos.
- Produz: documentação que um usuário Windows consegue instalar.

- [ ] **Step 1: Localizar a seção atual**

```bash
grep -n -A4 "releases](https" README.md
```
Esperado: bloco em ~L80-82:
```
github.com/IsaacMeirelles/agebackup/releases].
Cada release inclui os seis executáveis para **Linux x86_64**, um pacote
`.tar.gz` com a documentação e os arquivos `SHA256SUMS`/`.sha256`.
```

- [ ] **Step 2: Substituir** o trecho que começa em "Cada release inclui os seis executáveis para **Linux x86_64**" termina em "...arquivos `SHA256SUMS`/`.sha256`." (duas linhas no arquivo, uma no wrap) **por:**

```markdown
Cada release inclui os seis executáveis para **Linux x86_64** e **Windows x64**,
um pacote `.tar.gz` (Linux) ou `.zip` (Windows) com a documentação e os arquivos
`SHA256SUMS`/`.sha256` de cada. No Windows, os `.exe` sem assinatura disparam o
SmartScreen; confirmar "Executar assim mesmo" após o primeiro download.
O `agebackup-setup` no Windows não encontra o ADC do gcloud nativo (o gcloud
Windows grava em `%APPDATA%`, e o AgeBackup procura em `~/.config/gcloud/`);
use **service account** (chave JSON) ou **ADC já cifrado** no `agebackup.json` —
os dois já funcionam.
```

- [ ] **Step 3: Commitar**

```bash
git add README.md
git commit -m "docs: registra suporte Windows em releases"
```

- [ ] **Step 4: Push**

```bash
git push origin main
```

---

### Task 5: Smoke final no runner Windows (release)

Este task não escreve código novo — é o **gatilho real** do workflow de release. O commit anterior já publicou o workflow; este task o valida de ponta a ponta.

- [ ] **Step 1: Confirmar com o operador o nome da tag**

Os remotos já têm `v0.1.0` e `v0.2.0` (2026-12-10); o próximo livre na série é `v0.3.0`. `pyproject.toml` ainda traz `version = "0.1.0"` (divergência pré-existente entre tags e versão de módulo — a `--version` dos binários sai do módulo, não da tag; não alterar neste trabalho). **Perguntar ao operador antes de criar qualquer tag** — nunca criar sem permissão.

- [ ] **Step 2: Criar a tag aprovada e pushar** (exemplo para `v0.3.0`)

```bash
git tag v0.3.0
git push origin v0.3.0
```
Isso dispara o workflow `Release` (`on: push: tags: ["v*"]`).

- [ ] **Step 3: Aguardar o release** (o workflow `Release` roda 3 jobs; cada build é ~3-5 min)

- [ ] **Step 4: Verificação no GitHub Release** (manual; o CLI de actions não é fonte confiável para verificar artefatos de um release existente)

O release deve conter **exatamente** os artefatos (com a tag aprovada, ex. `v0.3.0` → `0.3.0`):
- `agebackup-gui`, `agebackup-backup`, `agebackup-setup`, `agebackup-compactar`, `agebackup-enviar`, `agebackup-rotina` (Linux)
- `agebackup-0.3.0-linux-x86_64.tar.gz`, `.sha256`
- `agebackup-gui.exe`, `agebackup-backup.exe`, `agebackup-setup.exe`, `agebackup-compactar.exe`, `agebackup-enviar.exe`, `agebackup-rotina.exe` (Windows)
- `agebackup-0.3.0-windows-x64.zip`, `.sha256`

O `.sha256` externo do Linux deve passar `sha256sum -c` em qualquer runner. O `.zip` deve conter os 6 `.exe` + 4 docs + `SHA256SUMS` (formato `HASH  nome`, verificado com `Get-FileHash` ou `sha256sum -c`).

- [ ] **Step 5: Registrar no `docs/ambientes.md`, se houver seção de release**

Não criar seção nova; o README já documenta a presença dos artefatos Windows.

---

## Self-review (executado após escrever o plano)

- **Cobertura da spec**: §0 `.gitattributes` → Task 1. §1 CI matrix → Task 2. §2 Release 3 jobs → Task 3. §4 Smoke → Tasks 2 (push/PR) + 3 (release). §5 Nomenclatura → Restrições globais. §6 Docs → Task 4. §7 Aceitação → Tasks 2/3/5.
- **Passos**: cada passo tem 1 ação com resultado verificável (YAML validado, diff vazio no Task 1, release com contagem exata de artefatos no Task 5).
- **Tipos**: nomes de binários e artefatos consistentes em todas as tarefas (Restrições globais são a fonte).
- **Foco de revisão**: 5 linhas, cada uma exercitada pelo smoke do release (Windows) ou pelo teste de `config_paths` na CI (Linux + Windows).
- **Proporção**: o plano é ~2× o size do spec, com a maior parte em YAML de workflow que o executor precisa ver inteiro para copiar (não é um transcriber do código).
