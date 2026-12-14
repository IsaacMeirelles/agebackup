"""Testes do espelho FTP/FTPS (servidor falso, sem rede)."""

import ftplib
import posixpath

import pytest

from agebackup import espelho_ftp, ftp, rotina
from agebackup.ftp import CredenciaisFtp


@pytest.fixture(autouse=True)
def _sem_espera(monkeypatch):
    monkeypatch.setattr(espelho_ftp, "RETRY_DELAY", 0)


class _Servidor:
    """FTP falso em memória: árvore de pastas/arquivos e FEAT opcional."""

    def __init__(
        self,
        arquivos: dict[str, bytes] | None = None,
        pastas: set[str] | None = None,
        mlst: bool = True,
        perder_bytes: int = 0,
        perder_em: str = "",
        falhar_rnto: bool = False,
        sem_feat: bool = False,
        size_exige_binario: bool = False,
    ):
        self.arquivos = dict(arquivos or {})
        self.pastas = {"/"}
        for nome in list(self.arquivos) + list(pastas or []):
            pai = posixpath.dirname(nome.rstrip("/")) or "/"
            while pai and pai != "/":
                self.pastas.add(pai)
                pai = posixpath.dirname(pai) or "/"
        self.pastas |= set(pastas or [])
        self.mlst = mlst
        self.atual = "/"
        self.comandos: list[str] = []
        self.conexoes = 0
        self.recusar_rnto = 0
        self.falhar_dele = False
        self.falhar_rnto = falhar_rnto
        self.perder_bytes = perder_bytes
        self.perder_em = perder_em
        self.sem_feat = sem_feat
        self.size_exige_binario = size_exige_binario
        self.binario = False

    def _abs(self, nome: str) -> str:
        return (
            posixpath.normpath(nome)
            if nome.startswith("/")
            else posixpath.normpath(posixpath.join(self.atual, nome))
        )

    def feat(self):
        if self.sem_feat:
            raise AttributeError("feat removido no Python 3.14")
        self.comandos.append("FEAT")
        return (
            "211-Features:\n MLST Type;Size;\n211 End"
            if self.mlst
            else "211 Features:\n211 End"
        )

    def voidcmd(self, comando: str):
        self.comandos.append(comando)
        if comando.strip().upper() == "TYPE I":
            self.binario = True
        return "200 ok"

    def mlsd(self, caminho: str = ""):
        self.comandos.append(f"MLSD {caminho}")
        alvo = self._abs(caminho) if caminho else self.atual
        if alvo not in self.pastas:
            raise ftplib.error_perm("550 pasta ausente")
        itens = []
        for nome, conteudo in self.arquivos.items():
            if posixpath.dirname(nome) == alvo:
                itens.append(
                    (
                        posixpath.basename(nome),
                        {"type": "file", "size": str(len(conteudo))},
                    )
                )
        for pasta in self.pastas:
            if pasta != alvo and posixpath.dirname(pasta) == alvo:
                itens.append((posixpath.basename(pasta), {"type": "dir"}))
        return iter(itens)

    def nlst(self, caminho: str = ""):
        self.comandos.append(f"NLST {caminho}")
        alvo = self._abs(caminho) if caminho else self.atual
        if alvo not in self.pastas:
            raise ftplib.error_perm("550 pasta ausente")
        return [
            posixpath.basename(nome)
            for nome in list(self.arquivos) + list(self.pastas)
            if nome != alvo and posixpath.dirname(nome) == alvo
        ]

    def cwd(self, caminho: str):
        self.comandos.append(f"CWD {caminho}")
        alvo = (
            self.atual
            if caminho == "."
            else (
                posixpath.dirname(self.atual) if caminho == ".." else self._abs(caminho)
            )
        )
        if alvo not in self.pastas:
            raise ftplib.error_perm("550 pasta ausente")
        self.atual = alvo

    def pwd(self):
        return self.atual

    def size(self, nome: str):
        self.comandos.append(f"SIZE {nome}")
        if self.size_exige_binario:
            if not self.binario:
                raise ftplib.error_perm("550 SIZE not allowed in ASCII mode")
            if not nome.startswith("/"):
                raise ftplib.error_perm("550 Couldn't access file")
        alvo = self._abs(nome)
        if alvo not in self.arquivos:
            raise ftplib.error_perm("550 arquivo ausente")
        return len(self.arquivos[alvo])

    def mkd(self, nome: str):
        self.comandos.append(f"MKD {nome}")
        alvo = self._abs(nome)
        if alvo in self.pastas:
            raise ftplib.error_perm("550 pasta existe")
        self.pastas.add(alvo)
        return alvo

    def delete(self, nome: str):
        self.comandos.append(f"DELE {nome}")
        alvo = self._abs(nome)
        if self.falhar_dele:
            raise ftplib.error_perm("550 permissao negada")
        if alvo not in self.arquivos:
            raise ftplib.error_perm("550 arquivo ausente")
        del self.arquivos[alvo]

    def rmd(self, nome: str):
        self.comandos.append(f"RMD {nome}")
        alvo = self._abs(nome)
        if alvo not in self.pastas or alvo == "/":
            raise ftplib.error_perm("550 pasta ausente")
        if any(posixpath.dirname(item) == alvo for item in self.arquivos) or any(
            posixpath.dirname(item) == alvo for item in self.pastas
        ):
            raise ftplib.error_perm("550 pasta nao vazia")
        self.pastas.remove(alvo)

    def rename(self, origem: str, destino: str):
        self.comandos.append(f"RNFR {origem}")
        self.comandos.append(f"RNTO {destino}")
        orig = self._abs(origem)
        dst = self._abs(destino)
        if self.falhar_rnto:
            raise ftplib.error_perm("550 renomeio recusado")
        if orig not in self.arquivos:
            raise ftplib.error_perm("550 arquivo ausente")
        if dst in self.arquivos and self.recusar_rnto > 0:
            self.recusar_rnto -= 1
            raise ftplib.error_perm("550 arquivo existe")
        self.arquivos[dst] = self.arquivos.pop(orig)

    def storbinary(self, comando: str, fonte, blocksize: int = 8192):
        self.comandos.append(comando)
        nome = comando.split(" ", 1)[1]
        partes = []
        while dados := fonte.read(blocksize):
            partes.append(dados)
        conteudo = b"".join(partes)
        sufixo = f"{self.perder_em}{espelho_ftp.NOME_TEMPORARIO}"
        if self.perder_bytes and (not self.perder_em or nome.endswith(sufixo)):
            conteudo = conteudo[: -self.perder_bytes]
        alvo = self._abs(nome)
        pai = posixpath.dirname(alvo)
        if pai not in self.pastas:
            raise ftplib.error_perm("550 pasta ausente")
        self.arquivos[alvo] = conteudo

    def quit(self):
        self.comandos.append("QUIT")

    def close(self):
        self.comandos.append("CLOSE")


