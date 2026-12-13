# v1.0: CLIs estritas, rotina empacotada e check de snapshot

- Data: 2026-12-12
- Status: proposto (aguardando aprovação)
- Contexto: fechar o "v1.0 utilizável" do AgeBackup depois da separação
  dev/produção/teste.

## Intenção

O produto já faz backup, compactação, envio e a rotina 3-2-1 (E1). Falta
tornar a interface de linha de comando confiável, levar a rotina para os
binários distribuídos e permitir conferir um snapshot offline. Este desenho
cobre as fases **A**, o **empacotamento da rotina** e **E3** do roadmap.

## Objetivos

1. **A — CLIs estritas:** converter `agebackup-backup`, `agebackup-setup`,
   `agebackup-compactar` e `agebackup-enviar` para `argparse` (a
   `agebackup-rotina` já usa), fazendo flag desconhecida virar erro em vez de
   ser ignorada; adicionar `--version` aos cinco comandos; criar CI no GitHub
   Actions com ruff, black e pytest.
2. **Rotina empacotada:** gerar `agebackup-rotina` com PyInstaller (spec e
   entry próprios), incluí-lo em `build.sh`, `build-homolog.sh`, release e
   documentação.
3. **E3 — check de snapshot:** `agebackup-rotina --check` confere, offline, a
   integridade de um snapshot contra o manifesto de backup que ele mesmo
   contém, com `--destino NOME` e `--run ID` opcionais.

## Não-objetivos

- E2 (rotina para FTP/FTPS), C (downloads paralelos) e D (testes contra a API
  real).
- Comparar o snapshot com a pasta de backup atual ("atualidade"); isso é um
  comando futuro, não o `--check`.
- Alterar o formato do manifesto, do estado da rotina ou dos snapshots.
- Renomear flags existentes, traduzir o help automático do `argparse` ou
  mudar os códigos de saída atuais (exceto erro de uso, que passa a ser 2).
- Bump de versão, corte de release ou promoção para produção.
- GUI.

## Anti-objetivos

- Quebrar scripts/flags existentes (`--dry-run`, `--conferir`, `--destino P`,
  `--manter N`, etc.).
- Fazer o `--check` tocar rede, apagar ou mover qualquer arquivo.
- Duplicar a lógica de conferência: uma única fonte em `verificacao.py`.
- Adicionar dependência de runtime ou de desenvolvimento.

## Restrições

- Python 3.14, `uv`, sem instalar nada na máquina local. O CI usa
  `ubuntu-latest` com `astral-sh/setup-uv@v6` (mesmo padrão do `release.yml`).
- Interface em português; commits sem acentos.
- Os testes atuais fixam o texto curado da ajuda (`Uso: agebackup-...`); ele
  deve ser preservado.
- `main()` deve continuar aceitando ser chamada nos testes; onde não houver,
  adicionar `argv: list[str] | None = None`.
- Binários PyInstaller onefile. A rotina importa `backup`/`drive`, então o
  spec precisa dos mesmos dados e hiddenimports do `agebackup-backup`.

## Decisões

- **E3 = integridade offline.** O `--check` responde "este snapshot está
  completo e íntegro?", não "está atualizado?". Reaproveita
  `verificacao.verificar()` sobre a raiz do snapshot.
- **A = argparse estrito com ajuda curada.** `add_help=False`, `-h/--help`
  continuam imprimindo o texto atual; o parser existe para validar e para
  `--version`.
- **Rotina = sexto binário**, com spec próprio copiando os dados/hiddenimports
  do backup.
- **`__version__` = constante em `src/agebackup/__init__.py`**, com teste
  comparando ao `pyproject.toml`. Não usar `importlib.metadata` (frágil em
  binário congelado).

### Respostas aos pontos em aberto da revisão

1. **`--sem-logs` permanece.** É flag viva em `ftp.py` e documentada no
   REQUISITOS/USERGUIDE; entra no parser do `agebackup-enviar` e nos testes.
   A tabela de flags abaixo é um resumo: na implementação, a fonte de verdade
   é o texto de `_ajuda()` e os usos de `_valor`/`in args` de cada comando.
   Nenhuma flag existente pode ficar de fora do parser.
