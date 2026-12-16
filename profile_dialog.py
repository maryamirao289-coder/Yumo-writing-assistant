"""API profile editor with a correctly parented scrollable form."""
import json
import queue
import threading
import uuid
import tkinter as tk
from tkinter import ttk
from services import DEFAULT_AI, AIClient, protect_secret, unprotect_secret


def open_profiles(self):
    existing = getattr(self, 'profile_window', None)
    if existing is not None and existing.winfo_exists():
        existing.deiconify(); existing.lift(); return
    win = self.dialog('AI API 配置管理', 900, 700)
    win.grab_release()
    self.profile_window = win
    win.minsize(700, 500)
    win.columnconfigure(1, weight=1)
    win.rowconfigure(0, weight=1)
    left = tk.Frame(win, bg=self.c['surface2'], width=190)
    left.grid(row=0, column=0, sticky='nsew', padx=(14, 8), pady=14)
    left.pack_propagate(False)
    tk.Label(left, text='我的配置', bg=self.c['surface2'], fg=self.c['text'], font=('Microsoft YaHei UI', 10, 'bold')).pack(anchor='w', padx=10, pady=10)
    actions = tk.Frame(left, bg=self.c['surface2']); actions.pack(side='bottom', fill='x', pady=8)
    listing = tk.Listbox(left, exportselection=False, bg=self.c['paper'], fg=self.c['text'], selectbackground=self.c['select'], selectforeground=self.c['accent'], relief='flat', font=('Microsoft YaHei UI', 10))
    listing.pack(fill='both', expand=True, padx=7, pady=4)
    area = tk.Frame(win, bg=self.c['surface']); area.grid(row=0, column=1, sticky='nsew', padx=(4,14), pady=14)
    footer = tk.Frame(area, bg=self.c['surface']); footer.pack(side='bottom', fill='x', pady=(10,0))
    status = tk.Label(footer, text='密钥仅加密保存在本机', bg=self.c['surface'], fg=self.c['muted'], anchor='w', wraplength=430)
    status.pack(fill='x', pady=(0,7))
    buttons = tk.Frame(footer, bg=self.c['surface']); buttons.pack(fill='x')
    canvas = tk.Canvas(area, bg=self.c['surface'], highlightthickness=0, width=1)
    scrollbar = ttk.Scrollbar(area, command=canvas.yview); scrollbar.pack(side='right', fill='y')
    canvas.pack(fill='both', expand=True)
    canvas.configure(yscrollcommand=scrollbar.set)
    form = tk.Frame(canvas, bg=self.c['surface'])
    item = canvas.create_window(0,0,window=form,anchor='nw')
    canvas.bind('<Configure>', lambda e: canvas.itemconfigure(item,width=max(1,e.width)))
    form.bind('<Configure>', lambda _e: canvas.configure(scrollregion=canvas.bbox('all')))
    win.bind('<MouseWheel>', lambda e: canvas.yview_scroll(-int(e.delta/120),'units'))
    fields = {key:tk.StringVar() for key in ('name','base_url','model','api_key','temperature','max_tokens')}
    self.profile_fields = fields
    self.profile_entries = {}
    for key,label in [('name','配置名称'),('base_url','API 地址'),('model','模型名称'),('api_key','API Key'),('temperature','创造性（0–2）'),('max_tokens','最大输出 Token')]:
        tk.Label(form,text=label,bg=self.c['surface'],fg=self.c['muted'],anchor='w',font=('Microsoft YaHei UI',9)).pack(fill='x',pady=(8,3))
        entry=ttk.Entry(form,textvariable=fields[key],show='●' if key=='api_key' else '')
        entry.pack(fill='x',padx=(0,8))
        self.profile_entries[key]=entry
    tk.Label(form,text='写作规则（可选）',bg=self.c['surface'],fg=self.c['muted'],anchor='w').pack(fill='x',pady=(12,4))
    style=tk.Text(form,height=4,width=1,wrap='word',bg=self.c['paper'],fg=self.c['text'],relief='solid',bd=1)
    style.pack(fill='x',padx=(0,8),pady=(0,10))
    try:
        profiles=json.loads(self.store.get_setting('ai.profiles','[]'))
    except (ValueError,TypeError):
        profiles=[]
    if not isinstance(profiles,list): profiles=[]
    if not profiles:
        try: legacy=json.loads(self.store.get_setting('ai.settings','{}'))
        except (ValueError,TypeError): legacy={}
        profiles=[{**DEFAULT_AI,**legacy,'id':str(uuid.uuid4()),'name':'默认配置'}]
    state={'id':None,'loading':False}

    def collect():
        temperature=float(fields['temperature'].get() or .5)
        tokens=int(fields['max_tokens'].get() or 3000)
        if not 0<=temperature<=2 or tokens<1: raise ValueError('创造性需在 0–2 之间，Token 需大于 0')
        if not fields['base_url'].get().strip().startswith(('https://','http://')): raise ValueError('API 地址需以 https:// 或 http:// 开头')
        if not fields['model'].get().strip(): raise ValueError('请填写模型名称')
        return {'name':fields['name'].get().strip() or '默认配置','base_url':fields['base_url'].get().strip(),'model':fields['model'].get().strip(),'api_key_encrypted':protect_secret(fields['api_key'].get().strip()),'temperature':temperature,'max_tokens':tokens,'style_guide':style.get('1.0','end-1c')}

    def load(profile):
        state['id']=profile['id']
        for key,var in fields.items():
            var.set(unprotect_secret(profile.get('api_key_encrypted','')) if key=='api_key' else str(profile.get(key,DEFAULT_AI.get(key,''))))
        style.delete('1.0','end'); style.insert('1.0',profile.get('style_guide',''))
        canvas.yview_moveto(0)

    def refresh(selected):
        listing.delete(0,'end')
        active=self.store.get_setting('ai.active_profile','')
        for i,p in enumerate(profiles):
            listing.insert('end',('● ' if p['id']==active else '')+p.get('name','默认配置'))
            if p['id']==selected: listing.selection_set(i)

    def choose(_event=None):
        selected=listing.curselection()
        if selected and profiles[selected[0]]['id']!=state['id']:
            load(profiles[selected[0]])
            status.configure(text='修改后点击“保存并启用”',fg=self.c['muted'])

    def save():
        try:
            values=collect()
            profile=next(p for p in profiles if p['id']==state['id'])
            profile.update(values)
            for p in profiles: p.pop('api_key',None)
            # Commit active profile and encrypted settings together.
            with self.store.conn:
                self.store.conn.executemany('INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', [('ai.profiles',json.dumps(profiles,ensure_ascii=False)),('ai.active_profile',profile['id'])])
            refresh(profile['id'])
            status.configure(text='✓ 已加密保存并启用；关闭窗口后仍会保留',fg=self.c['success'])
            return True
        except Exception as exc:
            status.configure(text='未保存：'+str(exc),fg=self.c['danger'])
            return False

    def new():
        profile={**DEFAULT_AI,'id':str(uuid.uuid4()),'name':f'配置 {len(profiles)+1}'}
        profile.pop('api_key',None); profiles.append(profile)
        load(profile); refresh(profile['id'])
        status.configure(text='填写完成后保存',fg=self.c['muted'])

    def remove():
        if len(profiles)==1:
            status.configure(text='至少保留一套配置；可直接修改当前配置',fg=self.c['muted']); return
        profiles[:]=[p for p in profiles if p['id']!=state['id']]
        load(profiles[0]); refresh(state['id']); save()

    def test():
        try: values=collect(); values['api_key']=fields['api_key'].get().strip()
        except Exception as exc: status.configure(text=str(exc),fg=self.c['danger']); return
        if not values['api_key']: status.configure(text='请填写 API Key',fg=self.c['danger']); return
        results=queue.Queue()
        test_button.configure(state='disabled'); status.configure(text='正在测试连接…',fg=self.c['muted'])
        def worker():
            try:
                AIClient.call(values,'指定任务','请只回复：连接成功','连接测试','','','',35)
                results.put((True,'连接成功'))
            except Exception as exc: results.put((False,str(exc)))
        def poll():
            if not win.winfo_exists(): return
            try: ok,message=results.get_nowait()
            except queue.Empty: win.after(100,poll); return
            test_button.configure(state='normal'); status.configure(text=message,fg=self.c['success'] if ok else self.c['danger'])
        threading.Thread(target=worker,daemon=True).start(); win.after(100,poll)

    self.button(actions,'＋ 新建',new,width=7).pack(side='left',padx=5)
    self.button(actions,'删除',remove,width=5).pack(side='right',padx=5)
    test_button=self.button(buttons,'测试连接',test); test_button.pack(side='left')
    self.profile_save_button=self.button(buttons,'保存并启用',save,primary=True); self.profile_save_button.pack(side='right')
    self.profile_save=save
    listing.bind('<<ListboxSelect>>',choose)
    active=self.store.get_setting('ai.active_profile','')
    selected=next((p for p in profiles if p['id']==active),profiles[0])
    load(selected); refresh(selected['id'])
    self.profile_canvas=canvas