def _conectar(servidor, monkeypatch):
    def fabrica(*args, **kwargs):
        servidor.conexoes += 1
        return servidor

    monkeypatch.setattr(espelho_ftp, "conectar", fabrica)
    return servidor


def _credenciais():
    return CredenciaisFtp(host="x", usuario="u", senha="p")


class TestValidarCaminho:
    def test_caminho_normaliza_barras_e_espacos(self):
        assert espelho_ftp.validar_caminho(" homolog/espelho/ ") == "homolog/espelho"
        assert espelho_ftp.validar_caminho("a//b") == "a/b"

    @pytest.mark.parametrize("invalido", ["", "/", "/abs", "a/../b", ".", "a/./b"])
    def test_caminho_invalido_e_recusado(self, invalido):
        with pytest.raises(ValueError):
            espelho_ftp.validar_caminho(invalido)


class TestListagem:
    def test_lista_com_mlsd(self, monkeypatch):
        servidor = _Servidor({"/r/sub/a.txt": b"a", "/r/b.txt": b"bb"}, mlst=True)
        sessao = espelho_ftp._Sessao(_credenciais())
        monkeypatch.setattr(espelho_ftp, "conectar", lambda *a, **k: servidor)

        arquivos, pastas = espelho_ftp.listar_remoto(sessao.conectar(), "/r")

        assert arquivos == {"sub/a.txt": 1, "b.txt": 2}
        assert pastas == {"sub"}
        assert servidor.atual == "/"

    def test_lista_sem_mlsd_usa_cwd_e_nlst(self, monkeypatch):
        servidor = _Servidor({"/r/sub/a.txt": b"a", "/r/b.txt": b"bb"}, mlst=False)
        sessao = espelho_ftp._Sessao(_credenciais())
        monkeypatch.setattr(espelho_ftp, "conectar", lambda *a, **k: servidor)

        arquivos, pastas = espelho_ftp.listar_remoto(sessao.conectar(), "/r")

        assert arquivos == {"sub/a.txt": 1, "b.txt": 2}
        assert pastas == {"sub"}
        assert any(comando.startswith("NLST") for comando in servidor.comandos)

    def test_lista_sem_mlsd_com_varias_entradas(self, monkeypatch):
        servidor = _Servidor(
            {
                "/r/primeiro.txt": b"a",
                "/r/sub/um.txt": b"bb",
                "/r/sub/dois.txt": b"ccc",
                "/r/ultimo.txt": b"dddd",
            },
            mlst=False,
        )
        sessao = espelho_ftp._Sessao(_credenciais())
        monkeypatch.setattr(espelho_ftp, "conectar", lambda *a, **k: servidor)

        arquivos, pastas = espelho_ftp.listar_remoto(sessao.conectar(), "/r")

        assert arquivos == {
            "primeiro.txt": 1,
            "sub/um.txt": 2,
            "sub/dois.txt": 3,
            "ultimo.txt": 4,
        }
        assert pastas == {"sub"}

    def test_raiz_inexistente_devolve_vazio(self, monkeypatch):
        servidor = _Servidor(mlst=True)
        sessao = espelho_ftp._Sessao(_credenciais())
        monkeypatch.setattr(espelho_ftp, "conectar", lambda *a, **k: servidor)

        assert espelho_ftp.listar_remoto(sessao.conectar(), "/nao-existe") == (
            {},
            set(),
        )


