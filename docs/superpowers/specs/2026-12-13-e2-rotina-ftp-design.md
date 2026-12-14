# E2: rotina em espelho para destinos FTP/FTPS

- Data: 2026-12-13
- Status: aprovado (validação no homolog antes da promoção)
- Contexto: o backup local (E1) cria snapshots full/incremental/diferencial
  com hardlinks em pastas e unidades montadas. Falta o "3" da regra 3-2-1
  fora de casa: uma cópia navegável do backup em um servidor FTP/FTPS.

## Intenção

Levar a rotina para um servidor FTP/FTPS, mantendo **uma árvore remota
espelhada** da pasta de backup: envia arquivos novos ou alterados, apaga os
que sumiram da fonte e poda pastas vazias. Sem hardlink remoto, snapshots
completos custariam ~16 GB e 68 mil arquivos por execução (com a retenção
padrão, ~400 GB no servidor); o espelho custa um backup fixo e executa rápido.
O histórico offsite continua nos `.tar.gz` que o `agebackup-enviar` manda
(full semanal + incrementais).

## Objetivos

1. Aceitar destinos `tipo: "ftp"` na chave `rotina` do `agebackup.json`,
   usando o bloco `ftp` global já configurado (Hetzner storagebox, FTPS,
   senha cifrada).
2. Sincronizar a fonte com a pasta remota: enviar novos/alterados, remover
   os que não existem mais na fonte e podar diretórios vazios.
3. Ser seguro em falhas: nada é apagado no servidor se algum envio falhar;
   arquivos sobem para um nome temporário e são renomeados por cima.
4. Manter o comportamento local intacto e permitir destinos locais e FTP
   no mesmo `agebackup.json`.
5. `--status`, `--destino`, `--dry-run` e `--full` funcionando para FTP;
   `--check` continua sendo só para destinos locais.

## Não-objetivos

- Snapshots remotos com histórico/retemção por pasta (a opção descartada).
- Cópia no lado do servidor (`SITE CPFR/CPCT`), retomada de arquivo parcial,
  envio paralelo ou ETA.
- Verificação remota byte a byte (`--check` em FTP); `--full` reenvia tudo.
- Credenciais por destino (usa o `ftp` global); GUI para a rotina.
- Alterar o formato dos snapshots locais ou a semântica de retenção local.

## Anti-objetivos

- Apagar qualquer coisa no servidor antes de todos os envios do run darem
  certo.
- Expor senha em log, mensagem de erro ou estado.
- Tocar a rede nos testes.
- Quebrar configurações existentes (destino sem `tipo` continua local) ou
  as flags atuais (`--destino`, `--status`, `--dry-run`, `--check`, `--run`).
- Duplicar a lógica de conexão/credenciais/`STOR`: reutilizar `ftp.py`.

## Restrições

- Python 3.14, `uv`, apenas a biblioteca padrão (`ftplib`); sem dependência
  nova.
- Alvo real: Hetzner storagebox, FTPS explícito, credenciais do bloco `ftp`
  do `agebackup.json` (a senha é decifrada por `crypto_ftp`).
- Interface e mensagens em português, commits sem acentos.
- Nenhum teste abre rede; servidor FTP falso local, como já se faz em
  `tests/test_ftp.py`.
- O binário `agebackup-rotina` continua sendo um PyInstaller onefile; o
  módulo novo é Python puro e não muda o spec.
- A versão continua `0.1.0` nesta fase.

## Abordagens consideradas

1. **Snapshots completos remotos** (fiel à semântica da E1): uma pasta
   datada por execução, como no destino local. Simples de entender e
   restaurar, mas sem hardlink remoto cada snapshot é uma árvore inteira:
   ~16 GB e 68 mil `STOR` por run, ~400 GB com a retenção padrão. Descartada
   pelo custo de banda, tempo e armazenamento.
2. **Espelho incremental (escolhida):** uma árvore remota única, sincronizada
   por diferença (tamanho ou ausência), com remoção do que saiu da fonte.
   Entrega a cópia offsite navegável com custo fixo e execução curta; o
   histórico offsite fica nos `.tar.gz`.
