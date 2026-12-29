"""Tela de configuração interativa da conta e credenciais."""

from __future__ import annotations

import json
import sys
import traceback
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from agebackup import __version__, argumentos, crypto_ftp
from agebackup import config as config_mod
from agebackup.config import (
    AUTH_ADC,
    AUTH_SERVICE_ACCOUNT,
    FULL_MAXIMO,
    LOGS_MAXIMO,
    LOGS_PADRAO_MANTER,
    MANTER_MAXIMO,
    READONLY_SCOPE,
    AccountConfig,
    BackupConfig,
    CompactacaoConfig,
    Config,
    ConfigError,
    LogConfig,
)

SEPARADOR = "=" * 62

# Digitado num campo que já tem valor, limpa o campo em vez de substituí-lo.
LIMPAR = "-"

# Arquivo de diagnóstico criado junto ao executável (agebackup-setup.exe).
LOG_NOME = "agebackup-setup.log"


class _Tee:
    """Espelha a saída do terminal para o arquivo de log."""

    def __init__(self, fluxo, arquivo):
        self._fluxo = fluxo
        self._arquivo = arquivo

    def write(self, texto: str) -> int:
        try:
            self._arquivo.write(texto)
            self._arquivo.flush()
        except OSError:
            pass
        if self._fluxo is None:
            return len(texto)
        return self._fluxo.write(texto)

    def flush(self) -> None:
        try:
            self._arquivo.flush()
        except OSError:
            pass
        if self._fluxo is not None:
            self._fluxo.flush()

    def isatty(self) -> bool:
        return bool(self._fluxo is not None and self._fluxo.isatty())

    def fileno(self) -> int:
        if self._fluxo is None:
            raise OSError("fluxo sem descritor")
        return self._fluxo.fileno()

    def __getattr__(self, nome):
        return getattr(self._fluxo, nome)


def _caminho_log() -> Path | None:
    """Caminho do log quando rodando pelo executável congelado."""
    if not getattr(sys, "frozen", False):
        return None
    return Path(sys.executable).resolve().parent / LOG_NOME


@contextmanager
def _log_execucao():
    """Registra a execução do setup em ``agebackup-setup.log`` junto ao exe.

    Só vale para o executável (``sys.frozen``): em desenvolvimento a saída
    continua apenas no terminal.
    """
    caminho = _caminho_log()
    if caminho is None:
        yield None
        return

    try:
        arquivo = caminho.open("a", encoding="utf-8", errors="replace", newline="\n")
    except OSError:
        yield None
        return

    try:
        arquivo.write(f"\n{'=' * 62}\n")
        arquivo.write(
            f"AgeBackup setup {__version__} - "
            f"{datetime.now().astimezone().isoformat(timespec='seconds')}\n"
        )
        arquivo.write(f"Executavel: {sys.executable}\n")
        arquivo.write(f"Diretorio: {Path.cwd()}\n")
        arquivo.write(f"Argumentos: {sys.argv[1:]}\n")
        arquivo.write(f"Python: {sys.version.split()[0]}\n")
        arquivo.flush()

        stdout_original, stderr_original = sys.stdout, sys.stderr
        sys.stdout = _Tee(stdout_original, arquivo)
        sys.stderr = _Tee(stderr_original, arquivo)
        try:
            yield arquivo
        finally:
            sys.stdout, sys.stderr = stdout_original, stderr_original
    finally:
        arquivo.close()


