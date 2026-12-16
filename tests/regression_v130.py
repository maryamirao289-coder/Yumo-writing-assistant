import json,sys,tempfile,time,threading,traceback
from pathlib import Path
import tkinter as tk
sys.path.insert(0,str(Path(sys.argv[1])) if len(sys.argv)>1 else str(Path(__file__).resolve().parents[1]))
import main,enhance_ui,writing_modes as modes
from services import decode_document

def pump(root,seconds=.2):
    end=time.perf_counter()+seconds
    while time.perf_counter()<end:root.update();time.sleep(.01)

def run():
    brief={'主题':'春天','最少字数':'8','最多字数':'20','必含关键词':'春天','禁用词':'冬天','征文要求':'真诚','其他限制':'不编造数据','参考资料':'校园花开','文体与读者':'散文'}
    calls=[];original=modes.AIClient.call
    def fake(*args,**kwargs):
        calls.append(args)
        return '冬天' if len(calls)==1 else '春天的校园开满鲜花。'
    modes.AIClient.call=fake
    result=modes.generate_article({'api_key':'fake'},brief,'测试',threading.Event())
    assert len(calls)==2 and result[2]==[]
    assert '校园花开' in calls[0][4] and '修正' in calls[1][3]
    stop=threading.Event();stop.set();assert modes.generate_article({},brief,'',stop) is None
    try:modes.validate_brief({**brief,'最多字数':'2'});raise AssertionError('invalid range accepted')
    except ValueError:pass
    with tempfile.TemporaryDirectory(prefix='yumo-modes-') as tmp:
        main.data_directory=lambda:tmp;enhance_ui._recovery_dir=lambda:tmp
        root=tk.Tk();root.geometry('1060x680');errors=[]
        root.report_callback_exception=lambda *e:errors.append(''.join(traceback.format_exception(*e)))
        app=main.YumoApp(root)
        try:
            work=app.store.create_work('模式回归','','技术文档');app.open_work(work);pump(root)
            assert app.writing_mode()=='技术文档'
            source=modes.TEMPLATES['API 文档']
            doc=app.new_mode_document('API 文档',source);pump(root)
            assert app.editor.get('1.0','end-1c')==source
            app.save_current();app.show_shelf();app.open_work(work);app.select_document(doc['id']);pump(root)
            assert app.editor.get('1.0','end-1c')==source
            app.editor.tag_add('sel','1.2','1.5');app.md_insert('**','**','');app.save_current()
            assert '**' in app.editor.get('1.0','end-1c')
            app.markdown_preview();pump(root)
            for child in root.winfo_children():
                if isinstance(child,tk.Toplevel):child.destroy()
            view=tk.Text(root);modes.render_markdown(view,'# 标题\n\n**重点**\n```python\nprint(1)\n```\n| A | B |\n- [ ] 检查')
            assert view.tag_ranges('h1') and view.tag_ranges('bold') and view.tag_ranges('code');view.destroy()
            app.change_mode('征文模式');assert app.store.list_works()[0]['category']=='征文模式'
            app.ai_settings=lambda:{'api_key':'fake','model':'test','base_url':'https://example.com'}
            app.contest_dialog();pump(root)
            for key,value in brief.items():
                field=app.contest_fields[key]
                if isinstance(field,tk.Text):field.delete('1.0','end');field.insert('1.0',value)
                else:field.delete(0,'end');field.insert(0,value)
            before=len(app.store.get_documents(work['id']))
            app.contest_start();pump(root,1)
            assert len(app.store.get_documents(work['id']))==before+1
            assert '检查通过' in app.contest_status.cget('text')
            assert any(n['title']=='征文要求（模式配置）' for n in app.store.list_notes(work['id']))
            app.contest_window.destroy();app.on_close()
            assert not errors,errors
            print('PASS: brief validation, bounded AI retry/cancel, Markdown persistence/preview, mode persistence, async generation saves a new chapter; no network requests')
        finally:
            modes.AIClient.call=original
            try:app.store.conn.close();root.destroy()
            except tk.TclError:pass

if __name__=='__main__':run()