2. **A rotina mantém o help automático do `argparse`** — ela nunca teve texto
   curado, e o help automático continua correto ao ganhar `--check` e
   `--version`. Ela passa a usar o `argumentos.Parser` com `add_help=True`
   (erro estrito, sem abreviação, mensagem em português). O critério de aceite
   fica: os quatro CLIs antigos preservam o texto curado; a rotina preserva o
   help automático.
3. **`--destino` passa a filtrar `--status` e `--check`.** Em `--status` ele
   mostra apenas o destino nomeado, inclusive inativo (inspeção); nome
   desconhecido é erro com código 1. Sem `--destino`, `--status` continua
   listando todos. O comando de snapshot continua exigindo destino ativo.
4. **Contrato de erro do `--check`:**
   - nenhum destino configurado → 1, mesma mensagem do `executar_rotina`;
   - `--destino` com nome inexistente, inativo ou sem snapshot → 1;
   - destino inacessível → 1, como "inacessivel" no `--status`;
   - qualquer snapshot com problema → 1; todos íntegros → 0.
   A seleção dos destinos reutiliza a mesma regra do `executar_rotina`
   (somente ativos, filtro por nome), extraída para um helper.
5. **`--run` é um ID de run, não caminho.** Exige `--destino` (um ID pertence a
   um destino) e precisa casar com `PADRAO_RUN`; sem `--run`, confere o
   snapshot mais recente. ID malformado ou `--run` sem `--destino` é erro de
   uso (2); ID bem formado mas ausente é snapshot inexistente (1). Isso impede
   `--run ../../x` de fazer o `verificar()` sair do destino. Sempre só leitura.

## Abordagens consideradas

### E3

1. **Reaproveitar `verificacao.verificar(snapshot)` (escolhida).** O snapshot
   é espelho da pasta de backup e inclui o manifesto; a conferência é a mesma
   do `agebackup-backup --check`. Prós: pouco código, offline, mensagens e
   códigos de saída consistentes. Contra: só confere arquivos listados no
   manifesto; arquivos fora dele são apenas informativos.
2. **Manifesto próprio do snapshot.** Gravar um manifesto com todos os
   arquivos no momento da cópia. Prós: confere também arquivos fora do
   manifesto do backup. Contra: muda a criação do snapshot, versiona um novo
   formato e não cobre snapshots antigos.
3. **Comparar com a fonte atual.** Prós: mede defasagem. Contra: não é
   integridade; depois de cada backup tudo parece "diferente".

### A

1. **argparse com `add_help=False` e ajuda curada (escolhida).** Mantém a
   interface em português e os testes; ganha validação estrita e `--version`.
2. **Manter o parsing manual e só validar flags conhecidas.** Rejeitada: não
   resolve tipos, exclusões nem o roadmap.
3. **argparse com help automático.** Rejeitada: texto em inglês, quebra a
   ajuda curada e os testes.

### Empacotamento da rotina

1. **Spec próprio, copiando datas/hiddenimports do backup (escolhida).**
2. **Importar o spec do backup.** Rejeitada: spec é executado pelo PyInstaller;
   import dinâmico é frágil.
3. **Não empacotar.** Rejeitada: a E1 não chegaria à pasta de produção.

## Desenho

### 1. Módulo de argumentos (fase A)

Novo `src/agebackup/argumentos.py`:

- `class Parser(argparse.ArgumentParser)` com `error()` sobrescrito para
  imprimir uma mensagem curta em português e sair com código 2.
- `criar(prog: str, *, auto_help: bool = False) -> Parser`: `allow_abbrev=False`;
  `add_help` é `False` nos quatro CLIs com ajuda curada e `True` na rotina.
- `adicionar_versao(parser)`: `--version` com `%(prog)s <__version__>`.
- `inteiro(texto)`: tipo para `--manter`, levantando `ArgumentTypeError` em
  português; o ajuste de faixa (`max/min`) continua no código de cada comando.

`src/agebackup/__init__.py` ganha `__version__ = "0.1.0"`.

Cada `main()` passa a:

1. montar o parser com as flags da tabela abaixo;
2. tratar `-h/--help` com a função `_ajuda()` existente;
3. `parse_args(argv)`;
4. despachar pelos atributos, mantendo a ordem de prioridade atual.