def configurar_logs(existente: LogConfig) -> LogConfig:
    """Passo 4: pasta, rotação e retenção dos logs."""
    _titulo("Passo 4 de 4 - Pasta, rotacao e retencao dos logs")

    print("  Os logs de falhas e de remocoes ficam numa subpasta do destino e")
    print("  sao comprimidos por mes. A retencao define por quanto tempo os")
    print("  arquivos antigos sao mantidos.")

    pasta_atual = existente.directory if existente else config_mod.LOGS_PADRAO
    print(f"\n  Pasta dos logs atual: {pasta_atual or '(raiz do destino)'}")
    print("  Digite '-' para gravar na raiz do destino.")
    pasta = _perguntar(
        "Pasta dos logs (dentro do destino)", pasta_atual, obrigatorio=False
    )
    if pasta == LIMPAR:
        pasta = ""
    pasta = config_mod.ajustar_pasta_logs(pasta)

    if existente is not None:
        atual = existente.keep_logs
        atual_texto = "indeterminado" if atual == 0 else f"{atual} execucoes"
        print(f"\n  Retencao atual: {atual_texto}")
        print(f"  Compactacao atual: {'gzip' if existente.compress else 'desativada'}")
        # O padrao e "nao": pressionar Enter nunca deve alterar o que ja foi
        # configurado por engano.
        if not _perguntar_bool("Alterar a retencao?", False):
            return LogConfig(
                enabled=True,
                keep_logs=existente.keep_logs,
                compress=existente.compress,
                directory=pasta,
            )

    print("\n  0 = guardar todos os logs, sem apagar nada")
    print(f"  1 a {LOGS_MAXIMO} = quantos logs fechar e manter")
    while True:
        resposta = _perguntar(
            "Logs a manter",
            str(LOGS_PADRAO_MANTER),
        )
        try:
            logs = int(resposta)
        except ValueError:
            print("    Digite um numero inteiro.")
            continue
        if 0 <= logs <= LOGS_MAXIMO:
            break
        print(f"    Precisa ser entre 0 e {LOGS_MAXIMO}.")

    compress = _perguntar_bool("Comprimir os logs antigos com gzip?", True)

    return LogConfig(enabled=True, keep_logs=logs, compress=compress, directory=pasta)


def configurar_compactacao(existente: CompactacaoConfig) -> CompactacaoConfig:
    """Pergunta a política de compactação e devolve a nova configuração.

    Cobre a pasta de destino, a retenção, o prefixo do nome e a periodicidade do
    *full* (`full_a_cada`): quantos dias entre um full e o próximo. Nos dias
    intermediários a compactação é incremental (só os arquivos novos e
    alterados).
    """
    print("\n  Politica de compactacao")

    pasta_atual = existente.destino
    print(f"\n  Pasta atual: {pasta_atual or '(pasta acima do backup)'}")
    print("  Digite '-' para gravar na pasta acima do backup.")
    pasta = _perguntar("Pasta dos arquivos compactados", pasta_atual, obrigatorio=False)
    if pasta == LIMPAR:
        pasta = ""

    print("\n  0 = guardar todos os arquivos compactados, sem apagar nada")
    print(f"  1 a {MANTER_MAXIMO} = quantos arquivos manter")
    while True:
        resposta = _perguntar("Arquivos a manter", str(existente.manter))
        try:
            manter = int(resposta)
        except ValueError:
            print("    Digite um numero inteiro.")
            continue
        if 0 <= manter <= MANTER_MAXIMO:
            break
        print(f"    Precisa ser entre 0 e {MANTER_MAXIMO}.")

    print("\n  Prefixo do nome do arquivo (vazio = sem prefixo).")
    prefixo = _perguntar("Prefixo", existente.prefixo, obrigatorio=False)
    prefixo = config_mod.ajustar_prefixo_compactacao(prefixo)
    if prefixo != existente.prefixo and prefixo:
        print(f"    Prefixo invalido ignorado; usando {prefixo!r}.")

    print("\n  0 = compactar tudo a cada execucao (sempre full)")
    print(f"  1 a {FULL_MAXIMO} = quantos dias entre um full e o proximo")
    while True:
        resposta = _perguntar("Full a cada N dias", str(existente.full_a_cada))
        try:
            full_a_cada = int(resposta)
        except ValueError:
            print("    Digite um numero inteiro.")
            continue
        if 0 <= full_a_cada <= FULL_MAXIMO:
            break
        print(f"    Precisa ser entre 0 e {FULL_MAXIMO}.")

    return CompactacaoConfig(
        destino=pasta,
        manter=manter,
        prefixo=prefixo,
        full_a_cada=full_a_cada,
    )


def _titulo(texto: str) -> None:
    print(f"\n{SEPARADOR}\n  {texto}\n{SEPARADOR}")


