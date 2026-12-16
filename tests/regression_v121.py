import sys,time,tempfile,json,traceback
from pathlib import Path
import tkinter as tk

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import main,enhance_ui
out=Path(__file__).parent
def pump(root):
    for _ in range(20): root.update(); time.sleep(.015)
def capture(win,name):
    win.lift(); win.focus_force(); pump(win)
with tempfile.TemporaryDirectory(prefix='yumo-visible-') as tmp:
    main.data_directory=lambda:tmp
    enhance_ui._recovery_dir=lambda:tmp
    main.enable_dpi_awareness()
    root=tk.Tk();root.tk.call('tk','scaling',root.winfo_fpixels('1i')/72)
    errors=[]
    root.report_callback_exception=lambda *e:errors.append(''.join(traceback.format_exception(*e)))
    app=main.YumoApp(root)
    try:
        for title,desc in [('雨夜来信','一封迟到十年的信，重新打开旧城的秘密。'),('山海之间','关于远行、故乡，以及那些未说出口的话。'),('微光集','收集日常生活里，值得被记住的微小瞬间。')]:
            app.store.create_work(title,desc,'长篇小说')
        root.geometry('1280x840+20+20');app.show_shelf();app.shelf_mode='卡片视图';app.refresh_shelf();pump(root)
        capture(root,'v121-cards.png')
        assert len(app.cards_frame.winfo_children())==3
        app.shelf_mode='实体书架';app.refresh_shelf();pump(root);capture(root,'v121-shelf.png')
        app.open_settings();win=app.profile_window;win.geometry('850x700+70+50');pump(root)
        capture(win,'v121-settings.png')
        for key in ('name','base_url','model','api_key'):
            entry=app.profile_entries[key]
            assert entry.winfo_ismapped(),key
            x=entry.winfo_rootx()+entry.winfo_width()//2;y=entry.winfo_rooty()+entry.winfo_height()//2
            assert root.winfo_containing(x,y)==entry,(key,'covered')
            entry.focus_force();entry.delete(0,'end')
            entry.insert(0,{'name':'可见表单测试','base_url':'https://example.com/v1','model':'test-model','api_key':'not-a-real-key-local-test'}[key])
        button=app.profile_save_button
        assert button.winfo_ismapped()
        x=button.winfo_rootx()+button.winfo_width()//2;y=button.winfo_rooty()+button.winfo_height()//2
        assert root.winfo_containing(x,y)==button
        button.invoke();pump(root)
        win.destroy();app.open_settings();pump(root)
        assert app.profile_entries['api_key'].get()=='not-a-real-key-local-test'
        assert 'not-a-real-key-local-test' not in app.store.get_setting('ai.profiles','')
        assert not errors,errors
        app.profile_window.destroy();app.on_close()
        print('PASS: visible and unobscured fields, real Entry edits, save button invocation, encrypted reopen, both shelf views')
    finally:
        try: app.store.conn.close();root.destroy()
        except tk.TclError:pass
