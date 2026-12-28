# AgeBackup

Backup automático e somente-leitura do Google Drive para o seu computador.

O **AgeBackup** espelha recursivamente uma pasta do Google Drive (ou a conta
inteira) para uma pasta local, rebaixando apenas o que mudou desde a última
execução. Documentos Google são exportados com a extensão correta
(`.docx`, `.xlsx`, `.pptx`), transferências instáveis são repetidas
automaticamente e os logs giram a cada execução com retenção configurável.

## Funcionalidades

- **Espelhamento recursivo** — replica a árvore de pastas do Drive no disco,
  com ou sem `folder_id` (raiz da conta).
- **Incremental** — arquivos inalterados não são rebaixados; o manifesto
  `.agebackup-manifest.json` mapeia cada arquivo do Drive ao seu caminho local.
- **Segue renomeações e movimentações** — quando um arquivo muda de nome ou de
  pasta no Drive, a cópia local é movida para a nova posição (sem rebaixar) e o
  manifesto é reenquadrado; a cópia órfã não fica mais para trás.
- **`--check` de integridade** — confere o backup local contra o manifesto sem
  tocar na API (faltantes, tamanhos divergentes, temporários e órfãos).
- **Nunca sobrescreve** — conflitos de nome ganham sufixo numérico; nada
  existente é substituído.
- **Exportação de documentos Google** — Docs → `.docx`, Planilhas → `.xlsx`,
  Apresentações → `.pptx`, Desenhos → `.pdf`. Documentos que passam do limite de
  10 MB por exportação são obtidos pelo `files.download` (operação de longa
  duração), que **não tem esse limite** nem precisa das APIs nativas: o próprio
  original editável é salvo. O mesmo método entrega os **Google Vids** (que
  recusam `files.export`) como `.mp4`. Só se o `files.download` falhar o AgeBackup
  cai para `.pdf` (que comprime as mídias) e, se a API nativa estiver habilitada,
  para a reconstrução editável `.reconstruido` (um Google Docs grande ainda ganha
  um `.reconstruido.md`, export de texto do Drive). O link para baixar o original
  pela web fica em `agebackup-backup --listar-grandes`, e os pendentes já salvos
  em PDF são recuperados com `agebackup-backup --reconstruir-grandes`.
- **Arquivos grandes (acima de 10 MB)** — só os documentos *nativos* do Google
  têm o limite de exportação; arquivos enviados (`.md`, `.txt`, `.xlsx`, PDFs,
  imagens, vídeos, de qualquer tamanho) são baixados em blocos, direto para o
  disco, sem esse limite. Para os nativos, o `files.download` dispensa o teto.
- **Retry configurável** — repetição automática de falhas temporárias de
  transferência (1 a 10 tentativas, padrão 3).
- **Logs com rotação por execução** — falhas e remoções registrados em
  `destino/logs/`, com data e hora no nome, comprimidos em `.log.gz` e com os 7
  mais recentes guardados.
- **Compactação do backup** — `agebackup-compactar` junta a pasta do backup
  inteira em um único `.tar.gz` datado, gravado no destino configurado (por
  padrão, a pasta acima do backup), com retenção opcional. A primeira
  compactação da semana é **full**; as demais, **incrementais** (só o que mudou).
- **Envio para FTP/FTPS** — `agebackup-enviar` sobe o `.tar.gz` mais recente
  para a pasta do ano/mês no servidor, confere o tamanho no destino e mantém os
  7 mais recentes. Em seguida envia os **logs** para conferência remota. As
  credenciais FTP ficam cifradas no `agebackup.json` e podem ser importadas de
  um `.ini` antigo pela GUI.
- **Rotina local (regra 3-2-1)** — `agebackup-rotina` grava snapshots completos
  do backup em um segundo destino: outro disco ou uma unidade de rede já
  montada. São três tipos: `full` (cópia independente), `incremental` (desde o
  último snapshot) e `diferencial` (desde o último full); arquivos inalterados
  viram hardlinks, então só o que mudou ocupa espaço. A retenção é por tipo e
  cada snapshot é um ponto no tempo — nada é apagado durante a cópia.
- **Dois modos de autenticação** — login OAuth no navegador (ADC, conta
  pessoal/gestor, sem gcloud) ou Service Account (compartilhando a pasta por
  e-mail).

## Requisitos

