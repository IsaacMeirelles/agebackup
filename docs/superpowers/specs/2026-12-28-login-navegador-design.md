# Design — Login no navegador (opção 1 do setup) sem gcloud

Data: 2026-12-28
Status: aguardando aprovação do operador

## Intenção e porquê

A opção 1 do assistente (`agebackup-setup`) chama o executável `gcloud`. Na
máquina de teste Windows ele não existe, e o assistente encerra com
"Configuração cancelada" sem abrir o navegador. Mesmo com gcloud instalado, o
Windows nativo gravaria o ADC em `%APPDATA%\gcloud\`, onde o AgeBackup não
procura.

A opção 1 passa a fazer o login OAuth ela mesma, no navegador, sem depender de
gcloud — em qualquer máquina (Windows, Linux, WSL).

## Objetivos

- Opção 1 abre o navegador (fluxo localhost com `google_auth_oauthlib`, já
  dependência do projeto e já embutida no exe; usa apenas `wsgiref` da stdlib —
  zero dependências novas).
- O JSON `authorized_user` resultante (com `refresh_token`) é cifrado em
  `account.adc_json_criptografado` — a leitura já existe em `build_credentials`
  e funciona em todas as plataformas.
- `auth_method = adc`; validação e e-mail via `verify_connection` existente.
- Falha de login nunca encerra o assistente em silêncio: imprime o motivo e
  volta ao menu de método (1 navegador / 2 service account / 3 manter).
- WSL/sem navegador: a URL é impressa para abrir manualmente (localhost do WSL2
  é visível para o navegador do Windows).
- Testes com o fluxo mockado; suíte verde no Linux e Windows do CI.

## Não objetivos

- Botão de login na GUI (futuro; a aba Configuração segue importando ADC de
  arquivo).
- Remover o caminho de login via gcloud (`login()` permanece no código).
- Gravar o arquivo ADC do gcloud (credencial fica só cifrada no agebackup.json).
- Verificação do app no Google (a tela "não verificado" segue a doc atual).

## Restrições

- Precisa de um **client ID OAuth tipo "Desktop app"** do projeto do GCP.
  `client_id` + `client_secret` entram como constantes em `config.py` (prática
  padrão p/ apps instalados — o Google trata o secret de desktop como público).
- Escopos idênticos ao fluxo gcloud: `drive.readonly` + os 3 de reconstrução +
  `cloud-platform`.
- Nenhuma dependência nova; nenhum arquivo novo de dados no exe.

## Abordagens consideradas

1. **Embutir a gcloud CLI no zip** — recusada: ~+200 MB de zip, licenciamento
   cinzento, exige achar a gcloud bundled e ainda consertar o caminho do ADC;
   não ataca a causa raiz.
2. **Login OAuth próprio no assistente** — escolhida: resolve em qualquer
   máquina, sem gcloud, sem crescer o zip; a infraestrutura de leitura
   (`adc_json_criptografado`) já existe.
3. **Só melhorar a mensagem de erro** — recusada: o login continuaria sem
   navegador.

## Decisões (como fica)

- Nova função em `src/agebackup/config.py`, junto de `login()`:
  `login_navegador(scopes, client_id=None, client_secret=None)` — monta
  `InstalledAppFlow` com o cliente OAuth recebido (ou, na falta dele, com as
  constantes embutidas), roda `run_local_server(port=0)` com mensagens em PT,
  devolve o JSON da credencial.
- Resolução do cliente OAuth, em ordem: **constantes embutidas** →
  **`account.oauth_client_id`/`oauth_client_secret` salvos no agebackup.json** →
  **pergunta ao usuário** (com instruções de criação: console do GCP →
  Credenciais → ID do cliente OAuth → tipo "App para computador").
- O cliente digitado é armazenado em `account.oauth_client_id/secret` (texto
  plano — o secret de app instalado é público por definição, documentação do
  Google) junto com o login bem-sucedido; execuções seguintes não perguntam de
  novo. Falha de login não persiste nada.
- Falha de login com cliente do usuário oferece "digitar outro cliente e
  tentar de novo" antes de voltar ao menu.
- `_configurar_adc` em `setup.py` reescrito: sem exigir gcloud; imprime a URL e
  tenta abrir o navegador; em qualquer falha, mensagem + retorno ao menu de
  método (nada de `SystemExit`).
- Menu: "1) Login no navegador (conta Google)".
- Reuso de credencial existente (ADC cifrado ou arquivo do gcloud) segue como
  hoje, com o mesmo prompt "Fazer login novamente?".

## Em aberto (só o operador resolve)

- **Opcional** (não bloqueia mais): criar o OAuth client e enviar
  `client_id`/`client_secret` para virar as constantes embutidas — dispensaria
  a pergunta na primeira execução. Sem ele, o assistente pergunta e grava:
  console.cloud.google.com → projeto do AgeBackup → APIs e Serviços →
  Credenciais → Criar credenciais → ID do cliente OAuth → tipo **App para
  computador (Desktop)** → nome "AgeBackup". A tela de consentimento já existe;
  o aviso de app não verificado é o já documentado no USERGUIDE.

## Deixado para o implementador

- Seams de teste (mock do `InstalledAppFlow`), timeout do `run_local_server`,
  textos exatos das mensagens e ajuste do help/README/USERGUIDE. Ao final,
  nova release (tag) sob permissão do operador, como v0.3.1.
