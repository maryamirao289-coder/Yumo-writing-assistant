from __future__ import annotations

import ctypes
import difflib
import json
import os
import re
import sys
import threading
import tkinter as tk
import tkinter.font as tkfont
from datetime import datetime
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any, Dict, List, Optional, Tuple

from exporters import export_docx, export_pdf, export_text
from services import AIClient, DEFAULT_AI, decode_document, protect_secret, unprotect_secret
from storage import Store, word_count


APP_NAME = "羽墨"
APP_VERSION = "1.3.0"


def resource_path(name: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def data_directory() -> str:
    return os.path.join(os.path.expanduser("~"), "Documents", "羽墨作品")


LIGHT = {
    "bg": "#ece8de", "surface": "#f7f4ed", "surface2": "#eeeadf", "paper": "#fffdfa",
    "text": "#293330", "muted": "#77807c", "faint": "#a6aca8", "line": "#dcd7ca",
    "accent": "#285f61", "accent2": "#38777a", "accent_soft": "#dceae7", "danger": "#aa514a",
    "success": "#3d7760", "select": "#d6e6e3",
}
DARK = {
    "bg": "#1c2322", "surface": "#242c2b", "surface2": "#2a3331", "paper": "#202826",
    "text": "#e5e6df", "muted": "#a3aaa6", "faint": "#727d78", "line": "#3a4542",
    "accent": "#78aaa5", "accent2": "#8cbcb7", "accent_soft": "#29403e", "danger": "#e07b72",
    "success": "#78b797", "select": "#31504c",
}

NOTE_LABELS = {"outline": "大纲", "character": "人物", "setting": "设定", "inspiration": "灵感", "reference": "资料"}
STATUS_LABELS = {"idea": "构思中", "draft": "草稿", "revision": "待修改", "final": "已定稿"}
STATUS_VALUES = {value: key for key, value in STATUS_LABELS.items()}


class YumoApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.store = Store(os.path.join(data_directory(), "yumo.db"))
        self.theme_name = self.store.get_setting("theme", "light")
        self.c = DARK if self.theme_name == "dark" else LIGHT
        self.style = ttk.Style(root)
        self.icon: Optional[tk.PhotoImage] = None
        self.current_work: Optional[Dict[str, Any]] = None
        self.documents: List[Dict[str, Any]] = []
        self.notes: List[Dict[str, Any]] = []
        self.current_doc: Optional[Dict[str, Any]] = None
        self.current_note: Optional[Dict[str, Any]] = None
        self.nav_mode = "documents"
        self.save_job: Optional[str] = None
        self.loading_editor = False
        self.focus_mode = False
        self.drag_item: Optional[str] = None
        self.version_ids: List[str] = []
        self.note_ids: List[str] = []
        self.archived_view = False
        self._configure_root()
        self._configure_styles()
        self.show_shelf()

    def _configure_root(self) -> None:
        self.root.title(f"{APP_NAME} · 写作助手")
        self.root.geometry("1480x900")
        self.root.minsize(820, 560)
        self.root.configure(bg=self.c["bg"])
        try:
            self.icon = tk.PhotoImage(file=resource_path("icon.png"))
            self.root.iconphoto(True, self.icon)
        except tk.TclError:
            self.icon = None
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def _configure_styles(self) -> None:
        c = self.c
        self.style.theme_use("clam")
        self.style.configure("TFrame", background=c["surface"])
        self.style.configure("Card.TFrame", background=c["surface"])
        self.style.configure("Paper.TFrame", background=c["paper"])
        self.style.configure("TLabel", background=c["surface"], foreground=c["text"], font=("Microsoft YaHei UI", 10))
        self.style.configure("Muted.TLabel", background=c["surface"], foreground=c["muted"], font=("Microsoft YaHei UI", 9))
        self.style.configure("Title.TLabel", background=c["surface"], foreground=c["accent"], font=("KaiTi", 25, "bold"))
        self.style.configure("Heading.TLabel", background=c["surface"], foreground=c["text"], font=("Microsoft YaHei UI", 16, "bold"))
        self.style.configure("TButton", background=c["surface2"], foreground=c["text"], borderwidth=0, padding=(11, 7), font=("Microsoft YaHei UI", 9))
        self.style.map("TButton", background=[("active", c["accent_soft"])], foreground=[("active", c["accent"])])
        self.style.configure("Primary.TButton", background=c["accent"], foreground="#ffffff", padding=(15, 8), font=("Microsoft YaHei UI", 9, "bold"))
        self.style.map("Primary.TButton", background=[("active", c["accent2"])] , foreground=[("active", "#ffffff")])
        self.style.configure("Nav.TButton", background=c["surface"], foreground=c["muted"], padding=(7, 8), font=("Microsoft YaHei UI", 8))
        self.style.configure("ActiveNav.TButton", background=c["accent_soft"], foreground=c["accent"], padding=(7, 8), font=("Microsoft YaHei UI", 8, "bold"))
        self.style.configure("TEntry", fieldbackground=c["paper"], foreground=c["text"], bordercolor=c["line"], insertcolor=c["text"], padding=7)
        self.style.configure("TCombobox", fieldbackground=c["paper"], background=c["surface2"], foreground=c["text"], arrowcolor=c["muted"], bordercolor=c["line"], padding=5)
        self.style.map("TCombobox", fieldbackground=[("readonly", c["paper"])] , foreground=[("readonly", c["text"])])
        self.style.configure("Treeview", background=c["surface"], fieldbackground=c["surface"], foreground=c["text"], borderwidth=0, rowheight=30, font=("Microsoft YaHei UI", 9))
        self.style.map("Treeview", background=[("selected", c["select"])], foreground=[("selected", c["accent"])])
        self.style.configure("Treeview.Heading", background=c["surface2"], foreground=c["muted"], borderwidth=0)
        self.style.configure("TNotebook", background=c["surface"], borderwidth=0)
        self.style.configure("TNotebook.Tab", background=c["surface"], foreground=c["muted"], padding=(11, 9), font=("Microsoft YaHei UI", 8))
        self.style.map("TNotebook.Tab", background=[("selected", c["accent_soft"])], foreground=[("selected", c["accent"])])
        self.style.configure("Vertical.TScrollbar", background=c["surface2"], troughcolor=c["surface"], borderwidth=0, arrowcolor=c["muted"])

    def clear_root(self) -> None:
        if self.current_work and hasattr(self, "outline_text") and self.outline_text.winfo_exists():
            self.save_outline()
        for name in ("outline_job", "recovery_job", "layout_job", "shelf_draw_job", "book_animation_job"):
            timer = getattr(self, name, None)
            if timer:
                try: self.root.after_cancel(timer)
                except tk.TclError: pass
                setattr(self, name, None)
        self.root.unbind_all("<MouseWheel>")
        if self.save_job:
            self.root.after_cancel(self.save_job)
            self.save_job = None
        for child in self.root.winfo_children():
            child.destroy()
        self.root.configure(bg=self.c["bg"])

    def button(self, parent: tk.Misc, text: str, command, primary: bool = False, width: Optional[int] = None) -> ttk.Button:
        return ttk.Button(parent, text=text, command=command, style="Primary.TButton" if primary else "TButton", width=width)

    def toast(self, text: str, error: bool = False) -> None:
        label = tk.Label(self.root, text=text, bg=self.c["danger"] if error else self.c["accent"], fg="#ffffff", font=("Microsoft YaHei UI", 9), padx=16, pady=9)
        label.place(relx=1.0, rely=1.0, x=-22, y=-22, anchor="se")
        label.lift()
        self.root.after(3500, label.destroy)

    # ---------- Bookshelf ----------
    def show_shelf(self) -> None:
        self.save_current()
        self.current_work = None
        self.current_doc = None
        self.current_note = None
        self.clear_root()
        outer = tk.Frame(self.root, bg=self.c["bg"])
        outer.pack(fill="both", expand=True)
        header = tk.Frame(outer, bg=self.c["surface"], height=102, highlightbackground=self.c["line"], highlightthickness=1)
        header.pack(fill="x")
        header.pack_propagate(False)
        brand = tk.Frame(header, bg=self.c["surface"])
        brand.pack(side="left", padx=44, pady=18)
        if self.icon:
            tk.Label(brand, image=self.icon, bg=self.c["surface"]).pack(side="left", padx=(0, 14))
        texts = tk.Frame(brand, bg=self.c["surface"])
        texts.pack(side="left")
        ttk.Label(texts, text="羽墨", style="Title.TLabel").pack(anchor="w")
        ttk.Label(texts, text="让想法落在纸上，让文字慢慢发光", style="Muted.TLabel").pack(anchor="w")
        controls = tk.Frame(header, bg=self.c["surface"])
        controls.pack(side="right", padx=42)
        self.button(controls, "☾ 主题", self.toggle_theme).pack(side="left", padx=4)
        self.button(controls, "⚙ AI 设置", self.open_settings).pack(side="left", padx=4)

        toolbar = tk.Frame(outer, bg=self.c["bg"])
        toolbar.pack(fill="x", padx=48, pady=(31, 20))
        left = tk.Frame(toolbar, bg=self.c["bg"])
        left.pack(side="left")
        tk.Label(left, text="归档作品" if self.archived_view else "我的作品", bg=self.c["bg"], fg=self.c["text"], font=("KaiTi", 22, "bold")).pack(anchor="w")
        self.shelf_count = tk.Label(left, text="", bg=self.c["bg"], fg=self.c["muted"], font=("Microsoft YaHei UI", 9))
        self.shelf_count.pack(anchor="w", pady=(3, 0))
        right = tk.Frame(toolbar, bg=self.c["bg"])
        right.pack(side="right")
        self.search_var = tk.StringVar()
        search = ttk.Entry(right, textvariable=self.search_var, width=22)
        search.pack(side="left", padx=4)
        search.bind("<KeyRelease>", lambda _e: self.refresh_shelf())
        self.button(right, "导入备份", self.import_backup).pack(side="left", padx=4)
        self.button(right, "返回书架" if self.archived_view else "查看归档", self.toggle_archived).pack(side="left", padx=4)
        self.button(right, "＋ 新建作品", self.new_work_dialog, primary=True).pack(side="left", padx=4)

        canvas_wrap = tk.Frame(outer, bg=self.c["bg"])
        canvas_wrap.pack(fill="both", expand=True, padx=40)
        self.shelf_canvas = tk.Canvas(canvas_wrap, bg=self.c["bg"], highlightthickness=0)
        scroll = ttk.Scrollbar(canvas_wrap, orient="vertical", command=self.shelf_canvas.yview)
        self.shelf_canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.shelf_canvas.pack(side="left", fill="both", expand=True)
        self.cards_frame = tk.Frame(self.shelf_canvas, bg=self.c["bg"])
        self.cards_window = self.shelf_canvas.create_window((0, 0), window=self.cards_frame, anchor="nw")
        self.cards_frame.bind("<Configure>", lambda _e: self.shelf_canvas.configure(scrollregion=self.shelf_canvas.bbox("all")))
        self.shelf_canvas.bind("<Configure>", lambda e: self.shelf_canvas.itemconfigure(self.cards_window, width=e.width))
        self.shelf_canvas.bind_all("<MouseWheel>", lambda e: self.shelf_canvas.yview_scroll(int(-e.delta / 120), "units"))
        footer = tk.Frame(outer, bg=self.c["surface"], height=34)
        footer.pack(fill="x")
        tk.Label(footer, text=f"羽墨 v{APP_VERSION}", bg=self.c["surface"], fg=self.c["faint"], font=("Microsoft YaHei UI", 8)).pack(side="left", padx=45)
        tk.Label(footer, text="作品数据自动保存在 文档 / 羽墨作品", bg=self.c["surface"], fg=self.c["faint"], font=("Microsoft YaHei UI", 8)).pack(side="right", padx=45)
        self.refresh_shelf()

    def refresh_shelf(self) -> None:
        for child in self.cards_frame.winfo_children():
            child.destroy()
        query = self.search_var.get().lower().strip()
        works = self.store.list_works(self.archived_view)
        if self.archived_view:
            works = [w for w in works if w["status"] == "archived"]
        if query:
            works = [w for w in works if query in (w["title"] + " " + w["description"] + " " + w["category"]).lower()]
        self.shelf_count.configure(text=f"{len(works)} 部作品 · {sum(int(w['word_count']) for w in works):,} 字")
        for column in range(4):
            self.cards_frame.columnconfigure(column, weight=1, uniform="books")
        if not works:
            empty = tk.Frame(self.cards_frame, bg=self.c["bg"], height=380)
            empty.grid(row=0, column=0, columnspan=4, sticky="nsew")
            empty.grid_propagate(False)
            tk.Label(empty, text="✒", bg=self.c["bg"], fg=self.c["accent"], font=("Segoe UI Symbol", 42)).place(relx=.5, rely=.42, anchor="center")
            tk.Label(empty, text="这里还没有作品" if not query else "没有找到匹配的作品", bg=self.c["bg"], fg=self.c["text"], font=("KaiTi", 18, "bold")).place(relx=.5, rely=.57, anchor="center")
            return
        for index, work in enumerate(works):
            self._book_card(work, index // 4, index % 4)

    def _book_card(self, work: Dict[str, Any], row: int, column: int) -> None:
        card = tk.Frame(self.cards_frame, bg=self.c["surface"], highlightbackground=self.c["line"], highlightthickness=1)
        card.grid(row=row, column=column, padx=11, pady=11, sticky="nsew")
        cover = tk.Frame(card, bg=work["cover_color"], height=170, cursor="hand2")
        cover.pack(fill="x")
        cover.pack_propagate(False)
        tk.Label(cover, text="✒", bg=work["cover_color"], fg="#f5ead5", font=("Segoe UI Symbol", 26)).pack(anchor="w", padx=22, pady=(17, 6))
        title = tk.Label(cover, text=work["title"], bg=work["cover_color"], fg="#ffffff", font=("KaiTi", 18, "bold"), wraplength=215, justify="left")
        title.pack(anchor="w", padx=22)
        tk.Label(cover, text=work["category"], bg=work["cover_color"], fg="#d6e5df", font=("Microsoft YaHei UI", 8)).pack(anchor="w", padx=22, pady=(9, 0))
        for widget in (cover, title):
            widget.bind("<Button-1>", lambda _e, w=work: self.open_work(w) if w["status"] != "archived" else None)
        meta = tk.Frame(card, bg=self.c["surface"])
        meta.pack(fill="both", expand=True, padx=14, pady=12)
        tk.Label(meta, text=work["title"], bg=self.c["surface"], fg=self.c["text"], font=("Microsoft YaHei UI", 10, "bold"), anchor="w").pack(fill="x")
        desc = work["description"] or "一部正在生长的作品"
        tk.Label(meta, text=desc, bg=self.c["surface"], fg=self.c["muted"], font=("Microsoft YaHei UI", 8), wraplength=230, justify="left", anchor="w").pack(fill="x", pady=(4, 10))
        actions = tk.Frame(meta, bg=self.c["surface"])
        actions.pack(fill="x")
        tk.Label(actions, text=f"{int(work['word_count']):,} 字 · {work['chapter_count']} 章", bg=self.c["surface"], fg=self.c["faint"], font=("Microsoft YaHei UI", 8)).pack(side="left")
        action_text = "恢复" if work["status"] == "archived" else "归档"
        tk.Button(actions, text=action_text, command=lambda w=work: self.archive_work(w), bg=self.c["surface"], fg=self.c["accent"], activebackground=self.c["surface2"], relief="flat", font=("Microsoft YaHei UI", 8), cursor="hand2").pack(side="right")
        if work["status"] == "archived":
            tk.Button(actions, text="删除", command=lambda w=work: self.delete_work(w), bg=self.c["surface"], fg=self.c["danger"], activebackground=self.c["surface2"], relief="flat", font=("Microsoft YaHei UI", 8), cursor="hand2").pack(side="right", padx=4)

    def new_work_dialog(self) -> None:
        win = self.dialog("新建作品", 620, 610)
        body = tk.Frame(win, bg=self.c["surface"])
        body.pack(fill="both", expand=True, padx=28, pady=22)
        title_var, category_var = tk.StringVar(), tk.StringVar(value="长篇小说")
        self.form_label(body, "作品名称").pack(anchor="w")
        title = ttk.Entry(body, textvariable=title_var)
        title.pack(fill="x", pady=(5, 14)); title.focus_set()
        self.form_label(body, "作品类型").pack(anchor="w")
        ttk.Combobox(body, textvariable=category_var, values=["长篇小说", "短篇小说", "散文随笔", "剧本", "非虚构", "征文模式", "技术文档", "其他"], state="readonly").pack(fill="x", pady=(5, 14))
        self.form_label(body, "一句话简介").pack(anchor="w")
        description = tk.Text(body, height=4, bg=self.c["paper"], fg=self.c["text"], insertbackground=self.c["text"], relief="solid", bd=1, highlightthickness=0, wrap="word", font=("Microsoft YaHei UI", 9))
        description.pack(fill="x", pady=(5, 18))
        buttons = tk.Frame(body, bg=self.c["surface"]); buttons.pack(fill="x")
        self.button(buttons, "取消", win.destroy).pack(side="right")
        def create() -> None:
            if not title_var.get().strip():
                messagebox.showwarning("缺少名称", "请为作品起一个名字。", parent=win); return
            work = self.store.create_work(title_var.get(), description.get("1.0", "end-1c"), category_var.get())
            win.destroy(); self.open_work(work)
        self.button(buttons, "进入写作", create, primary=True).pack(side="right", padx=8)

    def archive_work(self, work: Dict[str, Any]) -> None:
        self.store.update_work(work["id"], status="active" if work["status"] == "archived" else "archived")
        self.toast("作品已恢复" if work["status"] == "archived" else "作品已归档")
        self.refresh_shelf()

    def delete_work(self, work: Dict[str, Any]) -> None:
        if messagebox.askyesno("永久删除", f"确定永久删除《{work['title']}》吗？\n正文、资料和版本记录都将删除。"):
            self.store.delete_work(work["id"]); self.refresh_shelf()

    def toggle_archived(self) -> None:
        self.archived_view = not self.archived_view
        self.show_shelf()

    # ---------- Workspace ----------
    def open_work(self, work: Dict[str, Any]) -> None:
        self.save_current()
        self.current_work = work
        self.current_doc = None
        self.current_note = None
        self.clear_root()
        self.documents = self.store.get_documents(work["id"])
        self.notes = self.store.list_notes(work["id"])
        self.nav_mode = "documents"
        self._build_workspace()
        first = next((d for d in self.documents if d["type"] == "chapter"), None)
        if first:
            self.select_document(first["id"])

    def _build_workspace(self) -> None:
        top = tk.Frame(self.root, bg=self.c["surface"], height=50, highlightbackground=self.c["line"], highlightthickness=1)
        top.pack(fill="x"); top.pack_propagate(False)
        self.button(top, "← 书架", self.show_shelf).pack(side="left", padx=(9, 5), pady=7)
        if self.icon:
            small = self.icon.subsample(max(1, self.icon.width() // 27), max(1, self.icon.height() // 27))
            logo = tk.Label(top, image=small, bg=self.c["surface"]); logo.image = small; logo.pack(side="left", padx=4)
        work_title = tk.Button(top, text=self.current_work["title"], command=self.rename_work, bg=self.c["surface"], fg=self.c["text"], activebackground=self.c["surface2"], relief="flat", font=("KaiTi", 13, "bold"), cursor="hand2")
        work_title.pack(side="left", padx=5)
        self.save_label = tk.Label(top, text="● 已保存", bg=self.c["surface"], fg=self.c["success"], font=("Microsoft YaHei UI", 8))
        self.save_label.pack(side="left", padx=7)
        self.button(top, "⚙", self.open_settings, width=3).pack(side="right", padx=(2, 8), pady=7)
        self.button(top, "☾", self.toggle_theme, width=3).pack(side="right", padx=2, pady=7)
        self.button(top, "导出", self.export_dialog).pack(side="right", padx=2, pady=7)
        self.button(top, "专注", self.toggle_focus).pack(side="right", padx=2, pady=7)
        self.button(top, "搜索", self.search_dialog).pack(side="right", padx=2, pady=7)

        self.workspace_body = tk.Frame(self.root, bg=self.c["bg"])
        self.workspace_body.pack(fill="both", expand=True)
        self.workspace_body.columnconfigure(0, minsize=245)
        self.workspace_body.columnconfigure(1, weight=1)
        self.workspace_body.columnconfigure(2, minsize=335)
        self.workspace_body.rowconfigure(0, weight=1)
        self.left_panel = tk.Frame(self.workspace_body, bg=self.c["surface"], width=245, highlightbackground=self.c["line"], highlightthickness=1)
        self.center_panel = tk.Frame(self.workspace_body, bg=self.c["paper"])
        self.right_panel = tk.Frame(self.workspace_body, bg=self.c["surface"], width=335, highlightbackground=self.c["line"], highlightthickness=1)
        self.left_panel.grid(row=0, column=0, sticky="nsew")
        self.center_panel.grid(row=0, column=1, sticky="nsew")
        self.right_panel.grid(row=0, column=2, sticky="nsew")
        self.left_panel.grid_propagate(False); self.right_panel.grid_propagate(False)
        self.left_panel.pack_propagate(False); self.right_panel.pack_propagate(False)
        self._build_left_panel(); self._build_editor(); self._build_right_panel()

    def _build_left_panel(self) -> None:
        nav = tk.Frame(self.left_panel, bg=self.c["surface"])
        nav.pack(fill="x", padx=7, pady=7)
        items = [("documents", "正文"), ("outline", "大纲"), ("character", "人物"), ("setting", "设定"), ("inspiration", "灵感"), ("reference", "资料")]
        self.nav_buttons: Dict[str, ttk.Button] = {}
        for index, (key, label) in enumerate(items):
            nav.columnconfigure(index % 3, weight=1)
            button = ttk.Button(nav, text=label, style="ActiveNav.TButton" if key == self.nav_mode else "Nav.TButton", command=lambda k=key: self.switch_nav(k))
            button.grid(row=index // 3, column=index % 3, sticky="ew", padx=2, pady=2)
            self.nav_buttons[key] = button
        bar = tk.Frame(self.left_panel, bg=self.c["surface2"], height=38)
        bar.pack(fill="x")
        self.sidebar_title = tk.Label(bar, text="卷章目录", bg=self.c["surface2"], fg=self.c["muted"], font=("Microsoft YaHei UI", 8, "bold"))
        self.sidebar_title.pack(side="left", padx=10)
        self.sidebar_add = tk.Button(bar, text="＋", command=self.add_chapter, bg=self.c["surface2"], fg=self.c["accent"], activebackground=self.c["accent_soft"], relief="flat", font=("Microsoft YaHei UI", 12), cursor="hand2")
        self.sidebar_add.pack(side="right", padx=4)
        self.sidebar_body = tk.Frame(self.left_panel, bg=self.c["surface"])
        self.sidebar_body.pack(fill="both", expand=True)
        bottom = tk.Frame(self.left_panel, bg=self.c["surface2"], height=38)
        bottom.pack(fill="x")
        tk.Button(bottom, text="回收站", command=lambda: self.switch_nav("trash"), bg=self.c["surface2"], fg=self.c["muted"], activebackground=self.c["accent_soft"], relief="flat", font=("Microsoft YaHei UI", 8), cursor="hand2").pack(side="left", padx=7, pady=5)
        self.render_sidebar()

    def switch_nav(self, mode: str) -> None:
        self.save_current()
        self.nav_mode = mode
        for key, button in self.nav_buttons.items():
            button.configure(style="ActiveNav.TButton" if key == mode else "Nav.TButton")
        self.render_sidebar()

    def render_sidebar(self) -> None:
        for child in self.sidebar_body.winfo_children():
            child.destroy()
        if self.nav_mode == "documents":
            self.sidebar_title.configure(text="卷章目录"); self.sidebar_add.configure(command=self.add_chapter, state="normal")
            self.doc_tree = ttk.Treeview(self.sidebar_body, show="tree", selectmode="browse")
            scroll = ttk.Scrollbar(self.sidebar_body, orient="vertical", command=self.doc_tree.yview)
            self.doc_tree.configure(yscrollcommand=scroll.set)
            scroll.pack(side="right", fill="y"); self.doc_tree.pack(fill="both", expand=True, padx=5, pady=5)
            volumes = sorted((d for d in self.documents if d["type"] == "volume"), key=lambda d: d["sort_order"])
            for volume in volumes:
                self.doc_tree.insert("", "end", iid=volume["id"], text="▾  " + volume["title"], open=True, tags=("volume",))
                for chapter in sorted((d for d in self.documents if d["type"] == "chapter" and d.get("parent_id") == volume["id"]), key=lambda d: d["sort_order"]):
                    self.doc_tree.insert(volume["id"], "end", iid=chapter["id"], text=f"  {chapter['title']}    {chapter['word_count']}")
            for chapter in sorted((d for d in self.documents if d["type"] == "chapter" and not d.get("parent_id")), key=lambda d: d["sort_order"]):
                self.doc_tree.insert("", "end", iid=chapter["id"], text=f"{chapter['title']}    {chapter['word_count']}")
            self.doc_tree.tag_configure("volume", font=("Microsoft YaHei UI", 9, "bold"))
            self.doc_tree.bind("<<TreeviewSelect>>", self._tree_select)
            self.doc_tree.bind("<Double-1>", self.rename_tree_item)
            self.doc_tree.bind("<ButtonPress-1>", lambda e: setattr(self, "drag_item", self.doc_tree.identify_row(e.y)))
            self.doc_tree.bind("<ButtonRelease-1>", self.tree_drop)
            self.doc_tree.bind("<Button-3>", self.tree_context)
            if self.current_doc and self.doc_tree.exists(self.current_doc["id"]):
                self.doc_tree.selection_set(self.current_doc["id"])
        elif self.nav_mode == "trash":
            self.sidebar_title.configure(text="回收站"); self.sidebar_add.configure(state="disabled")
            trash = [d for d in self.store.get_documents(self.current_work["id"], True) if d.get("deleted_at")]
            for item in trash:
                row = tk.Frame(self.sidebar_body, bg=self.c["surface"]); row.pack(fill="x", padx=7, pady=3)
                tk.Label(row, text=item["title"], bg=self.c["surface"], fg=self.c["muted"], anchor="w", font=("Microsoft YaHei UI", 8)).pack(side="left", fill="x", expand=True, padx=4)
                tk.Button(row, text="恢复", command=lambda d=item: self.restore_doc(d), bg=self.c["surface"], fg=self.c["accent"], relief="flat", font=("Microsoft YaHei UI", 7)).pack(side="right")
                tk.Button(row, text="删除", command=lambda d=item: self.permanent_delete_doc(d), bg=self.c["surface"], fg=self.c["danger"], relief="flat", font=("Microsoft YaHei UI", 7)).pack(side="right")
            if not trash:
                tk.Label(self.sidebar_body, text="回收站是空的", bg=self.c["surface"], fg=self.c["faint"], font=("Microsoft YaHei UI", 8)).pack(pady=50)
        else:
            label = NOTE_LABELS[self.nav_mode]
            self.sidebar_title.configure(text=label); self.sidebar_add.configure(command=self.add_note, state="normal")
            self.note_list = tk.Listbox(self.sidebar_body, bg=self.c["surface"], fg=self.c["text"], selectbackground=self.c["select"], selectforeground=self.c["accent"], relief="flat", bd=0, highlightthickness=0, font=("Microsoft YaHei UI", 9), activestyle="none")
            self.note_list.pack(fill="both", expand=True, padx=7, pady=7)
            filtered = [n for n in self.notes if n["type"] == self.nav_mode]
            self.note_ids = [n["id"] for n in filtered]
            for note in filtered:
                self.note_list.insert("end", "  " + note["title"] + ("   #" + note["tags"] if note["tags"] else ""))
            self.note_list.bind("<<ListboxSelect>>", self._note_select)
            self.note_list.bind("<Double-1>", self.rename_note)
            self.note_list.bind("<Button-3>", self.note_context)

    def _tree_select(self, _event=None) -> None:
        selection = self.doc_tree.selection()
        if not selection:
            return
        doc = next((d for d in self.documents if d["id"] == selection[0]), None)
        if doc and doc["type"] == "chapter":
            if self.current_doc and self.current_doc["id"] == doc["id"]:
                return
            self.select_document(doc["id"])

    def select_document(self, doc_id: str) -> None:
        self.save_current()
        doc = next((d for d in self.documents if d["id"] == doc_id), None)
        if not doc:
            return
        self.current_doc, self.current_note = doc, None
        self.load_editor_document(doc)
        self.refresh_history(); self.refresh_stats()
        if hasattr(self, "doc_tree") and self.doc_tree.exists(doc_id):
            if self.doc_tree.selection() != (doc_id,):
                self.doc_tree.selection_set(doc_id)
            self.doc_tree.see(doc_id)

    def _note_select(self, _event=None) -> None:
        selected = self.note_list.curselection()
        if selected:
            self.select_note(self.note_ids[selected[0]])

    def select_note(self, note_id: str) -> None:
        self.save_current()
        note = next((n for n in self.notes if n["id"] == note_id), None)
        if not note:
            return
        self.current_note, self.current_doc = note, None
        self.load_editor_note(note)

    def add_chapter(self) -> None:
        menu = tk.Menu(self.root, tearoff=False)
        volumes = [d for d in self.documents if d["type"] == "volume"]
        for volume in volumes:
            menu.add_command(label=f"在“{volume['title']}”中新建章节", command=lambda v=volume: self._create_chapter(v["id"]))
        menu.add_separator(); menu.add_command(label="新建卷", command=self._create_volume)
        menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def _create_chapter(self, parent_id: Optional[str]) -> None:
        count = len([d for d in self.documents if d["type"] == "chapter" and d.get("parent_id") == parent_id])
        title = simpledialog.askstring("新建章节", "章节名称：", initialvalue=f"第{count + 1}章", parent=self.root)
        if title:
            doc = self.store.create_document(self.current_work["id"], "chapter", title, parent_id)
            self.reload_documents(); self.select_document(doc["id"])

    def _create_volume(self) -> None:
        count = len([d for d in self.documents if d["type"] == "volume"])
        title = simpledialog.askstring("新建卷", "卷名：", initialvalue=f"第{count + 1}卷", parent=self.root)
        if title:
            self.store.create_document(self.current_work["id"], "volume", title); self.reload_documents()

    def add_note(self) -> None:
        title = simpledialog.askstring(f"新建{NOTE_LABELS[self.nav_mode]}", "标题：", parent=self.root)
        if title:
            note = self.store.create_note(self.current_work["id"], self.nav_mode, title)
            self.reload_notes(); self.select_note(note["id"])

    def reload_documents(self) -> None:
        self.documents = self.store.get_documents(self.current_work["id"]); self.render_sidebar()

    def reload_notes(self) -> None:
        self.notes = self.store.list_notes(self.current_work["id"]); self.render_sidebar(); self.load_outline()

    def rename_tree_item(self, _event=None) -> None:
        item_id = self.doc_tree.focus()
        item = next((d for d in self.documents if d["id"] == item_id), None)
        if item:
            title = simpledialog.askstring("重命名", "新名称：", initialvalue=item["title"], parent=self.root)
            if title:
                self.store.update_document(item_id, title=title); self.reload_documents()

    def tree_context(self, event) -> None:
        item_id = self.doc_tree.identify_row(event.y)
        if not item_id:
            return
        self.doc_tree.selection_set(item_id)
        item = next((d for d in self.documents if d["id"] == item_id), None)
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label="重命名", command=self.rename_tree_item)
        if item and item["type"] == "volume":
            menu.add_command(label="新建章节", command=lambda: self._create_chapter(item_id))
        menu.add_separator(); menu.add_command(label="移入回收站", command=lambda: self.trash_doc(item))
        menu.tk_popup(event.x_root, event.y_root)

    def tree_drop(self, event) -> None:
        target_id = self.doc_tree.identify_row(event.y)
        source_id = self.drag_item; self.drag_item = None
        if not source_id or not target_id or source_id == target_id:
            return
        source = next((d for d in self.documents if d["id"] == source_id), None)
        target = next((d for d in self.documents if d["id"] == target_id), None)
        if not source or source["type"] != "chapter" or not target:
            return
        parent_id = target["id"] if target["type"] == "volume" else target.get("parent_id")
        siblings = sorted([d for d in self.documents if d["type"] == "chapter" and d.get("parent_id") == parent_id and d["id"] != source_id], key=lambda d: d["sort_order"])
        index = len(siblings) if target["type"] == "volume" else next((i for i, d in enumerate(siblings) if d["id"] == target_id), len(siblings))
        siblings.insert(index, source)
        self.store.reorder_documents([{"id": d["id"], "parent_id": parent_id, "sort_order": i} for i, d in enumerate(siblings)])
        self.reload_documents()

    def trash_doc(self, item: Optional[Dict[str, Any]]) -> None:
        if item and messagebox.askyesno("移入回收站", f"将“{item['title']}”移入回收站？"):
            self.store.trash_document(item["id"]); self.current_doc = None; self.reload_documents(); self.clear_editor()

    def restore_doc(self, item: Dict[str, Any]) -> None:
        self.store.trash_document(item["id"], True); self.reload_documents(); self.toast("已恢复")

    def permanent_delete_doc(self, item: Dict[str, Any]) -> None:
        if messagebox.askyesno("永久删除", f"永久删除“{item['title']}”？此操作无法撤销。"):
            self.store.delete_document(item["id"]); self.reload_documents()

    def rename_note(self, _event=None) -> None:
        selected = self.note_list.curselection()
        if not selected:
            return
        note = next(n for n in self.notes if n["id"] == self.note_ids[selected[0]])
        title = simpledialog.askstring("重命名", "新标题：", initialvalue=note["title"], parent=self.root)
        if title:
            self.store.update_note(note["id"], title=title); self.reload_notes()

    def note_context(self, event) -> None:
        index = self.note_list.nearest(event.y)
        if index < 0 or index >= len(self.note_ids):
            return
        note = next(n for n in self.notes if n["id"] == self.note_ids[index])
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label="重命名", command=self.rename_note)
        menu.add_command(label="删除", command=lambda: self.delete_note(note))
        menu.tk_popup(event.x_root, event.y_root)

    def delete_note(self, note: Dict[str, Any]) -> None:
        if messagebox.askyesno("删除资料", f"删除“{note['title']}”？"):
            self.store.delete_note(note["id"]); self.current_note = None; self.reload_notes(); self.clear_editor()

    # ---------- Editor ----------
    def _build_editor(self) -> None:
        self.center_panel.rowconfigure(2, weight=1); self.center_panel.columnconfigure(0, weight=1)
        heading = tk.Frame(self.center_panel, bg=self.c["paper"], height=68)
        heading.grid(row=0, column=0, sticky="ew"); heading.grid_propagate(False)
        self.title_var = tk.StringVar()
        self.title_entry = tk.Entry(heading, textvariable=self.title_var, bg=self.c["paper"], fg=self.c["text"], insertbackground=self.c["text"], relief="flat", justify="center", font=("KaiTi", 20, "bold"))
        self.title_entry.pack(side="left", fill="x", expand=True, padx=(90, 10), pady=15)
        self.title_entry.bind("<FocusOut>", lambda _e: self.save_title())
        self.status_var = tk.StringVar(value="草稿")
        self.status_combo = ttk.Combobox(heading, textvariable=self.status_var, values=list(STATUS_VALUES.keys()), state="readonly", width=8)
        self.status_combo.pack(side="right", padx=(0, 17)); self.status_combo.bind("<<ComboboxSelected>>", lambda _e: self.save_status())
        tools = tk.Frame(self.center_panel, bg=self.c["surface2"], height=42)
        tools.grid(row=1, column=0, sticky="ew"); tools.grid_propagate(False)
        for label, command in [("B", lambda: self.toggle_tag("bold")), ("I", lambda: self.toggle_tag("italic")), ("标题", lambda: self.toggle_tag("heading")), ("引用", lambda: self.toggle_tag("quote")), ("撤销", lambda: self.editor.event_generate("<<Undo>>")), ("重做", lambda: self.editor.event_generate("<<Redo>>")), ("保存", self.save_current)]:
            tk.Button(tools, text=label, command=command, bg=self.c["surface2"], fg=self.c["text"], activebackground=self.c["accent_soft"], activeforeground=self.c["accent"], relief="flat", padx=10, font=("Microsoft YaHei UI", 9, "bold" if label in ("B", "I") else "normal"), cursor="hand2").pack(side="left", padx=1, pady=5)
        editor_frame = tk.Frame(self.center_panel, bg=self.c["paper"])
        editor_frame.grid(row=2, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(editor_frame, orient="vertical")
        self.editor = tk.Text(editor_frame, wrap="word", undo=True, maxundo=-1, autoseparators=True, bg=self.c["paper"], fg=self.c["text"], insertbackground=self.c["accent"], selectbackground=self.c["select"], selectforeground=self.c["text"], relief="flat", bd=0, padx=70, pady=42, spacing1=3, spacing2=6, spacing3=5, font=("SimSun", 13))
        scroll.configure(command=self.editor.yview); self.editor.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y"); self.editor.pack(fill="both", expand=True)
        normal_font = tkfont.Font(family="SimSun", size=13)
        self.editor.tag_configure("bold", font=tkfont.Font(family="SimSun", size=13, weight="bold"))
        self.editor.tag_configure("italic", font=tkfont.Font(family="SimSun", size=13, slant="italic"))
        self.editor.tag_configure("heading", font=tkfont.Font(family="Microsoft YaHei UI", size=15, weight="bold"), spacing1=15, spacing3=8)
        self.editor.tag_configure("quote", lmargin1=25, lmargin2=25, foreground=self.c["muted"], background=self.c["surface2"])
        self.editor.bind("<<Modified>>", self.editor_modified)
        self.editor.bind("<Control-s>", lambda _e: (self.save_current(), "break")[1])
        self.editor.bind("<Control-b>", lambda _e: (self.toggle_tag("bold"), "break")[1])
        self.editor.bind("<Control-i>", lambda _e: (self.toggle_tag("italic"), "break")[1])
        bottom = tk.Frame(self.center_panel, bg=self.c["surface2"], height=30)
        bottom.grid(row=3, column=0, sticky="ew")
        self.editor_count = tk.Label(bottom, text="0 字", bg=self.c["surface2"], fg=self.c["faint"], font=("Microsoft YaHei UI", 8))
        self.editor_count.pack(side="right", padx=16, pady=6)

    def clear_editor(self) -> None:
        self.loading_editor = True
        self.title_var.set(""); self.editor.delete("1.0", "end"); self.editor.configure(state="disabled"); self.status_combo.configure(state="disabled")
        self.loading_editor = False

    def load_editor_document(self, doc: Dict[str, Any]) -> None:
        self.loading_editor = True
        self.editor.configure(state="normal"); self.status_combo.configure(state="readonly")
        self.title_var.set(doc["title"]); self.status_var.set(STATUS_LABELS.get(doc["status"], "草稿"))
        content = decode_document(doc.get("content", ""))
        self.editor.delete("1.0", "end"); self.editor.insert("1.0", content.get("text", ""))
        for tag, ranges in content.get("tags", {}).items():
            if tag not in ("bold", "italic", "heading", "quote"):
                continue
            for start, end in ranges:
                try: self.editor.tag_add(tag, start, end)
                except tk.TclError: pass
        self.editor.edit_modified(False); self.editor.mark_set("insert", "1.0"); self.editor.see("1.0")
        self.editor_count.configure(text=f"{word_count(content.get('text','')):,} 字")
        self.loading_editor = False

    def load_editor_note(self, note: Dict[str, Any]) -> None:
        self.loading_editor = True
        self.editor.configure(state="normal"); self.status_combo.configure(state="disabled")
        self.title_var.set(note["title"]); self.editor.delete("1.0", "end"); self.editor.insert("1.0", note.get("content", "")); self.editor.edit_modified(False)
        self.editor_count.configure(text=f"{word_count(note.get('content','')):,} 字"); self.loading_editor = False

    def editor_modified(self, _event=None) -> None:
        if self.loading_editor or not self.editor.edit_modified():
            return
        self.editor.edit_modified(False)
        text = self.editor.get("1.0", "end-1c")
        self.editor_count.configure(text=f"{word_count(text):,} 字")
        self.save_label.configure(text="● 正在保存…", fg="#b88646")
        if self.current_work and hasattr(self, "outline_text") and self.outline_text.winfo_exists():
            self.save_outline()
        for name in ("outline_job", "recovery_job", "layout_job", "shelf_draw_job", "book_animation_job"):
            timer = getattr(self, name, None)
            if timer:
                try: self.root.after_cancel(timer)
                except tk.TclError: pass
                setattr(self, name, None)
        self.root.unbind_all("<MouseWheel>")
        if self.save_job:
            self.root.after_cancel(self.save_job)
        self.save_job = self.root.after(700, self.save_current)

    def serialize_editor(self) -> str:
        tags: Dict[str, List[List[str]]] = {}
        for tag in ("bold", "italic", "heading", "quote"):
            values = self.editor.tag_ranges(tag); ranges: List[List[str]] = []
            for i in range(0, len(values), 2):
                ranges.append([str(values[i]), str(values[i + 1])])
            if ranges: tags[tag] = ranges
        return json.dumps({"text": self.editor.get("1.0", "end-1c"), "tags": tags}, ensure_ascii=False)

    def save_current(self) -> None:
        if self.save_job:
            try: self.root.after_cancel(self.save_job)
            except tk.TclError: pass
            self.save_job = None
        if self.loading_editor or not hasattr(self, "editor") or not (self.current_doc or self.current_note) or not self.editor.winfo_exists():
            return
        try:
            text = self.editor.get("1.0", "end-1c")
            if self.current_doc:
                self.store.update_document(self.current_doc["id"], content=self.serialize_editor(), plain_text=text)
                self.current_doc.update({"content": self.serialize_editor(), "plain_text": text, "word_count": word_count(text)})
            elif self.current_note:
                self.store.update_note(self.current_note["id"], content=text)
                self.current_note["content"] = text
            if hasattr(self, "save_label"):
                self.save_label.configure(text="● 已保存", fg=self.c["success"])
        except Exception as exc:
            if hasattr(self, "save_label"):
                self.save_label.configure(text="● 保存失败", fg=self.c["danger"])
            self.toast(str(exc), True)

    def save_title(self) -> None:
        title = self.title_var.get().strip() or "未命名"
        self.title_var.set(title)
        if self.current_doc and title != self.current_doc["title"]:
            self.store.update_document(self.current_doc["id"], title=title); self.current_doc["title"] = title; self.reload_documents()
        elif self.current_note and title != self.current_note["title"]:
            self.store.update_note(self.current_note["id"], title=title); self.current_note["title"] = title; self.reload_notes()

    def save_status(self) -> None:
        if self.current_doc:
            status = STATUS_VALUES.get(self.status_var.get(), "draft")
            self.store.update_document(self.current_doc["id"], status=status); self.current_doc["status"] = status; self.refresh_stats()

    def toggle_tag(self, tag: str) -> None:
        try:
            start, end = self.editor.index("sel.first"), self.editor.index("sel.last")
        except tk.TclError:
            return
        if tag in self.editor.tag_names("sel.first"):
            self.editor.tag_remove(tag, start, end)
        else:
            self.editor.tag_add(tag, start, end)
        self.editor.edit_modified(True)

    # ---------- Right panel ----------
    def _build_right_panel(self) -> None:
        self.right_tabs = ttk.Notebook(self.right_panel)
        self.right_tabs.pack(fill="both", expand=True)
        self.ai_tab = tk.Frame(self.right_tabs, bg=self.c["surface"])
        self.outline_tab = tk.Frame(self.right_tabs, bg=self.c["surface"])
        self.history_tab = tk.Frame(self.right_tabs, bg=self.c["surface"])
        self.stats_tab = tk.Frame(self.right_tabs, bg=self.c["surface"])
        self.right_tabs.add(self.ai_tab, text="AI 助手"); self.right_tabs.add(self.outline_tab, text="大纲"); self.right_tabs.add(self.history_tab, text="版本"); self.right_tabs.add(self.stats_tab, text="统计")
        self._build_ai_tab(); self._build_outline_tab(); self._build_history_tab(); self._build_stats_tab()

    def panel_heading(self, parent: tk.Misc, title: str, subtitle: str) -> None:
        box = tk.Frame(parent, bg=self.c["surface"]); box.pack(fill="x", padx=16, pady=(16, 10))
        tk.Label(box, text=title, bg=self.c["surface"], fg=self.c["text"], font=("Microsoft YaHei UI", 11, "bold")).pack(anchor="w")
        tk.Label(box, text=subtitle, bg=self.c["surface"], fg=self.c["muted"], font=("Microsoft YaHei UI", 8)).pack(anchor="w", pady=(3, 0))

    def _build_ai_tab(self) -> None:
        self.panel_heading(self.ai_tab, "✦ AI 写作助手", "选定范围，交给编辑处理")
        body = tk.Frame(self.ai_tab, bg=self.c["surface"]); body.pack(fill="both", expand=True, padx=16)
        self.form_label(body, "处理范围").pack(anchor="w", pady=(4, 3))
        self.ai_scope = tk.StringVar(value="当前章节")
        ttk.Combobox(body, textvariable=self.ai_scope, state="readonly", values=["选中文字", "当前章节", "章节＋资料"]).pack(fill="x", pady=(0, 10))
        self.form_label(body, "编辑任务").pack(anchor="w", pady=(4, 3))
        self.ai_action = tk.StringVar(value="综合点评")
        ttk.Combobox(body, textvariable=self.ai_action, state="readonly", values=["综合点评", "润色文字", "扩写细节", "精简压缩", "调整语气", "逻辑检查", "指定任务"]).pack(fill="x", pady=(0, 10))
        self.form_label(body, "补充要求（可选）").pack(anchor="w", pady=(4, 3))
        self.ai_instruction = tk.Text(body, height=6, wrap="word", bg=self.c["paper"], fg=self.c["text"], insertbackground=self.c["text"], relief="solid", bd=1, font=("Microsoft YaHei UI", 9))
        self.ai_instruction.pack(fill="x", pady=(0, 12))
        self.ai_run_button = self.button(body, "开始处理", self.run_ai, primary=True)
        self.ai_run_button.pack(fill="x")
        tk.Label(body, text="只有当前选择的范围会发送到你配置的 API。\n选择“章节＋资料”时，会附带大纲和设定。", bg=self.c["surface"], fg=self.c["faint"], justify="left", wraplength=280, font=("Microsoft YaHei UI", 8)).pack(anchor="w", pady=12)

    def ai_settings(self) -> Dict[str, Any]:
        raw = self.store.get_setting("ai.settings", "")
        settings = dict(DEFAULT_AI)
        if raw:
            try: settings.update(json.loads(raw))
            except json.JSONDecodeError: pass
        settings["api_key"] = unprotect_secret(str(settings.get("api_key_encrypted", "")))
        return settings

    def ai_context(self) -> str:
        parts: List[str] = []
        for note in self.notes:
            if note.get("content", "").strip():
                parts.append(f"【{note['title']}】\n{note['content']}")
        for doc in self.documents:
            if doc["type"] == "chapter" and self.current_doc and doc["id"] != self.current_doc["id"] and doc.get("summary", "").strip():
                parts.append(f"【章节摘要：{doc['title']}】\n{doc['summary']}")
        return "\n\n".join(parts)[:14000]

    def run_ai(self) -> None:
        if not self.current_doc:
            self.toast("请先选择一个正文章节", True); return
        scope, action = self.ai_scope.get(), self.ai_action.get()
        selection: Optional[Tuple[str, str]] = None
        if scope == "选中文字":
            try:
                selection = (self.editor.index("sel.first"), self.editor.index("sel.last"))
                source = self.editor.get(*selection)
            except tk.TclError:
                self.toast("请先在正文中选中一段文字", True); return
        else:
            source = self.editor.get("1.0", "end-1c")
        if not source.strip():
            self.toast("当前范围没有文字", True); return
        instruction = self.ai_instruction.get("1.0", "end-1c").strip()
        if action in ("调整语气", "指定任务") and not instruction:
            self.toast("请写下具体要求", True); return
        settings = self.ai_settings()
        context = self.ai_context() if scope == "章节＋资料" else ""
        self.ai_run_button.configure(text="正在处理…", state="disabled")
        def worker() -> None:
            try:
                result = AIClient.call(settings, action, source, instruction, context, self.current_work["title"], self.current_doc["title"])
                self.root.after(0, lambda: self.show_ai_result(action, source, result, selection))
            except Exception as exc:
                self.root.after(0, lambda message=str(exc): self.toast(message, True))
            finally:
                self.root.after(0, lambda: self.ai_run_button.configure(text="开始处理", state="normal"))
        threading.Thread(target=worker, daemon=True).start()

    def show_ai_result(self, action: str, source: str, result: str, selection: Optional[Tuple[str, str]]) -> None:
        win = self.dialog("AI 结果 · " + action, 830, 650)
        body = tk.Frame(win, bg=self.c["surface"]); body.pack(fill="both", expand=True, padx=18, pady=14)
        analysis = action in ("综合点评", "逻辑检查") or (action == "指定任务" and re.search(r"点评|分析|检查|建议", self.ai_instruction.get("1.0", "end-1c")))
        text = tk.Text(body, wrap="word", bg=self.c["paper"], fg=self.c["text"], insertbackground=self.c["text"], relief="solid", bd=1, padx=15, pady=15, font=("Microsoft YaHei UI", 10), spacing2=4)
        scroll = ttk.Scrollbar(body, command=text.yview); text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y"); text.pack(fill="both", expand=True)
        text.tag_configure("added", background="#d8eedb", foreground="#245d38")
        text.tag_configure("removed", background="#f2d5d2", foreground="#9c403b", overstrike=True)
        if analysis:
            text.insert("end", result)
        else:
            left = re.findall(r"\s+|\S+", source); right = re.findall(r"\s+|\S+", result)
            matcher = difflib.SequenceMatcher(None, left, right)
            for opcode, a1, a2, b1, b2 in matcher.get_opcodes():
                if opcode == "equal": text.insert("end", "".join(left[a1:a2]))
                elif opcode == "delete": text.insert("end", "".join(left[a1:a2]), "removed")
                elif opcode == "insert": text.insert("end", "".join(right[b1:b2]), "added")
                else:
                    text.insert("end", "".join(left[a1:a2]), "removed"); text.insert("end", "".join(right[b1:b2]), "added")
        text.configure(state="disabled")
        buttons = tk.Frame(win, bg=self.c["surface"]); buttons.pack(fill="x", padx=18, pady=(0, 15))
        self.button(buttons, "复制结果", lambda: (self.root.clipboard_clear(), self.root.clipboard_append(result), self.toast("结果已复制"))).pack(side="right")
        if not analysis:
            def apply_result() -> None:
                self.store.create_snapshot(self.current_doc["id"], "应用 AI 修改前")
                if selection:
                    self.editor.delete(*selection); self.editor.insert(selection[0], result)
                else:
                    self.editor.delete("1.0", "end"); self.editor.insert("1.0", result)
                self.editor.edit_modified(True); self.save_current(); self.refresh_history(); win.destroy(); self.toast("AI 修改已应用，原稿已存入版本记录")
            self.button(buttons, "应用修改", apply_result, primary=True).pack(side="right", padx=8)
        self.button(buttons, "关闭", win.destroy).pack(side="left")

    def _build_outline_tab(self) -> None:
        self.panel_heading(self.outline_tab, "故事大纲", "这里的内容可作为 AI 上下文")
        self.outline_text = tk.Text(self.outline_tab, wrap="word", bg=self.c["paper"], fg=self.c["text"], insertbackground=self.c["text"], relief="solid", bd=1, padx=10, pady=10, font=("Microsoft YaHei UI", 9))
        self.outline_text.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.outline_text.bind("<KeyRelease>", self.schedule_outline_save)
        self.outline_job: Optional[str] = None
        self.load_outline()

    def load_outline(self) -> None:
        if not hasattr(self, "outline_text"):
            return
        outline = next((n for n in self.notes if n["type"] == "outline"), None)
        self.outline_text.delete("1.0", "end")
        if outline:
            self.outline_text.insert("1.0", outline.get("content", ""))

    def schedule_outline_save(self, _event=None) -> None:
        if self.outline_job: self.root.after_cancel(self.outline_job)
        self.outline_job = self.root.after(600, self.save_outline)

    def save_outline(self) -> None:
        outline = next((n for n in self.notes if n["type"] == "outline"), None)
        if outline and hasattr(self, "outline_text") and self.outline_text.winfo_exists():
            value = self.outline_text.get("1.0", "end-1c"); self.store.update_note(outline["id"], content=value); outline["content"] = value

    def _build_history_tab(self) -> None:
        self.panel_heading(self.history_tab, "版本记录", "AI 修改和重要编辑都有退路")
        self.button(self.history_tab, "创建当前快照", self.create_snapshot).pack(fill="x", padx=15, pady=(0, 9))
        self.version_list = tk.Listbox(self.history_tab, bg=self.c["surface"], fg=self.c["text"], selectbackground=self.c["select"], selectforeground=self.c["accent"], relief="flat", bd=0, highlightthickness=0, font=("Microsoft YaHei UI", 8), activestyle="none")
        self.version_list.pack(fill="both", expand=True, padx=10, pady=(0, 10)); self.version_list.bind("<Double-1>", self.restore_selected_version)

    def refresh_history(self) -> None:
        if not hasattr(self, "version_list"):
            return
        self.version_list.delete(0, "end"); self.version_ids = []
        if not self.current_doc:
            return
        versions = self.store.list_versions(self.current_doc["id"]); self.version_ids = [v["id"] for v in versions]
        for version in versions:
            date = version["created_at"].replace("T", " ")
            self.version_list.insert("end", f"  {version['reason']}\n  {date} · {version['word_count']} 字")

    def create_snapshot(self) -> None:
        if not self.current_doc:
            self.toast("请先选择章节", True); return
        self.save_current(); self.store.create_snapshot(self.current_doc["id"]); self.refresh_history(); self.toast("已创建版本快照")

    def restore_selected_version(self, _event=None) -> None:
        selected = self.version_list.curselection()
        if not selected or not self.current_doc:
            return
        if messagebox.askyesno("恢复版本", "恢复所选版本？当前正文会先自动保留。"):
            self.store.restore_version(self.version_ids[selected[0]])
            self.reload_documents(); doc = next(d for d in self.documents if d["id"] == self.current_doc["id"]); self.current_doc = doc; self.load_editor_document(doc); self.refresh_history(); self.toast("版本已恢复")

    def _build_stats_tab(self) -> None:
        self.panel_heading(self.stats_tab, "写作统计", "每一点进展都算数")
        self.stats_labels: Dict[str, tk.Label] = {}
        for key, title in [("today", "今天新增"), ("total", "全书字数"), ("chapters", "章节总数"), ("final", "已定稿")]:
            card = tk.Frame(self.stats_tab, bg=self.c["paper"], highlightbackground=self.c["line"], highlightthickness=1)
            card.pack(fill="x", padx=15, pady=5)
            tk.Label(card, text=title, bg=self.c["paper"], fg=self.c["muted"], font=("Microsoft YaHei UI", 8)).pack(side="left", padx=12, pady=12)
            value = tk.Label(card, text="0", bg=self.c["paper"], fg=self.c["accent"], font=("Microsoft YaHei UI", 16, "bold")); value.pack(side="right", padx=12)
            self.stats_labels[key] = value
        self.refresh_stats()

    def refresh_stats(self) -> None:
        if not self.current_work or not hasattr(self, "stats_labels"):
            return
        stats = self.store.stats(self.current_work["id"])
        for key, label in self.stats_labels.items(): label.configure(text=f"{stats[key]:,}")

    # ---------- Dialogs, export, settings ----------
    def search_dialog(self) -> None:
        win = self.dialog("搜索整部作品", 700, 560)
        body = tk.Frame(win, bg=self.c["surface"]); body.pack(fill="both", expand=True, padx=18, pady=16)
        var = tk.StringVar(); entry = ttk.Entry(body, textvariable=var); entry.pack(fill="x"); entry.focus_set()
        results = tk.Listbox(body, bg=self.c["paper"], fg=self.c["text"], selectbackground=self.c["select"], selectforeground=self.c["accent"], relief="solid", bd=1, font=("Microsoft YaHei UI", 9), activestyle="none")
        results.pack(fill="both", expand=True, pady=(10, 0)); current: List[Dict[str, Any]] = []
        def update(*_args) -> None:
            current.clear(); current.extend(self.store.search(self.current_work["id"], var.get())); results.delete(0, "end")
            for item in current: results.insert("end", f"  {item['title']}  ·  {item['excerpt']}")
        def choose(_event=None) -> None:
            selected = results.curselection()
            if not selected: return
            item = current[selected[0]]; win.destroy()
            if item["kind"] == "document": self.switch_nav("documents"); self.select_document(item["id"])
            else: self.switch_nav(item["type"]); self.select_note(item["id"])
        var.trace_add("write", update); results.bind("<Double-1>", choose); entry.bind("<Return>", choose)

    def export_dialog(self) -> None:
        self.save_current()
        win = self.dialog("导出作品", 460, 430)
        body = tk.Frame(win, bg=self.c["surface"]); body.pack(fill="both", expand=True, padx=22, pady=18)
        options = [("Word 文档 (.docx)", "docx"), ("PDF 文档 (.pdf)", "pdf"), ("Markdown (.md)", "md"), ("纯文本 (.txt)", "txt"), ("羽墨完整备份 (.json)", "backup")]
        for title, fmt in options:
            self.button(body, title, lambda f=fmt: (win.destroy(), self.export_work(f))).pack(fill="x", pady=5)

    def export_work(self, fmt: str) -> None:
        work = next(w for w in self.store.list_works(True) if w["id"] == self.current_work["id"])
        docs = self.store.get_documents(work["id"])
        extension = {"docx": ".docx", "pdf": ".pdf", "md": ".md", "txt": ".txt", "backup": ".yumo.json"}[fmt]
        path = filedialog.asksaveasfilename(title="导出作品", initialfile=re.sub(r'[<>:"/\\|?*]', "_", work["title"]) + extension, defaultextension=extension)
        if not path: return
        try:
            if fmt == "docx": export_docx(path, work, docs)
            elif fmt == "pdf": export_pdf(path, work, docs)
            elif fmt in ("md", "txt"): export_text(path, work, docs, fmt == "md")
            else:
                with open(path, "w", encoding="utf-8") as handle: json.dump(self.store.export_payload(work["id"]), handle, ensure_ascii=False, indent=2)
            self.toast("导出成功：" + path)
        except Exception as exc:
            messagebox.showerror("导出失败", str(exc), parent=self.root)

    def import_backup(self) -> None:
        path = filedialog.askopenfilename(title="导入羽墨备份", filetypes=[("羽墨备份", "*.json"), ("所有文件", "*.*")])
        if not path: return
        try:
            with open(path, "r", encoding="utf-8") as handle: payload = json.load(handle)
            self.store.import_payload(payload); self.refresh_shelf(); self.toast("作品备份已导入")
        except Exception as exc: messagebox.showerror("导入失败", str(exc), parent=self.root)

    def open_settings(self) -> None:
        settings = self.ai_settings(); win = self.dialog("AI 与写作设置", 650, 650)
        body = tk.Frame(win, bg=self.c["surface"]); body.pack(fill="both", expand=True, padx=25, pady=18)
        tk.Label(body, text="API Key 使用 Windows 数据保护机制加密，只保存在本机。", bg=self.c["accent_soft"], fg=self.c["accent"], padx=12, pady=10, anchor="w", font=("Microsoft YaHei UI", 8)).pack(fill="x", pady=(0, 14))
        fields: Dict[str, tk.StringVar] = {}
        for key, label in [("name", "配置名称"), ("base_url", "API 地址"), ("model", "模型名称"), ("api_key", "API Key"), ("temperature", "创造性（0–1.2）"), ("max_tokens", "最长输出 Token")]:
            self.form_label(body, label).pack(anchor="w")
            fields[key] = tk.StringVar(value=str(settings.get(key, "")))
            entry = ttk.Entry(body, textvariable=fields[key], show="●" if key == "api_key" else "")
            entry.pack(fill="x", pady=(4, 10))
        self.form_label(body, "固定写作规则与风格").pack(anchor="w")
        style_text = tk.Text(body, height=5, wrap="word", bg=self.c["paper"], fg=self.c["text"], insertbackground=self.c["text"], relief="solid", bd=1, font=("Microsoft YaHei UI", 9))
        style_text.pack(fill="x", pady=(4, 12)); style_text.insert("1.0", settings.get("style_guide", ""))
        buttons = tk.Frame(body, bg=self.c["surface"]); buttons.pack(fill="x")
        def collect() -> Dict[str, Any]:
            try: temperature = max(0.0, min(1.2, float(fields["temperature"].get()))); tokens = max(256, int(fields["max_tokens"].get()))
            except ValueError: raise ValueError("创造性和最长输出必须是数字")
            return {"name": fields["name"].get(), "base_url": fields["base_url"].get(), "model": fields["model"].get(), "api_key": fields["api_key"].get(), "temperature": temperature, "max_tokens": tokens, "style_guide": style_text.get("1.0", "end-1c")}
        def save() -> None:
            try:
                value = collect(); persisted = dict(value); persisted.pop("api_key"); persisted["api_key_encrypted"] = protect_secret(value["api_key"]); self.store.set_setting("ai.settings", json.dumps(persisted, ensure_ascii=False)); win.destroy(); self.toast("AI 配置已安全保存")
            except Exception as exc: messagebox.showerror("保存失败", str(exc), parent=win)
        def test() -> None:
            try: value = collect()
            except Exception as exc: messagebox.showerror("配置错误", str(exc), parent=win); return
            test_button.configure(text="正在测试…", state="disabled")
            def worker() -> None:
                try:
                    AIClient.call(value, "指定任务", "请只回复：连接成功", "这是连接测试。", "", "连接测试", "", 35)
                    self.root.after(0, lambda: messagebox.showinfo("连接测试", "连接成功，模型可以正常响应。", parent=win))
                except Exception as exc: self.root.after(0, lambda message=str(exc): messagebox.showerror("连接失败", message, parent=win))
                finally: self.root.after(0, lambda: test_button.configure(text="测试连接", state="normal"))
            threading.Thread(target=worker, daemon=True).start()
        test_button = self.button(buttons, "测试连接", test); test_button.pack(side="left")
        self.button(buttons, "保存设置", save, primary=True).pack(side="right")
        self.button(buttons, "取消", win.destroy).pack(side="right", padx=8)

    def rename_work(self) -> None:
        title = simpledialog.askstring("作品名称", "新名称：", initialvalue=self.current_work["title"], parent=self.root)
        if title:
            self.store.update_work(self.current_work["id"], title=title); self.current_work["title"] = title; self.open_work(self.current_work)

    def toggle_focus(self) -> None:
        self.focus_mode = not self.focus_mode
        if self.focus_mode:
            self.left_panel.grid_remove(); self.right_panel.grid_remove()
        else:
            self.left_panel.grid(); self.right_panel.grid()

    def toggle_theme(self) -> None:
        self.save_current()
        self.theme_name = "dark" if self.theme_name == "light" else "light"; self.store.set_setting("theme", self.theme_name); self.c = DARK if self.theme_name == "dark" else LIGHT
        self._configure_styles()
        if self.current_work: self.open_work(self.current_work)
        else: self.show_shelf()

    def dialog(self, title: str, width: int, height: int) -> tk.Toplevel:
        win = tk.Toplevel(self.root); win.title(title); win.configure(bg=self.c["surface"]); win.geometry(f"{width}x{height}"); win.transient(self.root); win.grab_set(); win.minsize(min(width, 420), min(height, 320))
        if self.icon:
            try: win.iconphoto(True, self.icon)
            except tk.TclError: pass
        self.root.update_idletasks(); x = self.root.winfo_rootx() + (self.root.winfo_width() - width) // 2; y = self.root.winfo_rooty() + (self.root.winfo_height() - height) // 2; win.geometry(f"+{max(0,x)}+{max(0,y)}")
        return win

    def form_label(self, parent: tk.Misc, text: str) -> tk.Label:
        return tk.Label(parent, text=text, bg=self.c["surface"], fg=self.c["muted"], font=("Microsoft YaHei UI", 8, "bold"))

    def on_close(self) -> None:
        self.save_current()
        if self.current_work and hasattr(self, "outline_text") and self.outline_text.winfo_exists():
            self.save_outline()
        for timer in self.root.tk.call("after", "info"):
            self.root.after_cancel(timer)
        self.store.conn.close()
        self.root.destroy()


from enhancements import install_enhancements

install_enhancements(YumoApp)
from experience import install_experience
install_experience(YumoApp)
from writing_modes import install_modes
install_modes(YumoApp)

def enable_dpi_awareness() -> None:
    """Tell Windows to render the app at the monitor's native DPI."""
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass


def main() -> None:
    enable_dpi_awareness()
    root = tk.Tk()
    try:
        root.tk.call("tk", "scaling", root.winfo_fpixels("1i") / 72.0)
    except tk.TclError:
        pass
    YumoApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()