class TestSessao:
    def test_sessao_reconecta_e_repete(self, monkeypatch):
        monkeypatch.setattr(espelho_ftp, "RETRY_DELAY", 0)
        servidor = _Servidor()
        tentativas = []

        def acao(conexao):
            assert conexao is servidor
            tentativas.append(1)
            if len(tentativas) < 3:
                raise ftplib.error_temp("temporario")
            return "ok"

        sessao = espelho_ftp._Sessao(_credenciais())
        conexoes = []

        def fabrica():
            conexoes.append(1)
            return servidor

        monkeypatch.setattr(sessao, "conectar", fabrica)

        assert sessao.executar(acao) == "ok"
        assert len(tentativas) == 3
        assert len(conexoes) == 3

    def test_sessao_desiste_apos_tres_falhas(self, monkeypatch):
        monkeypatch.setattr(espelho_ftp, "RETRY_DELAY", 0)
        sessao = espelho_ftp._Sessao(_credenciais())
        conexoes = []

        def fabrica():
            conexoes.append(1)
            return _Servidor()

        monkeypatch.setattr(sessao, "conectar", fabrica)

        def acao(conexao):
            raise ftplib.error_temp("temporario")

        with pytest.raises(ftplib.error_temp):
            sessao.executar(acao)
        assert len(conexoes) == 3


def _fonte(tmp_path, arquivos: dict[str, bytes], pastas: tuple[str, ...] = ()):
    for rel, conteudo in arquivos.items():
        destino = tmp_path / rel
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(conteudo)
    for rel in pastas:
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    return rotina.varrer_fonte(tmp_path)


