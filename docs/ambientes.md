# Ambientes

Registro dos ambientes do AgeBackup. A versão legível por scripts está em
[`ambientes.json`](ambientes.json).

## Produção (atual)

O que roda hoje no WSL deste usuário:

| Item | Valor |
| --- | --- |
| Código | working tree de `main` em `/home/isaac/projetos/agebackup`, limpo no commit de código `621cb32` (tag `producao-2026-12-2`); commits posteriores são só documentação |
| Commit-base | `621cb32` (8 commits à frente do `origin/main`, não publicado) |
| Execução | cron `0 22 * * *` → `/home/isaac/projetos/agebackup/atualizar.sh` |
| Etapas | `backup → compactar → enviar`, com `flock` para evitar execução simultânea |
| Configuração | `/home/isaac/projetos/agebackup/agebackup.json` |
| Destino local | `/home/isaac/bkps` |
| Compactação | `/mnt/c/backups` |
| Envio | FTP Hetzner (credenciais cifradas no `agebackup.json`) |
| Artefatos | `dist/` — build de `2f2dc6e` (23/out), **defasado e não usado pelo cron** |
| Tag | `producao-2026-12-2` no commit `621cb32`; a tag anterior `producao-2026-12` marca `bda394c` |

> O cron executa `uv run` a partir do working tree. Com a árvore limpa, a
> produção é exatamente `621cb32`; novas alterações não commitadas entram no
> próximo horário agendado. Não há etapa automática de homologação antes disso.

## Homologação (local)

Ambiente separado para compilar e validar o código antes de promover:

| Item | Valor |
| --- | --- |
| Diretório | `~/agebackup-homolog/` |
| Código | `git archive` da tag `producao-2026-12-2` (`621cb32`), árvore limpa e reproduzível |
| Execução | manual (sem cron) |
| Configuração | `~/agebackup-homolog/agebackup.json` — sem credenciais reais |
| Destino | `~/agebackup-homolog/dados` |
| Logs | `~/agebackup-homolog/dados/logs` (dentro do destino, como o app exige) |
| Binários | `~/agebackup-homolog/` (5 executáveis PyInstaller, junto da config) |
| Hashes | `~/agebackup-homolog/SHA256SUMS` |
| Build | `~/agebackup-homolog/BUILD.md` (commit, data e comando) |

O ambiente de homologação **não** acessa o Google Drive, o FTP, `/home/isaac/bkps`
nem o cron de produção.

### Recompilar a homologação

```bash
./packaging/build-homolog.sh producao-2026-12-2 "$HOME/agebackup-homolog"
```

O primeiro argumento é a referência Git a compilar (padrão: `HEAD`, o commit
atual; alterações não commitadas ficam de fora); o segundo, o diretório de
destino (padrão: `~/agebackup-homolog`). O script não instala nada: usa o
`.venv` e o PyInstaller já presentes no projeto.

### Promover para produção

A promoção ainda é manual: revisar o resultado em `~/agebackup-homolog`,
commitar as alterações desejadas em `main`, atualizar este registro e, se
necessário, recompilar `dist/` com `./packaging/build.sh`.