def _perguntar(
    pergunta: str,
    padrao: str = "",
    obrigatorio: bool = True,
    propagar_eof: bool = False,
) -> str:
    """Pede um valor ao usuário.

    Com `obrigatorio=False`, uma resposta em branco é aceita e devolvida como
    string vazia. Isso existe para perguntas em que "em branco" é uma resposta
    legítima — por exemplo, deixar o ID da pasta vazio para copiar o Drive
    inteiro.

    Com `propagar_eof=True`, o EOF (Ctrl+D) é devolvido como `EOFError` em vez
    de cair no padrão.
    """
    sufixo = f" [{padrao}]" if padrao else ""
    while True:
        try:
            resposta = input(f"  {pergunta}{sufixo}: ").strip()
        except EOFError:
            if propagar_eof:
                raise
            return padrao
        if resposta:
            return resposta
        if padrao:
            return padrao
        if not obrigatorio:
            return ""
        print("    Preencha este campo ou digite Ctrl+C para cancelar.")


def _perguntar_bool(pergunta: str, padrao: bool, propagar_eof: bool = False) -> bool:
    """Pede um sim/não; `propagar_eof=True` devolve o `EOFError` em vez do padrão."""
    sufixo = " [S/n]" if padrao else " [n/S]"
    while True:
        try:
            resposta = input(f"  {pergunta}{sufixo}: ").strip().lower()
        except EOFError:
            if propagar_eof:
                raise
            return padrao
        if not resposta:
            return padrao
        if resposta in ("s", "sim", "y", "yes"):
            return True
        if resposta in ("n", "nao", "não", "no"):
            return False
        print("    Responda com s (sim) ou n (não).")


def _pular() -> None:
    print("\n  Configuração cancelada. Nada foi alterado.")
    caminho = _caminho_log()
    if caminho is not None:
        print(f"  Log: {caminho}")
    raise SystemExit(0)


def mostrar_status() -> None:
    """Exibe o estado atual sem alterar nada."""
    info = config_mod.status()
    adc = info["adc_info"]

    _titulo("Estado atual")

    print(
        f"  gcloud CLI     : {'instalado' if info['gcloud_installed'] else 'NAO INSTALADO'}"
    )
    if info["gcloud_path"]:
        print(f"    caminho      : {info['gcloud_path']}")

    cfg = info["config"]

    if cfg is not None and cfg.account.auth_method == AUTH_SERVICE_ACCOUNT:
        if cfg.account.service_account_json_criptografado:
            print("  Credenciais    : Service Account (JSON cifrado no config)")
        else:
            print("  Credenciais    : Service Account (arquivo JSON)")
        if cfg.account.email:
            print(f"    conta        : {cfg.account.email}")
    elif info["adc_present"]:
        if cfg is not None and cfg.account.adc_json_criptografado:
            print("  Credenciais    : encontradas (ADC cifrado no config)")
        else:
            print("  Credenciais    : encontradas (ADC)")
        if adc.get("email"):
            print(f"    conta        : {adc['email']}")
        if adc.get("project_id"):
            print(f"    projeto      : {adc['project_id']}")
    else:
        print("  Credenciais    : NENHUMA (rode a configuracao)")

    print(f"  Arquivo        : {info['config_file']}")
    if cfg is None:
        print("    conteudo     : ainda nao configurado")
    else:
        metodo = (
            "service_account"
            if cfg.account.auth_method == AUTH_SERVICE_ACCOUNT
            else "adc"
        )
        print(f"    conta        : {cfg.account.email or '(nao definida)'}")
        print(f"    metodo       : {metodo}")
        if (
            cfg.account.auth_method == AUTH_SERVICE_ACCOUNT
            and not info["chave_presente"]
        ):
            print("    autenticada  : NAO (chave de Service Account ausente)")
            print(
                f"    chave        : {cfg.account.service_account_key_path or '(nao definida)'}"
            )
            print(
                "    acao         : rode `uv run agebackup-setup` para apontar a chave"
            )
        else:
            print(
                f"    autenticada  : {'sim' if cfg.account.verified else 'nao validada'}"
            )
        print(f"    escopos      : {', '.join(cfg.account.scopes)}")
        print(f"    destino      : {cfg.backup.destination or '(nao definido)'}")
        print(f"    pasta Drive  : {cfg.backup.folder_id or '(Drive inteiro)'}")
        print(
            f"    drives       : {'incluidos' if cfg.backup.include_shared_drives else 'nao incluidos'}"
        )
        retencao = cfg.logs.keep_logs
        print(
            f"    retencao     : {'indeterminado' if retencao == 0 else f'{retencao} execucoes'}"
        )
        print(f"    compactacao  : {'gzip' if cfg.logs.compress else 'desativada'}")
        print(f"    pasta logs   : {cfg.logs.directory or '(raiz do destino)'}")
        print(
            f"    compactar    : {cfg.compactacao.pasta(Path(cfg.backup.destination))}"
        )
        print(f"    full a cada  : {cfg.compactacao.texto_full_a_cada()}")
        print(f"    prefixo      : {cfg.compactacao.prefixo or '(sem prefixo)'}")