| Comando | Ações exclusivas | Flags de execução |
| --- | --- | --- |
| backup | `--check`, `--falhas`, `--listar-grandes`, `--reconstruir-grandes`, `--logs` | `--dry-run`, `-v/--verbose` |
| setup | `--status`, `--test`, `--logs`, `--compactacao`, `--reset` | — |
| compactar | `--listar` | `--full`/`--incremental` (exclusivos), `--dry-run`, `--destino P`, `--manter N`, `--prefixo P` |
| enviar | — | `--dry-run`, `--sem-verificacao`, `--verificar-sha256`, `--sem-logs`, `--manter N`, `--arquivo P`, `--conferir P`, `--credenciais P` |
| rotina | `--status`, `--check` | `--full`/`--incremental`/`--diferencial`, `--destino NOME`, `--run ID`, `--dry-run` |

Todos ganham `--version`. A ajuda curada dos quatro comandos antigos ganha a
linha do `--version`; o help automático da rotina a ganha sozinho.

Mudanças de comportamento intencionais: flag desconhecida, valor faltante ou
combinação de ações exclusivas passa a sair com código 2 (antes era ignorada
ou a primeira ação vencia).

### 2. CI

Novo `.github/workflows/ci.yml`:

- gatilhos: `push` e `pull_request` (todas as branches) e `workflow_dispatch`;
- um job em `ubuntu-latest`, `timeout-minutes: 15`, com
  `actions/checkout@v4` e `astral-sh/setup-uv@v6`;
- passos: `uv sync --group dev`, `uv run ruff check src tests`,
  `uv run black --check src tests`, `uv run python -m pytest -q`;
- sem segredos; `concurrency` para cancelar execuções antigas da mesma ref.

### 3. Rotina empacotada

- `packaging/entry_rotina.py`, no mesmo molde do `entry_backup.py`.
- `packaging/agebackup-rotina.spec`: cópia do spec do backup, trocando entry e
  nome; mantém `collect_data_files` de pptx/docx/certifi/googleapiclient e os
  hiddenimports.
- `packaging/build.sh`: incluir o spec no laço e no `ls` final.
- `packaging/build-homolog.sh`: incluir `agebackup-rotina` em `binarios`.
- `.github/workflows/release.yml`: copiar, somar no `SHA256SUMS` e anexar o
  sexto binário.
- Documentação: listas de binários em `README.md`, `DEPLOY.md`,
  `REQUISITOS.md`, `USERGUIDE.md` e `docs/ambientes.md` passam a citar seis
  executáveis.

### 4. E3 — `agebackup-rotina --check`

Em `verificacao.py`:

- extrair a impressão do resultado de `cli._check()` para
  `exibir(resultado, destino)`, mantendo exatamente os textos e limites
  atuais; `cli._check()` passa a chamar essa função.

Em `rotina.py`:

- `_selecionar_destinos(config, nome, *, somente_ativos) -> list | str`: helper
  com a regra de seleção hoje embutida no `executar_rotina` (somente ativos;
  filtro por nome; devolve a mensagem de erro quando não sobra nenhum).
- `verificar_snapshot(run_dir: Path) -> ResultadoCheck`: delega a
  `verificacao.verificar(run_dir)`.
- `_check(config, run_id, nome_destino) -> int`:
  - seleciona os destinos ativos (ou o de `--destino`), com o helper;
  - por destino, usa o snapshot mais recente ou o `--run ID` pedido;
  - se o destino não existe, não tem snapshot ou o `--run` não existe, imprime
    erro e marca falha;
  - imprime título, destino, snapshot e o relatório compartilhado;
  - retorna 1 se algum snapshot tiver problema (manifesto inutilizável,
    faltando ou tamanho divergente), 0 se todos passarem.
- `_status(config, nome_destino="")`: com `--destino`, mostra apenas o destino
  nomeado (inclusive inativo); nome desconhecido → 1. Sem filtro, comportamento
  atual.
