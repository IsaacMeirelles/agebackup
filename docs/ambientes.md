# Ambientes

Registro dos ambientes do AgeBackup. A versão legível por scripts está em
[`ambientes.json`](ambientes.json).

## Desenvolvimento

| Item | Valor |
| --- | --- |
| Código | `~/projetos/agebackup` (repo git, branch `main`) |
| Papel | onde o código é alterado e versionado; **não é** a pasta executada pelo cron |

## Produção

Pasta dedicada, isolada do desenvolvimento. O cron executa os binários daqui.

| Item | Valor |
| --- | --- |
| Diretório | `~/agebackup-producao/` |
| Execução | cron `0 22 * * *` → `/home/isaac/agebackup-producao/atualizar.sh` |
| Etapas | `backup → compactar → enviar` (binários locais, sem uv/Python), com `flock` |
| Configuração | `/home/isaac/agebackup-producao/agebackup.json` (+ `.agebackup-ftp.key`) |
| Destino local | `/home/isaac/bkps` |
| Compactação | `/mnt/c/backups` |
| Envio | FTP Hetzner (credenciais cifradas no `agebackup.json`) |
| Artefatos | binários PyInstaller do build da tag `producao-2026-12-3` (`34c8642`), copiados de `~/agebackup-teste/` |
| Rollback | binários anteriores (`621cb32`) em `~/agebackup-producao/.anterior-621cb32/` (o rollback da promoção anterior segue em `.anterior-2f2dc6e/`) |

> O cron **não** usa `~/projetos/agebackup` nem `uv`. A promoção é manual e
> sempre passa pelo ambiente de teste (veja abaixo); o `agebackup.json` e o
> `.agebackup-ftp.key` existentes são mantidos.

## Teste (local)

Ambiente separado para compilar e validar o código antes de promover:

| Item | Valor |
| --- | --- |
| Diretório | `~/agebackup-teste/` |
| Código | `git archive HEAD` (`62763d0` — tag `producao-2026-12-4`: roadmap completo, backup paralelo, rotina com destinos FTP e suite real opt-in), árvore limpa e reproduzível |
| Execução | manual (sem cron) |
| Configuração | `~/agebackup-teste/agebackup.json` — sem credenciais reais |
| Destino | `~/agebackup-teste/dados` |
| Logs | `~/agebackup-teste/dados/logs` (dentro do destino, como o app exige) |
| Binários | `~/agebackup-teste/` (6 executáveis PyInstaller, junto da config) |
| Hashes | `~/agebackup-teste/SHA256SUMS` |
| Build | `~/agebackup-teste/BUILD.md` (commit, data e comando) |

O ambiente de teste **não** acessa o Google Drive, o FTP, `/home/isaac/bkps`
nem o cron de produção.

### Recompilar o teste

```bash
./packaging/build-homolog.sh HEAD "$HOME/agebackup-teste"
```

O primeiro argumento é a referência Git a compilar (padrão: `HEAD`, o commit
atual; alterações não commitadas ficam de fora); o segundo, o diretório de
destino (padrão: `~/agebackup-teste`). O script não instala nada: usa o
`.venv` e o PyInstaller já presentes no projeto.

### Promover para produção

A promoção é manual e passa pelo ambiente de teste:

1. Compilar a referência desejada em `~/agebackup-teste` e validar
   (`sha256sum -c SHA256SUMS`, `--help`, `agebackup-setup --status`).
2. Guardar os binários atuais em `~/agebackup-producao/.anterior-<ref>/`.
3. Copiar os 6 binários de `~/agebackup-teste` para `~/agebackup-producao`,
   **sem** tocar em `agebackup.json`, `.agebackup-ftp.key` nem `atualizar.sh`.
4. Conferir os hashes e repetir `agebackup-setup --status` na produção.

O `dist/` só precisa ser recompilado (`./packaging/build.sh`) se você quiser
atualizar o pacote de distribuição; o cron não o utiliza.