class TestSincronizar:
    def test_envia_novos_e_cria_pastas_vazias(self, tmp_path, monkeypatch):
        dados = _fonte(tmp_path, {"a.txt": b"a", "sub/b.txt": b"bb"}, ("vazia",))
        servidor = _conectar(_Servidor(), monkeypatch)

        resultado = espelho_ftp.sincronizar(tmp_path, dados, "r", _credenciais())

        assert resultado.erro == ""
        assert resultado.enviados == 2
        assert sorted(servidor.arquivos) == ["/r/a.txt", "/r/sub/b.txt"]
        assert "/r/vazia" in servidor.pastas
        assert any(
            comando.startswith("STOR /r/a.txt.agebackup.tmp")
            for comando in servidor.comandos
        )

    def test_ignora_mesmo_tamanho(self, tmp_path, monkeypatch):
        dados = _fonte(tmp_path, {"a.txt": b"a"})
        _conectar(_Servidor({"/r/a.txt": b"x"}), monkeypatch)

        resultado = espelho_ftp.sincronizar(tmp_path, dados, "r", _credenciais())

        assert resultado.enviados == 0 and resultado.ignorados == 1

    def test_reenvia_tudo_com_flag(self, tmp_path, monkeypatch):
        dados = _fonte(tmp_path, {"a.txt": b"a"})
        servidor = _conectar(_Servidor({"/r/a.txt": b"x"}), monkeypatch)

        resultado = espelho_ftp.sincronizar(
            tmp_path, dados, "r", _credenciais(), reenviar_tudo=True
        )

        assert resultado.enviados == 1 and servidor.arquivos["/r/a.txt"] == b"a"

    def test_envia_quando_tamanho_difere(self, tmp_path, monkeypatch):
        dados = _fonte(tmp_path, {"a.txt": b"a"})
        servidor = _conectar(_Servidor({"/r/a.txt": b"xxxx"}), monkeypatch)

        resultado = espelho_ftp.sincronizar(tmp_path, dados, "r", _credenciais())

        assert resultado.enviados == 1 and servidor.arquivos["/r/a.txt"] == b"a"

    def test_dry_run_nao_escreve_nada(self, tmp_path, monkeypatch):
        dados = _fonte(tmp_path, {"a.txt": b"a", "sub/b.txt": b"bc"})
        servidor = _conectar(_Servidor(), monkeypatch)

        resultado = espelho_ftp.sincronizar(
            tmp_path, dados, "r", _credenciais(), dry_run=True
        )

        assert resultado.planejados == 2 and resultado.planejados_bytes == 3
        assert resultado.enviados == 0
        assert not any(
            comando.startswith(("STOR", "MKD", "DELE", "RNFR"))
            for comando in servidor.comandos
        )

    def test_conflito_de_tipo_aborta_sem_escrever(self, tmp_path, monkeypatch):
        dados = _fonte(tmp_path, {}, ("x",))
        servidor = _conectar(_Servidor({"/r/x": b"antigo"}), monkeypatch)

        resultado = espelho_ftp.sincronizar(tmp_path, dados, "r", _credenciais())

        assert "x" in resultado.conflitos and resultado.erro
        assert servidor.arquivos == {"/r/x": b"antigo"}

    def test_fonte_vazia_nao_esvazia_o_espelho(self, tmp_path, monkeypatch):
        servidor = _conectar(_Servidor({"/r/a.txt": b"a"}), monkeypatch)

        resultado = espelho_ftp.sincronizar(
            tmp_path, rotina.varrer_fonte(tmp_path), "r", _credenciais()
        )

        assert "fonte vazia" in resultado.erro
        assert resultado.removidos == 0
        assert servidor.arquivos == {"/r/a.txt": b"a"}

    def test_arquivo_maior_que_um_bloco_chega_inteiro(self, tmp_path, monkeypatch):
        conteudo = b"x" * (ftp.BLOCO + 123)
        dados = _fonte(tmp_path, {"grande.bin": conteudo})
        servidor = _conectar(_Servidor(), monkeypatch)

        resultado = espelho_ftp.sincronizar(tmp_path, dados, "r", _credenciais())

        assert resultado.erro == ""
        assert servidor.arquivos["/r/grande.bin"] == conteudo

    def test_nome_com_espaco_e_acento(self, tmp_path, monkeypatch):
        nome = "nota ção.txt"
        dados = _fonte(tmp_path, {nome: b"oi"})
        servidor = _conectar(_Servidor(), monkeypatch)

        resultado = espelho_ftp.sincronizar(tmp_path, dados, "r", _credenciais())

        assert resultado.erro == ""
        assert servidor.arquivos[f"/r/{nome}"] == b"oi"

    def test_arquivo_encolhe_durante_o_envio_e_falha(self, tmp_path, monkeypatch):
        dados = _fonte(tmp_path, {"a.txt": b"abcdef"})
        servidor = _conectar(
            _Servidor({"/r/antigo.txt": b"x"}, perder_bytes=2), monkeypatch
        )

        resultado = espelho_ftp.sincronizar(tmp_path, dados, "r", _credenciais())

        assert resultado.erro and resultado.removidos == 0
        assert "/r/antigo.txt" in servidor.arquivos
        assert not any(nome.endswith(".agebackup.tmp") for nome in servidor.arquivos)

    def test_progresso_a_cada_250_arquivos(self, tmp_path, monkeypatch, capsys):
        dados = _fonte(tmp_path, {f"f{i:03}.txt": b"x" for i in range(250)})
        _conectar(_Servidor(), monkeypatch)

        resultado = espelho_ftp.sincronizar(
            tmp_path,
            dados,
            "r",
            _credenciais(),
            progresso=lambda enviados, _bytes: print(f"{enviados} arquivo(s)"),
        )

        assert resultado.enviados == 250
        assert "250 arquivo(s)" in capsys.readouterr().out

    def test_progresso_por_volume(self, tmp_path, monkeypatch, capsys):
        monkeypatch.setattr(espelho_ftp, "LIMITE_PROGRESSO", 10)
        dados = _fonte(tmp_path, {"a.txt": b"x" * 12})
        _conectar(_Servidor(), monkeypatch)

        espelho_ftp.sincronizar(
            tmp_path,
            dados,
            "r",
            _credenciais(),
            progresso=lambda _enviados, bytes_enviados: print(f"{bytes_enviados} B"),
        )

        assert "12 B" in capsys.readouterr().out

    def test_cria_a_raiz_remota_quando_ausente(self, tmp_path, monkeypatch):
        dados = _fonte(tmp_path, {"a.txt": b"a"})
        servidor = _conectar(_Servidor(), monkeypatch)

        espelho_ftp.sincronizar(tmp_path, dados, "r", _credenciais())

        assert "/r" in servidor.pastas


