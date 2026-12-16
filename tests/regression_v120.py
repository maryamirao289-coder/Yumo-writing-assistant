import json
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path
from types import SimpleNamespace
import tkinter as tk

project = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
sys.path.insert(0, str(project))
import main
import enhance_ui

def pump(root, seconds=.15):
    until = time.perf_counter() + seconds
    while time.perf_counter() < until:
        root.update()
        time.sleep(.01)

def run():
    with tempfile.TemporaryDirectory(prefix='yumo-v120-') as directory:
        main.data_directory = lambda: directory
        recovery = Path(directory) / 'recovery'
        recovery.mkdir()
        enhance_ui._recovery_dir = lambda: str(recovery)
        main.enable_dpi_awareness()
        root = tk.Tk()
        root.tk.call('tk', 'scaling', root.winfo_fpixels('1i')/72)
        errors = []
        root.report_callback_exception = lambda *args: errors.append(''.join(traceback.format_exception(*args)))
        app = main.YumoApp(root)
        try:
            work = app.store.create_work('雨夜来信', '回归测试', '长篇小说')
            app.open_work(work)
            measurements = []
            for size in ('1480x900', '1060x680', '820x560', '1800x1000'):
                root.geometry(size)
                pump(root)
                app.apply_layout()
                pump(root)
                widths = [app.center_panel.winfo_width(), app.left_panel.winfo_ismapped(), app.right_panel.winfo_ismapped()]
                assert widths[0] >= root.winfo_width() * .3, (size, widths)
                for button in app.panel_buttons.values():
                    assert button.winfo_ismapped(), (size, button.cget('text'))
                    assert button.winfo_rootx() >= root.winfo_rootx()
                    assert button.winfo_rootx()+button.winfo_width() <= root.winfo_rootx()+root.winfo_width()
                measurements.append([size, *widths])
            root.geometry('1060x680')
            for panel in ('目录', 'AI / 资料', '正文'):
                app.choose_panel(panel)
                pump(root)
                assert app.center_panel.winfo_width() >= 450
            app.open_settings()
            pump(root)
            assert app.profile_fields['model'].get()
            fake_key = 'local-regression-key-no-network'
            app.profile_fields['api_key'].set(fake_key)
            app.profile_fields['model'].set('test-model')
            app.profile_save()
            pump(root)
            assert app.ai_settings()['api_key'] == fake_key
            raw = app.store.get_setting('ai.profiles', '')
            assert fake_key not in raw
            app.profile_window.destroy()
            app.open_settings()
            pump(root)
            assert app.profile_fields['api_key'].get() == fake_key
            assert root.grab_current() is None
            app.profile_window.destroy()
            for _ in range(3):
                root.iconify()
                pump(root, .2)
                root.deiconify()
                pump(root, .2)
                assert root.state() == 'normal'
                assert root.grab_current() is None
            modal = app.dialog('窗口恢复回归', 420, 320)
            pump(root)
            root.iconify()
            pump(root, .2)
            root.deiconify()
            pump(root, .2)
            assert root.grab_current() is None
            modal.destroy()
            app.outline_text.insert('1.0', '切换前待保存的大纲')
            app.schedule_outline_save()
            app.show_shelf()
            pump(root)
            assert any(n['content'] == '切换前待保存的大纲' for n in app.store.list_notes(work['id']))
            for mode in ('卡片视图', '实体书架'):
                app.shelf_mode = mode
                app.refresh_shelf()
                pump(root)
                assert len(app.book_bounds) == 1
            x1, y1, x2, y2, _ = app.book_bounds[0]
            app.set_book_hover(work['id'])
            pump(root, .35)
            assert app.book_progress[work['id']] > .95
            app.click_book(SimpleNamespace(x=(x1+x2)/2, y=(y1+y2)/2))
            pump(root, .7)
            assert app.current_work['id'] == work['id']
            app.show_shelf()
            pump(root)
            assert not errors, errors
            app.on_close()
            print(json.dumps({'status':'PASS', 'layouts':measurements, 'key_encrypted_roundtrip':True, 'minimize_restore':4, 'animation_open':True, 'shelf_close':True}, ensure_ascii=False))
        finally:
            try:
                app.store.conn.close()
                root.destroy()
            except tk.TclError:
                pass

if __name__ == '__main__':
    run()
