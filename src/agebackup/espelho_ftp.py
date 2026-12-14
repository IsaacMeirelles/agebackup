"""Espelho incremental de uma pasta local em um servidor FTP/FTPS.

Uma pasta local é sincronizada com uma pasta remota: arquivos novos ou com
tamanho diferente sobem; os que não existem mais na fonte são removidos e as
pastas vazias são podadas. A comparação é por tamanho (mtime remoto não é
confiável). Cada arquivo sobe com um sufixo temporário e só substitui o
anterior depois do ``STOR`` integral.
"""

from __future__ import annotations

import ftplib
import time
from dataclasses import dataclass, field
from pathlib import Path

from agebackup.ftp import BLOCO, CredenciaisFtp, conectar

NOME_TEMPORARIO = ".agebackup.tmp"
NOME_RESERVA = ".agebackup.old"
TENTATIVAS = 3
RETRY_DELAY = 2.0
LIMITE_PROGRESSO = 64 * 1024 * 1024


class _FalhaEnvio(Exception):
    """Validacao do envio falhou; nao e uma falha de rede, nao repete."""


@dataclass
class ResultadoEspelho:
    """O que a sincronizacao fez (ou faria, em ``dry_run``)."""

    enviados: int = 0
    bytes: int = 0
    ignorados: int = 0
    removidos: int = 0
    pastas_removidas: int = 0
    temporarios_limpos: int = 0
    planejados: int = 0
    planejados_bytes: int = 0
    planejados_removidos: int = 0
    exemplos: list[str] = field(default_factory=list)
    conflitos: list[str] = field(default_factory=list)
    erro: str = ""


@dataclass
class _Plano:
    enviar: list[tuple[str, int]] = field(default_factory=list)
    ignorar: int = 0
    apagar: list[str] = field(default_factory=list)
    podar: set[str] = field(default_factory=set)
    conflitos: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    bytes: int = 0


def validar_caminho(caminho: str) -> str:
    """Normaliza a pasta remota relativa; recusa absoluta e ``..``."""
    texto = caminho.strip()
    if not texto or texto.startswith("/"):
        raise ValueError(f"pasta remota invalida: {caminho!r}")
    partes = [parte for parte in texto.split("/") if parte]
    if not partes or any(parte in {".", ".."} for parte in partes):
        raise ValueError(f"pasta remota invalida: {caminho!r}")
    return "/".join(partes)


class _Sessao:
    """Conexão FTP que reconecta e repete operações transitórias."""

    def __init__(self, credenciais: CredenciaisFtp) -> None:
        self.credenciais = credenciais
        self.atual: ftplib.FTP | None = None

    def conectar(self) -> ftplib.FTP:
        if self.atual is None:
            self.atual = conectar(self.credenciais)
        return self.atual

    def executar(self, acao):
        """Executa ``acao(conexao)``, reconectando em falhas transitórias."""
        ultimo: Exception | None = None
        for tentativa in range(TENTATIVAS):
            if tentativa:
                time.sleep(RETRY_DELAY)
                self.fechar()
            try:
                return acao(self.conectar())
            except ftplib.all_errors as erro:
                ultimo = erro
        assert ultimo is not None
        raise ultimo

    def fechar(self) -> None:
        if self.atual is None:
            return
        conexao, self.atual = self.atual, None
        try:
            conexao.quit()
        except ftplib.all_errors:
            try:
                conexao.close()
            except OSError:
                pass


def _tem_mlst(ftp: ftplib.FTP) -> bool:
    feat = getattr(ftp, "feat", None)
    if feat is None:
        # Python 3.14 removeu FTP.feat(); a sonda e o proprio MLSD.
        return hasattr(ftp, "mlsd")
    try:
        return "MLST" in feat().upper()
    except AttributeError:
        # feat() indisponivel (versao antiga/nova): sonda MLSD.
        return hasattr(ftp, "mlsd")
    except ftplib.all_errors:
        return False


def listar_remoto(ftp: ftplib.FTP, raiz_abs: str) -> tuple[dict[str, int], set[str]]:
    """Lista arquivos (tamanho) e pastas relativos à raiz informada."""
    if _tem_mlst(ftp):
        try:
            return _listar_mlsd(ftp, raiz_abs)
        except ftplib.all_errors:
            pass  # anunciou MLST mas nao respondeu: tenta o fallback
    try:
        return _listar_nlst(ftp, raiz_abs)
    except ftplib.all_errors:
        return {}, set()


def _listar_mlsd(ftp: ftplib.FTP, raiz_abs: str) -> tuple[dict[str, int], set[str]]:
    arquivos: dict[str, int] = {}
    pastas: set[str] = set()

    def percorrer(diretorio: str, prefixo: str) -> None:
        for nome, dados in ftp.mlsd(diretorio):
            if nome in {".", ".."}:
                continue
            rel = f"{prefixo}{nome}"
            tipo = dados.get("type", "").lower()
            if tipo == "dir":
                pastas.add(rel)
                percorrer(f"{diretorio.rstrip('/')}/{nome}", f"{rel}/")
            elif tipo == "file":
                try:
                    arquivos[rel] = int(dados.get("size", 0))
                except TypeError, ValueError:
                    arquivos[rel] = 0

    percorrer(raiz_abs, "")
    return arquivos, pastas


