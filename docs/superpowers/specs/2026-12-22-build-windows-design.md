# Design: builds de AgeBackup para Windows na CI

- Data: 2026-12-22
- Status: rascunho (aguardando aprovação)
- Escopo: gerar e publicar binários `.exe` para Windows a partir de tags `v*`,
  manter a suite de testes rodando em `windows-latest` a cada push/PR, sem
  alterar o fluxo Linux existente.

## Objetivo

Tornar o Windows um alvo de release de primeira classe: cada tag `v*` produz um
Release GitHub com **Linux x86_64** e **Windows x64 (arm64 em `v*` futuro, se
necessário — fora de escopo)**; a suite de testes validando o código num
Windows real a cada push/PR.

Fora de escopo: assinatura de código do Windows (fora do GitHub Actions com
certificadora), instaladores `.msi`, macOS, cross-compile (PyInstaller não suporta).

## Restrição central

PyInstaller não faz cross-compile. Build Windows **precisa** rodar num runner
Windows → GitHub Actions `windows-latest` (x64, gratuito no repositório,
`ubuntu-latest` já é usado hoje com o mesmo custo relativo).

## Arquitetura

### 0. `.gitattributes` — pin de LF em todo o repositório (pré-requisito)

- Estado verificado: arquivo inexistente; 92 arquivos rastreados, todos puros LF.
- Conteúdo (inteiro):
  ```gitattributes
  # Quebra de linha única em todo o repo e em todo checkout (Linux e Windows)
  * text=auto eol=lf
  ```
- Por quê: sem pin, o checkout depende do `core.autocrlf` de cada máquina; os
  runners Windows do GitHub Actions rodam com `autocrlf=true` por padrão, e um
  commit vindo de um Windows com CRLF quebraria o fluxo Linux
  (`git archive` → `.sh` CRLF → `bad interpreter`). `eol=lf` tem precedência
  sobre o `core.autocrlf` local; `text=auto` protege binários futuros.
- Entra **antes** do primeiro checkout Windows na CI. Diff real: só o arquivo
  novo (nada muda nos 92 arquivos atuais, já LF).

### 1. `ci.yml` — matrix Linux + Windows

O job `testes` vira matrix `os: [ubuntu-latest, windows-latest]`, mantendo
`concurrency` e `timeout-minutes`:

- `Checkout` → `actions/checkout@v4`
- `Instalar uv` → `astral-sh/setup-uv@v6` (tem suporte nativo a Windows)
- `Instalar dependências` → `uv sync --group dev` (shell PowerShell nativo;
  PyInstaller para Windows já está no grupo dev, nada novo a declarar)
- `Ruff` / `Black` → `uv run ...` idêntico
- `Pytest` → `uv run python -m pytest -q` — **mesmos 631 testes**, nenhuma
  adição específica de Windows
- `Smoke (Windows only)` → step com `if: runner.os == 'Windows'` que compila um
  binário (`agebackup-setup`, o que exercita `argumentos`, `config_paths`,
  `crypto_ftp` via import) e roda os três checks offline descritos em §4

### 2. `release.yml` — 2 jobs de plataforma + 1 de publicação

```
linux    (runs-on: ubuntu-latest)   → dist/agebackup-*-linux-x86_64.tar.gz + .sha256
windows  (runs-on: windows-latest)  → dist/agebackup-*-windows-x64.zip    + .sha256
release (needs: [linux, windows])   → softprops/action-gh-release com todos os artefatos
```

- O job `windows` espelha o fluxo do `linux` (hoje monolítico): `uv sync --group
  dev` → build via PowerShell → estágio → `SHA256SUMS` via `Get-FileHash` →
  `.zip` via tar (presente em Win10+) → `.sha256` do archive.
- `workflow_dispatch` (input `tag`) continua funcionando: os dois jobs checam
  `ref: inputs.tag || ref_name`.
- O job `release` não muda de lógica, só ganha os artefatos Windows na lista de
  `files:` (padrão `dist/agebackup-*-windows-x64.zip` + `.sha256`).
- **Sem codeowners/labels de proteção**: release permanece manual por tag `v*`
  ou dispatch.

### 3. Specs PyInstaller — zero mudanças

- 5 CLIs: `console=True` → `agebackup-<nome>.exe` com console, idênticos à UX
  Linux (logs, stdout, `--help`).
