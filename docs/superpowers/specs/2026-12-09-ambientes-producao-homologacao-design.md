# Ambientes: producao e homologacao

Desenho curto aprovado antes da implementacao (skill `brainstorming`).

## Intencao

Formalizar o ambiente atual como **producao** e criar um ambiente local de
**homologacao** com compilacao propria, isolado dos dados e credenciais de
producao, registrando os dois para uso futuro.

## Objetivos

- Registrar a producao (codigo, execucao, config, destino, artefatos) em
  formato legivel por pessoas e por scripts.
- Criar `~/agebackup-homolog/` com os 5 binarios compilados de `bda394c`,
  config de teste propria, dados e logs separados.
- Deixar o build reproduzivel e auditavel (commit, data, hashes, comando).
- Nao alterar a producao: cron, `agebackup.json`, `/home/isaac/bkps` e FTP
  permanecem intocados.

## Nao-objetivos

- Nao instalar nada: usa o `.venv` e o PyInstaller ja existentes (`--no-sync`).
- Nao promover a homologacao a producao.
- Nao executar backup real na homologacao (sem credenciais reais).
- Nao commitar as 38 alteracoes pendentes do working tree.

## Restricoes

- `bda394c` (producao) esta 1 commit a frente do `origin/main`; publicar a
  branch agora levaria esse commit junto, entao so a tag sera enviada.
- Convencao do repositorio: portugues, sem acentos, commit em linha unica.
- `dist/` (build `2f2dc6e`) permanece intocado.

## Abordagem escolhida

- Compilar a homologacao a partir de `git archive bda394c` (arvore limpa e
  reproduzivel) em `~/agebackup-homolog/src`, usando o PyInstaller do `.venv`,
  com `--distpath ~/agebackup-homolog` e `--workpath ~/agebackup-homolog/build`.
- Alternativas descartadas: working tree atual (nao reproduzivel, 38 alteracoes
  nao revisadas) e `origin/main` (nao e o codigo em producao).
- Registro: `docs/ambientes.md` + `docs/ambientes.json` + tag anotada
  `producao-2026-12` no commit `bda394c`.

## Desenho

```
~/agebackup-homolog/
├── agebackup-gui ... agebackup-enviar   # 5 executaveis
├── SHA256SUMS
├── agebackup.json  # config de teste, sem credenciais
├── src/            # git archive de bda394c (sem .git)
├── build/          # intermediarios do PyInstaller (descartavel)
├── dados/          # destino de backup de teste (logs em dados/logs)
└── BUILD.md        # commit, data, hashes e comando de build
```

- `agebackup.json` de homologacao: `Config()` padrao com
  `backup.destination=~/agebackup-homolog/dados`, `folder_id` vazio,
  `include_shared_drives=false`, `compactacao.destino=~/agebackup-homolog/dados/compactados`,
  `compactacao.prefixo=HOMOLOG`, sem FTP e sem caminho de chave.
- Script `packaging/build-homolog.sh`: recebe ref (padrao `bda394c`) e destino
  (padrao `~/agebackup-homolog`); faz `git archive`, compila os 5 specs,
  grava `SHA256SUMS` e `BUILD.md`.
- `docs/ambientes.json` registra, por ambiente: nome, host, commit/describe,
  execucao, config, destino, artefatos e tag.
- Um commit local `Registra ambientes de producao e homologacao` com os dois
  documentos e o script. A tag `producao-2026-12` e enviada ao origin; a branch
  `main` nao e enviada.

## Criterios de sucesso

- `docs/ambientes.json` valido, com os dois ambientes e caminhos corretos.
- `~/agebackup-homolog/bin/` com 5 executaveis; `--help` responde em cada um.
- Hashes em `SHA256SUMS`/`BUILD.md`; nenhuma credencial de producao nos arquivos.
- Cron, config e `/home/isaac/bkps` inalterados.
- Tag `producao-2026-12` no origin apontando para `bda394c`.

## Decisoes deixadas ao construtor

- Campos exatos do JSON, dentro do schema acima.
- Texto do `BUILD.md`.