def _listar_nlst(ftp: ftplib.FTP, raiz_abs: str) -> tuple[dict[str, int], set[str]]:
    arquivos: dict[str, int] = {}
    pastas: set[str] = set()
    original = ftp.pwd() if hasattr(ftp, "pwd") else "/"
    try:
        # SIZE e recusado em modo ASCII por servidores como o Storage Box.
        ftp.voidcmd("TYPE I")
    except (*ftplib.all_errors, AttributeError):
        pass
    ftp.cwd(raiz_abs)
    absoluta = f"/{raiz_abs.strip('/')}"

    def percorrer(rel: str) -> None:
        for nome in ftp.nlst():
            if nome in {".", ".."} or "/" in nome:
                continue
            filho = f"{rel}/{nome}" if rel else nome
            try:
                ftp.cwd(nome)
            except ftplib.all_errors:
                # Caminho absoluto: alguns servidores ignoram o CWD no SIZE.
                arquivos[filho] = int(ftp.size(f"{absoluta}/{filho}") or 0)
                continue
            pastas.add(filho)
            try:
                percorrer(filho)
            finally:
                ftp.cwd("..")

    try:
        percorrer("")
    finally:
        ftp.cwd(original)
    return arquivos, pastas


def _nome_seguro(rel: str) -> bool:
    """Nome relativo da listagem remota sem ``..``, barra inicial ou vazio."""
    return (
        bool(rel)
        and not rel.startswith("/")
        and all(parte not in {"", ".", ".."} for parte in rel.split("/"))
    )


def _planejar(
    arquivos: dict[str, tuple[int, int]],
    pastas,
    remoto_arquivos: dict[str, int],
    remoto_pastas: set[str],
    reenviar_tudo: bool = False,
) -> _Plano:
    """Compara a fonte com o que o servidor reportou e decide cada acao."""
    plano = _Plano()
    fonte_pastas = set(pastas)
    fonte_arquivos = set(arquivos)

    for rel, (tamanho, _mtime) in arquivos.items():
        if rel in remoto_pastas:
            plano.conflitos.append(rel)
            continue
        atual = remoto_arquivos.get(rel)
        if atual is None or atual != tamanho or reenviar_tudo:
            plano.enviar.append((rel, tamanho))
            plano.bytes += tamanho
        else:
            plano.ignorar += 1

    for rel in remoto_arquivos:
        if rel.endswith((NOME_TEMPORARIO, NOME_RESERVA)):
            continue  # limpeza propria, antes dos envios
        if not _nome_seguro(rel):
            plano.avisos.append(f"nome remoto ignorado: {rel}")
            continue
        if rel in fonte_arquivos:
            continue
        if rel in fonte_pastas:
            plano.conflitos.append(rel)
            continue
        plano.apagar.append(rel)

    for rel in remoto_pastas:
        if not _nome_seguro(rel):
            plano.avisos.append(f"pasta remota ignorada: {rel}")
            continue
        if rel in fonte_pastas:
            continue
        if rel in fonte_arquivos:
            plano.conflitos.append(rel)
            continue
        plano.podar.add(rel)

    return plano


def _remoto(raiz: str, rel: str) -> str:
    return f"/{raiz}/{rel}" if rel else f"/{raiz}"


def _garantir_arvore(ftp: ftplib.FTP, raiz: str, pastas) -> None:
    """Cria a raiz e cada nivel das pastas da fonte, da mais rasa a mais funda."""
    criar = {""}
    for pasta in pastas:
        partes = [parte for parte in pasta.split("/") if parte]
        for indice in range(len(partes) + 1):
            criar.add("/".join(partes[:indice]))
    for rel in sorted(criar, key=lambda item: (item.count("/"), item)):
        try:
            ftp.mkd(_remoto(raiz, rel))
        except ftplib.error_perm:
            pass  # ja existe


def _enviar_arquivo(
    ftp: ftplib.FTP, origem: Path, raiz: str, rel: str, tamanho: int
) -> None:
    """Sobe para um temporario, confere o tamanho e so entao troca o nome."""
    final = _remoto(raiz, rel)
    temporario = final + NOME_TEMPORARIO
    reserva = final + NOME_RESERVA
    try:
        with origem.open("rb") as dados:
            ftp.storbinary(f"STOR {temporario}", dados, blocksize=BLOCO)
        recebido = ftp.size(temporario)
        if recebido != tamanho:
            raise _FalhaEnvio(
                f"{rel}: destino recebeu {recebido} bytes, esperado {tamanho}"
            )
        try:
            ftp.rename(temporario, final)
        except ftplib.error_perm:
            # Servidor recusa sobrescrever: guarda o antigo antes de trocar.
            # Se a troca falhar, a reserva volta e o alvo antigo permanece.
            ftp.rename(final, reserva)
            try:
                ftp.rename(temporario, final)
            except BaseException:
                try:
                    ftp.rename(reserva, final)
                except ftplib.all_errors:
                    pass
                raise
            try:
                ftp.delete(reserva)
            except ftplib.all_errors:
                pass
    except BaseException:
        try:
            ftp.delete(temporario)
        except ftplib.all_errors:
            pass
        raise


