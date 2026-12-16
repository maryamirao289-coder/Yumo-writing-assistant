from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
import time
import tkinter as tk


PROJECT = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, PROJECT)

import enhance_ui  # noqa: E402
import main  # noqa: E402


def close_dialogs(root: tk.Tk) -> None:
    for child in list(root.winfo_children()):
        if isinstance(child, tk.Toplevel):
            try:
                child.grab_release()
            except tk.TclError:
                pass
            child.destroy()
    root.update_idletasks()


def find_button(widget: tk.Misc, text: str):
    for child in widget.winfo_children():
        if child.winfo_class() in ("Button", "TButton") and child.cget("text") == text:
            return child
        found = find_button(child, text)
        if found:
            return found
    return None


def run() -> None:
    with tempfile.TemporaryDirectory(prefix="yumo-v110-", ignore_cleanup_errors=True) as temp:
        main.data_directory = lambda: temp
        recovery = os.path.join(temp, "recovery")
        os.makedirs(recovery, exist_ok=True)
        enhance_ui._recovery_dir = lambda: recovery

        root = tk.Tk()
        root.withdraw()
        app = main.YumoApp(root)
        root.update()

        work = app.store.create_work("回归测试作品", "测试", "长篇小说")
        start = time.perf_counter()
        app.open_work(work)
        root.update()
        first_open_ms = (time.perf_counter() - start) * 1000
        assert app.current_doc and app.current_doc["title"] == "第一章"
        assert hasattr(app, "annotation_list")
        assert hasattr(app, "daily_goal_var")
        assert hasattr(app, "ai_cancel_button")

        # Editor, save, cursor restore, list and divider tools.
        app.editor.insert("1.0", "第一段文字\n第二段文字")
        app.editor.mark_set("insert", "1.4")
        app.editor.tag_add("sel", "1.0", "2.end")
        app.apply_list(False)
        app.insert_divider()
        app.save_current()
        doc_id = app.current_doc["id"]
        assert app.store.get_setting("cursor." + doc_id, "")

        # Recovery draft is written and a normal save removes it.
        app.editor.insert("end", "异常恢复测试")
        app.write_recovery_draft()
        draft_path = os.path.join(recovery, doc_id + ".json")
        assert os.path.isfile(draft_path)
        app.save_current()
        assert not os.path.exists(draft_path)

        # Note tag editing.
        note = app.store.create_note(work["id"], "character", "人物甲")
        app.store.update_note(note["id"], content="人物资料", tags="主角,侦探")
        app.notes = app.store.list_notes(work["id"])
        note = next(item for item in app.notes if item["id"] == note["id"])
        app.current_doc = None
        app.current_note = note
        app.load_editor_note(note)
        app.tags_var.set("主角,调查员")
        app.save_current()
        saved_note = next(item for item in app.store.list_notes(work["id"]) if item["id"] == note["id"])
        assert saved_note["tags"] == "主角,调查员"

        # Global inspiration and annotation persistence.
        inspiration = app.store.create_global_inspiration("雨夜线索")
        app.store.update_global_inspiration(inspiration["id"], content="钟声在午夜停止", tags="悬疑", favorite=1)
        assert app.store.list_global_inspirations()[0]["favorite"] == 1

        app.documents = app.store.get_documents(work["id"])
        chapter = next(item for item in app.documents if item["id"] == doc_id)
        app.current_note = None
        app.current_doc = chapter
        app.load_editor_document(chapter)
        annotation = app.store.create_annotation(doc_id, "todo", "1.0", "1.2", "第一", "加强开场")
        app.refresh_annotations()
        assert annotation["id"] in app.annotation_ids

        # Work rules, daily goal/trend, context selection, pin/favorite.
        app.store.set_setting("work.rules." + work["id"], "保持第三人称限知视角")
        assert "第三人称" in app.ai_settings()["style_guide"]
        app.daily_goal_var.set("1200")
        app.save_daily_goal()
        assert app.store.get_setting("daily_goal." + work["id"], "") == "1200"
        assert len(app.store.writing_trend(work["id"], 7)) == 7
        app.toggle_work_flag(work["id"], "works.pinned")
        app.toggle_work_flag(work["id"], "works.favorites")

        # Scale test: create and switch through many chapters.
        volume = next(item for item in app.store.get_documents(work["id"]) if item["type"] == "volume")
        for index in range(1, 121):
            app.store.create_document(work["id"], "chapter", f"第{index + 1}章", volume["id"])
        app.open_work(work)
        root.update()
        chapters = [item for item in app.documents if item["type"] == "chapter"]
        switch_start = time.perf_counter()
        for chapter_item in chapters[:30]:
            app.select_document(chapter_item["id"])
            root.update_idletasks()
        switch_ms = (time.perf_counter() - switch_start) * 1000
        assert len(chapters) == 121

        # Dialog construction smoke tests.
        app.open_global_inbox(); root.update(); close_dialogs(root)
        app.open_find_replace(); root.update(); close_dialogs(root)
        app.open_work_rules(); root.update(); close_dialogs(root)
        app.open_settings(); root.update(); close_dialogs(root)
        app.show_ai_result("润色文字", "原句", "更好的句子", None); root.update(); close_dialogs(root)
        app.show_ai_result("综合点评", "原句", "节奏清晰，可加强人物动机。", None); root.update()
        save_analysis = find_button(root, "保存到资料")
        assert save_analysis is not None
        save_analysis.invoke(); root.update()
        assert any(note_item.get("linked_document_id") == app.current_doc["id"] and note_item.get("tags") == "AI点评" for note_item in app.store.list_notes(work["id"]))
        close_dialogs(root)

        # Back to shelf and reopen repeatedly to catch selection recursion/regressions.
        loop_start = time.perf_counter()
        for _ in range(8):
            app.show_shelf(); root.update_idletasks()
            app.open_work(work); root.update_idletasks()
        reopen_ms = (time.perf_counter() - loop_start) * 1000

        app.store.conn.close()
        root.destroy()
        print(json.dumps({
            "status": "PASS",
            "first_open_ms": round(first_open_ms, 1),
            "thirty_switches_ms": round(switch_ms, 1),
            "eight_reopens_ms": round(reopen_ms, 1),
            "chapters": len(chapters),
        }, ensure_ascii=False))


if __name__ == "__main__":
    run()