3. **Híbrido (espelho + full datado mensal):** mantém um histórico esparso,
   ao custo de mais um envio completo por mês e mais código de retenção.
   Fica para depois, se o histórico no FTP passar a ser necessário.

## Desenho

### Configuração

`DestinoRotinaConfig` ganha `tipo: str = "local"`. Valores aceitos: `local`
(pasta ou unidade montada, comportamento atual) e `ftp`. Um `tipo`
desconhecido não é silenciosamente tratado como local: a rotina recusa o
destino com erro claro (evita criar pasta local por engano).

```json
{
  "rotina": {
    "destinos": [
      { "nome": "nas", "caminho": "/mnt/nas/bkps-rotina" },
      { "nome": "hetzner", "tipo": "ftp", "caminho": "bkps-rotina" }
    ],
    "manter": { "full": 4, "incremental": 14, "diferencial": 8 }
  }
}
```

- No destino FTP, `caminho` é a pasta remota **relativa à raiz do login**
  (ex.: `bkps-rotina`). Barras nas pontas são normalizadas; `..` e caminhos
  absolutos são recusados. A pasta é criada no primeiro run.
- A pasta deve ser **exclusiva do espelho**: raiz vazia, `/` ou igual à
  pasta usada pelo `agebackup-enviar` (`ftp.pasta_remota`/`envio.pasta_remota`)
  é recusado, para não apagar `.tar.gz` do envio.
- Dois destinos FTP ativos não podem usar a mesma pasta remota (o estado é
  por `nome`, mas o conteúdo remoto seria disputado).
- A varredura da fonte é a autoridade: pastas vazias da fonte também são
  criadas no remoto. Nomes remotos vindos da listagem com `/` ou `..` são
  ignorados com aviso, nunca apagados.
- O bloco `ftp` global precisa ter host e usuário; senão o destino FTP falha
  com "FTP nao configurado" (sem tentar `ftp.ini`, para não misturar fontes).
- `manter` vale só para destinos locais; o espelho não tem retenção.
- Vários destinos FTP (pastas diferentes no mesmo storagebox) e mistura de
  locais + FTP são permitidos; o estado é por `nome`, como hoje.

### Módulo `espelho_ftp.py`

Módulo profundo, testável sem rede, que concentra transporte e comparação.
Delega conexão e credenciais ao `ftp.py`:

```python
def sincronizar(
    fonte: Path,
    dados: Fonte,              # de rotina.varrer_fonte
    caminho_remoto: str,
    credenciais: CredenciaisFtp,
    *,
    dry_run: bool = False,
    reenviar_tudo: bool = False,
) -> ResultadoEspelho: ...
```

`ResultadoEspelho` carrega `enviados`, `bytes`, `ignorados`, `removidos`,
`pastas_removidas`, `temporarios_limpos`, `plano` (para dry-run) e `erro`.

Funções internas:

- `_validar_caminho(caminho)` — relativo, sem `..`, sem componente vazio.
- `_listar(ftp, raiz)` — `MLSD` recursivo quando o servidor anuncia `MLST`
  no `FEAT`; senão `NLST` + `SIZE` (mais lento, mas funciona). Devolve
  `arquivos: dict[rel, tamanho]` e `pastas: set[rel]`.
- `_garantir_pasta(ftp, rel)` — cria níveis relativos à raiz com `MKD`/`CWD`,
  reaproveitando o padrão de `ftp.garantir_pasta`.
- `_enviar_arquivo(ftp, origem, rel)` — `STOR rel + ".agebackup.tmp"` e
  `RNFR`/`RNTO rel`; se o servidor recusar sobrescrever, `DELE rel` e tenta
  o `RNTO` de novo; em falha, apaga o temporário.
- `_apagar_arquivo`, `_poda_pastas` — `DELE` e `RMD` (mais fundo primeiro),
  ignorando pasta não vazia.

O envio usa um único `STOR` por arquivo, `blocksize` de 1 MiB e o mesmo
`_enviar_blocos` do `ftp.py` (ajustado para aceitar nome remoto), sem
reconectar por arquivo.

### Algoritmo de sincronização