@dataclass
class AuthForm:
    """Decisões de autenticação tomadas no passo 1.

    `auth_method` vale "manter" quando o usuário escolheu continuar com as
    credenciais já gravadas, ou AUTH_ADC / AUTH_SERVICE_ACCOUNT quando escolheu
    (re)autenticar de outra forma.

    `adc_json` é o JSON `authorized_user` do login no navegador; `oauth_client_id`
    e `oauth_client_secret` são o cliente OAuth usado quando não é o embutido.
    Ficam vazios quando o assistente reaproveita uma credencial existente.
    """

    auth_method: str = "manter"
    service_account_key_path: str = ""
    email: str = ""
    reuse_existing: bool = True
    adc_json: str = ""
    oauth_client_id: str = ""
    oauth_client_secret: str = ""


def _resumo_conta(account: AccountConfig) -> str:
    """Uma linha legível descrevendo a autenticação salva."""
    if account.auth_method == AUTH_SERVICE_ACCOUNT:
        metodo = "Service Account"
    else:
        metodo = "ADC (conta Google)"
    return f"{metodo} - {account.email or 'conta desconhecida'}"


def configurar_conta(anterior: Config | None = None) -> AuthForm:
    """Passo 1: escolha do método de autenticação e das credenciais.

    Antes de qualquer coisa, pergunta se deve reaproveitar a configuração
    existente. Se a autenticação salva estiver quebrada, avisa e não deixa
    "manter" como escolha segura.
    """
    _titulo("Passo 1 de 4 - Conta e credenciais")

    form = AuthForm()

    if anterior is not None:
        print(f"  Configuracao existente: {_resumo_conta(anterior.account)}")
        if anterior.account.ask_reuse:
            usar = _perguntar_bool("\n  Usar a configuracao existente?", True)
        else:
            usar = True
            print(
                "\n  Reaproveitando automaticamente (a pergunta foi desativada"
                " numa execucao anterior)."
            )
        if not usar:
            print("\n  A configuracao existente sera IGNORADA. Comecando do zero.")
            form.reuse_existing = False
            anterior = None

    # Valida a autenticação atual antes de oferecer a opção de mantê-la.
    credenciais_validas = False
    if anterior is not None:
        print("\n  Verificando a autenticacao atual...")
        ok, mensagem, _ = config_mod.verify_connection(anterior.account)
        print(f"  {mensagem}")
        credenciais_validas = ok
        if not ok:
            print("  ATENCAO: a autenticacao atual NAO esta funcionando.")
            print("  Escolha um metodo abaixo para reautenticar.")

    padrao = "3" if credenciais_validas else "1"
    while True:
        print("\n  Metodo de autenticacao:")
        print("    1) Login no navegador (conta Google)")
        print("    2) Service Account    - chave em JSON, sem navegador")
        if credenciais_validas:
            print("    3) Manter a autenticacao atual (validada agora)")

        escolha = _perguntar("  Opcao", padrao, obrigatorio=False, propagar_eof=True)
        if not escolha:
            escolha = padrao
        if escolha == "1":
            form.auth_method = AUTH_ADC
            resultado = _configurar_adc(form, anterior)
            if resultado is None:
                print("\n  Escolha outro metodo ou tente de novo.")
                continue
            return resultado
        if escolha == "2":
            form.auth_method = AUTH_SERVICE_ACCOUNT
            return _configurar_service_account(form)
        if escolha == "3" and credenciais_validas:
            form.auth_method = "manter"
            return form
        print("    Responda com 1, 2 ou 3.")