def test_nome_remoto_invalido_e_ignorado_e_nao_apagado():
    plano = espelho_ftp._planejar(
        {"a.txt": (1, 0)}, [], {"../fora.txt": 1}, set(), False
    )
    assert plano.apagar == []


class TestRemocoes:
    def test_apaga_remotos_ausentes_e_poda_pastas(self, tmp_path, monkeypatch):
        dados = _fonte(tmp_path, {"a.txt": b"a"})
        servidor = _conectar(
            _Servidor({"/r/a.txt": b"a", "/r/antigo/b.txt": b"x"}), monkeypatch
        )

        resultado = espelho_ftp.sincronizar(tmp_path, dados, "r", _credenciais())

        assert resultado.removidos == 1 and resultado.pastas_removidas >= 1
        assert set(servidor.arquivos) == {"/r/a.txt"}
        assert "/r/antigo" not in servidor.pastas

    def test_falha_de_envio_cancela_remocoes(self, tmp_path, monkeypatch):
        dados = _fonte(tmp_path, {"a.txt": b"a", "b.txt": b"b"})
        servidor = _conectar(
            _Servidor({"/r/antigo.txt": b"x"}, perder_bytes=1, perder_em="b.txt"),
            monkeypatch,
        )

        resultado = espelho_ftp.sincronizar(tmp_path, dados, "r", _credenciais())

        assert resultado.erro and resultado.removidos == 0
        assert "/r/antigo.txt" in servidor.arquivos
        assert "/r/a.txt" in servidor.arquivos

    def test_temporarios_de_runs_anteriores_sao_limpos(self, tmp_path, monkeypatch):
        dados = _fonte(tmp_path, {"a.txt": b"a"})
        servidor = _conectar(
            _Servidor({"/r/a.txt.agebackup.tmp": b"parcial"}), monkeypatch
        )

        resultado = espelho_ftp.sincronizar(tmp_path, dados, "r", _credenciais())

        assert resultado.temporarios_limpos == 1
        assert "/r/a.txt.agebackup.tmp" not in servidor.arquivos
        assert servidor.arquivos["/r/a.txt"] == b"a"

    def test_rnto_sobre_existente_recusado_apaga_e_renomeia(
        self, tmp_path, monkeypatch
    ):
        dados = _fonte(tmp_path, {"a.txt": b"novo"})
        servidor = _conectar(_Servidor({"/r/a.txt": b"antigo"}), monkeypatch)
        servidor.recusar_rnto = 1

        resultado = espelho_ftp.sincronizar(tmp_path, dados, "r", _credenciais())

        assert resultado.enviados == 1 and resultado.erro == ""
        assert servidor.arquivos["/r/a.txt"] == b"novo"

    def test_falha_persistente_no_rename_remove_o_temporario(
        self, tmp_path, monkeypatch
    ):
        dados = _fonte(tmp_path, {"a.txt": b"novo"})
        servidor = _conectar(
            _Servidor({"/r/a.txt": b"antigo"}, falhar_rnto=True), monkeypatch
        )

        resultado = espelho_ftp.sincronizar(tmp_path, dados, "r", _credenciais())

        assert resultado.erro and resultado.removidos == 0
        assert servidor.arquivos["/r/a.txt"] == b"antigo"
        assert not any(nome.endswith(".agebackup.tmp") for nome in servidor.arquivos)

    def test_error_perm_ao_apagar_vira_erro_do_destino(self, tmp_path, monkeypatch):
        dados = _fonte(tmp_path, {"a.txt": b"a"})
        servidor = _conectar(_Servidor({"/r/antigo.txt": b"x"}), monkeypatch)
        servidor.falhar_dele = True

        resultado = espelho_ftp.sincronizar(tmp_path, dados, "r", _credenciais())

        assert resultado.erro and resultado.removidos == 0

    def test_remove_nome_com_espaco_e_acento(self, tmp_path, monkeypatch):
        nome = "nota ção.txt"
        dados = _fonte(tmp_path, {"outro.txt": b"x"})
        servidor = _conectar(_Servidor({f"/r/{nome}": b"velho"}), monkeypatch)

        resultado = espelho_ftp.sincronizar(tmp_path, dados, "r", _credenciais())

        assert resultado.removidos == 1
        assert f"/r/{nome}" not in servidor.arquivos