1. Validar `caminho_remoto` e credenciais. Conectar uma vez, entrar/criar a
   raiz e listar o remoto.
2. Comparar com a varredura da fonte (`varrer_fonte`, que já exclui
   `.agebackup-rotina` e temporários de download):
   - **enviar**: não existe no remoto ou tamanho difere (ou
     `reenviar_tudo`);
   - **ignorar**: mesmo tamanho;
   - **apagar**: existe no remoto e não na fonte;
   - **podar**: pasta remota sem correspondência na fonte.
3. Detectar **conflitos de tipo** (arquivo no remoto onde a fonte tem pasta,
   ou vice-versa). Havendo qualquer um, o destino aborta **sem alterar
   nada** e reporta os caminhos.
4. Limpar `*.agebackup.tmp` remanescentes de runs anteriores.
5. Criar **todas** as pastas da fonte no remoto, inclusive as vazias, e
   enviar os arquivos, reportando progresso a cada 250 arquivos ou 64 MiB.
6. **Só se nenhum envio falhou**, apagar os removidos e podar pastas vazias.
   Qualquer falha de envio cancela as remoções deste destino e retorna 1.
7. Gravar o estado e desconectar. Cada operação de rede tem até 3 tentativas
   com 2 s de espera e reconexão; se a mesma operação falhar três vezes, o
   destino aborta (sem remoções) e os outros seguem.

### Comparação

Tamanho é a regra: mesmo tamanho = não envia. `mtime` remoto não é confiável
(fuso/granularidade dos servidores FTP), então não entra na decisão.
`--full` força o reenvio de todos os arquivos (útil para reparar um espelho
suspeito). `--incremental` e `--diferencial` significam a mesma sincronização
normal; o tipo só altera destinos locais.

### Dry-run

Conecta e lista o remoto em modo somente leitura (nenhum `STOR`, `MKD`,
`DELE` ou `RNTO`), mostra quantos arquivos/bytes seriam enviados, quantos
seriam apagados e até 10 exemplos de caminhos. Se a conexão falhar, sai 1.

### Estado

O arquivo `estado-<nome>.json` na fonte passa à `versao: 2`, com `modo`
(`local` ou `ftp`) e a mesma lista de runs, mantendo leitura da versão 1.
Para FTP, cada run grava um registro `tipo: "espelho"` com `enviados`,
`bytes`, `removidos`, `pastas_removidas` e `falhas`; o histórico é limitado
aos 50 runs mais recentes. Para local, `runs` continua sendo reconstruído a
partir do disco, como hoje. `--status` lê apenas o estado (sem rede) e
mostra o último espelho; destino FTP nunca sincronizado aparece como tal.

### CLI e códigos de saída

- Sem flags novas. `--full` também vale para FTP (reenviar tudo);
  `--destino` filtra locais e FTP; `--dry-run` planeja remoto.
- `--check` e `--run` continuam só para destinos locais: com `--destino`
  apontando para FTP, sai 1 com mensagem clara; sem filtro, o check ignora
  os destinos FTP com um aviso.
- 0 = tudo sincronizado; 1 = destino inacessível, credencial ausente,
  conflito de tipo, falha de envio/remoção; 2 = erro de uso (parser).
- Falha em um destino não impede os outros (como hoje).

### Fail-safe

- A fonte é varrida antes de qualquer destino; erro de leitura aborta tudo.
- Remoções só depois de todos os envios bem-sucedidos.
- Conflito de tipo aborta antes de escrever.
- Temporários remotos são limpos no início; um run interrompido deixa no
  máximo arquivos `.agebackup.tmp`, nunca um arquivo final truncado.
- Nunca se apaga a raiz remota inteira; só entradas dentro dela.

### Testes

- `tests/test_espelho_ftp.py`, com um servidor falso em memória (dicionário
  de árvore) e `monkeypatch` de `espelho_ftp.conectar`:
  envia novos e alterados; ignora mesmo tamanho; apaga removidos; poda
  pastas; falha de envio cancela remoções; limpa temporários; conflito de
  tipo aborta; dry-run não escreve; fallback NLST+SIZE; caminho inválido;
  retry com reconexão; falha de conexão vira código 1.
