# Requisitos e Manual do Usuário — AgeBackup

Backup do Google Drive para o seu computador.

Este manual é o caminho completo, do zero até o backup rodando em produção.
Siga na ordem.

---

## Sumário

1. [O que o AgeBackup faz](#1-o-que-o-agebackup-faz)
2. [Pré-requisitos](#2-pré-requisitos)
3. [Autenticar sua conta](#3-autenticar-sua-conta)
4. [Configurar (passo a passo)](#4-configurar-passo-a-passo)
5. [Referência dos campos](#5-referência-dos-campos)
6. [Executar o backup](#6-executar-o-backup)
7. [Os logs](#7-os-logs)
8. [Agendar execução automática](#8-agendar-execução-automática)
   - [Enviar para o FTP](#8b-enviar-para-o-ftp)
   - [Rotina para um segundo destino](#8c-rotina-para-um-segundo-destino-regra-3-2-1)
9. [Referência de comandos](#9-referência-de-comandos)
10. [Problemas comuns](#10-problemas-comuns)
11. [Limitações conhecidas](#11-limitações-conhecidas)
12. [Empacotamento (executável autônomo)](#12-empacotamento-executável-autônomo)

---

## 1. O que o AgeBackup faz

Você aponta o AgeBackup para uma pasta local. Ele lê o seu Google Drive e copia os
arquivos para lá. Na segunda execução, só baixa o que mudou.

Ponto importante: **o AgeBackup nunca apaga nada do seu computador.** Ele apenas
*registra* em log quando um arquivo some do Drive, para você decidir.

Além do backup, há o comando separado `agebackup-compactar`, que junta a pasta
do backup inteira em um arquivo `.tar.gz` datado (ver
[seção 6](#6-executar-o-backup)), e a `agebackup-rotina`, que grava snapshots
completos em um segundo destino, com hardlinks para o que não mudou
(ver [seção 8c](#8c-rotina-para-um-segundo-destino-regra-3-2-1)).

---

## 2. Pré-requisitos

### Python — já instalado

O projeto já está pronto em `~/projetos/agebackup`, com Python 3.14 e as
dependências. Nada a fazer aqui.

### gcloud CLI — opcional

O agebackup usa a **gcloud CLI** para obter credenciais quando o método é ADC. Ela
**não é obrigatória**: o método Service Account funciona sem gcloud.

```sh
sudo apt-get update && sudo apt-get install -y google-cloud-cli
```

Se preferir o instalador oficial: <https://cloud.google.com/sdk/docs/install>

Confirme que funcionou:

```sh
gcloud --version
```

> Sem a gcloud CLI você ainda consegue configurar e usar o backup — basta
> escolher o método **Service Account** no assistente.

---

## 3. Autenticar sua conta

O agebackup precisa de uma credencial que representa **você**, para ter acesso aos
seus arquivos. Há **dois métodos**, e o assistente pergunta qual usar:

| Método | Navegador? | Quando usar |
| --- | --- | --- |
| **ADC via gcloud** | Sim (ou copiar URL) | Uso pessoal, conta Google comum |
| **Service Account** | **Não** | Servidores, WSL sem navegador, automação |

### Método 1 — ADC via gcloud (recomendado no dia a dia)

Você não precisa rodar o comando na mão: o próprio `agebackup-setup` dispara

```sh
gcloud auth application-default login \
  --scopes https://www.googleapis.com/auth/drive.readonly,\
https://www.googleapis.com/auth/presentations.readonly,\
https://www.googleapis.com/auth/documents.readonly,\
https://www.googleapis.com/auth/spreadsheets.readonly,\
https://www.googleapis.com/auth/cloud-platform
```

O escopo `cloud-platform` é acrescentado automaticamente porque versões
recentes do gcloud **recusam** emitir credenciais só com o escopo do Drive.
Os escopos `presentations.readonly`, `documents.readonly` e
`spreadsheets.readonly` são necessários para a **reconstrução** de Slides,
Docs e Sheets (ver [reconstrução](#reconstrução-de-nativos)); sem eles a
reconstrução falha com `insufficient_scope` mesmo com as APIs habilitadas.

O navegador abre e você autoriza. Escolha sua conta e permita o acesso.

> **Em WSL / servidor sem navegador:** o gcloud não abre o navegador sozinho. O
> agebackup detecta isso e usa `--no-launch-browser`: ele imprime uma URL. Copie,
> abra no navegador do Windows (ou de outra máquina), autorize, copie o
> **código** exibido e cole de volta no terminal.

### Método 2 — Service Account (sem navegador)

Não depende de navegador nem de gcloud. Como usar:

1. No [Google Cloud Console](https://console.cloud.google.com/iam-admin/serviceaccounts),
   crie uma **conta de serviço**.
2. Gere uma **chave JSON** para ela (Keys → Add key → JSON).
3. **Compartilhe** a pasta (ou o Drive) que quer copiar com o e-mail da conta
   de serviço (`client_email`), com permissão de **Leitor**.
4. No `agebackup-setup`, escolha a opção `2` e informe o caminho do arquivo JSON.

O agebackup valida o arquivo na hora: se não for uma chave de Service Account
(campo `type` diferente de `service_account`), ele avisa e pede outro.

### Aviso de "app não verificado"

No fluxo ADC, o Google mostra um aviso, porque o AgeBackup é um projeto próprio,
fora da lista de aplicativos verificados. **Isso é esperado.** Clique em:

**Avançado** → **Acessar o AgeBackup (não seguro)**

Só faça isso porque você sabe que o app é o seu. Nunca dispense esse aviso em um
site que você não reconhece.

### Se a gcloud CLI não estiver instalada

Sem a gcloud você ainda pode usar o **Service Account** (método 2), que não
depende dela. Escolha a opção `2` no assistente.

---

## 4. Configurar (passo a passo)

```sh
cd ~/projetos/agebackup
uv run agebackup-setup
```

O assistente faz **4 passos**. Ele mostra o estado atual antes de perguntar
qualquer coisa, e mostra a opção sugerida entre colchetes — basta apertar
Enter para aceitá-la.

### Se você já configurou antes

Ao rodar o assistente novamente, a **primeira pergunta** é se deve reaproveitar
a configuração existente:

```
  Configuracao existente: ADC (gcloud) - usuario@exemplo.com

  Usar a configuracao existente? [S/n]:
```

| Resposta | O que acontece |
| --- | --- |
| **Enter** (`s`) | Reaproveita tudo; cada passo mostra o valor atual |
| `n` | **Ignora** a configuração antiga e começa do zero |

Se você responder `s`, cada passo passa a mostrar o valor atual:

```
==============================================================
  Configuracao do AgeBackup
==============================================================

  Pressione Enter para manter, ou digite outro valor para alterar.
  Para nao alterar nada, pressione Ctrl+C a qualquer momento.
```

A regra é simples:

| O que você faz | O que acontece |
| --- | --- |
| Aperta **Enter** | Mantém o valor atual |
| Digita outro valor | Substitui apenas esse campo |
| Digita **`-`** | **Limpa** o campo (volta ao padrão) |
| Aperta **Ctrl+C** | Cancela tudo; nada é salvo |

**Nada é alterado por acidente.** Se você simplesmente for até o fim
apertando Enter, a configuração termina exatamente igual.

Depois de uma autenticação **validada com sucesso**, o assistente pergunta uma
última coisa:

```
  Na proxima vez, perguntar de novo se deve usar a configuracao existente? [S/n]:
```

Responda `n` para **desligar** essa pergunta nas próximas execuções (guardado no
campo `ask_reuse` da configuração). Assim o setup reaproveita direto, sem nag.

Exemplo real — uma configuração com pasta definida e 6 meses de retenção:

```
  Passo 2 de 4 - Destino e escopo do backup
==============================================================
  Pasta local onde os arquivos serao gravados.
  Configuracao atual: /dados/backup
  Destino local [/dados/backup]: /home/isaac/novo

  Para fazer backup de apenas uma pasta do Drive, informe o ID.
  Configuracao atual: PASTA_123
  Pressione Enter para manter, ou digite - para voltar ao Drive inteiro.
  ID da pasta no Drive [PASTA_123]:

  Shared drives (Drive compartilhado de equipe) exigem escopo extra
  e podem nao estar acessiveis com sua conta.
  Configuracao atual: sim
  Incluir shared drives? [S/n]:
```

> **Importante:** quando existe uma pasta configurada, apertar Enter **mantém**
> a pasta. Para voltar a copiar o Drive inteiro, digite `-`.

### Passo 1 — Conta e credenciais

Se já existir configuração e você aceitou reaproveitá-la, o AgeBackup **testa a
autenticação atual** antes de oferecer mantê-la:

```
  Verificando a autenticacao atual...
  Conectado como usuario@exemplo.com
```

Depois, o menu de método de autenticação:

```
  Metodo de autenticacao:
    1) ADC via gcloud     - usa sua conta Google (abre ou copia uma URL)
    2) Service Account    - chave em JSON, sem navegador
    3) Manter a autenticacao atual (validada agora)
  Opcao [3]:
```

A opção `3` (**Manter**) só aparece quando as credenciais atuais foram
**validadas agora**. Se a autenticação estiver quebrada, o assistente avisa:

```
  ATENCAO: a autenticacao atual NAO esta funcionando.
  Escolha um metodo abaixo para reautenticar.
```

Nesse caso o padrão muda para `1`, e "manter" deixa de ser sugerido — para você
não gravar de novo uma configuração que já falhou.

Escolhendo **1 (ADC)**, se já houver credenciais:

```
  Credenciais ADC ja existem para: usuario@exemplo.com
    Fazer login novamente? [n/S]:
```

Responda `n` para reaproveitar. Responda `s` para refazer a autorização — útil
se você trocou de conta ou se algum arquivo der erro de permissão.

**Se a gcloud CLI não estiver instalada**, o AgeBackup avisa e sugere o método 2
(Service Account), que não precisa dela.

### Passo 2 — Destino e escopo

Você define **para onde** e **o quê** copiar.

**Destino local** — pasta onde os arquivos serão gravados.

```
  Destino local [/home/isaac/agebackup]:
```

Sugestão padrão: `~/agebackup`. Pressione Enter para aceitar. Digite outro caminho
se preferir (ex.: `/mnt/disco-externo/backup`). A pasta é criada sozinha se não
existir.

**ID da pasta no Drive** — o mais importante para o desempenho.

```
  ID da pasta no Drive:
```

Aqui você tem duas opções:

| O que digitar | O que acontece | Quando usar |
| --- | --- | --- |
| *(vazio, só Enter)* | Baixa **o Drive inteiro** | Quer um backup completo |
| Um ID de pasta | Baixa **essa pasta e tudo dentro dela** | Quer algo menor ou mais rápido |

Como descobrir o ID: abra a pasta no navegador do Drive. O final da URL é o
ID, algo como `1a2B3cD4eF5gH6iJ7kL8mN9oP0qR`.

> A pasta **é recursiva**: subpastas dentro dela também são copiadas. O agebackup
> espelha a estrutura do Drive no disco (veja "Como os arquivos são
> organizados" abaixo).

**Shared drives** — unidades compartilhadas de equipe.

```
  Incluir shared drives? [n/S]:
```

| Opção | O que acontece |
| --- | --- |
| `n` (recomendado) | Baixa só o seu Drive pessoal |
| `s` | Inclui também os drives compartilhados |

Shared drives pertencem à sua organização e podem exigir escopos adicionais.
Comece com `n` — é mais simples e normalmente é o que você quer.

### Passo 3 — Teste de conexão

```
  Consultando a Drive API...
  Conectado como usuario@exemplo.com
```

O agebackup faz uma chamada real à API. Se mostrar erro aqui, não adianta seguir:
volte ao [passo 3](#3-autenticar-sua-conta).

### Passo 4 — Pasta, rotação e retenção dos logs

Define em que subpasta do destino os logs ficam e quanto tempo guardar os
antigos. Explicado em detalhe na [seção 7](#7-os-logs).

```
  Pasta dos logs atual: logs
  Digite '-' para gravar na raiz do destino.
  Pasta dos logs (dentro do destino) [logs]:
  Retencao atual: 7 execucoes
  Alterar a retencao? [n/S]:
```

Pressione Enter para manter a pasta `logs`. Digite outro nome para trocar, ou
`-` para gravar os logs na raiz do destino (como nas versões antigas).
Responda `n` para manter os 7 logs de retenção, ou `s` para escolher outro
número.

### Conferindo a configuração

```sh
uv run agebackup-setup --status
```

```
==============================================================
  Estado atual
==============================================================
  gcloud CLI     : instalado
    caminho      : /usr/bin/gcloud
  Credenciais    : encontradas (ADC)
    conta        : usuario@exemplo.com
    projeto      : meu-projeto
  Arquivo        : /home/isaac/.config/agebackup/config.json
    conta        : usuario@exemplo.com
    metodo       : adc
    autenticada  : sim
    escopos      : https://www.googleapis.com/auth/drive.readonly
    destino      : /home/isaac/agebackup
    pasta Drive  : (Drive inteiro)
    drives       : nao incluidos
    retencao     : 7 execucoes
    compactacao  : gzip
    pasta logs   : logs
```

### Onde fica salvo

`agebackup.json`, junto ao aplicativo, com permissão `600` (só você pode ler).
As credenciais cifradas usam a chave `.agebackup-ftp.key`, no mesmo diretório.
Sem essa chave, os valores cifrados **não podem ser lidos**: o AgeBackup trata
as credenciais como vazias em vez de gerar uma chave nova (uma chave nova não
decifraria o que já estava gravado). Guarde os dois arquivos juntos.

---

## 5. Referência dos campos

Referência completa de todos os campos. O arquivo tem as seções `account`,
`backup`, `logs`, `retry` e `compactacao`.

```json
{
  "account": {
    "email": "usuario@exemplo.com",
    "scopes": ["https://www.googleapis.com/auth/drive.readonly"],
    "auth_method": "adc",
    "service_account_key_path": "",
    "service_account_json_criptografado": "",
    "adc_json_criptografado": "",
    "verified": true,
    "ask_reuse": true
  },
  "backup": {
    "destination": "/home/isaac/agebackup",
    "folder_id": "",
    "include_shared_drives": false
  },
  "logs": {
    "enabled": true,
    "keep_logs": 7,
    "compress": true,
    "directory": "logs"
  },
  "retry": {
    "attempts": 3
  },
  "compactacao": {
    "destino": "",
    "manter": 0
  }
}
```

### Seção `account`

#### `email`

A conta Google usada no backup. É preenchida automaticamente após o login —
você não precisa editar.

#### `scopes` — **tem mais de uma opção**

Lista de permissões pedidas à sua conta. Define **o que o AgeBackup pode ver e
fazer**.

| Valor | O que permite | Consequência |
| --- | --- | --- |
| `drive.readonly` **(padrão)** | Ler e baixar arquivos | Seguro, sem burocracia |
| `drive.file` | Ler arquivos que o próprio app criou | Não ajuda em backup |
| `drive` | Ver e gerenciar **todo** o seu Drive | Escopo restrito: o Google exige verificação do app |

**Qual usar?** `drive.readonly`.

`drive` é o único que realmente faria sentido para um backup completo, mas é
um *escopo restrito*: para uso fora do seu próprio projeto, o Google exige
verificação do app, o que leva dias e exige passar por análise. Para um
backup pessoal, `drive.readonly` funciona e evita esse trâmite.

> ⚠️ **Atenção:** com `drive.readonly`, o AgeBackup pode ler o conteúdo dos
> arquivos, mas não pode gravá-los no Drive. É exatamente o que um backup
> unidirecional precisa.

**Trocar o escopo:** edite o JSON e rode `uv run agebackup-setup` de novo para
reautenticar com a nova permissão. Alterar a lista sem reautenticar mantém a
credencial antiga.

#### `auth_method` — **tem mais de uma opção**

Como a credencial é obtida:

| Valor | O que é | Precisa de navegador? |
| --- | --- | --- |
| `adc` **(padrão)** | Application Default Credentials, via `gcloud` | Sim (ou copiar URL no WSL) |
| `service_account` | Chave JSON de conta de serviço | **Não** |

#### `service_account_key_path`

Caminho do arquivo JSON da chave de Service Account. Só é usado quando
`auth_method` é `service_account`. O arquivo precisa ter `"type":
"service_account"`.

Quando você informa uma chave no assistente, o AgeBackup **copia** o JSON para
`~/.config/agebackup/` com permissão `0o600` e grava esse caminho. Assim a
chave não fica dentro do repositório git. O arquivo original não é removido.

> **Nunca remova um arquivo de credencial sem ter uma cópia.** A chave de
> Service Account (e qualquer `credentials.json`/`token.json`) não é
> recuperável pelo git, porque `*.json` é ignorado. Antes de qualquer `rm`,
> `mv` ou limpeza de repositório, confirme que existe uma cópia de segurança.

#### `service_account_json_criptografado`

Conteúdo completo do JSON da Service Account, cifrado. Quando preenchido, tem
prioridade sobre `service_account_key_path` e dispensa o arquivo externo. Pode
ser importado na GUI em **Configuração → Conta → Importar JSON...**.

#### `adc_json_criptografado`

Conteúdo do ADC do gcloud (`authorized_user`) cifrado. Quando preenchido,
permite usar a autenticação ADC sem depender do arquivo externo do `HOME`.
Pode ser importado na GUI em **Configuração → Conta → Importar ADC do gcloud**.

#### `verified`

`true` depois que o AgeBackup conseguiu conectar à API com essas credenciais na
última configuração. `false` significa que a autenticação ainda não foi
validada (ou falhou). Serve para diagnóstico rápido.

#### `ask_reuse` — **tem mais de uma opção**

Controla se o `agebackup-setup` pergunta, ao abrir, se deve **reaproveitar a
configuração existente**.

| Valor | O que acontece |
| --- | --- |
| `true` **(padrão)** | Pergunta "Usar a configuracao existente?" a cada abertura |
| `false` | Reaproveita direto, sem perguntar |

Depois de uma autenticação **bem-sucedida**, o assistente oferece desligar essa
pergunta. Você também pode editar o campo à mão.

### Seção `backup`

#### `destination`

Pasta local onde os arquivos caem. Não precisa existir: o AgeBackup cria.

Cuidados:

- **Use um disco com espaço.** O backup ocupa aproximadamente o tamanho do
  Drive.
- **Evite a própria pasta do Drive.** Se o destino estiver dentro de uma pasta
  sincronizada pelo Google, cada download pode disparar uma nova sincronização
  e o backup pode nunca terminar.

#### Como os arquivos são organizados

O agebackup **espelha a árvore de pastas do Drive** no destino. Um arquivo em
`Didaticos/Administracao/lei.pdf` no Drive vira
`<destino>/Didaticos/Administracao/lei.pdf` no disco.

- **Sem `folder_id`** (Drive inteiro): o caminho local reproduz o caminho no
  Drive a partir da raiz.
- **Com `folder_id`**: o nome da pasta informada vira o primeiro nível local.
  Ex.: apontando para `Didaticos`, o arquivo acima fica em
  `<destino>/Didaticos/Administracao/lei.pdf`.

Arquivos que estão na raiz do Drive caem direto no destino, sem subpasta.
Nomes repetidos na mesma pasta ganham sufixo `(1)`, `(2)`, ... — o AgeBackup nunca
sobrescreve um arquivo existente.

#### Documentos do Google (Docs, Sheets, Slides, Desenhos)

Arquivos nativos do Google não têm conteúdo para baixar direto: o AgeBackup os
exporta para um formato comum e **acrescenta a extensão** ao nome (que no Drive
não tem uma):

| Tipo no Drive | Exportado como |
| --- | --- |
| Documento (`application/vnd.google-apps.document`) | `.docx` |
| Planilha (`...spreadsheet`) | `.xlsx` |
| Apresentação (`...presentation`) | `.pptx` |
| Desenho (`...drawing`) | `.pdf` |
| Script (`...script`) | `.json` |
| Vídeo / Google Vids (`...video`) | `.mp4` (só via `files.download`) |

O `files.export` da API tem **limite de 10 MB por requisição**. Quando o formato
principal não cabe, o AgeBackup usa o `files.download` — uma **operação de longa
duração** (LRO) em que o Google monta o arquivo no servidor e devolve uma URL,
**sem esse limite**. O resultado é o **próprio original editável**, gravado com o
nome normal (`Proposta de consultoria.pptx`), e exige apenas o escopo
`drive.readonly` — **sem** habilitar as APIs nativas.

```
files.export (rápido) ─ exportSizeLimitExceeded ─▶ files.download (LRO, sem 10 MB)
                                                       │ falhou
                                                       ▼
                                             PDF (comprime as mídias)
                                                       │ falhou
                                                       ▼
                                    reconstrução nativa (.reconstruido) / .md
```

Se o `files.download` falhar, o AgeBackup cai para o **PDF**, que costuma ser bem
menor porque comprime as mídias. Quando a API nativa correspondente está
habilitada (Slides, Docs, Sheets), ele ainda **reconstrói o formato editável** a
partir dela — gravando um arquivo extra com o sufixo `.reconstruido`
(ex.: `Proposta de consultoria.reconstruido.pptx`), ao lado do PDF:

| Nativo grande | Original (`files.download`) | PDF (reserva) | Reconstruído (best-effort) | API p/ reconstruir |
| --- | --- | --- | --- | --- |
| Apresentação | `.pptx` | `.pdf` | `.reconstruido.pptx` | Slides API |
| Documento | `.docx` | `.pdf` | `.reconstruido.docx` | Docs API |
| Documento (sem Docs API) | `.docx` | `.pdf` | `.reconstruido.md` | Drive API (`text/markdown`) |
| Planilha | `.xlsx` | `.pdf` | `.reconstruido.xlsx` | Sheets API |
| Desenho | `.pdf` | `.pdf` | — (o PDF já é o formato) | — |

Um **Google Docs** grande tem um plano B que dispensa a Docs API: o Drive pode
exportar o documento como `text/markdown` (`.md`), mas isso é tentado **só quando
a reconstrução nativa falha** (ou quando o PDF também estoura o limite). Não é
um segundo arquivo garantido em toda reconstrução de Docs. Planilhas gigantes são
lidas em blocos de 5000 linhas
(`'Aba'!A1:Z5000`, `'Aba'!A5001:Z10000`, ...) para não estourar o tamanho da
resposta nem a memória.

A reconstrução é **estrutural**, não byte a byte: preserva texto, formas,
imagens, tabelas, células e fórmulas, mas não o tema/matriz, as transições, as
animações nem a mídia embutida (vídeo). Por isso ela leva o sufixo
`.reconstruido` e **não entra no manifesto** (o PDF é quem representa o arquivo
do Drive). Já o arquivo vindo do `files.download` é um export fiel e leva o nome
normal.

O **Google Vids** (`application/vnd.google-apps.video`) é um caso à parte: ele
**recusa** o `files.export` (`fileNotExportable`) e **não tem** PDF nem
reconstrução de reserva — o `files.download` é o único caminho, e entrega um
`.mp4`. Por isso ele vai direto para o LRO (sem tentar o export) e, se o download
falhar mesmo após as repetições, é registrado como falha (`operacao_longa`).

O conteúdo visível fica sempre garantido: no original (`files.download`) ou no
PDF. Se o PDF for usado e a reconstrução falhar, o PDF é mantido e o arquivo
entra na lista de `--listar-grandes` (com o link do original no Drive), **sem
contar como falha**. Se nem o PDF couber, o editável reconstruído (ou o `.md` do
Doc) vira o próprio arquivo salvo, para o backup não ficar vazio. Só se nada
disso der certo o arquivo vira uma falha `grande_demais` no log, sem nada salvo
(o original continua intacto no Drive).

Reconstruir um original grande pela API nativa exige as APIs habilitadas no mesmo
projeto Google das credenciais. Sem elas, o backup funciona igual: o
`files.download` já traz o original e, no pior caso, o PDF é mantido (e, para
Docs, o `.md`).

O limite de 10 MB é imposto pelo **servidor** do Google (`files.export`), então
nenhuma biblioteca de terceiros (wrappers da Drive API) consegue contorná-lo pelo
mesmo endpoint. O `files.download` é o caminho oficial sem o limite (e só com
`drive.readonly`); as APIs nativas servem como alternativa de reconstrução. Para
os arquivos **enviados** (não nativos), que não têm esse limite, o download é
feito em blocos (8 MB por vez), direto para o disco, o que também evita carregar
arquivos grandes inteiros na memória.

#### `folder_id` — **tem mais de uma opção**

Qual pasta do Drive copiar. Vazio significa o Drive inteiro.

| Valor | O que acontece | Trade-off |
| --- | --- | --- |
| `""` (vazio) | Drive inteiro | Completo, porém lento na primeira vez |
| ID de uma pasta | Essa pasta e todas as subpastas | Rápido, parcial |

Exemplo:

```json
"folder_id": "1a2B3c4D5eF6gH7iJ8kL9mN0oP1qR"
```

Como obter o ID: abra a pasta no Drive; o ID é o último trecho da URL.

> O `folder_id` **é recursivo**: o AgeBackup desce nas subpastas e reproduz a
> estrutura de pastas no disco. O nome da pasta informada vira o primeiro
> nível local (ex.: `bkps/Didaticos/Administracao/arquivo.pdf`).

#### `include_shared_drives` — **tem mais de uma opção**

Se os drives compartilhados da sua organização entram no backup.

| Valor | Inclui | Quando usar |
| --- | --- | --- |
| `false` (padrão) | Só o seu Drive pessoal | Caso comum |
| `true` | Também os drives de equipe | Você depende de arquivos da equipe |

Ao marcar `true`, o AgeBackup usa `corpora=allDrives` na listagem e
`supportsAllDrives` também no download/exportação, para que os arquivos dos
drives de equipe sejam baixados normalmente. Pode encontrar:

- drives em que você não tem acesso — o log vai marcar como `bloqueado`;
- erros de permissão na listagem.

Comece com `false`. Só ligue se realmente precisar.

### Seção `logs`

Controla os arquivos de registro. Detalhes na [seção 7](#7-os-logs).

#### `enabled`

| Valor | Efeito |
| --- | --- |
| `true` (padrão) | Logs são rotacionados, comprimidos e expurgados |
| `false` | Logs são rotacionados **sem compressão** (`.log`); a retenção `keep_logs` ainda apaga os mais antigos |

Use `false` apenas para depurar ou quando outro processo lê os `.log` diretamente.
Em uso normal, deixe ligado — o gzip reduz os logs em 80% ou mais.

#### `keep_logs` — **tem mais de uma opção**

Quantos logs fechados manter. Cada execução gera um log com data e hora no
nome; os mais antigos são apagados.

| Valor | Efeito | Quando usar |
| --- | --- | --- |
| `0` | Guarda **tudo**, nunca apaga | Quer histórico completo |
| `1` a `365` | Mantém N logs, apaga o mais antigo | Padrão |

- **Padrão:** `7` (uma semana de execuções diárias).
- **Valores fora do intervalo** são ajustados: acima de 365 vira 365, negativo
  vira 0.
- **Valor não numérico** volta ao padrão (7).

Como o cálculo funciona: com `keep_logs: 3`, o AgeBackup guarda apenas os 3 logs
fechados mais recentes (a ordem vem da data/hora do nome) e apaga os anteriores.
O log da execução corrente nunca é apagado.

Para alterar sem refazer o assistente:

```sh
uv run agebackup-setup --logs
```

#### `compress`

| Valor | Efeito | Quando usar |
| --- | --- | --- |
| `true` (padrão) | Logs antigos viram `.gz` (gzip) | Normal |
| `false` | Logs antigos ficam em texto puro | Quer ler sem `zcat` |

O gzip reduz logs de texto em 80% ou mais. Não há motivo forte para desligar.

#### `directory`

Subpasta do destino onde os logs são gravados.

| Valor | Efeito |
| --- | --- |
| `"logs"` (padrão) | Logs em `<destino>/logs/` |
| `""` (vazio) | Logs na raiz do destino (comportamento antigo) |
| outro nome | Logs em `<destino>/<nome>/` |

O manifesto `.agebackup-manifest.json` **não** muda: continua na raiz do destino.

- **Caminhos absolutos** (`/etc`) e com `..` voltam ao padrão (`logs`): os logs
  precisam ficar dentro do backup.

Para alterar:

```sh
uv run agebackup-setup --logs
```

Evite escolher um nome de pasta que exista no Drive que você faz backup (por
exemplo, uma pasta `logs` na origem), para não misturar os logs do AgeBackup com os
arquivos copiados. Se acontecer, eles não colidem pelos nomes (os logs começam
com `.agebackup-`), mas ficam juntos.

### Seção `compactacao`

Controla o comando `agebackup-compactar`, que junta a pasta do backup inteira em
um `.tar.gz` datado. É um passo separado do backup.

#### `destino`

Pasta onde os arquivos compactados são gravados.

| Valor | Efeito |
| --- | --- |
| `""` (padrão) | Grava na pasta **acima** do backup |
| caminho | Grava nesse caminho (ex.: `/mnt/c/backups`) |

> A pasta de destino **não** pode ficar dentro do backup: senão o próprio
> arquivo entraria no backup e cresceria a cada execução.

#### `manter`

Quantos arquivos compactados ficam guardados.

| Valor | Efeito |
| --- | --- |
| `0` (padrão) | Guarda todos |
| `1` a `60` | Mantém só os N mais recentes; os demais são apagados |

Valores fora do intervalo são ajustados ao máximo (60). O nome
(`<pasta>_AAAAMMDD-HHMM.tar.gz`) já ordena cronologicamente.

A retenção **nunca apaga o full mais recente enquanto houver incrementais
guardados**: ele é a base necessária para restaurá-los (extraia o full e depois
os incrementais, em ordem). O arquivo recém-criado também é sempre preservado.

#### `prefixo`

Texto opcional inserido no nome do arquivo, entre a pasta e a data:
`<pasta>_<prefixo>_AAAAMMDD-HHMM.tar.gz` (ex.: `bkps_nuvem_20261019-1437.tar.gz`).

| Valor | Efeito |
| --- | --- |
| `""` (padrão) | Sem prefixo: `<pasta>_AAAAMMDD-HHMM.tar.gz` |
| texto | Acrescenta o texto antes da data |

Valores com separador de caminho (`/`, `\`) ou `..` são ignorados (o prefixo
entra no nome de um arquivo, não abre pasta). A opção `--prefixo X` sobrepõe o
valor configurado; `--prefixo ""` limpa.

### Resumo das opções múltiplas

| Campo | Opções | Padrão |
| --- | --- | --- |
| `scopes` | `drive.readonly`, `drive`, `drive.file` | `drive.readonly` |
| `folder_id` | vazio (Drive todo) ou ID de uma pasta | vazio |
| `include_shared_drives` | `true`, `false` | `false` |
| `logs.enabled` | `true`, `false` | `true` |
| `logs.keep_logs` | `0` a `365` | `7` |
| `logs.compress` | `true`, `false` | `true` |
| `logs.directory` | nome de subpasta ou vazio | `logs` |
| `compactacao.destino` | caminho ou vazio | vazio (pasta acima do backup) |
| `compactacao.manter` | `0` a `60` | `0` |
| `compactacao.prefixo` | texto ou vazio | vazio |

---

## 6. Executar o backup

### Sempre comece simulando

```sh
uv run agebackup-backup --dry-run
```

Isso lista o que **seria** baixado, sem gravar nada:

```
  baixaria     relatorio.pdf (2.0KB)
  baixaria     planilha (0B)

==============================================================
  Resumo
==============================================================
  128 arquivos, 128 a baixar, 0 inalterados

  Simulacao: nenhum arquivo foi gravado.
```

Confira a lista. Se estiver correta, siga.

### Executando de verdade

```sh
uv run agebackup-backup
```

```
==============================================================
  Backup do Google Drive
==============================================================
  Conta    : usuario@exemplo.com
  Destino  : /home/isaac/agebackup
  Pasta    : Drive inteiro
  Drives   : apenas o meu
  Modo     : real
  Logs     : /home/isaac/agebackup/logs

  baixando     relatorio.pdf...
  ok           relatorio.pdf

==============================================================
  Resumo
==============================================================
  128 arquivos, 96 baixados, 30 inalterados, 87.3MB novos
```

### Segunda execução

```sh
uv run agebackup-backup
```

```
  128 arquivos, 0 baixados, 128 inalterados
```

O agebackup compara a data de modificação do Drive com a do arquivo local e,
para arquivos binários (com tamanho informado pelo Drive), também o tamanho. Só
rebaixa o que mudou — um arquivo copiado com `cp -p` (mesmo `mtime`, conteúdo
diferente) é detectado e baixado de novo. Documentos nativos do Workspace não
têm tamanho útil no Drive, então nesses casos vale a data de modificação.

### Opções

| Opção | Efeito |
| --- | --- |
| `--dry-run` | Só lista; não grava nada |
| `--verbose`, `-v` | Mostra também os inalterados |
| `--falhas` | Lista as últimas falhas registradas |
| `--listar-grandes` | Lista os grandes que ainda estão só em PDF (esconde os já recuperados) |
| `--reconstruir-grandes` | Baixa o original/editável dos grandes já em PDF (`files.download`; reconstrução nativa como reserva) |
| `--logs` | Mostra os logs, a política e os comprimidos |
| `--check` | Confere o backup local contra o manifesto, sem tocar na API |
| `--workers N` | Downloads em paralelo (padrão: 4) |
| `--version` | Mostra a versão e sai |
| `-h`, `--help` | Mostra a ajuda |

**Código de saída:** `0` se tudo deu certo, `1` se houve falha (ver
[seção 11](#11-limitações-conhecidas)). Com `--check`, `1` significa erro de
integridade (arquivo faltando ou tamanho divergente); avisos isolados
(temporários órfãos, arquivos não constantes no manifesto) saem com `0`.

### Compactar o backup em um arquivo

O backup em si é uma pasta. Para guardar um retrato datado (em outro disco ou na
nuvem), o comando `agebackup-compactar` junta tudo em um único `.tar.gz`:

```sh
uv run agebackup-compactar          # gera <pasta>_AAAAMMDD-HHMM.tar.gz
uv run agebackup-compactar --listar # lista os arquivos gerados
```

A primeira compactação da semana é **full** (a pasta inteira); as demais são
**incrementais** (`<pasta>[_<prefixo>]_inc_AAAAMMDD-HHMM.tar.gz`), guardando só
os arquivos modificados desde o full. A semana é ISO (segunda a domingo) e o
estado fica em `.agebackup-compactacao.json`, na pasta de destino. Para forçar um
modo: `--full` ou `--incremental`. Para restaurar, extraia o full da semana e os
incrementais por cima, em ordem.

A gravação é atômica (escreve um `.tmp` e só então renomeia) e os `.tmp`
residuais ficam de fora do arquivo. O destino e a retenção vêm da seção
`compactacao` (ver a [seção 5](#seção-compactacao)); `--destino P` e `--manter N`
sobrepõem os valores configurados. É um passo **separado** do backup — pode ir no
cron logo depois dele (ver [seção 8](#8-agendar-execução-automática)).

---

## 7. Os logs

O agebackup mantém três logs e um manifesto. Por padrão, os **logs** ficam numa
subpasta `logs/` dentro do backup — o nome da pasta é configurável no Passo 4
do assistente (ou pela chave `logs.directory`). O **manifesto** fica na raiz do
backup.

```
~/agebackup/
├── logs/
│   ├── .agebackup-falhas.log
│   ├── .agebackup-removidos.log
│   └── .agebackup-envios.log
└── .agebackup-manifest.json
```

### O que cada um registra

| Arquivo | Registra | Nunca apaga conteúdo? |
| --- | --- | --- |
| `logs/.agebackup-falhas.log` | O que **não conseguiu baixar** | Só expurga por retenção |
| `logs/.agebackup-removidos.log` | O que **sumiu do Drive** | Só expurga por retenção |
| `logs/.agebackup-envios.log` | Status de cada **envio ao FTP** | Só expurga por retenção |
| `.agebackup-manifest.json` | Ligação arquivo local ↔ ID no Drive | Atualizado sempre |

### Arquivos removidos na origem

Quando um arquivo que o AgeBackup já baixou deixa de aparecer na listagem do
Drive, ele consulta o arquivo por ID para saber **por que** saiu:

```
  removido    notas-antigas.txt
  excluido    contrato-2025.pdf
  sem acesso  relatorio.pdf
  registrado em /home/isaac/agebackup/logs/.agebackup-removidos.log
```

| Rótulo | Significado | Situação típica |
| --- | --- | --- |
| `removido` | Ainda existe e não está na lixeira, mas saiu da listagem | Caso raro |
| `excluido` | Está na lixeira do Drive | Você apagou |
| `sem acesso` | A API respondeu 403/404 | Foi movido para uma pasta **não compartilhada** com a conta |

No resumo, `removido` e `excluido` entram como **"N removidos na origem"**;
`sem acesso` aparece separado como **"N sem acesso (fora do escopo)"**.

**O arquivo continua no seu computador.** O agebackup não apaga nada. A decisão é
sua.

Formato do log:

```
2026-10-12T12:39:38+00:00	removido	notas-antigas.txt
2026-10-12T12:41:02+00:00	excluido	contrato-2025.pdf
2026-10-12T12:45:10+00:00	sem_acesso	relatorio.pdf
```

Data e hora da detecção + motivo + caminho. Uma linha por arquivo.

**Como ele sabe o que foi removido?** O manifesto (`.agebackup-manifest.json`)
guarda a correspondência entre o caminho local e o ID no Drive. Isso evita
falsos positivos:

| Situação | Reporta como removido? |
| --- | --- |
| Baixou `a.pdf`, foi deletado do Drive | **sim** (`excluido`) |
| Arquivo movido para pasta não compartilhada | não (`sem acesso`) |
| Você mesmo colocou `nota.txt` na pasta | não |
| Arquivo que o AgeBackup nunca baixou | não |
| A listagem do Drive falhou no meio | não |
| Arquivo já limpo do disco antes | não |

### Arquivos que falharam

```
  Falhas (2):
    - contrato-restrito.pdf: bloqueado
        download bloqueado pelo dono do arquivo
    - video-grande: operacao_longa
        exige files.download (operação de longa duração); motivo da API: fileNotExportable
```

Categorias:

| Categoria | Significado | O que fazer |
| --- | --- | --- |
| `operacao_longa` | Tipo que só o `files.download` (LRO) entrega (ex.: Google Vids) e cujo download falhou | Repita; se persistir, baixe pela web |
| `grande_demais` | Passou de 10 MB e nem PDF nem editável couberam | Baixe o original pela web |
| `bloqueado` | O dono restringiu o download | Nada a fazer |
| `permissao` | A conta autenticada não tem acesso (HTTP 401/403) | Verifique se a pasta foi compartilhada com a conta do backup |
| `inexistente` | Sumiu do Drive durante o backup | Normal |
| `cota_excedida` | Limite de requisições da API (HTTP 403 com motivo de *rate limit* ou 429) | Espere ou peça mais cota; a retentativa automática pode resolver |
| `temporaria` | Erro 429/500/503 ou queda de rede | Repita; já tentou 3x sozinho |
| `erro_local` | Disco cheio, permissão de pasta | Verifique o destino |
| `erro_api` | Outro erro da API | Veja o detalhe no log |
| `listagem` | A listagem parou no meio | Repita o backup |

O log grava: data/hora, nome, categoria, tentativas, ID no Drive, detalhe,
caminho local completo e data de modificação no Drive. As duas últimas colunas
foram acrescentadas no fim; logs antigos de seis colunas continuam legíveis.

O **detalhe** mostra o status HTTP e o motivo devolvido pela API, mas nunca a URL
da requisição — ela pode conter links assinados (tokens temporários) que não
devem parar no log.

Consultar:

```sh
uv run agebackup-backup --falhas

# só as de hoje
grep "^2026-10-12" ~/agebackup/logs/.agebackup-falhas.log

# quantas de cada tipo
awk -F'\t' '{print $3}' ~/agebackup/logs/.agebackup-falhas.log | sort | uniq -c

# só as que falharam por exigir operação longa
awk -F'\t' '$3=="operacao_longa" {print $2}' ~/agebackup/logs/.agebackup-falhas.log
```

### Status dos envios ao FTP

Cada tentativa de envio — pela aba **Upload Manual** ou pelo comando
`agebackup-enviar` — acrescenta uma linha em `.agebackup-envios.log`. Envios que
falham também são registrados, para você saber o que faltou. Formato TSV:

```
data<TAB>status<TAB>arquivo<TAB>caminho<TAB>tamanho_local<TAB>tamanho_remoto<TAB>pasta_remota<TAB>conferencia<TAB>detalhe
```

| Coluna | Conteúdo |
| --- | --- |
| `data` | data/hora da tentativa (ISO 8601) |
| `status` | `ok` ou `falha` |
| `arquivo` | nome do arquivo enviado |
| `caminho` | caminho local completo |
| `tamanho_local` / `tamanho_remoto` | bytes; remoto `0` quando não conferido |
| `pasta_remota` | pasta calculada no servidor |
| `conferencia` | `tamanho`, `sha256` ou vazio |
| `detalhe` | mensagem de erro, quando houver |

Na interface, use a aba **Log** → **Carregar .agebackup-envios.log**; o filtro
`falha` mostra só o que não subiu.

### Rotação e retenção

Os logs são comprimidos a cada execução, dentro da pasta de logs:

```
~/agebackup/logs/
├── .agebackup-falhas.log                        # execução atual (texto)
├── .agebackup-falhas.2026-10-21-1842.log.gz     # execução anterior
├── .agebackup-removidos.log
├── .agebackup-removidos.2026-10-21-1842.log.gz
├── .agebackup-envios.log
└── .agebackup-envios.2026-10-21-1842.log.gz
```

Formatos antigos, com o mês no nome (`...2026-09.log.gz`), continuam sendo
lidos e respeitam a retenção.

Ler um compactado:

```sh
zcat ~/agebackup/logs/.agebackup-falhas.2026-09.log.gz | less
```

Listar tudo:

```sh
uv run agebackup-backup --logs
```

**Como a virada de execução é detectada:** a rotação roda **no início da
execução, antes de qualquer escrita**. Se um log existir nesse momento, ele é da
execução anterior e é fechado com a data/hora do próprio arquivo (mtime). Cada
log tem seu ciclo, de forma independente. Versões antigas usavam um arquivo de
marca, `.agebackup-mes`; ele **não é mais criado** e, se existir, é removido na
próxima execução e ignorado pela conferência.

A rotação é idempotente: rodar várias vezes sem um log corrente não faz nada
além do necessário. Duas execuções no mesmo minuto não se perdem: o conteúdo é
somado no mesmo arquivo comprimido.

**Configurando a retenção e a pasta dos logs:**

```sh
uv run agebackup-setup --logs
```

### Apagar logs manualmente

Nenhum log é apagado automaticamente além da retenção. Para liberar espaço:

```sh
rm ~/agebackup/logs/.agebackup-falhas.2026-08.log.gz
```

Não apague `.agebackup-manifest.json` — sem ele o AgeBackup perde a capacidade de
detectar remoções.

---

## 8. Agendar execução automática

O script `atualizar.sh` faz os três passos em sequência: baixa o backup,
compacta (full/incremental) e envia para o FTP (o `.tar.gz` e os logs). Falhas
parciais de download **não** impedem os passos seguintes.

Edite o crontab:

```sh
crontab -e
```

Backup, compactação e envio todo dia às 22h:

```cron
PATH=/home/isaac/.local/bin:/usr/local/bin:/usr/bin:/bin
0 22 * * * /home/isaac/projetos/agebackup/atualizar.sh >> /home/isaac/agebackup-atualizar.log 2>&1
```

Detalhes que importam:

- **A linha `PATH=` é necessária**: o cron não herda `~/.local/bin`, onde o `uv`
  costuma ficar. Sem ela, o script falha com `uv: command not found`.
- **`>>` e não `>`**: acrescentar, para preservar o histórico.
- O script usa `flock`: se a execução anterior ainda estiver rodando, a nova sai
  sem fazer nada.
- **Verifique** rodando: `tail -20 ~/agebackup-atualizar.log`.

O resultado de cada passo fica nos logs do projeto (`logs/backup.log`,
`logs/compactacao.log`, `logs/envio.log`) e os logs do backup vão para o servidor
FTP (`/ano/mês/logs/`) para conferência remota.

---

## 8b. Enviar para o FTP

O `agebackup-enviar` sobe o `.tar.gz` mais recente para a pasta do ano e do mês
(`/2026/10/`), confere o tamanho no servidor e mantém os 7 mais recentes. O
arquivo recém-enviado é sempre preservado pela retenção. Em seguida, envia os
**logs** para a subpasta `logs/` do mesmo mês; a retenção dos logs considera
apenas `.log.gz` e `.log`, nunca apagando `.tar.gz` que estejam nessa pasta.

```sh
uv run agebackup-enviar                       # envia o mais recente e os logs
uv run agebackup-enviar --dry-run             # simula
uv run agebackup-enviar --sem-logs            # não envia os logs
uv run agebackup-enviar --verificar-sha256    # prova byte a byte (baixa de volta)
uv run agebackup-enviar --conferir P          # só confere um arquivo já enviado
```

As credenciais podem ficar **cifradas no próprio `agebackup.json`**, na seção
`ftp` (host, porta, usuário, senha e TLS), editáveis na GUI em
**Configuração → Envio (FTP/FTPS)**.

Ainda é aceito um arquivo externo, com permissão `600`:

```
ftp://servidor.exemplo.de
user: usuario
password: senha
```

O caminho é `envio.credenciais` na configuração (padrão `ftp.ini` na pasta do
aplicativo). Ele só é usado quando a seção `ftp` está vazia. A conexão usa
**FTPS explícito** quando `tls` está ligado; `tls = false` força FTP puro.

---

## 8c. Rotina para um segundo destino (regra 3-2-1)

O backup principal mantém uma cópia do Drive no disco. A **rotina** é a camada
seguinte: pega a pasta do backup e a replica em um destino próprio — outro disco
ou uma unidade de rede **já montada** (a rotina não monta nada), ou um servidor
FTP/FTPS via `tipo: "ftp"`. É o "2" da regra 3-2-1: uma segunda mídia,
independente do Google.

Há dois modos, escolhidos por `destinos[].tipo` (padrão `local`):

- **`local`**: grava **snapshots completos** (`AAAA-MM-DDTHHMMSS-<tipo>`) com
  hardlinks, um ponto no tempo por execução (detalhes abaixo).
- **`ftp`**: mantém um **espelho** da pasta de backup no servidor — envia só o
  que mudou e remove o que sumiu, sem criar snapshots remotos.

### Configuração

A rotina não tem tela no assistente; ela é configurada no `agebackup.json`,
na chave `rotina` (que pode ser acrescentada à mão):

```json
{
  "rotina": {
    "destinos": [
      { "nome": "nas", "caminho": "/mnt/nas/bkps-rotina", "ativo": true },
      { "nome": "hd-externo", "caminho": "/media/isaac/Backup", "ativo": false },
      { "nome": "bkps-rotina", "tipo": "ftp", "caminho": "bkps-rotina", "ativo": true }
    ],
    "manter": { "full": 4, "incremental": 14, "diferencial": 8 }
  }
}
```

| Campo | Padrão | O que faz |
| --- | --- | --- |
| `destinos[].nome` | — | Apelido, usado em `--destino` e no nome do estado (obrigatório) |
| `destinos[].tipo` | `local` | `local` = pasta/unidade montada; `ftp` = pasta no servidor do bloco `ftp` |
| `destinos[].caminho` | — | Pasta local (ou unidade montada) no modo `local`; caminho **relativo no servidor** no modo `ftp` (obrigatório) |
| `destinos[].ativo` | `true` | `false` desliga o destino sem apagar a entrada |
| `manter.full` | `4` | Quantos snapshots `full` guardar (`0` = todos) |
| `manter.incremental` | `14` | Quantos `incremental` guardar (`0` = todos) |
| `manter.diferencial` | `8` | Quantos `diferencial` guardar (`0` = todos) |

Entradas sem `nome` ou `caminho` são ignoradas. A retenção é limitada a 365.

### Semântica dos três tipos

Todos produzem uma **árvore completa**: qualquer arquivo pode ser copiado
direto do snapshot, sem "aplicar" incrementais. A diferença é quanto é copiado:

| Tipo | Âncora | O que copia |
| --- | --- | --- |
| `full` | nenhuma | Tudo, do zero. Ponto no tempo **independente** (sem hardlink a runs anteriores) |
| `incremental` | último snapshot (de qualquer tipo) | Só o que mudou desde a âncora |
| `diferencial` | último `full` | Só o que mudou desde a âncora |

Arquivos com o mesmo tamanho e `mtime_ns` da âncora viram **hardlinks**
destino → destino: só uma entrada de diretório, sem gastar espaço. Como o link
é sempre dentro da própria âncora/destino, funciona mesmo quando a fonte está
em outro sistema de arquivos. Se o destino não suportar hardlink (alguns
SMB/exFAT), a rotina avisa e copia os inalterados — o snapshot fica correto,
mas ocupa mais espaço.

Casos de borda:

- **Primeiro run** de um destino: qualquer tipo vira `full` (não há âncora).
- **`--diferencial` sem `full` anterior**: degrada para `full`, com aviso.
- **Arquivo removido na fonte**: não entra no snapshot novo, mas continua nos
  snapshots anteriores (nada é apagado durante a cópia).
- **Falha ou queda no meio**: o snapshot fica como `.<nome>.tmp`, não é
  promovido e não vira âncora; o próximo run limpa o resto.
- **Destino dentro da fonte** (ou igual a ela): recusado, para não criar
  recursão.
- **Item ilegível na fonte** (permissão, link simbólico de pasta): a execução
  aborta antes de gravar qualquer snapshot — melhor falhar do que gerar um
  snapshot incompleto em silêncio.
- **`*.tmp`**: um parcial de download (quando o arquivo final existe ao lado)
  fica de fora; um arquivo legítimo terminado em `.tmp`, vindo do Drive, entra
  normalmente.
- **Nomes de destino repetidos**: dois destinos não podem gerar o mesmo arquivo
  de estado (mesmo `nome`, ou nomes que só diferem em pontuação); a rotina
  recusa e pede para renomear um deles.
- **Sem trava própria**: evite duas execuções simultâneas no mesmo destino
  (o cron deve espaçar os horários).

### Destino FTP (espelho)

Com `tipo: "ftp"` a rotina **não cria snapshots**: ela mantém `caminho` como um
espelho da pasta de backup. O host, a porta, o usuário, a senha cifrada e o TLS
vêm do bloco `ftp` global do `agebackup.json` — o mesmo usado pelo
`agebackup-enviar`. A conexão usa FTPS explícito quando `ftp.tls` está ligado.
O `caminho` do destino é **relativo** ao servidor; não use `/` no início nem
`.`/`..`.

Semântica do espelho:

- Um arquivo é considerado igual quando o **tamanho** bate com o da fonte;
  `--full` ignora essa comparação e **reenvia tudo**. No FTP, `--incremental`
  e `--diferencial` são sinônimos (não há âncora nem hardlink remoto).
- Cada envio grava primeiro um temporário `.agebackup.tmp` e só depois faz o
  `RNTO` para o nome final; se o alvo existir e o servidor recusar sobrescrever,
  o antigo é guardado, trocado e removido. Restos de execuções interrompidas
  são limpos no início do run.
- Arquivos que sumiram da fonte e pastas que ficaram vazias são removidos
  **depois** que todos os envios terminam com sucesso. Se qualquer envio falhar,
  nada é apagado. Se a fonte estiver vazia e o espelho cheio, a execução aborta
  sem apagar nada.
- `manter` **não** se aplica ao FTP. Não há histórico no servidor: ele continua
  nos `.tar.gz` do `agebackup-enviar`. Para restaurar, copie a árvore remota de
  volta — ela é sempre a cópia mais recente da pasta de backup.
- `--check` é somente leitura e **não cobre FTP**: sem `--destino`, os destinos
  FTP são ignorados com um aviso; com `--destino` apontando para um FTP, o
  comando recusa. Para conferir o espelho, use a própria rotina (ou `--full`
  para reenviar tudo).
- A pasta remota deve ser **exclusiva**: a rotina recusa um `caminho` vazio,
  igual ao do envio (`envio.pasta_remota`/`ftp.pasta_remota`) ou que o
  sobreponha, e também um nome de ano (`^\d{4}$`) quando o envio usa a raiz.
  Dois destinos FTP não podem apontar para a mesma pasta. **Nunca aponte o
  espelho para uma pasta compartilhada**: o conteúdo que não estiver na fonte
  é apagado.

O estado de um destino FTP fica na fonte, em
`.agebackup-rotina/estado-<nome>.json`, no formato `versao: 2`, `modo: "ftp"`.
Ele guarda os **50** runs mais recentes (sem snapshots para reconstruir);
`--status --destino NOME` mostra a última sincronização sem abrir a rede.
Destinos `local` também gravam `versao: 2` (com `modo: "local"`), e arquivos
de estado `versao: 1` continuam legíveis.

### Layout no destino (modo local)

Cada execução cria `AAAA-MM-DDTHHMMSS-<tipo>`:

```
/mnt/nas/bkps-rotina/
├── 2026-11-01T220000-full/
├── 2026-11-02T220000-inc/
├── 2026-11-03T220000-inc/
└── 2026-11-08T220000-full/
```

O estado de cada destino fica na **fonte**, em
`.agebackup-rotina/estado-<nome>.json` (fora dos snapshots). Ele registra os
runs, contadores e o último `full`; se o arquivo sumir ou ficar inválido, a
lista é reconstruída a partir dos diretórios no disco.

### Comandos

```sh
uv run agebackup-rotina --dry-run        # simula (não grava nada)
uv run agebackup-rotina                  # incremental (padrão)
uv run agebackup-rotina --full           # cópia completa
uv run agebackup-rotina --diferencial    # desde o último full
uv run agebackup-rotina --destino nas    # só um destino
uv run agebackup-rotina --status         # snapshots existentes
uv run agebackup-rotina --check          # confere os snapshots (offline)
uv run agebackup-rotina --check --destino nas --run ID   # um snapshot específico
uv run agebackup-rotina --destino bkps-rotina # espelha só o destino FTP
uv run agebackup-rotina --status --destino bkps-rotina  # última sync do FTP
uv run agebackup-rotina --version        # mostra a versão
```

O `--dry-run` mostra quantos arquivos seriam copiados e ligados (e quanto seria
copiado) e quantos snapshots a retenção removeria, sem gravar nada. Num destino
FTP ele mostra o que seria enviado/removido, sem tocar no servidor.

O `--check` é somente leitura e não usa a rede: confere o snapshot mais recente
de cada destino ativo contra o manifesto que ele mesmo carrega. Com
`--destino NOME` (que também filtra o `--status`), restringe a um destino; com
`--run ID`, confere um snapshot específico e exige `--check` e `--destino`.
Snapshot sem manifesto, arquivo faltando ou tamanho divergente saem com `1`.

O código de saída é `0` quando tudo deu certo e `1` se um destino estava
inacessível, sem permissão de escrita ou se a cópia de algum arquivo falhou
(os outros destinos continuam). Flags de tipo são mutuamente exclusivas, e uma
flag desconhecida vira erro de uso (código `2`).

### Restaurar

Não há formato proprietário: copie o arquivo de dentro do snapshot desejado.
Num destino FTP, copie a árvore remota direto — ela é o espelho mais recente da
pasta de backup (o histórico fica nos `.tar.gz` do `agebackup-enviar`).

```sh
cp "/mnt/nas/bkps-rotina/2026-11-06T223000-inc/Documentos/contrato.docx" ~/
```

### Agendar

Depois do backup diário, um incremental; um `full` por semana (domingo):

```cron
PATH=/home/isaac/.local/bin:/usr/local/bin:/usr/bin:/bin
30 22 * * * cd /home/isaac/projetos/agebackup && uv run agebackup-rotina >> logs/rotina.log 2>&1
30 22 * * 0 cd /home/isaac/projetos/agebackup && uv run agebackup-rotina --full >> logs/rotina.log 2>&1
```

> Não agende o `full` e o incremental no mesmo horário: o segundo encontraria o
> primeiro ainda em andamento. A rotina não tem trava própria — evite execuções
> simultâneas no mesmo destino.

---

## 9. Referência de comandos

### Configuração

| Comando | O quê |
| --- | --- |
| `uv run agebackup-setup` | Assistente completo (4 passos) |
| `uv run agebackup-setup --status` | Mostra o estado atual |
| `uv run agebackup-setup --test` | Testa a conexão com a API |
| `uv run agebackup-setup --logs` | Edita pasta, rotação e retenção dos logs |
| `uv run agebackup-setup --reset` | Apaga a configuração |

### Backup

| Comando | O quê |
| --- | --- |
| `uv run agebackup-backup --dry-run` | Simula, não grava |
| `uv run agebackup-backup` | Executa |
| `uv run agebackup-backup -v` | Detalhado |
| `uv run agebackup-backup --falhas` | Últimas falhas |
| `uv run agebackup-backup --listar-grandes` | Grandes ainda só em PDF (com link) |
| `uv run agebackup-backup --reconstruir-grandes` | Baixa o original dos grandes já em PDF |
| `uv run agebackup-backup --logs` | Logs e política de rotação |
| `uv run agebackup-backup --check` | Verifica integridade do backup local (offline) |

### Compactação

| Comando | O quê |
| --- | --- |
| `uv run agebackup-compactar` | Compacta: full na primeira da semana, incremental depois |
| `uv run agebackup-compactar --full` | Força a compactação full |
| `uv run agebackup-compactar --incremental` | Força a incremental (só o que mudou) |
| `uv run agebackup-compactar --destino P` | Grava em `P` |
| `uv run agebackup-compactar --manter N` | Mantém só os N arquivos mais recentes |
| `uv run agebackup-compactar --listar` | Lista os arquivos gerados |
| `uv run agebackup-compactar --dry-run` | Simula, não grava |

### Envio para FTP

| Comando | O quê |
| --- | --- |
| `uv run agebackup-enviar` | Envia o `.tar.gz` mais recente e os logs |
| `uv run agebackup-enviar --arquivo P` | Envia um arquivo específico |
| `uv run agebackup-enviar --manter N` | Mantém só os N arquivos no servidor |
| `uv run agebackup-enviar --sem-logs` | Não envia os logs |
| `uv run agebackup-enviar --verificar-sha256` | Confere byte a byte (baixa de volta) |
| `uv run agebackup-enviar --conferir P` | Só confere um arquivo já enviado |
| `uv run agebackup-enviar --dry-run` | Simula, não envia |

### Rotina (segundo destino)

| Comando | O quê |
| --- | --- |
| `uv run agebackup-rotina` | Snapshot incremental (padrão) em todos os destinos ativos |
| `uv run agebackup-rotina --full` | Cópia completa e independente |
| `uv run agebackup-rotina --diferencial` | Só o que mudou desde o último full |
| `uv run agebackup-rotina --destino NOME` | Executa apenas um destino |
| `uv run agebackup-rotina --status` | Lista os snapshots de cada destino |
| `uv run agebackup-rotina --dry-run` | Simula, não grava |

---

## 10. Problemas comuns

### "gcloud CLI não encontrado"

A gcloud CLI não está instalada. Você pode instalá-la (veja a
[seção 2](#2-pré-requisitos)) **ou** usar o método Service Account, que não
depende dela: rode `uv run agebackup-setup` e escolha a opção `2`.

### "cloud-platform scope is required but not requested"

Versões recentes do gcloud recusam emitir credenciais só com escopos restritos
como o do Drive. O agebackup já pede os **dois** escopos automaticamente
(`drive.readonly` + `cloud-platform`). Se você estiver rodando o gcloud na mão,
inclua o `cloud-platform`:

```sh
gcloud auth application-default login \
  --scopes https://www.googleapis.com/auth/drive.readonly,https://www.googleapis.com/auth/cloud-platform
```

### O navegador não abre (WSL, servidor, SSH)

O agebackup detecta o WSL e usa `--no-launch-browser`: ele imprime uma URL. Copie,
abra no navegador do Windows (ou de outra máquina), autorize, copie o código e
cole de volta no terminal. Se nem isso funcionar, use o método **Service
Account** (opção `2`), que não precisa de navegador.

### "Credenciais ausentes"

```sh
gcloud auth application-default login
uv run agebackup-setup
```

Ou, sem gcloud, escolha o método Service Account no assistente.

### A autenticação anterior parou de funcionar

Rode `uv run agebackup-setup`. No Passo 1 o AgeBackup **testa** as credenciais e, se
estiverem quebradas, avisa e já sugere reautenticar (a opção "manter" deixa de
aparecer). Se preferir começar limpo, responda `n` à pergunta "Usar a
configuracao existente?".

### App "não verificado" no navegador

Escolha **Avançado** → **Acessar o AgeBackup (não seguro)**. É esperado: o AgeBackup é
um projeto próprio, fora da lista de apps verificados do Google.

### Arquivos aparecem como "arquivo (1).ext"

Já existe um arquivo com esse nome na pasta. O agebackup nunca sobrescreve: cria um
novo com sufixo.

### Download marcado como `bloqueado`

O dono do arquivo restringiu o download
([`canDownload`](https://developers.google.com/workspace/drive/api/reference/rest/v3/files)
é `false`). Não há como contornar.

### Erro de cota (`cota_excedida`)

Você atingiu o limite de requisições da API. A API costuma devolver **HTTP 403**
com um motivo de *rate limit* (`rateLimitExceeded`, `userRateLimitExceeded`,
`dailyLimitExceeded` ou `sharingRateLimitExceeded`), além do clássico 429. Esses
casos contam como falha **temporária** e entram na retentativa automática; se
persistirem, espere algumas horas ou peça
[aumento de cota](https://developers.google.com/workspace/drive/api/guides/limits).

### `erro_local: disco cheio`

O destino não tem espaço. O backup precisa de espaço aproximadamente igual ao
tamanho do Drive.

### `build-essential` ausente

Só é necessário se alguma dependência compilar código nativo. Não afeta o uso
normal:

```sh
sudo apt-get update && sudo apt-get install -y build-essential
```

---

## 11. Limitações conhecidas

Seja claro sobre o que **não** funciona:

| Limitação | Detalhe |
| --- | --- |
| **Reconstrução nativa é estrutural, não fiel** | Quando o `files.download` falha, o AgeBackup cai para `.pdf` (e reconstrói o formato editável quando a API nativa está habilitada; um Doc grande ainda sai como `.md` pelo export do Drive). A reconstrução preserva o conteúdo, mas não o tema/transições/mídia — por isso leva o sufixo `.reconstruido`. Só se nada der certo o arquivo vira `grande_demais` |
| **Alguns tipos nativos exigem `files.download`** | O Google Vids (`application/vnd.google-apps.video`) recusa `files.export` (`fileNotExportable`) e só sai como `.mp4` pelo `files.download` (LRO). Se esse download falhar mesmo após as repetições, o arquivo é registrado como `operacao_longa` |
| **Não sincroniza de volta** | É somente leitura, por opção de segurança |
| **Não apaga arquivos locais** | Só registra a remoção no log |
| **Não baixa versões anteriores** | Só a versão atual de cada arquivo |
| **Não agenda sozinho** | Use cron |
| **Destino da rotina sem hardlink** | Em sistemas de arquivos que não suportam hardlink (alguns SMB/exFAT), a rotina copia os arquivos inalterados em vez de linkar. Os snapshots ficam corretos, mas cada um ocupa o espaço de uma cópia completa |
| **Não apaga a cópia antiga em renomeação com conteúdo alterado** | Se um arquivo muda de nome **e** de conteúdo, o AgeBackup baixa a nova versão no lugar novo e a cópia antiga fica no disco (não apaga nada localmente); o `--check` a lista como fora do manifesto. Renomeação ou mudança de pasta sem mudança de conteúdo é resolvida movendo a cópia local, sem rebaixar |
| **Testes usam servidor emulado** | A suíte automatizada roda contra um servidor HTTP local; o caminho real já foi verificado manualmente com uma conta somente-leitura |

### Sobre a última limitação

Isto é importante: o código está coberto por **631 testes** que rodam contra um
servidor HTTP local emulado, reproduzindo o comportamento da API. O caminho
real já foi exercitado manualmente (leitura somente, com uma Service Account),
mas não é coberto pela suíte automatizada.

Sugestão: rode primeiro o `--dry-run`, e depois faça o backup de uma pasta
pequena (usando `folder_id`) antes de soltar o Drive inteiro.

---

## 12. Empacotamento (executável autônomo)

Além do `uv build` (wheel/sdist), o projeto pode ser congelado em **executáveis
autônomos** com o [PyInstaller](https://pyinstaller.org/), que dispensam Python
e `uv` na máquina de destino:

```bash
./packaging/build.sh
# dist/agebackup-gui   dist/agebackup-backup   dist/agebackup-setup   dist/agebackup-compactar   dist/agebackup-enviar   dist/agebackup-rotina
```

| Aspecto | Detalhe |
| --- | --- |
| Formato | `onefile` (arquivo único), um binário por comando real |
| Conteúdo | interpretador, dependências e *data files* (templates `.pptx`/`.docx`, `cacert.pem`, discovery docs da API) |
| Plataforma | específico do SO; ainda depende da glibc do sistema (não é estático) |
| Binários | `agebackup-gui`, `agebackup-backup`, `agebackup-setup`, `agebackup-compactar` e `agebackup-enviar`; o entry point `agebackup` (placeholder) **não** é empacotado |

Os *data files* entram à mão nos specs porque a análise estática não os enxerga.
Em especial, os discovery docs (`drive.v3`, `slides.v1`, `docs.v1`, `sheets.v4`)
são **obrigatórios**: `googleapiclient.discovery.build` usa descoberta estática
por padrão (sem fallback de rede). Detalhes em
[packaging/README.md](packaging/README.md). Para levar os binários a outro
servidor (pré-requisitos, permissões, Service Account, FTP e `systemd`), veja
[DEPLOY.md](DEPLOY.md).

---

## Estrutura do projeto

```
~/projetos/agebackup/
├── src/agebackup/
│   ├── backup.py      # motor do backup
│   ├── cli.py         # comando agebackup-backup
│   ├── compactacao.py # comando agebackup-compactar (.tar.gz full/incremental)
│   ├── config.py      # configuração, credenciais, política de logs
│   ├── drive.py       # cliente da Drive API e download
│   ├── falhas.py      # log de falhas
│   ├── ftp.py         # comando agebackup-enviar (envio e conferência no FTP)
│   ├── manifest.py    # manifesto e log de remoções
│   ├── reconstruir.py # reconstrói .pptx/.docx/.xlsx de nativos grandes
│   ├── rotacao.py     # rotação por execução e retenção
│   ├── rotina.py      # comando agebackup-rotina (snapshots no 2º destino)
│   ├── setup.py       # tela de configuração
│   └── verificacao.py # verificação offline de integridade (--check)
├── packaging/         # executável autônomo (PyInstaller)
├── tests/             # 631 testes
├── USERGUIDE.md        # guia do usuário
└── .opencode/skills/  # documentação de referência da API
```

## Referência da API

- [Visão geral da Drive API](https://developers.google.com/workspace/drive/api/guides/about-sdk)
- [Download e export](https://developers.google.com/workspace/drive/api/guides/manage-downloads)
- [Escolha de escopos](https://developers.google.com/workspace/drive/api/guides/api-specific-auth)
- [Erros comuns](https://developers.google.com/workspace/drive/api/guides/handle-errors)
- [Limites de uso](https://developers.google.com/workspace/drive/api/guides/limits)