- GUI: `console=False` → janela Tk, nada a mexer.
- As specs usam `Path`/`collect_data_files` — já portável.
- **Risco conhecido, mitigado na CI**: `config.py` define
  `ADC_FILE = ~/.config/gcloud/...` (caminho POSIX). No Windows nativo o gcloud
  grava em `APPDATA` → o botão "Importar ADC do gcloud" não achará a credencial
  externa. Isso **não afeta** o backup (service account e ADC cifrado no
  `agebackup.json` funcionam) nem os testes. Registrar como limite documentado,
  corrigir em trabalho futuro se houver adoção real de Windows.

### 4. Smoke test Windows (o que "valida" no runner)

Sem display de GUI no runner e sem credenciais, o mínimo honrado é:

1. `agebackup-setup --help` → lista opções (parser OK)
2. `agebackup-setup --version` → `0.1.0`
3. `agebackup-setup --status` → sai `0` offline sem credenciais
   (lê `agebackup.json` ao lado do exe via `config_paths`, mesmo sem credencial)
4. `Test-Path agebackup-backup.exe` etc. → os 7 artefatos existem (6 CLIs + GUI)

Executados **após o build no CI de push/PR** (1 binário, barata) e **antes do
artefato no release** (6 binários, completo).

### 5. Padrões de nomenclatura

| Item | Linux (atual) | Windows (novo) |
| --- | --- | --- |
| Nome do arquivo | `agebackup-<ver>-linux-x86_64.tar.gz` | `agebackup-<ver>-windows-x64.zip` |
| Conteúdo | 6 executáveis + docs + `SHA256SUMS` | 6 `.exe` + docs + `SHA256SUMS` |
| Hash do archive | `.tar.gz.sha256` (uma linha + nome) | `.zip.sha256` (mesma forma) |
| `SHA256SUMS` interno | `sha256sum` format | `Get-FileHash` (formato compatível em hash; sufixo de hash pode variar — normalizar para `HASH  nome`) |

## Documentação a atualizar

- `README.md` ~L80-82: "Cada release inclui os seis executáveis para **Linux
  x86_64**" → incluir Windows (instruções: baixar `.zip`, extrair, `agebackup-setup`
  uma vez por conta, ativar `agebackup-rotina` via Task Scheduler).
- `DEPLOY.md` (se existir seção de release): idem, breve.
- Nada em `REQUISITOS.md`/`USERGUIDE.md` (fluxo de uso idêntico).

## Critérios de aceitação

1. Push em `main` → CI: 2 jobs `testes` (ubuntu + windows), ambos verdes,
   631/631 em cada, `concurrency` preservado.
2. Tag `v0.1.0` (ou dispatch manual) → Release GitHub com **8 artefatos**:
   tarball Linux + `.sha256`, tarballs de 6 executáveis separados (manter o
   comportamento atual), zip Windows + `.sha256`.
   *(Nota: o `files:` atual do `release.yml` também anexa os 6 executáveis
   Linux individuais — isso continua; ganhamos apenas os 2 artefatos Windows.)*
3. `sha256sum -c` no conteúdo do zip (via `Get-FileHash` no Windows) passa.
4. Os 3 checks de smoke passam no release Windows.
5. `docs/ambientes.md` não muda (produção segue Linux-only, sem promoção
   Windows).

## Decisões registradas

- Multiplataforma na CI a cada push (não só no release) — decisão do dono.
- Smoke test mínimo nos runners — não há UI nem rede para exercitar além disso.
- Caminho `ADC_FILE` POSIX: fora de escopo (limitação documentada).
- Sem assinatura de código: `.exe` sem assinatura dispara SmartScreen;
  documentar no README como passo manual.

## Riscos / aberturas

- **Primeiro build Windows real**: hooks de data-file e hiddenimports podem
  precisar de ajuste fino (`collect_data_files` para certifi/Google API). A
  smoke de `--help/--version` puxa a maior parte disso; a suite de 631 testes
  roda **antes** do build no mesmo runner, então regressões no código Python
  aparecem primeiro.
- **`Get-FileHash` vs `sha256sum` format**: padronizar a forma
  `<hash em maiúsculas>  <nome>` para que ambas as plataformas se leiam com as
  ferramentas de cada uma (ou documentar apenas que `Get-FileHash` é o
  verificador no Windows).
- Runner Windows é x64 — alinha com `windows-x64` sem surpresas.
