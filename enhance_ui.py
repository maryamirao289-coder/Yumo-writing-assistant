from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import threading
import time
import tkinter as tk
import uuid
from datetime import datetime
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any, Dict, List, Optional, Set, Tuple

from services import AIClient, DEFAULT_AI, decode_document, protect_secret, unprotect_secret
from storage import Store, word_count


def _json_setting(store: Store, key: str, default):
    try:
        value = json.loads(store.get_setting(key, ""))
        return value
    except (json.JSONDecodeError, TypeError):
        return default


def _id_set(store: Store, key: str) -> Set[str]:
    value = _json_setting(store, key, [])
    return set(value) if isinstance(value, list) else set()


def _save_id_set(store: Store, key: str, value: Set[str]) -> None:
    store.set_setting(key, json.dumps(sorted(value), ensure_ascii=False))


def _recovery_dir() -> str:
    path = os.path.join(os.path.expanduser("~"), "Documents", "羽墨作品", "recovery")
    os.makedirs(path, exist_ok=True)
    return path


def install_ui_enhancements(App) -> None:
    # ---------- shelf: pinned/favorites/global inbox ----------
    old_refresh_shelf = App.refresh_shelf
    old_show_shelf = App.show_shelf
    old_book_card = App._book_card

    def enhanced_refresh_shelf(self) -> None:
        original_list = self.store.list_works
        pinned = _id_set(self.store, "works.pinned")
        favorites = _id_set(self.store, "works.favorites")

        def ordered(include_archived: bool = False):
            works = original_list(include_archived)
            if getattr(self, "favorite_only", False):
                works = [work for work in works if work["id"] in favorites]
            return sorted(works, key=lambda work: (work["id"] not in pinned, work.get("last_opened_at", "")), reverse=False)

        self.store.list_works = ordered
        try:
            old_refresh_shelf(self)
        finally:
            self.store.list_works = original_list

    def enhanced_show_shelf(self) -> None:
        if not hasattr(self, "favorite_only"):
            self.favorite_only = False
        old_show_shelf(self)
        outer = self.root.winfo_children()[0]
        header = outer.winfo_children()[0]
        children = header.winfo_children()
        controls = children[-1]
        extra = tk.Frame(header, bg=self.c["surface"])
        extra.pack(side="right", before=controls)
        self.button(extra, "✦ 灵感箱", self.open_global_inbox).pack(side="left", padx=3)
        favorite_text = "显示全部" if self.favorite_only else "★ 只看收藏"
        self.button(extra, favorite_text, self.toggle_favorite_filter).pack(side="left", padx=3)

    def enhanced_book_card(self, work: Dict[str, Any], row: int, column: int) -> None:
        old_book_card(self, work, row, column)
        cards = self.cards_frame.grid_slaves(row=row, column=column)
        if not cards:
            return
        card = cards[0]
        meta = card.winfo_children()[-1]
        actions = meta.winfo_children()[-1]
        pinned = work["id"] in _id_set(self.store, "works.pinned")
        favorite = work["id"] in _id_set(self.store, "works.favorites")
        tk.Button(actions, text="📌" if pinned else "置顶", command=lambda w=work: self.toggle_work_flag(w["id"], "works.pinned"), bg=self.c["surface"], fg=self.c["accent"], activebackground=self.c["surface2"], relief="flat", font=("Microsoft YaHei UI", 7), cursor="hand2").pack(side="right", padx=2)
        tk.Button(actions, text="★" if favorite else "☆", command=lambda w=work: self.toggle_work_flag(w["id"], "works.favorites"), bg=self.c["surface"], fg="#b58336" if favorite else self.c["muted"], activebackground=self.c["surface2"], relief="flat", font=("Microsoft YaHei UI", 10), cursor="hand2").pack(side="right", padx=2)

    def toggle_work_flag(self, work_id: str, key: str) -> None:
        values = _id_set(self.store, key)
        values.remove(work_id) if work_id in values else values.add(work_id)
        _save_id_set(self.store, key, values)
        try:
            if hasattr(self, "cards_frame") and self.cards_frame.winfo_exists():
                self.refresh_shelf()
        except tk.TclError:
            pass

    def toggle_favorite_filter(self) -> None:
        self.favorite_only = not self.favorite_only
        self.show_shelf()

    def open_global_inbox(self) -> None:
        win = self.dialog("全局灵感箱", 920, 620)
        body = tk.Frame(win, bg=self.c["surface"])
        body.pack(fill="both", expand=True, padx=14, pady=14)
        left = tk.Frame(body, bg=self.c["surface2"], width=250)
        left.pack(side="left", fill="y"); left.pack_propagate(False)
        right = tk.Frame(body, bg=self.c["surface"])
        right.pack(side="left", fill="both", expand=True, padx=(12, 0))
        listing = tk.Listbox(left, bg=self.c["surface"], fg=self.c["text"], selectbackground=self.c["select"], selectforeground=self.c["accent"], relief="flat", bd=0, font=("Microsoft YaHei UI", 9), activestyle="none")
        listing.pack(fill="both", expand=True, padx=6, pady=6)
        title_var, tags_var = tk.StringVar(), tk.StringVar()
        favorite_var = tk.IntVar(value=0)
        ttk.Entry(right, textvariable=title_var, font=("Microsoft YaHei UI", 13)).pack(fill="x", pady=(0, 8))
        row = tk.Frame(right, bg=self.c["surface"]); row.pack(fill="x", pady=(0, 8))
        ttk.Entry(row, textvariable=tags_var).pack(side="left", fill="x", expand=True)
        tk.Checkbutton(row, text="收藏", variable=favorite_var, bg=self.c["surface"], fg=self.c["text"], selectcolor=self.c["paper"], activebackground=self.c["surface"], font=("Microsoft YaHei UI", 8)).pack(side="left", padx=8)
        content = tk.Text(right, wrap="word", bg=self.c["paper"], fg=self.c["text"], insertbackground=self.c["text"], relief="solid", bd=1, padx=12, pady=12, font=("Microsoft YaHei UI", 10))
        content.pack(fill="both", expand=True)
        buttons = tk.Frame(right, bg=self.c["surface"]); buttons.pack(fill="x", pady=(10, 0))
        state: Dict[str, Any] = {"items": [], "current": None}

        def save(silent: bool = False) -> None:
            if not state["current"]:
                return
            self.store.update_global_inspiration(state["current"], title=title_var.get().strip() or "未命名灵感", tags=tags_var.get().strip(), content=content.get("1.0", "end-1c"), favorite=favorite_var.get())
            if not silent:
                self.toast("灵感已保存")

        def reload_items(select_id: Optional[str] = None) -> None:
            state["items"] = self.store.list_global_inspirations()
            listing.delete(0, "end")
            for item in state["items"]:
                listing.insert("end", ("★ " if item["favorite"] else "  ") + item["title"] + ("  #" + item["tags"] if item["tags"] else ""))
            if select_id:
                for index, item in enumerate(state["items"]):
                    if item["id"] == select_id:
                        listing.selection_set(index); listing.event_generate("<<ListboxSelect>>"); break

        def choose(_event=None) -> None:
            selected = listing.curselection()
            if not selected:
                return
            if state["current"]:
                save(True)
            item = state["items"][selected[0]]; state["current"] = item["id"]
            title_var.set(item["title"]); tags_var.set(item["tags"]); favorite_var.set(item["favorite"])
            content.delete("1.0", "end"); content.insert("1.0", item["content"])

        def create() -> None:
            item = self.store.create_global_inspiration("新灵感")
            reload_items(item["id"]); content.focus_set()

        def remove() -> None:
            if state["current"] and messagebox.askyesno("删除灵感", "删除当前灵感？", parent=win):
                self.store.delete_global_inspiration(state["current"]); state["current"] = None
                title_var.set(""); tags_var.set(""); content.delete("1.0", "end"); reload_items()

        def copy_to_work() -> None:
            if not state["current"]:
                return
            save(True)
            works = [work for work in self.store.list_works() if work["status"] == "active"]
            if not works:
                self.toast("还没有可接收灵感的作品", True); return
            chooser = self.dialog("复制到作品", 380, 360)
            box = tk.Listbox(chooser, bg=self.c["paper"], fg=self.c["text"], selectbackground=self.c["select"], relief="flat", font=("Microsoft YaHei UI", 9))
            box.pack(fill="both", expand=True, padx=14, pady=14)
            for work in works: box.insert("end", work["title"])
            def commit() -> None:
                selected = box.curselection()
                if not selected: return
                item = next(i for i in self.store.list_global_inspirations() if i["id"] == state["current"])
                note = self.store.create_note(works[selected[0]]["id"], "inspiration", item["title"])
                self.store.update_note(note["id"], content=item["content"], tags=item["tags"])
                chooser.destroy(); self.toast("已复制到作品灵感")
            self.button(chooser, "复制", commit, primary=True).pack(pady=(0, 12))

        listing.bind("<<ListboxSelect>>", choose)
        self.button(buttons, "＋ 新建", create, primary=True).pack(side="left")
        self.button(buttons, "保存", save).pack(side="left", padx=5)
        self.button(buttons, "复制到作品", copy_to_work).pack(side="left", padx=5)
        self.button(buttons, "删除", remove).pack(side="right")
        reload_items()

    # ---------- workspace/editor tools ----------
    old_build_workspace = App._build_workspace
    old_build_editor = App._build_editor
    old_load_document = App.load_editor_document
    old_load_note = App.load_editor_note
    old_save_current = App.save_current
    old_editor_modified = App.editor_modified

    def enhanced_build_workspace(self) -> None:
        old_build_workspace(self)
        top = self.root.winfo_children()[0]
        self.button(top, "作品规则", self.open_work_rules).pack(side="right", padx=2, pady=7)
        self.button(top, "查找替换", self.open_find_replace).pack(side="right", padx=2, pady=7)
        self.button(top, "灵感箱", self.open_global_inbox).pack(side="right", padx=2, pady=7)

    def enhanced_build_editor(self) -> None:
        old_build_editor(self)
        heading = self.center_panel.grid_slaves(row=0, column=0)[0]
        self.tags_var = tk.StringVar()
        self.tags_entry = ttk.Entry(heading, textvariable=self.tags_var, width=18)
        self.tags_entry.bind("<FocusOut>", lambda _event: self.save_current())
        tools = self.center_panel.grid_slaves(row=1, column=0)[0]
        tk.Button(tools, text="更多工具 ▾", command=self.open_editor_tools, bg=self.c["surface2"], fg=self.c["text"], activebackground=self.c["accent_soft"], activeforeground=self.c["accent"], relief="flat", padx=9, font=("Microsoft YaHei UI", 8), cursor="hand2").pack(side="left", padx=1, pady=5)
        self.editor.tag_configure("annotation", background="#fff1a8", foreground=self.c["text"])
        self.editor.tag_configure("todo_done", overstrike=True, foreground=self.c["faint"])
        self.editor.tag_configure("search_hit", background="#f4c76a", foreground="#2f2b22")
        self.editor.bind("<Control-f>", lambda _event: (self.open_find_replace(), "break")[1], add="+")
        self.inline_images: List[tk.PhotoImage] = []
        self.recovery_job: Optional[str] = None

    def enhanced_load_document(self, doc: Dict[str, Any]) -> None:
        old_load_document(self, doc)
        if hasattr(self, "tags_entry"):
            self.tags_entry.pack_forget()
            if not self.status_combo.winfo_ismapped():
                self.status_combo.pack(side="right", padx=(0, 17))
        self.render_image_references()
        cursor = self.store.get_setting("cursor." + doc["id"], "1.0")
        try: self.editor.mark_set("insert", cursor); self.editor.see(cursor)
        except tk.TclError: pass
        self.restore_recovery_draft(doc)
        self.refresh_annotations()

    def enhanced_load_note(self, note: Dict[str, Any]) -> None:
        old_load_note(self, note)
        self.status_combo.pack_forget()
        self.tags_var.set(note.get("tags", ""))
        self.tags_entry.pack(side="right", padx=(0, 17), before=self.title_entry)

    def enhanced_save_current(self) -> None:
        active_doc = self.current_doc
        active_note = self.current_note
        if active_doc and hasattr(self, "editor") and self.editor.winfo_exists():
            try: self.store.set_setting("cursor." + active_doc["id"], self.editor.index("insert"))
            except tk.TclError: pass
        old_save_current(self)
        if active_note and hasattr(self, "tags_var"):
            self.store.update_note(active_note["id"], tags=self.tags_var.get().strip())
            active_note["tags"] = self.tags_var.get().strip()
        if active_doc and hasattr(self, "save_label") and "已保存" in str(self.save_label.cget("text")):
            path = os.path.join(_recovery_dir(), active_doc["id"] + ".json")
            if os.path.isfile(path):
                try: os.remove(path)
                except OSError: pass

    def enhanced_editor_modified(self, event=None) -> None:
        old_editor_modified(self, event)
        if self.current_doc and hasattr(self, "recovery_job"):
            if self.recovery_job:
                try: self.root.after_cancel(self.recovery_job)
                except tk.TclError: pass
            self.recovery_job = self.root.after(180, self.write_recovery_draft)

    def write_recovery_draft(self) -> None:
        self.recovery_job = None
        if not self.current_doc or not self.editor.winfo_exists():
            return
        payload = {"document_id": self.current_doc["id"], "saved_at": time.time(), "content": self.serialize_editor()}
        path = os.path.join(_recovery_dir(), self.current_doc["id"] + ".json")
        temp = path + ".tmp"
        try:
            with open(temp, "w", encoding="utf-8") as handle: json.dump(payload, handle, ensure_ascii=False)
            os.replace(temp, path)
        except OSError:
            pass

    def restore_recovery_draft(self, doc: Dict[str, Any]) -> None:
        path = os.path.join(_recovery_dir(), doc["id"] + ".json")
        if not os.path.isfile(path):
            return
        try:
            with open(path, "r", encoding="utf-8") as handle: payload = json.load(handle)
            draft = decode_document(payload.get("content", ""))
            current = self.editor.get("1.0", "end-1c")
            if draft.get("text", "") != current and messagebox.askyesno("恢复未保存草稿", f"检测到《{doc['title']}》异常关闭前的草稿，是否恢复？", parent=self.root):
                self.editor.delete("1.0", "end"); self.editor.insert("1.0", draft.get("text", ""))
                for tag, ranges in draft.get("tags", {}).items():
                    for start, end in ranges:
                        try: self.editor.tag_add(tag, start, end)
                        except tk.TclError: pass
                self.editor.edit_modified(True); self.toast("已恢复异常关闭前的草稿")
            os.remove(path)
        except (OSError, json.JSONDecodeError):
            pass

    def open_editor_tools(self) -> None:
        menu = tk.Menu(self.root, tearoff=False, bg=self.c["surface"], fg=self.c["text"], activebackground=self.c["accent_soft"], activeforeground=self.c["accent"])
        menu.add_command(label="• 项目符号列表", command=lambda: self.apply_list(False))
        menu.add_command(label="1. 编号列表", command=lambda: self.apply_list(True))
        menu.add_command(label="插入分隔线", command=self.insert_divider)
        menu.add_command(label="插入图片", command=self.insert_image_reference)
        menu.add_separator()
        menu.add_command(label="添加批注", command=lambda: self.add_annotation("comment"))
        menu.add_command(label="添加待办", command=lambda: self.add_annotation("todo"))
        menu.add_command(label="查找与替换  Ctrl+F", command=self.open_find_replace)
        try:
            menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())
        finally:
            menu.grab_release()

    def apply_list(self, numbered: bool) -> None:
        try:
            start = self.editor.index("sel.first linestart"); end = self.editor.index("sel.last lineend")
        except tk.TclError:
            start = self.editor.index("insert linestart"); end = self.editor.index("insert lineend")
        lines = self.editor.get(start, end).split("\n")
        output = []
        for index, line in enumerate(lines, 1):
            clean = re.sub(r"^\s*(?:[•·*-]|\d+[.、])\s*", "", line)
            output.append((f"{index}. " if numbered else "• ") + clean)
        self.editor.delete(start, end); self.editor.insert(start, "\n".join(output)); self.editor.edit_modified(True)

    def insert_divider(self) -> None:
        self.editor.insert("insert", "\n────────────\n"); self.editor.edit_modified(True)

    def insert_image_reference(self) -> None:
        if not self.current_work:
            return
        source = filedialog.askopenfilename(title="插入图片", filetypes=[("PNG/GIF 图片", "*.png *.gif"), ("PNG", "*.png"), ("GIF", "*.gif")])
        if not source:
            return
        folder = os.path.join(os.path.expanduser("~"), "Documents", "羽墨作品", "attachments", self.current_work["id"])
        os.makedirs(folder, exist_ok=True)
        extension = os.path.splitext(source)[1].lower()
        target = os.path.join(folder, str(uuid.uuid4()) + extension)
        shutil.copy2(source, target)
        self.editor.insert("insert", f"\n【图片：{target}】\n")
        self.editor.edit_modified(True); self.render_image_references()

    def render_image_references(self) -> None:
        # Remove previews created by the previous render while preserving markers.
        for item in reversed(self.editor.dump("1.0", "end", image=True)):
            if item[0] == "image":
                try:
                    self.editor.delete(item[2])
                except tk.TclError:
                    pass
        self.inline_images = []
        text = self.editor.get("1.0", "end-1c")
        matches = list(re.finditer(r"【图片：(.+?)】", text))
        for match in reversed(matches):
            path = match.group(1)
            if not os.path.isfile(path):
                continue
            try:
                image = tk.PhotoImage(file=path)
                factor = max(1, (image.width() + 519) // 520)
                if factor > 1: image = image.subsample(factor, factor)
                self.editor.image_create(f"1.0+{match.end()}c", image=image, padx=8, pady=8)
                self.inline_images.append(image)
            except tk.TclError:
                continue

    def open_find_replace(self) -> None:
        if not hasattr(self, "editor") or not self.editor.winfo_exists():
            return
        win = self.dialog("查找与替换", 520, 320)
        body = tk.Frame(win, bg=self.c["surface"]); body.pack(fill="both", expand=True, padx=22, pady=18)
        find_var, replace_var = tk.StringVar(), tk.StringVar()
        self.form_label(body, "查找").pack(anchor="w"); find_entry = ttk.Entry(body, textvariable=find_var); find_entry.pack(fill="x", pady=(4, 10)); find_entry.focus_set()
        self.form_label(body, "替换为").pack(anchor="w"); ttk.Entry(body, textvariable=replace_var).pack(fill="x", pady=(4, 10))
        case_var = tk.IntVar(value=0)
        tk.Checkbutton(body, text="区分大小写", variable=case_var, bg=self.c["surface"], fg=self.c["text"], selectcolor=self.c["paper"], activebackground=self.c["surface"], font=("Microsoft YaHei UI", 8)).pack(anchor="w")
        status = tk.Label(body, text="", bg=self.c["surface"], fg=self.c["muted"], font=("Microsoft YaHei UI", 8)); status.pack(anchor="w", pady=5)

        def find_next() -> None:
            needle = find_var.get()
            if not needle: return
            self.editor.tag_remove("search_hit", "1.0", "end")
            start = self.editor.index("insert +1c")
            index = self.editor.search(needle, start, stopindex="end", nocase=not bool(case_var.get()))
            if not index: index = self.editor.search(needle, "1.0", stopindex=start, nocase=not bool(case_var.get()))
            if index:
                end = f"{index}+{len(needle)}c"; self.editor.tag_add("search_hit", index, end); self.editor.tag_add("sel", index, end); self.editor.mark_set("insert", end); self.editor.see(index); status.configure(text="已定位下一处")
            else: status.configure(text="没有找到")

        def replace_one() -> None:
            try:
                selected = self.editor.get("sel.first", "sel.last")
                equal = selected == find_var.get() if case_var.get() else selected.lower() == find_var.get().lower()
                if equal:
                    start = self.editor.index("sel.first"); self.editor.delete("sel.first", "sel.last"); self.editor.insert(start, replace_var.get()); self.editor.edit_modified(True)
            except tk.TclError: pass
            find_next()

        def replace_current_all() -> None:
            needle = find_var.get()
            if not needle: return
            source = self.editor.get("1.0", "end-1c")
            flags = 0 if case_var.get() else re.IGNORECASE
            result, count = re.subn(re.escape(needle), lambda _m: replace_var.get(), source, flags=flags)
            if count:
                if self.current_doc: self.store.create_snapshot(self.current_doc["id"], "全文替换前")
                self.editor.delete("1.0", "end"); self.editor.insert("1.0", result); self.editor.edit_modified(True); self.save_current()
            status.configure(text=f"已替换 {count} 处")

        def replace_work_all() -> None:
            needle = find_var.get()
            if not needle or not self.current_work: return
            flags = 0 if case_var.get() else re.IGNORECASE
            total, files = 0, 0
            for doc in self.store.get_documents(self.current_work["id"]):
                if doc["type"] != "chapter": continue
                data = decode_document(doc["content"]); result, count = re.subn(re.escape(needle), lambda _m: replace_var.get(), data["text"], flags=flags)
                if count:
                    self.store.create_snapshot(doc["id"], "全书替换前")
                    self.store.update_document(doc["id"], content=json.dumps({"text": result, "tags": {}}, ensure_ascii=False), plain_text=result)
                    total += count; files += 1
            self.reload_documents()
            if self.current_doc:
                current = next((doc for doc in self.documents if doc["id"] == self.current_doc["id"]), None)
                if current: self.current_doc = current; self.load_editor_document(current)
            status.configure(text=f"全书共替换 {total} 处，涉及 {files} 个章节")

        row = tk.Frame(body, bg=self.c["surface"]); row.pack(fill="x", pady=(8, 0))
        self.button(row, "查找下一个", find_next, primary=True).pack(side="left")
        self.button(row, "替换当前", replace_one).pack(side="left", padx=4)
        self.button(row, "替换本章全部", replace_current_all).pack(side="left", padx=4)
        self.button(row, "替换全书", replace_work_all).pack(side="right")
        find_entry.bind("<Return>", lambda _event: find_next())

    # ---------- annotations/todos ----------
    old_build_right_panel = App._build_right_panel

    def enhanced_build_right_panel(self) -> None:
        old_build_right_panel(self)
        self.annotation_tab = tk.Frame(self.right_tabs, bg=self.c["surface"])
        self.right_tabs.add(self.annotation_tab, text="批注")
        self.panel_heading(self.annotation_tab, "批注与待办", "与当前章节一起保存")
        controls = tk.Frame(self.annotation_tab, bg=self.c["surface"]); controls.pack(fill="x", padx=12, pady=(0, 8))
        self.button(controls, "＋ 批注", lambda: self.add_annotation("comment")).pack(side="left")
        self.button(controls, "＋ 待办", lambda: self.add_annotation("todo")).pack(side="left", padx=4)
        self.annotation_list = tk.Listbox(self.annotation_tab, bg=self.c["surface"], fg=self.c["text"], selectbackground=self.c["select"], selectforeground=self.c["accent"], relief="flat", bd=0, font=("Microsoft YaHei UI", 8), activestyle="none")
        self.annotation_list.pack(fill="both", expand=True, padx=9, pady=4)
        self.annotation_list.bind("<Double-1>", self.goto_annotation)
        bottom = tk.Frame(self.annotation_tab, bg=self.c["surface"]); bottom.pack(fill="x", padx=12, pady=10)
        self.button(bottom, "完成/恢复", self.toggle_annotation_done).pack(side="left")
        self.button(bottom, "删除", self.delete_annotation).pack(side="right")
        self.annotation_ids: List[str] = []

    def add_annotation(self, kind: str) -> None:
        if not self.current_doc:
            self.toast("请先选择章节", True); return
        try:
            start, end = self.editor.index("sel.first"), self.editor.index("sel.last")
            excerpt = self.editor.get(start, end)
        except tk.TclError:
            start = self.editor.index("insert linestart"); end = self.editor.index("insert lineend"); excerpt = self.editor.get(start, end)
        prompt = "待办内容：" if kind == "todo" else "批注内容："
        content = simpledialog.askstring("添加待办" if kind == "todo" else "添加批注", prompt, initialvalue=excerpt[:80], parent=self.root)
        if content:
            self.store.create_annotation(self.current_doc["id"], kind, start, end, excerpt[:240], content)
            self.refresh_annotations(); self.toast("已添加" + ("待办" if kind == "todo" else "批注"))

    def refresh_annotations(self) -> None:
        if not hasattr(self, "annotation_list"):
            return
        self.annotation_list.delete(0, "end"); self.annotation_ids = []
        if hasattr(self, "editor") and self.editor.winfo_exists(): self.editor.tag_remove("annotation", "1.0", "end")
        if not self.current_doc: return
        items = self.store.list_annotations(self.current_doc["id"]); self.annotation_ids = [item["id"] for item in items]
        full_text = self.editor.get("1.0", "end-1c")
        for item in items:
            mark = "✓" if item["done"] else ("☐" if item["kind"] == "todo" else "▣")
            self.annotation_list.insert("end", f" {mark} {item['content']}\n    {item['excerpt'][:45]}")
            if not item["done"] and item["excerpt"]:
                start = item["start_index"]
                try:
                    if self.editor.get(start, f"{start}+{len(item['excerpt'])}c") != item["excerpt"]:
                        offset = full_text.find(item["excerpt"]); start = f"1.0+{offset}c" if offset >= 0 else ""
                    if start: self.editor.tag_add("annotation", start, f"{start}+{len(item['excerpt'])}c")
                except tk.TclError: pass

    def selected_annotation(self) -> Optional[Dict[str, Any]]:
        selected = self.annotation_list.curselection() if hasattr(self, "annotation_list") else ()
        if not selected or not self.current_doc: return None
        item_id = self.annotation_ids[selected[0]]
        return next((item for item in self.store.list_annotations(self.current_doc["id"]) if item["id"] == item_id), None)

    def goto_annotation(self, _event=None) -> None:
        item = self.selected_annotation()
        if not item: return
        full = self.editor.get("1.0", "end-1c"); offset = full.find(item["excerpt"])
        start = f"1.0+{offset}c" if offset >= 0 else item["start_index"]
        try: self.editor.tag_remove("sel", "1.0", "end"); self.editor.tag_add("sel", start, f"{start}+{len(item['excerpt'])}c"); self.editor.mark_set("insert", start); self.editor.see(start)
        except tk.TclError: pass

    def toggle_annotation_done(self) -> None:
        item = self.selected_annotation()
        if item: self.store.update_annotation(item["id"], done=0 if item["done"] else 1); self.refresh_annotations()

    def delete_annotation(self) -> None:
        item = self.selected_annotation()
        if item and messagebox.askyesno("删除", "删除这条批注或待办？", parent=self.root): self.store.delete_annotation(item["id"]); self.refresh_annotations()

    # ---------- goals/trend ----------
    old_build_stats = App._build_stats_tab
    old_refresh_stats = App.refresh_stats

    def enhanced_build_stats(self) -> None:
        old_build_stats(self)
        goal_box = tk.Frame(self.stats_tab, bg=self.c["paper"], highlightbackground=self.c["line"], highlightthickness=1)
        goal_box.pack(fill="x", padx=15, pady=8)
        tk.Label(goal_box, text="每日目标", bg=self.c["paper"], fg=self.c["muted"], font=("Microsoft YaHei UI", 8)).pack(anchor="w", padx=10, pady=(9, 3))
        row = tk.Frame(goal_box, bg=self.c["paper"]); row.pack(fill="x", padx=10)
        self.daily_goal_var = tk.StringVar(value="1000")
        ttk.Entry(row, textvariable=self.daily_goal_var, width=9).pack(side="left")
        self.button(row, "保存", self.save_daily_goal).pack(side="left", padx=5)
        self.goal_progress_label = tk.Label(goal_box, text="", bg=self.c["paper"], fg=self.c["accent"], font=("Microsoft YaHei UI", 8)); self.goal_progress_label.pack(anchor="w", padx=10, pady=(5, 4))
        self.trend_label = tk.Label(goal_box, text="", bg=self.c["paper"], fg=self.c["muted"], justify="left", font=("Consolas", 8)); self.trend_label.pack(anchor="w", padx=10, pady=(0, 9))
        self.refresh_stats()

    def save_daily_goal(self) -> None:
        if not self.current_work: return
        try: goal = max(1, int(self.daily_goal_var.get()))
        except ValueError: self.toast("每日目标必须是整数", True); return
        self.store.set_setting("daily_goal." + self.current_work["id"], str(goal)); self.refresh_stats(); self.toast("每日目标已保存")

    def enhanced_refresh_stats(self) -> None:
        old_refresh_stats(self)
        if not self.current_work or not hasattr(self, "goal_progress_label"):
            return
        try:
            if not self.goal_progress_label.winfo_exists():
                return
        except tk.TclError:
            return
        goal = int(self.store.get_setting("daily_goal." + self.current_work["id"], "1000") or 1000)
        self.daily_goal_var.set(str(goal)); stats = self.store.stats(self.current_work["id"]); percent = min(100, round(stats["today"] / goal * 100))
        self.goal_progress_label.configure(text=f"今日 {stats['today']:,} / {goal:,} 字（{percent}%）")
        trend = self.store.writing_trend(self.current_work["id"], 7); peak = max([item["words"] for item in trend] + [1])
        lines = []
        for item in trend:
            bars = "▰" * round(item["words"] / peak * 10); lines.append(f"{item['date'][5:]}  {bars:<10} {item['words']:>5}")
        self.trend_label.configure(text="最近七天\n" + "\n".join(lines))

    # ---------- work rules, profiles, context, cancel ----------
    old_ai_settings = App.ai_settings
    old_open_settings = App.open_settings
    old_build_ai_tab = App._build_ai_tab
    old_run_ai = App.run_ai
    old_ai_context = App.ai_context

    def enhanced_ai_settings(self) -> Dict[str, Any]:
        profiles = _json_setting(self.store, "ai.profiles", [])
        active = self.store.get_setting("ai.active_profile", "")
        profile = next((item for item in profiles if item.get("id") == active), None) if isinstance(profiles, list) else None
        if profile:
            settings = dict(DEFAULT_AI); settings.update(profile); settings["api_key"] = unprotect_secret(profile.get("api_key_encrypted", ""))
        else:
            settings = old_ai_settings(self)
        if self.current_work:
            rule = self.store.get_setting("work.rules." + self.current_work["id"], "").strip()
            if rule: settings["style_guide"] = (settings.get("style_guide", "") + "\n\n当前作品专属规则：\n" + rule).strip()
        return settings

    def open_work_rules(self) -> None:
        if not self.current_work: return
        win = self.dialog("作品专属写作规则", 650, 540)
        body = tk.Frame(win, bg=self.c["surface"]); body.pack(fill="both", expand=True, padx=22, pady=18)
        tk.Label(body, text="这些规则只用于当前作品，会在 AI 请求中自动附带。", bg=self.c["accent_soft"], fg=self.c["accent"], padx=10, pady=9, anchor="w", font=("Microsoft YaHei UI", 8)).pack(fill="x", pady=(0, 10))
        text = tk.Text(body, wrap="word", bg=self.c["paper"], fg=self.c["text"], insertbackground=self.c["text"], relief="solid", bd=1, padx=12, pady=12, font=("Microsoft YaHei UI", 9))
        text.pack(fill="both", expand=True); text.insert("1.0", self.store.get_setting("work.rules." + self.current_work["id"], ""))
        hint = "可记录：叙事视角、时态、整体语气、人物说话习惯、必须保留的设定、不希望出现的措辞。"
        tk.Label(body, text=hint, bg=self.c["surface"], fg=self.c["muted"], wraplength=580, justify="left", font=("Microsoft YaHei UI", 8)).pack(anchor="w", pady=8)
        def insert_character_template() -> None:
            template = "\n【人物说话规则】\n- 人物：\n- 常用语气与句式：\n- 避免使用：\n- 情绪变化时的表达：\n- 与其他人物的称呼：\n"
            text.insert("end", template if text.get("1.0", "end-1c").strip() else template.lstrip())
            text.focus_set()
        actions = tk.Frame(body, bg=self.c["surface"]); actions.pack(fill="x")
        self.button(actions, "插入人物规则模板", insert_character_template).pack(side="left")
        def save() -> None: self.store.set_setting("work.rules." + self.current_work["id"], text.get("1.0", "end-1c")); win.destroy(); self.toast("作品规则已保存")
        self.button(actions, "保存规则", save, primary=True).pack(side="right")

    def open_profile_manager(self) -> None:
        win = self.dialog("AI API 配置管理", 850, 720)
        win.grab_release()
        body = tk.Frame(win, bg=self.c["surface"]); body.pack(fill="both", expand=True, padx=14, pady=14)
        left = tk.Frame(body, bg=self.c["surface2"], width=220); left.pack(side="left", fill="y"); left.pack_propagate(False)
        right = tk.Frame(body, bg=self.c["surface"]); right.pack(side="left", fill="both", expand=True, padx=(14, 0))
        listing = tk.Listbox(left, bg=self.c["surface"], fg=self.c["text"], selectbackground=self.c["select"], relief="flat", font=("Microsoft YaHei UI", 9)); listing.pack(fill="both", expand=True, padx=5, pady=5)
        profiles = _json_setting(self.store, "ai.profiles", [])
        if not isinstance(profiles, list): profiles = []
        if not profiles:
            legacy = _json_setting(self.store, "ai.settings", {})
            profiles = [{**DEFAULT_AI, **legacy, "id": str(uuid.uuid4()), "name": "默认配置"}]
            profiles[0].pop("api_key", None)
        fields = {key: tk.StringVar() for key in ("name", "base_url", "model", "api_key", "temperature", "max_tokens")}
        for key, label in [("name", "配置名称"), ("base_url", "API 地址"), ("model", "模型名称"), ("api_key", "API Key"), ("temperature", "创造性"), ("max_tokens", "最长输出 Token")]:
            self.form_label(right, label).pack(anchor="w")
            ttk.Entry(right, textvariable=fields[key], show="●" if key == "api_key" else "").pack(fill="x", pady=(3, 8))
        self.form_label(right, "全局写作规则").pack(anchor="w")
        style_text = tk.Text(right, height=5, wrap="word", bg=self.c["paper"], fg=self.c["text"], insertbackground=self.c["text"], relief="solid", bd=1, font=("Microsoft YaHei UI", 8)); style_text.pack(fill="x", pady=(3, 9))
        state = {"current": None}
        self.profile_fields = fields
        self.profile_window = win

        def reload_list(select_id: Optional[str] = None) -> None:
            listing.delete(0, "end"); active = self.store.get_setting("ai.active_profile", "")
            for item in profiles: listing.insert("end", ("● " if item.get("id") == active else "  ") + item.get("name", "未命名配置"))
            if select_id:
                for index, item in enumerate(profiles):
                    if item.get("id") == select_id: listing.selection_set(index); listing.event_generate("<<ListboxSelect>>"); break

        def choose(_event=None) -> None:
            selected = listing.curselection()
            if not selected: return
            item = profiles[selected[0]]; state["current"] = item["id"]
            for key in fields:
                if key == "api_key": fields[key].set(unprotect_secret(item.get("api_key_encrypted", "")))
                else: fields[key].set(str(item.get(key, DEFAULT_AI.get(key, ""))))
            style_text.delete("1.0", "end"); style_text.insert("1.0", item.get("style_guide", ""))

        def new_profile() -> None:
            item = {"id": str(uuid.uuid4()), **DEFAULT_AI, "api_key_encrypted": ""}; item.pop("api_key", None); profiles.append(item); reload_list(item["id"])

        def collect() -> Dict[str, Any]:
            return {"name": fields["name"].get().strip() or "未命名配置", "base_url": fields["base_url"].get().strip(), "model": fields["model"].get().strip(), "api_key_encrypted": protect_secret(fields["api_key"].get()), "temperature": float(fields["temperature"].get() or 0.5), "max_tokens": int(fields["max_tokens"].get() or 3000), "style_guide": style_text.get("1.0", "end-1c")}

        def save_profile() -> None:
            if not state["current"]:
                item = {"id": str(uuid.uuid4())}
                profiles.append(item)
                state["current"] = item["id"]
            try:
                values = collect()
                if not values["base_url"].startswith(("https://", "http://")) or not values["model"]:
                    raise ValueError("请填写有效 API 地址和模型名称")
                if values["max_tokens"] <= 0 or not 0 <= values["temperature"] <= 2:
                    raise ValueError("Token 必须大于 0，创造性范围为 0–2")
            except (ValueError, OSError) as exc:
                messagebox.showerror("配置未保存", str(exc), parent=win); return
            item = next(item for item in profiles if item["id"] == state["current"]); item.update(values)
            self.store.set_setting("ai.profiles", json.dumps(profiles, ensure_ascii=False)); self.store.set_setting("ai.active_profile", item["id"]); reload_list(item["id"]); save_status.configure(text="✓ 已加密保存并启用")

        def remove_profile() -> None:
            if not state["current"]: return
            profiles[:] = [item for item in profiles if item["id"] != state["current"]]; state["current"] = None
            self.store.set_setting("ai.profiles", json.dumps(profiles, ensure_ascii=False)); self.store.set_setting("ai.active_profile", profiles[0]["id"] if profiles else ""); reload_list()

        def test_profile() -> None:
            try: values = collect(); values["api_key"] = fields["api_key"].get()
            except ValueError: self.toast("配置数值不正确", True); return
            test_button.configure(text="测试中…", state="disabled")
            def worker() -> None:
                try:
                    AIClient.call(values, "指定任务", "请只回复：连接成功", "连接测试", "", "连接测试", "", 35)
                    self.root.after(0, lambda: messagebox.showinfo("连接测试", "连接成功。", parent=win))
                except Exception as error:
                    self.root.after(0, lambda message=str(error): messagebox.showerror("连接失败", message, parent=win))
                finally: self.root.after(0, lambda: test_button.configure(text="测试连接", state="normal"))
            threading.Thread(target=worker, daemon=True).start()

        listing.bind("<<ListboxSelect>>", choose)
        left_buttons = tk.Frame(left, bg=self.c["surface2"]); left_buttons.pack(fill="x", padx=5, pady=5)
        self.button(left_buttons, "＋ 新建", new_profile).pack(side="left"); self.button(left_buttons, "删除", remove_profile).pack(side="right")
        buttons = tk.Frame(right, bg=self.c["surface"]); buttons.pack(side="bottom", fill="x", before=right.winfo_children()[0], pady=8)
        save_status = tk.Label(right, text="", bg=self.c["surface"], fg=self.c["success"])
        save_status.pack(side="bottom", fill="x", before=right.winfo_children()[0])
        test_button = self.button(buttons, "测试连接", test_profile); test_button.pack(side="left")
        self.profile_save = save_profile
        self.button(buttons, "保存并启用", save_profile, primary=True).pack(side="right")
        reload_list()
        if profiles: listing.selection_set(0); choose()

    def enhanced_build_ai_tab(self) -> None:
        old_build_ai_tab(self)
        self.ai_context_selection: Optional[Set[str]] = None
        self.ai_cancel_requested = False
        body = self.ai_run_button.master
        row = tk.Frame(body, bg=self.c["surface"]); row.pack(fill="x", pady=(6, 0))
        self.button(row, "选择上下文", self.choose_ai_context).pack(side="left", fill="x", expand=True)
        self.ai_cancel_button = self.button(row, "取消生成", self.cancel_ai_generation)
        self.ai_cancel_button.pack(side="left", fill="x", expand=True, padx=(5, 0)); self.ai_cancel_button.configure(state="disabled")

    def choose_ai_context(self) -> None:
        win = self.dialog("选择 AI 上下文", 560, 580)
        body = tk.Frame(win, bg=self.c["surface"]); body.pack(fill="both", expand=True, padx=16, pady=14)
        tk.Label(body, text="只勾选本次需要发送给 AI 的资料。", bg=self.c["surface"], fg=self.c["muted"], font=("Microsoft YaHei UI", 8)).pack(anchor="w", pady=(0, 8))
        canvas = tk.Canvas(body, bg=self.c["surface"], highlightthickness=0); scroll = ttk.Scrollbar(body, command=canvas.yview); canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y"); canvas.pack(fill="both", expand=True)
        frame = tk.Frame(canvas, bg=self.c["surface"]); canvas.create_window((0, 0), window=frame, anchor="nw"); frame.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        options: List[Tuple[str, str]] = [("note:" + note["id"], f"{note['title']} · {note.get('tags','')}") for note in self.notes if note.get("content", "").strip()]
        options += [("doc:" + doc["id"], "章节摘要 · " + doc["title"]) for doc in self.documents if doc.get("summary", "").strip() and (not self.current_doc or doc["id"] != self.current_doc["id"])]
        selected = self.ai_context_selection if self.ai_context_selection is not None else {key for key, _ in options}
        variables: Dict[str, tk.IntVar] = {}
        for key, label in options:
            variables[key] = tk.IntVar(value=1 if key in selected else 0)
            tk.Checkbutton(frame, text=label, variable=variables[key], bg=self.c["surface"], fg=self.c["text"], selectcolor=self.c["paper"], activebackground=self.c["surface"], anchor="w", justify="left", font=("Microsoft YaHei UI", 8)).pack(fill="x", pady=3)
        def commit() -> None:
            self.ai_context_selection = {key for key, var in variables.items() if var.get()}; win.destroy(); self.toast(f"已选择 {len(self.ai_context_selection)} 条上下文")
        self.button(body, "确定", commit, primary=True).pack(pady=(10, 0))

    def enhanced_ai_context(self) -> str:
        if self.ai_context_selection is None: return old_ai_context(self)
        parts = []
        for note in self.notes:
            if "note:" + note["id"] in self.ai_context_selection: parts.append(f"【{note['title']}】\n{note['content']}")
        for doc in self.documents:
            if "doc:" + doc["id"] in self.ai_context_selection: parts.append(f"【章节摘要：{doc['title']}】\n{doc['summary']}")
        return "\n\n".join(parts)[:14000]

    def enhanced_run_ai(self) -> None:
        self.ai_cancel_requested = False
        if hasattr(self, "ai_cancel_button"): self.ai_cancel_button.configure(state="normal")
        old_run_ai(self)

    def cancel_ai_generation(self) -> None:
        self.ai_cancel_requested = True
        self.ai_run_button.configure(text="开始处理", state="normal")
        self.ai_cancel_button.configure(state="disabled")
        self.toast("已取消显示本次生成结果")

    def enhanced_show_ai_result(self, action: str, source: str, result: str, selection: Optional[Tuple[str, str]]) -> None:
        if getattr(self, "ai_cancel_requested", False): return
        if hasattr(self, "ai_cancel_button"): self.ai_cancel_button.configure(state="disabled")
        win = self.dialog("AI 结果 · " + action, 980, 680)
        body = tk.Frame(win, bg=self.c["surface"]); body.pack(fill="both", expand=True, padx=14, pady=12)
        analysis = action in ("综合点评", "逻辑检查") or (action == "指定任务" and re.search(r"点评|分析|检查|建议", self.ai_instruction.get("1.0", "end-1c")))
        if analysis:
            text = tk.Text(body, wrap="word", bg=self.c["paper"], fg=self.c["text"], relief="solid", bd=1, padx=15, pady=15, font=("Microsoft YaHei UI", 10), spacing2=4)
            text.pack(fill="both", expand=True); text.insert("1.0", result); text.configure(state="disabled")
            row = tk.Frame(body, bg=self.c["surface"]); row.pack(fill="x", pady=(9, 0))
            def save_analysis() -> None:
                if not self.current_work:
                    return
                chapter_name = self.current_doc["title"] if self.current_doc else "未关联章节"
                note = self.store.create_note(self.current_work["id"], "reference", f"AI {action} · {chapter_name}")
                self.store.update_note(note["id"], content=result, tags="AI点评", linked_document_id=self.current_doc["id"] if self.current_doc else None)
                self.notes = self.store.list_notes(self.current_work["id"])
                self.toast("AI 点评已保存到资料，并关联当前章节")
            self.button(row, "复制", lambda: (self.root.clipboard_clear(), self.root.clipboard_append(result), self.toast("结果已复制"))).pack(side="right")
            self.button(row, "保存到资料", save_analysis).pack(side="right", padx=6)
            self.button(row, "关闭", win.destroy).pack(side="left")
            return
        pane = tk.PanedWindow(body, orient="horizontal", bg=self.c["line"], sashwidth=5, relief="flat")
        pane.pack(fill="both", expand=True)
        preview_frame = tk.Frame(pane, bg=self.c["surface"]); changes_frame = tk.Frame(pane, bg=self.c["surface"], width=320)
        pane.add(preview_frame, stretch="always"); pane.add(changes_frame, minsize=280)
        preview = tk.Text(preview_frame, wrap="word", bg=self.c["paper"], fg=self.c["text"], relief="solid", bd=1, padx=13, pady=13, font=("Microsoft YaHei UI", 9))
        preview.pack(fill="both", expand=True); preview.tag_configure("added", background="#d8eedb", foreground="#245d38"); preview.tag_configure("removed", background="#f2d5d2", foreground="#9c403b", overstrike=True)
        left_tokens, right_tokens = re.findall(r"\s+|\S+", source), re.findall(r"\s+|\S+", result)
        opcodes = difflib.SequenceMatcher(None, left_tokens, right_tokens).get_opcodes(); variables: List[Optional[tk.IntVar]] = []
        for opcode, a1, a2, b1, b2 in opcodes:
            if opcode == "equal": preview.insert("end", "".join(left_tokens[a1:a2])); variables.append(None)
            else:
                if opcode in ("delete", "replace"): preview.insert("end", "".join(left_tokens[a1:a2]), "removed")
                if opcode in ("insert", "replace"): preview.insert("end", "".join(right_tokens[b1:b2]), "added")
                variables.append(tk.IntVar(value=1))
        preview.configure(state="disabled")
        tk.Label(changes_frame, text="逐项接受修改", bg=self.c["surface"], fg=self.c["text"], font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w", padx=10, pady=(4, 7))
        change_canvas = tk.Canvas(changes_frame, bg=self.c["surface"], highlightthickness=0); change_scroll = ttk.Scrollbar(changes_frame, command=change_canvas.yview); change_canvas.configure(yscrollcommand=change_scroll.set)
        change_scroll.pack(side="right", fill="y"); change_canvas.pack(fill="both", expand=True)
        checks = tk.Frame(change_canvas, bg=self.c["surface"]); change_canvas.create_window((0, 0), window=checks, anchor="nw"); checks.bind("<Configure>", lambda _e: change_canvas.configure(scrollregion=change_canvas.bbox("all")))
        for index, ((opcode, a1, a2, b1, b2), var) in enumerate(zip(opcodes, variables)):
            if var is None: continue
            old = "".join(left_tokens[a1:a2]).strip(); new = "".join(right_tokens[b1:b2]).strip(); label = {"replace": "替换", "insert": "新增", "delete": "删除"}[opcode] + f"：{old[:35]}" + (f" → {new[:35]}" if new else "")
            tk.Checkbutton(checks, text=label, variable=var, bg=self.c["surface"], fg=self.c["text"], selectcolor=self.c["paper"], activebackground=self.c["surface"], wraplength=260, justify="left", anchor="w", font=("Microsoft YaHei UI", 8)).pack(fill="x", padx=6, pady=4)

        def selected_result() -> str:
            parts = []
            for (opcode, a1, a2, b1, b2), var in zip(opcodes, variables):
                accepted = True if var is None else bool(var.get())
                if opcode == "equal": parts.extend(left_tokens[a1:a2])
                elif opcode == "delete": parts.extend([] if accepted else left_tokens[a1:a2])
                elif opcode == "insert": parts.extend(right_tokens[b1:b2] if accepted else [])
                elif opcode == "replace": parts.extend(right_tokens[b1:b2] if accepted else left_tokens[a1:a2])
            return "".join(parts)

        row = tk.Frame(body, bg=self.c["surface"]); row.pack(fill="x", pady=(9, 0))
        def apply_selected() -> None:
            value = selected_result(); self.store.create_snapshot(self.current_doc["id"], "应用 AI 修改前")
            if selection: self.editor.delete(*selection); self.editor.insert(selection[0], value)
            else: self.editor.delete("1.0", "end"); self.editor.insert("1.0", value)
            self.editor.edit_modified(True); self.save_current(); self.refresh_history(); win.destroy(); self.toast("所选 AI 修改已应用")
        def save_alternate() -> None:
            value = selected_result(); doc = self.store.create_document(self.current_work["id"], "chapter", self.current_doc["title"] + "（AI 备选）", self.current_doc.get("parent_id"))
            self.store.update_document(doc["id"], content=json.dumps({"text": value, "tags": {}}, ensure_ascii=False), plain_text=value)
            self.reload_documents(); self.toast("已保存为新的备选章节")
        self.button(row, "应用所选修改", apply_selected, primary=True).pack(side="right")
        self.button(row, "保存为备选章节", save_alternate).pack(side="right", padx=6)
        self.button(row, "复制所选结果", lambda: (self.root.clipboard_clear(), self.root.clipboard_append(selected_result()), self.toast("结果已复制"))).pack(side="right")
        self.button(row, "关闭", win.destroy).pack(side="left")

    # install wrappers and new methods
    App.refresh_shelf = enhanced_refresh_shelf
    App.show_shelf = enhanced_show_shelf
    App._book_card = enhanced_book_card
    App.toggle_work_flag = toggle_work_flag
    App.toggle_favorite_filter = toggle_favorite_filter
    App.open_global_inbox = open_global_inbox
    App._build_workspace = enhanced_build_workspace
    App._build_editor = enhanced_build_editor
    App.load_editor_document = enhanced_load_document
    App.load_editor_note = enhanced_load_note
    App.save_current = enhanced_save_current
    App.editor_modified = enhanced_editor_modified
    App.write_recovery_draft = write_recovery_draft
    App.restore_recovery_draft = restore_recovery_draft
    App.open_editor_tools = open_editor_tools
    App.apply_list = apply_list
    App.insert_divider = insert_divider
    App.insert_image_reference = insert_image_reference
    App.render_image_references = render_image_references
    App.open_find_replace = open_find_replace
    App._build_right_panel = enhanced_build_right_panel
    App.add_annotation = add_annotation
    App.refresh_annotations = refresh_annotations
    App.selected_annotation = selected_annotation
    App.goto_annotation = goto_annotation
    App.toggle_annotation_done = toggle_annotation_done
    App.delete_annotation = delete_annotation
    App._build_stats_tab = enhanced_build_stats
    App.refresh_stats = enhanced_refresh_stats
    App.save_daily_goal = save_daily_goal
    App.ai_settings = enhanced_ai_settings
    App.open_settings = open_profile_manager
    App.open_work_rules = open_work_rules
    App._build_ai_tab = enhanced_build_ai_tab
    App.choose_ai_context = choose_ai_context
    App.ai_context = enhanced_ai_context
    App.run_ai = enhanced_run_ai
    App.cancel_ai_generation = cancel_ai_generation
    App.show_ai_result = enhanced_show_ai_result