def _limpar_temporarios(
    ftp: ftplib.FTP, raiz: str, remoto_arquivos: dict[str, int]
) -> int:
    """Remove restos de envios interrompidos em execucoes anteriores."""
    limpos = 0
    for rel in remoto_arquivos:
        if not rel.endswith((NOME_TEMPORARIO, NOME_RESERVA)):
            continue
        try:
            ftp.delete(_remoto(raiz, rel))
            limpos += 1
        except ftplib.error_perm:
            pass
    return limpos


def _apagar_arquivos(ftp: ftplib.FTP, raiz: str, caminhos: list[str]) -> int:
    """Apaga os arquivos remotos que nao existem mais na fonte."""
    apagados = 0
    for rel in caminhos:
        ftp.delete(_remoto(raiz, rel))
        apagados += 1
    return apagados


def _podar_pastas(ftp: ftplib.FTP, raiz: str, pastas: set[str]) -> int:
    """Remove pastas vazias, da mais funda para a mais rasa."""
    removidas = 0
    for rel in sorted(pastas, key=lambda item: (-item.count("/"), item)):
        try:
            ftp.rmd(_remoto(raiz, rel))
            removidas += 1
        except ftplib.error_perm:
            pass  # ainda tem conteudo (ou ja foi removida)
    return removidas


def sincronizar(
    fonte: Path,
    dados,
    caminho_remoto: str,
    credenciais: CredenciaisFtp,
    *,
    dry_run: bool = False,
    reenviar_tudo: bool = False,
    progresso=None,
) -> ResultadoEspelho:
    """Espelha a fonte na pasta remota; remocoes so acontecem apos os envios."""
    resultado = ResultadoEspelho()
    try:
        raiz = validar_caminho(caminho_remoto)
    except ValueError as erro:
        resultado.erro = str(erro)
        return resultado

    sessao = _Sessao(credenciais)
    try:
        if not dry_run:
            sessao.executar(lambda ftp: _garantir_arvore(ftp, raiz, dados.pastas))
        remoto_arquivos, remoto_pastas = sessao.executar(
            lambda ftp: listar_remoto(ftp, f"/{raiz}")
        )
        plano = _planejar(
            dados.arquivos,
            dados.pastas,
            remoto_arquivos,
            remoto_pastas,
            reenviar_tudo,
        )
        resultado.planejados = len(plano.enviar)
        resultado.planejados_bytes = plano.bytes
        resultado.planejados_removidos = len(plano.apagar) + len(plano.podar)
        resultado.exemplos = [rel for rel, _ in plano.enviar[:10]] + plano.avisos
        if plano.conflitos:
            resultado.conflitos = plano.conflitos
            resultado.erro = "tipos divergentes: " + ", ".join(plano.conflitos[:5])
            return resultado
        if not dados.arquivos and remoto_arquivos:
            resultado.erro = "fonte vazia: espelho nao foi alterado"
            return resultado
        if dry_run:
            return resultado

        resultado.temporarios_limpos = sessao.executar(
            lambda ftp: _limpar_temporarios(ftp, raiz, remoto_arquivos)
        )
        resultado.ignorados = plano.ignorar
        enviar = dict(plano.enviar)
        bytes_desde_progresso = 0
        for rel, (tamanho, _mtime) in dados.arquivos.items():
            if enviar.get(rel) != tamanho:
                continue
            sessao.executar(
                lambda ftp, rel=rel, tamanho=tamanho: _enviar_arquivo(
                    ftp, Path(fonte) / rel, raiz, rel, tamanho
                )
            )
            resultado.enviados += 1
            resultado.bytes += tamanho
            bytes_desde_progresso += tamanho
            if progresso and (
                resultado.enviados % 250 == 0
                or bytes_desde_progresso >= LIMITE_PROGRESSO
            ):
                progresso(resultado.enviados, resultado.bytes)
                bytes_desde_progresso = 0

        # Só depois de todos os envios: nunca apaga o que ainda nao subiu.
        resultado.removidos = sessao.executar(
            lambda ftp: _apagar_arquivos(ftp, raiz, plano.apagar)
        )
        resultado.pastas_removidas = sessao.executar(
            lambda ftp: _podar_pastas(ftp, raiz, plano.podar)
        )
    except (*ftplib.all_errors, _FalhaEnvio) as erro:
        resultado.erro = str(erro) or type(erro).__name__
    finally:
        sessao.fechar()
    return resultado
