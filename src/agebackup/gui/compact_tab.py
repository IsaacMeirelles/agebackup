"""Aba de compactação."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from agebackup import compactacao
from agebackup import config as config_mod
from agebackup.config import ConfigError
from agebackup.logging_paths import caminho_completo

from .utils import ThreadedRunner, formatar_tamanho


class CompactTab:
    def __init__(self, notebook, status_callback):
        self.frame = ttk.Frame(notebook, padding=10)
        notebook.add(self.frame, text="Compactação")
        self.status_callback = status_callback
        self._criar()
        self.atualizar_lista()

    def _criar(self):
        topo = ttk.Frame(self.frame)
        topo.pack(fill=tk.X)
        self.botoes_acao = []
        for texto, comando in (
            ("Seguir política (auto)", self.compactar_auto),
            ("Forçar FULL", self.forcar_full),
            ("Forçar INCREMENTAL", self.forcar_inc),
            ("Aplicar retenção", self.aplicar_retencao),
        ):
            botao = ttk.Button(topo, text=texto, command=comando)
            botao.pack(side=tk.LEFT, padx=2)
            self.botoes_acao.append(botao)
        ttk.Button(topo, text="Atualizar lista", command=self.atualizar_lista).pack(
            side=tk.LEFT, padx=2
        )

        cols = ("arquivo", "tipo", "tamanho", "caminho_completo")
        self.tree = ttk.Treeview(self.frame, columns=cols, show="headings", height=12)
        self.tree.heading("arquivo", text="Arquivo")
        self.tree.heading("tipo", text="Tipo")
        self.tree.heading("tamanho", text="Tamanho")
        self.tree.heading("caminho_completo", text="Caminho completo")
        self.tree.column("arquivo", width=220)
        self.tree.column("tipo", width=80)
        self.tree.column("tamanho", width=100)
        self.tree.column("caminho_completo", width=420)
        scroll = ttk.Scrollbar(self.frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, pady=5)
        scroll.pack(side=tk.RIGHT, fill=tk.Y, pady=5)

        self.lbl_info = ttk.Label(self.frame, text="")
        self.lbl_info.pack(anchor=tk.W)

    def atualizar_lista(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        try:
            cfg = config_mod.load()
        except ConfigError as e:
            messagebox.showerror("Erro ao carregar configuração", str(e))
            self.lbl_info.config(text="Sem configuração")
            return
        if not cfg:
            self.lbl_info.config(text="Sem configuração")
            return
        destino_backup = Path(cfg.backup.destination).expanduser()
        pasta = cfg.compactacao.pasta(destino_backup)
        if not pasta.exists():
            self.lbl_info.config(text=f"Pasta não existe: {caminho_completo(pasta)}")
            return
        arquivos = compactacao.arquivos_compactados(pasta)
        for arq in arquivos:
            tipo = "INCREMENTAL" if "_inc_" in arq.name else "FULL"
            try:
                tam = formatar_tamanho(arq.stat().st_size)
            except OSError:
                tam = "-"
            self.tree.insert(
                "", tk.END, values=(arq.name, tipo, tam, caminho_completo(arq))
            )
        self.lbl_info.config(
            text=f"{len(arquivos)} arquivo(s) compactado(s) em {caminho_completo(pasta)}"
        )

    def _rodar(self, args):
        # Evita duas execuções no mesmo minuto: o arquivo temporário e o nome
        # final usam a data AAAAMMDD-HHMM e uma segunda rodada sobrescreveria
        # a primeira.
        for botao in self.botoes_acao:
            botao.configure(state=tk.DISABLED)
        runner = ThreadedRunner(self.frame.winfo_toplevel())

        def _exec():
            return compactacao.main(args)

        def _finalizar():
            for botao in self.botoes_acao:
                botao.configure(state=tk.NORMAL)

        def _ok(r):
            _finalizar()
            self.atualizar_lista()
            if self.status_callback:
                self.status_callback("Compactação concluída")
            if r != 0:
                messagebox.showerror(
                    "Compactação", "A compactação falhou; veja o terminal."
                )
            else:
                messagebox.showinfo("Compactação", "Compactação finalizada.")

        def _err(e):
            _finalizar()
            messagebox.showerror("Erro na compactação", str(e))

        runner.run(_exec, on_done=_ok, on_error=_err)

    def compactar_auto(self):
        self._rodar([])

    def forcar_full(self):
        self._rodar(["--full"])

    def forcar_inc(self):
        self._rodar(["--incremental"])

    def aplicar_retencao(self):
        try:
            cfg = config_mod.load()
        except ConfigError as e:
            messagebox.showerror("Erro ao carregar configuração", str(e))
            return
        if not cfg:
            return
        destino_backup = Path(cfg.backup.destination).expanduser()
        pasta = cfg.compactacao.pasta(destino_backup)
        nome_base = destino_backup.name
        prefixo = cfg.compactacao.prefixo
        if prefixo:
            base = f"{nome_base}_{prefixo}"
        else:
            base = nome_base
        removidos = compactacao._aplicar_retencao(pasta, base, cfg.compactacao.manter)
        if removidos:
            messagebox.showinfo(
                "Retenção aplicada", f"{len(removidos)} arquivo(s) removido(s)."
            )
        else:
            messagebox.showinfo(
                "Retenção", "Nenhum arquivo removido (manter=0 ou dentro do limite)."
            )
        self.atualizar_lista()