def test_reserva_de_run_anterior_e_limpa(tmp_path, monkeypatch):
    dados = _fonte(tmp_path, {"a.txt": b"a"})
    servidor = _conectar(_Servidor({"/r/a.txt.agebackup.old": b"antigo"}), monkeypatch)

    resultado = espelho_ftp.sincronizar(tmp_path, dados, "r", _credenciais())

    assert resultado.erro == "" and resultado.temporarios_limpos == 1
    assert "/r/a.txt.agebackup.old" not in servidor.arquivos
    assert servidor.arquivos["/r/a.txt"] == b"a"


class TestListagemRealista:
    def test_sem_feat_usa_mlsd_e_nao_exige_size(self):
        servidor = _Servidor(
            {"/r/sub/a.txt": b"a", "/r/b.txt": b"bb"},
            sem_feat=True,
            size_exige_binario=True,
        )

        arquivos, pastas = espelho_ftp.listar_remoto(servidor, "r")

        assert arquivos == {"sub/a.txt": 1, "b.txt": 2}
        assert pastas == {"sub"}
        assert any(comando.startswith("MLSD") for comando in servidor.comandos)
        assert not any(comando.startswith("NLST") for comando in servidor.comandos)

    def test_sem_mlsd_fallback_exige_binario_e_caminho_absoluto(self):
        servidor = _Servidor(
            {"/r/sub/a.txt": b"a", "/r/b.txt": b"bb"},
            mlst=False,
            size_exige_binario=True,
        )

        arquivos, pastas = espelho_ftp.listar_remoto(servidor, "r")

        assert arquivos == {"sub/a.txt": 1, "b.txt": 2}
        assert pastas == {"sub"}
        assert "TYPE I" in servidor.comandos
        assert any(comando.startswith("SIZE /r/") for comando in servidor.comandos)
