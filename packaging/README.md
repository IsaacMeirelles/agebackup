# Empacotamento — executável autônomo

Esta pasta reúne o que o [PyInstaller](https://pyinstaller.org/) usa para gerar
os executáveis **autônomos** do AgeBackup: binários que rodam sem Python
instalado.

## Gerar os binários

Da raiz do projeto (ou de qualquer lugar):

```bash
./packaging/build.sh
```

Saída (em `dist/`, que é *gitignored*):

| Arquivo | Equivale a |
| --- | --- |
| `dist/agebackup-gui` | `uv run agebackup-gui` |
| `dist/agebackup-backup` | `uv run agebackup-backup` |
| `dist/agebackup-setup` | `uv run agebackup-setup` |
| `dist/agebackup-compactar` | `uv run agebackup-compactar` |
| `dist/agebackup-enviar` | `uv run agebackup-enviar` |
| `dist/agebackup-rotina` | `uv run agebackup-rotina` |

O `agebackup-rotina` também alcança destinos FTP/FTPS (espelho incremental via
`ftplib` da stdlib); o processo de build não muda por causa disso.

Os intermediários ficam em `build/pyinstaller/` (`build/` também é *gitignored*)
e podem ser apagados a qualquer momento.

Requisito único: `uv` no `PATH`. O PyInstaller faz parte do grupo de dependências
de desenvolvimento (`pyproject.toml`), então não é preciso ativar nada à mão.

## Por que seis binários

O projeto declara seis comandos reais — `agebackup-gui`, `agebackup-backup`,
`agebackup-setup`, `agebackup-compactar`, `agebackup-enviar` e
`agebackup-rotina` — e cada um vira um executável. O entry point `agebackup` é
apenas um *placeholder* que imprime uma saudação; por isso **não** é empacotado.

## O que é embutido além do código

O PyInstaller encontra sozinho os módulos importados, mas não os *arquivos de
dados*. Os specs (`agebackup-gui.spec`, `agebackup-backup.spec`,
`agebackup-setup.spec`, `agebackup-compactar.spec`, `agebackup-enviar.spec` e
`agebackup-rotina.spec`)
acrescentam:

| Item | Por quê |
| --- | --- |
| `pptx/templates/*` | o `python-pptx` carrega o template ao criar um `.pptx` |
| `docx/templates/*` | o `python-docx` carrega o template ao criar um `.docx` |
| `certifi/cacert.pem` | validação TLS das chamadas HTTPS |
| `googleapiclient/discovery_cache/documents/{drive.v3,slides.v1,docs.v1,sheets.v4}.json` | `googleapiclient.discovery.build` usa **descoberta estática** por padrão; sem esses JSONs o binário falha com `UnknownApiNameOrVersion`, pois não há *fallback* de rede |

O binário é **onefile** (um único arquivo, que se extrai para um diretório
temporário ao rodar) e usa `upx=False` — o UPX costuma não estar instalado e pode
corromper bibliotecas nativas.

## Arquivos

| Arquivo | Papel |
| --- | --- |
| `build.sh` | constrói os seis executáveis |
| `agebackup-gui.spec` | spec do PyInstaller (janela única) |
| `agebackup-backup.spec` | spec do PyInstaller (backup) |
| `agebackup-setup.spec` | spec do PyInstaller (setup) |
| `agebackup-compactar.spec` | spec do PyInstaller (compactação) |
| `entry_gui.py` | script de entrada congelado (GUI) |
| `entry_backup.py` | script de entrada congelado (backup) |
| `entry_setup.py` | script de entrada congelado (setup) |
| `entry_compactar.py` | script de entrada congelado (compactação) |
| `agebackup-enviar.spec` | spec do PyInstaller (envio FTP) |
| `entry_enviar.py` | script de entrada congelado (envio FTP) |
| `agebackup-rotina.spec` | spec do PyInstaller (rotina) |
| `entry_rotina.py` | script de entrada congelado (rotina) |

Os specs resolvem os caminhos via `SPECPATH`, então o build funciona de qualquer
diretório de trabalho.

## Levar para outro servidor

O passo a passo de transferência, pré-requisitos do destino, configuração da
Service Account/FTP, agendamento com `systemd` e restauração em servidor sem
tela está em [DEPLOY.md](../DEPLOY.md).

## Limitações

- O `onefile` continua dependendo da **glibc** do sistema (não é um binário
  estático). Gerado e testado neste ambiente: Ubuntu 26.04.1 LTS, glibc 2.43,
  Python 3.14.4, PyInstaller 6.22.3.
- Cerca de **49 a 55 MB** por binário (o da GUI inclui o Tkinter).
- O binário é específico da plataforma: um executável gerado no Linux não roda
  no Windows/macOS (é preciso empacotar em cada sistema).