def _configurar_service_account(form: AuthForm) -> AuthForm:
    """Lê e valida o arquivo JSON de uma Service Account."""
    print("\n  Service Account: informe o caminho do arquivo JSON da chave.")
    print("  Crie a chave no Google Cloud e compartilhe as pastas do Drive")
    print("  com o e-mail da conta de servico (client_email) como Leitor.")

    while True:
        caminho = _perguntar(
            "  Caminho do JSON", "", obrigatorio=False, propagar_eof=True
        )
        if not caminho:
            print("    Informe um caminho ou digite Ctrl+C para cancelar.")
            continue

        chave = Path(caminho).expanduser()
        if not chave.exists():
            print(f"    Arquivo nao encontrado: {chave}")
            continue

        try:
            dados = json.loads(chave.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as erro:
            print(f"    Nao foi possivel ler o JSON: {erro}")
            continue

        if not isinstance(dados, dict) or dados.get("type") != "service_account":
            print("    Este arquivo nao parece ser uma chave de Service Account.")
            continue

        # Guarda o caminho protegido: copia a chave para CONFIG_DIR se estiver
        # fora dele, evitando deixar a chave no repositório git.
        caminho_protegido = config_mod.proteger_chave_service_account(
            str(chave.resolve())
        )
        form.service_account_key_path = caminho_protegido
        form.email = dados.get("client_email", "")
        print(f"    OK: {form.email or 'conta de servico'}")
        return form


def _obter_cliente_oauth(
    form: AuthForm, anterior: Config | None
) -> tuple[str, str, str]:
    """Resolve o cliente OAuth do login e informa a origem.

    Precedência: cliente embutido (`builtin`), cliente salvo na configuração
    ou já digitado nesta sessão (`config`) e, por fim, digitado agora (`usuario`).
    """
    if config_mod.OAUTH_CLIENT_ID and config_mod.OAUTH_CLIENT_SECRET:
        return (
            config_mod.OAUTH_CLIENT_ID,
            config_mod.OAUTH_CLIENT_SECRET,
            "builtin",
        )

    if (
        anterior is not None
        and anterior.account.oauth_client_id
        and anterior.account.oauth_client_secret
    ):
        return (
            anterior.account.oauth_client_id,
            anterior.account.oauth_client_secret,
            "config",
        )

    if form.oauth_client_id and form.oauth_client_secret:
        return form.oauth_client_id, form.oauth_client_secret, "config"

    print("\n  Cliente OAuth necessario para o login no navegador.")
    print("  O login usa o OAuth do seu proprio projeto Google (gratuito).")
    print(
        "  Crie um cliente OAuth em console.cloud.google.com → APIs e Serviços "
        "→ Credenciais → ID do cliente OAuth → tipo 'App para computador'."
    )
    print("  Copie abaixo o Client ID e o Client secret gerados.")
    print(
        '  Na autorizacao o Google pode exibir o aviso de app "não verificado": '
        'clique em "Avancado" e continue para o AgeBackup.'
    )
    cid = _perguntar("  Client ID", propagar_eof=True)
    csec = _perguntar("  Client secret", propagar_eof=True)
    return cid, csec, "usuario"


def _configurar_adc(form: AuthForm, anterior: Config | None = None) -> AuthForm | None:
    """Login no navegador da conta Google (com suporte a WSL)."""
    if config_mod.adc_present():
        info = config_mod.adc_info()
        conta = info.get("email") or "conta desconhecida"
        print(f"  Credenciais ADC ja existem para: {conta}")
        if not _perguntar_bool("  Fazer login novamente?", False, propagar_eof=True):
            form.email = info.get("email", "")
            return form

    texto = _autenticar(form, anterior)
    if texto is None:
        return None

    form.adc_json = texto
    form.email = config_mod.adc_info().get("email", "") or form.email
    return form


def _autenticar(form: AuthForm, anterior: Config | None = None) -> str | None:
    """Executa o login no navegador e devolve o JSON authorized_user."""
    print(
        "\n  Escopos pedidos (leitura do Drive + cloud-platform + APIs de reconstrução):"
    )
    print(f"    {READONLY_SCOPE}")
    for scope in config_mod.SCOPES_RECONSTRUCAO:
        print(f"    {scope}")
    print(f"    {config_mod.CLOUD_PLATFORM_SCOPE}")

    if config_mod.in_wsl():
        print(
            "\n  WSL detectado: se o navegador nao abrir sozinho, copie o "
            "endereco exibido abaixo para o navegador do Windows."
        )
    else:
        print("\n  Vai abrir o navegador para voce autorizar o acesso.")
    print("  Se aparecer o aviso de app não verificado:")
    print('  escolha "Avancado" e depois "Acessar o AgeBackup (nao seguro)".')

    primeira = True
    while True:
        cid, csec, origem = _obter_cliente_oauth(form, anterior if primeira else None)
        primeira = False

        try:
            dados = config_mod.login_navegador(
                [READONLY_SCOPE, *config_mod.SCOPES_RECONSTRUCAO], cid, csec
            )
        except ConfigError as error:
            print(f"\n  ERRO: {error}")
            print("\n  Dica: o metodo 2 (Service Account) nao depende de navegador.")
            if origem != "builtin" and _perguntar_bool(
                "  Digitar outro cliente OAuth e tentar de novo?",
                False,
                propagar_eof=True,
            ):
                continue
            return None

        if origem != "builtin":
            form.oauth_client_id = cid
            form.oauth_client_secret = csec
        print("\n  Login no navegador concluido com sucesso.")
        return json.dumps(dados)


@dataclass
class BackupForm:
    """Respostas do passo 2 do assistente."""

    destination: str
    folder_id: str
    shared_drives: bool


def _rotulo(atual: str, padrao: str) -> str:
    """Marca o valor atual quando difere do padrão."""
    if atual == padrao:
        return ""
    return f"  (atual: {atual})"


def configurar_backup(atual: BackupConfig | None = None) -> BackupForm:
    """Passo 2: opções do backup.

    Quando já existe configuração, cada pergunta mostra o valor atual como
    padrão. Pressionar Enter mantém; digitar outro valor substitui.
    """
    _titulo("Passo 2 de 4 - Destino e escopo do backup")

    padrao_destino = str(Path.home() / "agebackup")
    destino_atual = atual.destination if atual else ""

    print("  Pasta local onde os arquivos serao gravados.")
    if destino_atual and destino_atual != padrao_destino:
        print(f"  Configuracao atual: {destino_atual}")
    destino = _perguntar("Destino local", destino_atual or padrao_destino)

    folder_atual = atual.folder_id if atual else ""
    print("\n  Para fazer backup de apenas uma pasta do Drive, informe o ID.")
    if folder_atual:
        print(f"  Configuracao atual: {folder_atual}")
        print(
            "  Pressione Enter para manter, ou digite - para voltar ao Drive inteiro."
        )
    else:
        print("  Deixe em branco para baixar o Drive inteiro.")
    folder = _perguntar("ID da pasta no Drive", folder_atual, obrigatorio=False)
    if folder == LIMPAR:
        folder = ""

    shared_atual = atual.include_shared_drives if atual else False
    print("\n  Shared drives (Drive compartilhado de equipes) exigem escopo extra")
    print("  e podem nao estar acessiveis com sua conta.")
    if shared_atual:
        print("  Configuracao atual: sim")
    shared = _perguntar_bool("Incluir shared drives?", shared_atual)

    return BackupForm(destino, folder, shared)


def testar_conexao(
    account: AccountConfig | None = None, folder_id: str = ""
) -> tuple[bool, str]:
    """Passo 3: verificação real contra a API.

    Devolve (sucesso, email). O email vem da API e é a fonte confiável do
    endereço da conta. Quando `folder_id` é informado, confere também o acesso
    à pasta — é o que evita um backup silencioso de "0 arquivos".
    """
    _titulo("Passo 3 de 4 - Teste de conexao")

    print("  Consultando a Drive API...")
    ok, mensagem, email = config_mod.verify_connection(account, folder_id)
    print(f"  {mensagem}")
    return ok, email


def _perguntar_reuso_futuro(config: Config) -> None:
    """Depois de autenticar com sucesso, oferece desligar a pergunta de reuso."""
    print()
    perguntar = _perguntar_bool(
        "  Na proxima vez, perguntar de novo se deve usar a configuracao existente?",
        True,
    )
    config.account.ask_reuse = perguntar
    if not perguntar:
        print("  Ok. O setup vai reaproveitar a configuracao sem perguntar.")


def wizard() -> int:
    """Executa o assistente completo de configuração."""
    mostrar_status()

    _titulo("Configuracao do AgeBackup")

    # Carrega a configuração existente para usar seus valores como padrão.
    anterior = config_mod.load()

    if anterior is not None:
        print("\n  Pressione Enter para manter, ou digite outro valor para alterar.")
        print("  Para nao alterar nada, pressione Ctrl+C a qualquer momento.")

    try:
        auth = configurar_conta(anterior)

        base = anterior if (anterior is not None and auth.reuse_existing) else None

        resultado = configurar_backup(base.backup if base else None)

        config = base if base is not None else Config()

        if auth.auth_method != "manter":
            config.account.auth_method = auth.auth_method
            config.account.service_account_key_path = auth.service_account_key_path
            if auth.auth_method == AUTH_SERVICE_ACCOUNT:
                # O caminho recém-escolhido tem prioridade sobre um JSON antigo
                # que estivesse embutido na configuração.
                config.account.service_account_json_criptografado = ""
            else:
                if auth.adc_json:
                    config.account.adc_json_criptografado = crypto_ftp.criptografar(
                        auth.adc_json
                    )
                elif not config.account.adc_json_criptografado and anterior is not None:
                    # Reutilizar a conta (sem relogin) nao pode apagar a
                    # credencial salva: o reuso ignora a config anterior,
                    # mas a credencial ADC gravada continua valendo.
                    config.account.adc_json_criptografado = (
                        anterior.account.adc_json_criptografado
                    )
                # Reuso nao pode apagar credencial valida: quando `auth.adc_json`
                # esta vazio, preserva o `adc_json_criptografado` ja gravado.
                if auth.oauth_client_id:
                    # Armazena o cliente digitado; builtin e reuso nao alteram
                    # o cliente OAuth gravado.
                    config.account.oauth_client_id = auth.oauth_client_id
                    config.account.oauth_client_secret = auth.oauth_client_secret
            if auth.email:
                config.account.email = auth.email
        config.account.scopes = [READONLY_SCOPE]

        config.backup.destination = resultado.destination
        config.backup.folder_id = resultado.folder_id
        config.backup.include_shared_drives = resultado.shared_drives

        conexao_ok, email_api = testar_conexao(config.account, config.backup.folder_id)
        config.account.verified = conexao_ok
        if email_api:
            # Fonte confiável do endereço (o ADC do gcloud não guarda o e-mail).
            config.account.email = email_api

        config.logs = configurar_logs(config.logs)

        config.compactacao = configurar_compactacao(config.compactacao)

        if conexao_ok:
            _perguntar_reuso_futuro(config)
        else:
            # Não valida a autenticação: mantém a pergunta ligada para o usuário
            # poder corrigir na próxima execução.
            config.account.ask_reuse = True

        caminho = config_mod.save(config)

    except KeyboardInterrupt, EOFError:
        print()
        _pular()

    _titulo("Configuracao salva")
    print(f"  Arquivo: {caminho}")
    print("  Permissoes: 600 (somente o usuario le)")

    if conexao_ok:
        print("\n  Tudo pronto. O backup pode ser executado.")
    else:
        print("\n  Configuracao salva, mas a conexao nao foi confirmada.")
        print("  Rode o teste novamente antes de fazer backup.")

    return 0


def editar_logs() -> int:
    """Edita apenas a política de rotação, preservando o resto da config."""
    _titulo("Politica de rotacao dos logs")

    atual = config_mod.load()
    if atual is None:
        print("  Nao ha configuracao salva. Rode primeiro: uv run agebackup-setup")
        return 1

    try:
        atual.logs = configurar_logs(atual.logs)
        caminho = config_mod.save(atual)
    except KeyboardInterrupt, EOFError:
        print()
        _pular()

    _titulo("Politica salva")
    print(f"  Arquivo: {caminho}")
    print(f"  Pasta dos logs: {atual.logs.directory or '(raiz do destino)'}")
    retencao = atual.logs.keep_logs
    print(
        f"  Retencao: {'indeterminado' if retencao == 0 else f'{retencao} execucoes'}"
    )
    return 0


def editar_compactacao() -> int:
    """Edita apenas a política de compactação, preservando o resto da config."""
    _titulo("Politica de compactacao")

    atual = config_mod.load()
    if atual is None:
        print("  Nao ha configuracao salva. Rode primeiro: uv run agebackup-setup")
        return 1

    try:
        atual.compactacao = configurar_compactacao(atual.compactacao)
        caminho = config_mod.save(atual)
    except KeyboardInterrupt, EOFError:
        print()
        _pular()

    _titulo("Politica salva")
    print(f"  Arquivo: {caminho}")
    print(f"  Pasta: {atual.compactacao.destino or '(pasta acima do backup)'}")
    retencao = atual.compactacao.manter
    print(
        f"  Retencao: {'indeterminado' if retencao == 0 else f'{retencao} arquivo(s)'}"
    )
    print(f"  Full: {atual.compactacao.texto_full_a_cada()}")
    return 0


def _ajuda() -> int:
    """Mostra a ajuda da tela de configuração."""
    _titulo("agebackup-setup - ajuda")
    print(
        "  Uso: agebackup-setup [opcoes]\n\n"
        "    (sem opcoes)   Assistente completo (4 passos)\n"
        "    --status       Mostra o estado atual\n"
        "    --test         Testa a conexao com a API\n"
        "    --logs         Edita so a retencao dos logs\n"
        "    --compactacao  Edita so a politica de compactacao\n"
        "    --reset        Apaga a configuracao\n"
        "    --version      Mostra a versao e sai\n"
        "    -h, --help     Mostra esta ajuda"
    )
    return 0


def _parser() -> argumentos.Parser:
    """Flags do assistente; a ajuda continua sendo a curada de `_ajuda`."""
    parser = argumentos.criar("agebackup-setup")
    grupo = parser.add_mutually_exclusive_group()
    grupo.add_argument("--status", action="store_true")
    grupo.add_argument("--test", action="store_true")
    grupo.add_argument("--logs", action="store_true")
    grupo.add_argument("--compactacao", action="store_true")
    grupo.add_argument("--reset", action="store_true")
    argumentos.adicionar_versao(parser)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada da tela de configuração.

    Configuração corrompida deve virar mensagem amigável, não traceback.
    No executável, toda a execução também é registrada em
    ``agebackup-setup.log`` junto ao ``agebackup-setup.exe``.
    """
    # Sob pipe (ou no exe, sem tty) o stdout ficaria em buffer bloco a bloco:
    # a URL do login no navegador só apareceria quando o buffer enchesse.
    # Linha a linha garante que o endereço aparece em tempo real.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    with _log_execucao() as log:
        try:
            return _main(argv)
        except ConfigError as error:
            print(f"\n  ERRO: configuração inválida: {error}", file=sys.stderr)
            return 1
        except SystemExit as error:
            if log is not None:
                log.write(f"\n[setup] encerrado com codigo {error.code}\n")
                log.flush()
            raise
        except BaseException:
            if log is not None:
                traceback.print_exc(file=log)
                log.flush()
            raise


def _main(argv: list[str] | None = None) -> int:
    """Executa as opções do assistente (sem tratamento de ConfigError)."""
    brutos = list(sys.argv[1:] if argv is None else argv)
    if "-h" in brutos or "--help" in brutos:
        return _ajuda()

    args = _parser().parse_args(brutos)

    if args.status:
        mostrar_status()
        return 0

    if args.logs:
        return editar_logs()

    if args.compactacao:
        return editar_compactacao()

    if args.reset:
        if config_mod.clear():
            print(f"  Configuracao removida: {config_mod.CONFIG_FILE}")
        else:
            print("  Nao havia configuracao para remover.")
        return 0

    if args.test:
        cfg = config_mod.load()
        folder = cfg.backup.folder_id if cfg is not None else ""
        ok, mensagem, _ = config_mod.verify_connection(folder_id=folder)
        print(f"  {mensagem}")
        return 0 if ok else 1

    return wizard()