- `tests/test_rotina.py`: leitura de `tipo`, destino desconhecido recusado,
  mistura local+FTP, `--full` mapeado para `reenviar_tudo`, `--status` FTP
  pelo estado, `--check` recusando FTP, `--dry-run` sem escrita, códigos de
  saída e isolamento da config real (monkeypatch de `carregar_configuracao`).
- `tests/test_config.py`: normalização de `tipo`, compatibilidade com
  configs sem o campo, estado v1 ainda legível.

### Documentação

- `README.md`: destino FTP na rotina, flags e roadmap (E2 concluída).
- `USERGUIDE.md`/`REQUISITOS.md`: configuração, funcionamento do espelho,
  remoções, `--full`, o que o `--check` não cobre e como restaurar do FTP.
- `packaging/README.md`/`DEPLOY.md`: nada muda no binário; citar que a
  rotina agora alcança FTP.
- Contagem de testes atualizada ao final.

## Validação no ambiente de homologação

A validação acontece antes de qualquer promoção, no ambiente de teste
(`~/agebackup-teste`), apontando para uma pasta exclusiva do storagebox:

- Pasta remota `homolog/espelho` (já criada no servidor); o envio de teste usa
  `homolog/envio` (`ftp.pasta_remota`), então as duas não se sobrepõem.
- O `agebackup.json` do teste já recebeu o bloco `ftp` da produção e a chave
  `.agebackup-ftp.key` (permissão 600), permitindo decifrar a senha.
- O destino `hetzner-homolog` fica **inativo** (`"ativo": false`) até a
  implementação existir; a rotina atual descarta o campo `tipo` desconhecido,
  por isso o desenho prevê esse campo no config.
- Fonte de teste: árvore sintética em `~/agebackup-teste/dados` (poucos
  arquivos e subpastas, incluindo um arquivo que some entre execuções), em
  vez dos 16 GB reais — o objetivo é validar o espelho, não o volume.
- Roteiro: `--dry-run` (nada muda no servidor), primeira sincronização
  (envia tudo), segunda sem mudanças (ignora tudo), alteração + remoção na
  fonte (envia um, apaga o outro), `--full` (reenvia tudo) e `--status`.
- Produção só é tocada depois do homolog aprovado, com o destino FTP
  criado na configuração de produção e a mesma pasta exclusiva (sem
  `homolog/`).

## Decisões tomadas nesta conversa

- Semântica: espelho incremental (opção 2), não snapshots remotos.
- Alvo: Hetzner storagebox já configurado.
- Credenciais: bloco `ftp` global; cada destino só escolhe a pasta remota.
- Histórico offsite: continua nos `.tar.gz`, não no espelho.
- Validação primeiro no homolog, com pasta `homolog/espelho` no storagebox e
  configuração do ambiente de teste já ajustada.

## Chamadas do autor (conferir na revisão)

- Comparar por tamanho e ignorar `mtime`; `--full` reenvia tudo.
- `--incremental` e `--diferencial` são sinônimos no FTP.
- `--check` não cobre FTP nesta fase e ignora destinos FTP sem filtro.
- Dry-run conecta em modo leitura para dar números reais.
- Conflito de tipo aborta o destino inteiro, em vez de resolver apagando.
- Temporário remoto com sufixo `.agebackup.tmp` e `RNTO` por cima.
- Estado v2 com histórico de 50 runs para FTP; local continua reconstruído
  do disco.
- Pasta remota exclusiva do espelho; recusa raiz vazia e sobreposição com a
  pasta do `agebackup-enviar`.
- Pastas vazias da fonte são criadas no remoto; nomes remotos inválidos são
  ignorados com aviso, nunca apagados.
- Retry vale por operação de rede; a mesma operação falhando 3 vezes aborta
  o destino.

## O que fica para o plano

- Ordem das tarefas, nomes de testes e textos exatos das mensagens.
- Detalhes do servidor falso (métodos e respostas) e do progresso.
- Ajuste fino de `_enviar_blocos`/`garantir_pasta` para nome remoto sem
  quebrar os usos atuais.
- Atualização da contagem de testes e do roadmap ao final.