- Python 3.14+ (gerenciado pelo [uv](https://docs.astral.sh/uv/))
- Uma conta Google com a **Google Drive API** habilitada
- Credenciais: **login no navegador** (sem gcloud) **ou** chave de Service
  Account (JSON). Pela GUI, ambas podem ser importadas e ficam **cifradas no
  `agebackup.json`**.

## Instalação

```bash
git clone git@github.com:IsaacMeirelles/agebackup.git
cd agebackup
uv sync
```

## Binários prontos

As versões publicadas ficam em
[github.com/IsaacMeirelles/agebackup/releases](https://github.com/IsaacMeirelles/agebackup/releases).
Cada release inclui os seis executáveis para **Linux x86_64** e **Windows x64**,
um pacote `.tar.gz` (Linux) ou `.zip` (Windows) com a documentação e os arquivos
`SHA256SUMS`/`.sha256` de cada. No Windows, os `.exe` sem assinatura disparam o
SmartScreen; confirmar "Executar assim mesmo" após o primeiro download.
O `agebackup-setup` faz o login no navegador em qualquer sistema (Windows,
Linux, WSL) sem precisar do gcloud: a opção `1` abre o navegador para autorizar
a conta Google e guarda a credencial cifrada no `agebackup.json`. Na primeira
execução, se o binário não trouxer um cliente OAuth embutido, o assistente pede
o `client_id` e o `client_secret` de um cliente OAuth do tipo **"App para
computador"**, criado em [console.cloud.google.com](https://console.cloud.google.com/)
(APIs e Serviços → Credenciais → ID do cliente OAuth), e grava ambos no
`agebackup.json` para não perguntar de novo — o secret de um app instalado é
público segundo o Google. Para servidores sem navegador, use **Service Account**
(chave JSON, opção `2`).

No Windows, baixe o `.zip`, extraia e execute `agebackup-setup.exe` uma vez por
conta; para backups periódicos, agende o `agebackup-rotina.exe` no **Agendador
de Tarefas** (Task Scheduler). Cada execução do `agebackup-setup.exe` também
grava tudo o que apareceu na tela em `agebackup-setup.log`, ao lado do
executável — se a janela fechar ou o assistente cancelar, o motivo está lá.

Os binários Linux são compilados no Ubuntu mais recente do GitHub Actions e os
do Windows no `windows-latest`. Para outra arquitetura Linux ou uma glibc mais
antiga, recompile com `./packaging/build.sh`.

## Uso

```bash
uv run agebackup-setup    # assistente de configuração e autenticação
uv run agebackup-setup --test   # testa credenciais e acesso à pasta
uv run agebackup-backup --dry-run   # simula, sem gravar
uv run agebackup-backup             # executa o backup
uv run agebackup-compactar          # arquiva o backup em um .tar.gz
uv run agebackup-rotina             # copia o backup para o segundo destino
```

A opção `1` do `agebackup-setup` abre o navegador para autorizar a conta Google
(sem gcloud) e salva a credencial cifrada no `agebackup.json`; a opção `2` usa
Service Account, sem navegador, indicada para servidores.

Parâmetros úteis de `agebackup-backup`:

| Flag | Efeito |
| --- | --- |
| `--dry-run` | Lista o que seria baixado, sem gravar |
| `--verbose` | Detalha cada arquivo processado |
| `--falhas` | Lista as últimas falhas registradas |
| `--listar-grandes` | Lista os grandes ainda só em PDF (com link) |
| `--reconstruir-grandes` | Baixa o original/editável dos grandes já em PDF |
| `--logs` | Mostra os logs e a política de rotação |
| `--check` | Confere o backup local contra o manifesto (offline, sem API) |
| `--workers N` | Downloads em paralelo (padrão: 4) |
| `--version` | Mostra a versão e sai |
| `-h`, `--help` | Mostra a ajuda |

Parâmetros úteis de `agebackup-compactar`:

| Flag | Efeito |
| --- | --- |
| `--destino P` | Grava o arquivo em `P` (padrão: o configurado, ou a pasta acima do backup) |
| `--manter N` | Guarda apenas os N arquivos mais recentes (0 = todos) |
| `--prefixo X` | Texto entre a pasta e a data (`<pasta>_X_AAAAMMDD-HHMM.tar.gz`; vazio = sem) |
| `--listar` | Lista os arquivos de compactação já gerados |
| `--dry-run` | Simula, sem gravar |
| `-h`, `--help` | Mostra a ajuda |

O nome gerado é `<pasta>_AAAAMMDD-HHMM.tar.gz` (ou
`<pasta>_<prefixo>_AAAAMMDD-HHMM.tar.gz` quando há prefixo), e a gravação é
atômica (escreve um `.tmp` e só então renomeia).

Parâmetros úteis de `agebackup-rotina`:

| Flag | Efeito |
| --- | --- |
| `--incremental` | Só o que mudou desde o último snapshot (padrão) |
| `--full` | Cópia completa e independente (padrão no primeiro run) |
| `--diferencial` | Só o que mudou desde o último `full` |
| `--destino NOME` | Executa apenas o destino com esse apelido (também filtra `--status` e `--check`) |
| `--status` | Lista os snapshots existentes em cada destino |
| `--check` | Confere os snapshots contra o manifesto embutido (offline) |
| `--run ID` | Com `--check` e `--destino`, confere um snapshot específico |
| `--dry-run` | Simula, sem gravar nada |
| `--version` | Mostra a versão e sai |
| `-h`, `--help` | Mostra a ajuda |

Os destinos e a retenção ficam na chave `rotina` do `agebackup.json`
(`destinos: [{nome, caminho, ativo}]` e `manter: {full, incremental,
diferencial}`); detalhes no [REQUISITOS.md](REQUISITOS.md#8c-rotina-para-um-segundo-destino-regra-3-2-1).

A configuração fica em `agebackup.json`, **ao lado do executável** (por
exemplo, `/opt/agebackup/agebackup.json`), e o assistente (`agebackup-setup`)
reapresenta os valores atuais a cada execução, pedindo confirmação — nada
precisa ser reescrito do zero. O arquivo legado em
`~/.config/agebackup/config.json` é migrado automaticamente na primeira
execução, se ainda existir. A migração grava primeiro um arquivo temporário e
só depois troca pelo `agebackup.json`, com permissão `600`, para uma interrupção
no meio da cópia não deixar uma configuração truncada.

## Executável autônomo

Para rodar **sem Python instalado**, o projeto gera binários únicos com o
[PyInstaller](https://pyinstaller.org/):

```bash
./packaging/build.sh
# dist/agebackup-gui   dist/agebackup-backup   dist/agebackup-setup   dist/agebackup-compactar   dist/agebackup-enviar   dist/agebackup-rotina
```

Cada binário embute o interpretador, as dependências e os dados necessários
(templates `.pptx`/`.docx`, `cacert.pem` e os discovery docs da API), funcionando
offline para montar o cliente. Detalhes em [packaging/README.md](packaging/README.md).

## Estrutura do backup

```
destino/
├── .agebackup-manifest.json   # mapa Drive → caminho local
├── Pastas...                  # espelho da árvore do Drive
└── logs/
    ├── .agebackup-falhas.log                  # execução corrente
    ├── .agebackup-falhas.2026-10-21-1842.log.gz  # execuções fechadas
    ├── .agebackup-removidos.log               # arquivos removidos do Drive
    └── .agebackup-envios.log                  # status dos envios ao FTP
```

## Documentação

| Documento | Conteúdo |
| --- | --- |
| [REQUISITOS.md](REQUISITOS.md) | Requisitos e manual completo, do zero à produção |
| [USERGUIDE.md](USERGUIDE.md) | Guia rápido de uso passo a passo |
| [DEPLOY.md](DEPLOY.md) | Transferir e executar em outro servidor: pré-requisitos, configuração, systemd e problemas comuns |
| [packaging/README.md](packaging/README.md) | Executável autônomo (PyInstaller) |

## Desenvolvimento

```bash
uv run python -m pytest   # 631 testes (nenhum chama a API real)
uv run black .            # formatação
uv run ruff check .       # lint
./packaging/build.sh      # executáveis autônomos (ver packaging/README.md)
```

A suíte usa um servidor HTTP local que emula a Drive API — não há chamadas
de rede nos testes.

## Roadmap

> **Fases A, B, C, D, E1, E2 e E3 concluídas.**

| Fase | O que traz |
| --- | --- |
| ~~**A**~~ | **Concluída:** CLIs com `argparse` (flag inválida vira erro de uso, em vez de cair no fluxo do backup; `--version` nos cinco comandos) + CI no GitHub Actions (ruff, black, pytest) |
| ~~**B**~~ | **Concluída:** detecção de renomeações/movimentações via manifesto (sem cópia órfã no nome antigo) + `--check` — verificação offline de integridade |
| ~~**E1**~~ | **Concluída:** `agebackup-rotina` — snapshots full/incremental/diferencial com hardlinks para destinos locais ou unidades de rede montadas, retenção por tipo e estado na fonte |
| ~~**E3**~~ | **Concluída:** `agebackup-rotina --check` — confere um snapshot contra o manifesto que ele mesmo carrega, offline, com filtro por `--destino` e `--run` |
| ~~**E2**~~ | **Concluída:** `agebackup-rotina` em espelho para FTP/FTPS — envia só o que mudou (compara por tamanho), remove o que sumiu e poda pastas; sem histórico no FTP (ele segue nos `.tar.gz` do `agebackup-enviar`) |
| ~~**C**~~ | **Concluída:** downloads paralelos com `--workers` (padrão 4) e progresso/ETA por arquivo |
| ~~**D**~~ | **Concluída:** suíte opt-in contra a API real (`pytest -m real`, com credenciais); suíte padrão não faz rede |

## Licença

GPL-3.0 — veja [LICENSE](LICENSE).