- CLI: `--check` entra no grupo exclusivo que já contém `--status`;
  `--run ID` exige `--check` e `--destino`, e o ID precisa casar com
  `PADRAO_RUN` (erro de uso 2 caso contrário); `--destino` vale para
  `--status`, `--check` e a execução.
- Nada é apagado, movido ou baixado: a conferência é somente leitura.

Observação: o snapshot é espelho da pasta de backup e inclui
`.agebackup-manifest.json`; logs e arquivos internos já são ignorados por
`verificacao`. Snapshots sem manifesto (backup sem manifesto) resultam em
"manifesto inutilizável" e código 1, como no `--check` do backup.

### 5. Testes

- `tests/test_argumentos.py`: flag desconhecida sai com 2 e mensagem em
  português; `--version` imprime `prog versão` e sai com 0; `--manter` inválido
  vira erro de uso.
- `tests/test_version.py`: `__version__` bate com `[project].version` do
  `pyproject.toml` (via `tomllib`).
- `tests/test_cli.py`: ajuda continua com `Uso: agebackup-backup` e passa a
  conter `--version`.
- `tests/test_compactacao.py` e `tests/test_ftp.py`: mesmos casos, chamando as
  novas assinaturas; `--arquivo` continua vencendo `--conferir`.
- `tests/test_rotina.py`: snapshot íntegro → 0; arquivo faltando e tamanho
  divergente → 1; `.tmp` → aviso e 0; `--run` e `--destino`; destino sem
  snapshot, `--run` inexistente e `--destino` inválido → 1; `--run` sem
  `--destino` e `--run` com caminho → 2; `--status --destino` filtra (inclusive
  inativo); ajuda lista `--check` e `--version`.
- `tests/test_setup.py` (se existir): nenhuma regressão de `--status`/`--logs`.

### 6. Ordem de implementação

1. `__version__` + `argumentos.py` + conversão dos quatro CLIs + testes.
2. CI.
3. Spec/entry da rotina + build/release + documentação.
4. E3 (`verificacao.exibir`, `rotina --check`) + testes + documentação.
5. Suíte completa, build da rotina no ambiente de teste e validação do
   binário.

## O que fica com o construtor

- Nomes internos, textos exatos das mensagens e fixtures dos testes.
- Estrutura do `ci.yml` (nomes de jobs, cache) dentro das restrições acima.
- Conteúdo exato do spec da rotina (desde que espelhe o do backup).
- Ajustes de formatação (black) e lint (ruff).

## Critérios de aceite

- `agebackup-{backup,setup,compactar,enviar} --help` mantém o texto curado; o
  `agebackup-rotina --help` lista `--check` e `--version`; `--version` funciona
  nos cinco.
- Flag desconhecida ou valor faltante sai com 2 e mensagem em português;
  nenhuma flag existente foi renomeada ou removida (inclui `--sem-logs`).
- `uv run ruff check src tests`, `uv run black --check src tests` e
  `uv run python -m pytest -q` passam; o CI roda os três.
- `packaging/agebackup-rotina.spec` gera o binário; no ambiente de teste ele
  roda `--help`, `--version`, `--status` e `--check`.
- `--check` acusa arquivo faltando e tamanho divergente, aceita `--destino` e
  `--run`, não usa rede e não altera o snapshot.
- Release passa a listar seis binários; `SHA256SUMS` e o `.tar.gz` os incluem.
- README marca A e E3 como concluídas e as tabelas de flags citam `--version`
  e `--check`.

## Riscos

- **Mudança de comportamento do argparse:** scripts que passavam flags
  desconhecidas agora falham. É o objetivo; documentar no USERGUIDE/README.
- **Regressão na ajuda:** mitigada mantendo `_ajuda()` e testando o texto.
- **Release quebrada:** o workflow não pode ser executado localmente; revisar
  o diff com cuidado e manter o padrão dos passos atuais.
- **Spec da rotina incompleto:** copiar os dados/hiddenimports do backup e
  validar o binário no ambiente de teste antes de promover.
- **Snapshot sem manifesto:** o `--check` falha com mensagem clara, igual ao
  `--check` do backup.
- **`--status --destino` é comportamento novo:** antes o filtro era ignorado;
  agora mostra um destino (inclusive inativo) ou falha. Documentar nas tabelas
  de flags.
