"""Desktop host. Only the local, bundled UI receives the bridge."""

from pathlib import Path
import ctypes
import threading
import os
import sqlite3
import sys
import webview
from bridge import Library


def database(folder):
    folder.mkdir(exist_ok=True, parents=True)
    old = folder / "yumo.db"
    path = folder / "yumo2.db"
    if old.exists() and not path.exists():
        tmp = folder / "migration.tmp"
        src = sqlite3.connect(old.as_uri() + "?mode=ro", uri=True)
        dest = sqlite3.connect(tmp)
        try:
            src.backup(dest)
            if dest.execute("pragma integrity_check").fetchone()[0] != "ok":
                raise ValueError("旧库校验未通过")
        finally:
            src.close()
            dest.close()
        tmp.rename(path)
    return path


def main():
    kernel = ctypes.windll.kernel32
    kernel.CreateMutexW.restype = ctypes.c_void_p
    mutex = kernel.CreateMutexW(None, False, "Local\\YumoWriter2")
    if mutex and kernel.GetLastError() == 183:
        ctypes.windll.user32.MessageBoxW(
            None, "羽墨已启动，请从任务栏切换。", "羽墨", 0
        )
        return
    folder = Path.home() / "Documents" / "羽墨作品"
    lib = Library(database(folder))
    ui = Path(__file__).parent / "web"
    html = (
        (ui / "index.html")
        .read_text("utf8")
        .replace("/*theme*/", (ui / "style.css").read_text("utf8"))
        .replace(
            "/*bundle*/",
            (ui / "app.js").read_text("utf8").replace("</script>", "<\\/script>"),
        )
    )
    window = webview.create_window(
        "羽墨 · 写作助手",
        html=html,
        js_api=lib,
        width=1280,
        height=840,
        min_size=(760, 520),
        background_color="#F7F6F1",
    )
    lib._window = window
    lib._exit = False

    def closing():
        if lib._exit or not lib._ready:
            return
        threading.Thread(target=check_close, daemon=True).start()
        return False

    def check_close():
        try:
            window.run_js("window.flushAndClose()")
        except Exception:
            lib.exit_app()

    window.events.closing += closing
    webview.start(gui="edgechromium")
    lib._db.conn.close()


if __name__ == "__main__":
    main()
