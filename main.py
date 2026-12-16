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


def main(folder=None):
    isolated = folder is not None
    kernel = ctypes.windll.kernel32
    kernel.CreateMutexW.restype = ctypes.c_void_p
    mutex = kernel.CreateMutexW(
        None, False, "Local\\YumoWriter2" + ("Test" if isolated else "")
    )
    if mutex and kernel.GetLastError() == 183:
        user = ctypes.windll.user32
        user.FindWindowW.restype = ctypes.c_void_p
        hwnd = user.FindWindowW(None, "羽墨 · 写作助手 2.0.1")
        if hwnd:
            user.ShowWindowAsync(ctypes.c_void_p(hwnd), 9)
            user.SetForegroundWindow(ctypes.c_void_p(hwnd))
            return
        ctypes.windll.user32.MessageBoxW(
            None, "羽墨已启动，请从任务栏切换。", "羽墨", 0
        )
        return
    folder = folder or Path.home() / "Documents" / "羽墨作品"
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
        "羽墨 · 写作助手 2.0.1",
        html=html,
        js_api=lib,
        width=1280,
        height=840,
        min_size=(540, 400),
        background_color="#F7F6F1",
    )
    lib._window = window
    lib._exit = False

    checking = threading.Lock()

    def closing():
        if lib._exit or not lib._ready:
            return
        if checking.acquire(False):
            threading.Thread(target=check_close, daemon=True).start()
        return False

    def check_close():
        try:
            if ctypes.windll.user32.IsIconic(int(window.native.Handle.ToInt64())):
                window.restore()
            window.run_js("window.flushAndClose()")
        except Exception:
            ctypes.windll.user32.MessageBoxW(
                None, "未能确认保存，请恢复窗口后重试。", "羽墨", 0
            )
        finally:
            checking.release()

    window.events.closing += closing
    webview.start(gui="edgechromium")
    with lib._lock:
        lib._db.conn.close()


if __name__ == "__main__":
    main()
