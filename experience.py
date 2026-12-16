"""Responsive workspace, window lifecycle, and animated bookshelf."""
import json
import math
import time
import tkinter as tk
from tkinter import ttk


def install_experience(App):
    original_workspace = App._build_workspace
    original_root = App._configure_root
    original_dialog = App.dialog
    original_settings = App.open_settings
    original_ai_tab = App._build_ai_tab
    original_stats_tab = App._build_stats_tab

    def scroll_tab(self, attribute, builder):
        host = getattr(self, attribute)
        canvas = tk.Canvas(host, bg=self.c['surface'], highlightthickness=0, width=1)
        bar = ttk.Scrollbar(host, command=canvas.yview)
        bar.pack(side='right', fill='y')
        canvas.pack(fill='both', expand=True)
        canvas.configure(yscrollcommand=bar.set)
        content = tk.Frame(canvas, bg=self.c['surface'])
        window = canvas.create_window(0, 0, window=content, anchor='nw')
        setattr(self, attribute, content)
        builder(self)
        canvas.bind('<Configure>', lambda e: canvas.itemconfigure(window, width=max(1, e.width)))
        content.bind('<Configure>', lambda _e: canvas.configure(scrollregion=canvas.bbox('all')))
        def bind_wheel(widget):
            if not isinstance(widget, (tk.Text, ttk.Combobox)):
                widget.bind('<MouseWheel>', lambda e: (canvas.yview_scroll(-int(e.delta / 120), 'units'), 'break')[1])
            for child in widget.winfo_children():
                bind_wheel(child)
        bind_wheel(content)

    def build_ai(self):
        scroll_tab(self, 'ai_tab', original_ai_tab)

    def build_stats(self):
        scroll_tab(self, 'stats_tab', original_stats_tab)


    def configure_root(self):
        original_root(self)
        self.layout_job = None
        self.shelf_draw_job = None
        self.book_animation_job = None
        self._modal_before_minimize = None
        self.root.bind('<Unmap>', self.window_unmapped, add='+')
        self.root.bind('<Map>', self.window_mapped, add='+')

    def window_unmapped(self, event):
        if event.widget != self.root:
            return
        modal = self.root.grab_current()
        if modal:
            self._modal_before_minimize = modal
            modal.grab_release()

    def window_mapped(self, event):
        if event.widget != self.root:
            return
        modal = self._modal_before_minimize
        self._modal_before_minimize = None
        if modal and modal.winfo_exists():
            modal.deiconify()
            modal.lift()
            # Leave input unlocked after restore, so the taskbar and close button work.
            modal.focus_set()

    def dialog(self, title, width, height):
        width = min(width, max(600, self.root.winfo_screenwidth() - 100))
        height = min(height, max(480, self.root.winfo_screenheight() - 120))
        win = original_dialog(self, title, width, height)
        def release(event):
            if event.widget == win and self.root.grab_current() == win:
                win.grab_release()
        win.bind('<Unmap>', release, add='+')
        win.bind('<Escape>', lambda _e: win.destroy())
        return win

    def settings(self):
        from profile_dialog import open_profiles
        open_profiles(self)

    def workspace(self):
        original_workspace(self)
        self.focus_mode = False
        self.compact_panel = '正文'
        top = self.root.winfo_children()[0]
        for child in top.winfo_children():
            child.destroy()
        top.configure(height=96)
        panel_row = tk.Frame(top, bg=self.c['surface'])
        panel_row.pack(side='bottom', fill='x', pady=3)
        self.button(top, '← 书架', self.show_shelf, width=7).pack(side='left', padx=5, pady=4)
        self.workspace_title = tk.Label(top, text=self.current_work['title'], bg=self.c['surface'], fg=self.c['text'], font=('Microsoft YaHei UI', 10, 'bold'), width=12, anchor='w')
        self.workspace_title.pack(side='left', padx=5)
        self.save_label = tk.Label(top, text='● 已保存', bg=self.c['surface'], fg=self.c['success'], font=('Microsoft YaHei UI', 8))
        self.save_label.pack(side='left', padx=4)
        self.button(top, '设置', self.open_settings, width=5).pack(side='right', padx=3)
        more = tk.Menubutton(top, text='工具 ▾', bg=self.c['surface2'], fg=self.c['text'], relief='flat', padx=10, pady=7)
        menu = tk.Menu(more, tearoff=False)
        for title, command in [('灵感箱', self.open_global_inbox), ('查找替换', self.open_find_replace), ('作品规则', self.open_work_rules), ('搜索作品', self.search_dialog), ('导出', self.export_dialog), ('切换主题', self.toggle_theme), ('重命名作品', self.rename_work)]:
            menu.add_command(label=title, command=command)
        more.configure(menu=menu)
        more.pack(side='right', padx=3)
        self.button(top, '专注', self.toggle_focus, width=5).pack(side='right', padx=3)
        self.panel_buttons = {}
        for title in ('AI / 资料', '目录', '正文'):
            button = self.button(panel_row, title, lambda name=title: self.choose_panel(name), width=7)
            button.pack(side='right', padx=2)
            self.panel_buttons[title] = button
        self.editor.configure(width=1, padx=24, pady=24)
        self.ai_instruction.configure(width=1, height=4)
        self.outline_text.configure(width=1)
        self.title_entry.pack_configure(padx=(14, 8))
        self.annotation_tab.winfo_children()[-1].pack_configure(side='bottom', before=self.annotation_list)
        self.workspace_body.bind('<Configure>', self.schedule_layout)
        self.apply_layout()

    def schedule_layout(self, event=None):
        if self.layout_job:
            self.root.after_cancel(self.layout_job)
        self.layout_job = self.root.after(35, self.apply_layout)

    def choose_panel(self, name):
        self.compact_panel = '正文' if self.compact_panel == name else name
        self.focus_mode = False
        self.apply_layout()

    def toggle_focus(self):
        self.focus_mode = not self.focus_mode
        self.apply_layout()

    def apply_layout(self):
        self.layout_job = None
        if not self.current_work or not self.workspace_body.winfo_exists():
            return
        body = self.workspace_body
        width = max(1, body.winfo_width())
        scale = max(1.0, self.root.winfo_fpixels('1i') / 96)
        left = round(210 * scale)
        right = round(300 * scale)
        editor_min = round(420 * scale)
        wide = width >= left + right + editor_min
        for widget in (self.left_panel, self.right_panel):
            widget.grid_remove()
        for col in (0, 2):
            body.columnconfigure(col, minsize=0, weight=0)
        body.columnconfigure(1, minsize=0, weight=1)
        self.center_panel.grid()
        self.left_panel.configure(width=left)
        self.right_panel.configure(width=right)
        if not self.focus_mode:
            show_left = wide or self.compact_panel == '目录'
            show_right = wide or self.compact_panel == 'AI / 资料'
            if show_left:
                self.left_panel.grid()
                body.columnconfigure(0, minsize=min(left, round(width * .32)))
            if show_right:
                self.right_panel.grid()
                body.columnconfigure(2, minsize=min(right, round(width * .44)))
        for button in self.panel_buttons.values():
            button.configure(state='normal')

    def show_shelf(self):
        self.save_current()
        # clear_root must flush the outgoing outline before current_work is reset.
        self.clear_root()
        self.current_work = self.current_doc = self.current_note = None
        self.favorite_only = getattr(self, 'favorite_only', False)
        self.shelf_mode = self.store.get_setting('shelf.mode', '卡片视图')
        self.book_hover = None
        self.book_opening = None
        self.book_progress = {}
        outer = tk.Frame(self.root, bg=self.c['bg'])
        outer.pack(fill='both', expand=True)
        head = tk.Frame(outer, bg=self.c['surface'])
        head.pack(fill='x')
        tk.Label(head, text='羽墨  /  我的书房', bg=self.c['surface'], fg=self.c['accent'], font=('Microsoft YaHei UI', 17, 'bold')).pack(side='left', padx=22, pady=14)
        self.button(head, '新建作品', self.new_work_dialog, primary=True).pack(side='right', padx=12)
        self.button(head, 'AI 设置', self.open_settings).pack(side='right', padx=3)
        self.button(head, '灵感箱', self.open_global_inbox).pack(side='right', padx=3)
        self.button(head, '◐', self.toggle_theme, width=2).pack(side='right', padx=3)
        toolbar = tk.Frame(outer, bg=self.c['bg'])
        toolbar.pack(fill='x', padx=16, pady=12)
        self.search_var = tk.StringVar()
        search = ttk.Entry(toolbar, textvariable=self.search_var, width=17)
        search.pack(side='left', padx=4)
        search.bind('<KeyRelease>', lambda _e: self.refresh_shelf())
        mode = tk.StringVar(value=self.shelf_mode)
        self.shelf_mode_var = mode
        selector = ttk.Combobox(toolbar, textvariable=mode, values=['实体书架', '卡片视图'], state='readonly', width=9)
        selector.pack(side='left', padx=5)
        def change(_e=None):
            self.shelf_mode = mode.get()
            self.store.set_setting('shelf.mode', self.shelf_mode)
            self.refresh_shelf()
        selector.bind('<<ComboboxSelected>>', change)
        self.button(toolbar, '全部 / 收藏', self.toggle_favorite_filter, width=10).pack(side='left', padx=3)
        self.button(toolbar, '归档 / 书架', self.toggle_archived, width=10).pack(side='right', padx=3)
        self.button(toolbar, '导入', self.import_backup, width=5).pack(side='right', padx=3)
        self.shelf_count = tk.Label(outer, text='', bg=self.c['bg'], fg=self.c['muted'], anchor='w')
        self.shelf_count.pack(fill='x', padx=22, pady=(0, 8))
        wrap = tk.Frame(outer, bg=self.c['bg'])
        wrap.pack(fill='both', expand=True, padx=16)
        self.shelf_canvas = tk.Canvas(wrap, bg=self.c['bg'], highlightthickness=0)
        scroll = ttk.Scrollbar(wrap, command=self.shelf_canvas.yview)
        scroll.pack(side='right', fill='y')
        self.shelf_canvas.pack(fill='both', expand=True)
        self.shelf_canvas.configure(yscrollcommand=scroll.set)
        self.shelf_canvas.bind('<Configure>', self.schedule_shelf_draw)
        self.shelf_canvas.bind('<Motion>', self.hover_book)
        self.shelf_canvas.bind('<Leave>', lambda _e: self.set_book_hover(None))
        self.shelf_canvas.bind('<Button-1>', self.click_book)
        self.shelf_canvas.bind('<Button-3>', self.book_menu)
        self.shelf_canvas.bind('<MouseWheel>', lambda e: self.shelf_canvas.yview_scroll(-int(e.delta / 120), 'units'))
        tk.Label(outer, text='移动鼠标抽出书籍 · 单击翻开 · 右键整理    |    羽墨 1.3.0', bg=self.c['surface'], fg=self.c['muted'], pady=7).pack(fill='x')
        self.refresh_shelf()

    def refresh_shelf(self):
        if self.current_work is not None or not hasattr(self, 'shelf_canvas') or not self.shelf_canvas.winfo_exists():
            return
        if hasattr(self, 'shelf_mode_var'): self.shelf_mode_var.set(self.shelf_mode)
        query = self.search_var.get().strip().lower()
        works = self.store.list_works(self.archived_view)
        if self.archived_view:
            works = [w for w in works if w['status'] == 'archived']
        pinned = set(json.loads(self.store.get_setting('works.pinned', '[]')))
        favorites = set(json.loads(self.store.get_setting('works.favorites', '[]')))
        if self.favorite_only:
            works = [w for w in works if w['id'] in favorites]
        if query:
            works = [w for w in works if query in (w['title'] + w['description'] + w['category']).lower()]
        self.shelf_works = sorted(works, key=lambda w: w['id'] not in pinned)
        self.shelf_favorites = favorites
        self.shelf_pinned = pinned
        self.shelf_count.configure(text=f'{len(works)} 部作品   ·   {sum(w["word_count"] for w in works):,} 字' + ('   ·   归档作品' if self.archived_view else ''))
        self.draw_shelf()

    def schedule_shelf_draw(self, event=None):
        if self.shelf_draw_job:
            self.root.after_cancel(self.shelf_draw_job)
        self.shelf_draw_job = self.root.after(50, self.draw_shelf)

    def draw_shelf(self):
        self.shelf_draw_job = None
        if self.current_work or not self.shelf_canvas.winfo_exists():
            return
        canvas = self.shelf_canvas
        canvas.delete('all')
        if hasattr(self, 'cards_frame') and self.cards_frame.winfo_exists():
            self.cards_frame.destroy()
        width = max(300, canvas.winfo_width())
        scale = max(1, self.root.winfo_fpixels('1i') / 96)
        physical = self.shelf_mode == '实体书架'
        if not physical:
            self.draw_cards(width, scale)
            return
        cell_w = round(192 * scale)
        cell_h = round(270 * scale)
        cabinet_width = min(width-32, round(1080*scale))
        columns = max(1, int((cabinet_width-40)//cell_w))
        gutter = max(28, (width-columns*cell_w)/2)
        count = len(self.shelf_works)
        rows = max(2, math.ceil(count / columns))
        canvas.configure(scrollregion=(0, 0, width, rows * cell_h + 28))
        if physical:
            for row in range(rows):
                y = (row + 1) * cell_h - 32
                cabinet_left, cabinet_right = gutter-22, gutter+columns*cell_w+8
                canvas.create_rectangle(cabinet_left, row*cell_h+8, cabinet_right, y, fill='#e9e0d2' if self.theme_name=='light' else '#30302b', outline='')
                canvas.create_rectangle(cabinet_left, row*cell_h+8, cabinet_left+10, y+18, fill='#b49a7b', outline='')
                canvas.create_rectangle(cabinet_right-10, row*cell_h+8, cabinet_right, y+18, fill='#b49a7b', outline='')
                canvas.create_rectangle(cabinet_left+10, row*cell_h+8, cabinet_right-10, row*cell_h+19, fill='#d4c7b4' if self.theme_name=='light' else '#272820', outline='')
                canvas.create_rectangle(cabinet_left, y, cabinet_right, y + 12, fill='#b78e64', outline='')
                canvas.create_rectangle(cabinet_left, y + 12, cabinet_right, y + 18, fill='#765b42', outline='')
                canvas.create_line(cabinet_left, y, cabinet_right, y, fill='#e5c9a7', width=2)
        self.book_bounds = []
        for index, work in enumerate(self.shelf_works):
            col, row = index % columns, index // columns
            progress = self.book_progress.get(work['id'], 0)
            x = gutter + col * cell_w + 10
            y = row * cell_h + 24 - 14 * progress
            w, h = round(146*scale), round(216*scale)
            y = (row+1)*cell_h-32-h-14*progress
            self.book_bounds.append((x, y, x+w+12, y+h+12, work))
            color = work['cover_color']
            canvas.create_rectangle(x+7+4*progress, y+9, x+w+8+4*progress, y+h+7, fill='#b6aa97' if self.theme_name == 'light' else '#141a18', outline='')
            if physical:
                canvas.create_polygon(x+w, y+2, x+w+9, y-4, x+w+9, y+h-5, x+w, y+h+2, fill='#f2ebd9', outline='#c8bba5')
            canvas.create_rectangle(x, y, x+w, y+h, fill=color, outline='')
            canvas.create_rectangle(x+7, y, x+12, y+h, fill='#263c39', outline='')
            canvas.create_rectangle(x+23, y+18, x+w-12, y+h-18, outline='#c2b68f')
            flag = ('置顶  ' if work['id'] in self.shelf_pinned else '') + ('★' if work['id'] in self.shelf_favorites else '')
            canvas.create_text(x+26, y+30, text=flag or '羽 墨', anchor='nw', fill='#e2d7ba', font=('Microsoft YaHei UI', 8))
            canvas.create_text(x+28, y+h*.36, text=work['title'][:36], anchor='nw', width=w-44, fill='#fff8e7', font=('KaiTi', 17, 'bold'))
            canvas.create_text(x+28, y+h-39, text=f'{work["word_count"]:,} 字', anchor='nw', fill='#eadfc6', font=('Microsoft YaHei UI', 8))
            if self.book_opening and self.book_opening[0]['id'] == work['id']:
                t = min(1, (time.perf_counter()-self.book_opening[1])/.45)
                edge = x+w*(1-2*t)
                canvas.create_rectangle(x+14, y+4, x+w-2, y+h-4, fill='#fff9eb', outline='#cabf9f')
                for line in range(6):
                    ly = y+45+line*18
                    canvas.create_line(x+30, ly, x+w-16, ly, fill='#d7cfba')
                canvas.create_polygon(x+12, y, edge, y-8*math.sin(t*math.pi), edge, y+h+8*math.sin(t*math.pi), x+12, y+h, fill=color, outline='#c2b68f')
        if not count:
            canvas.create_text(width/2, 115, text='还没有作品，点击「新建作品」开始写作', fill=self.c['muted'], font=('Microsoft YaHei UI', 12))

    def draw_cards(self, width, scale):
        canvas=self.shelf_canvas
        self.cards_frame=tk.Frame(canvas,bg=self.c['bg'])
        usable=min(width-32,round(1200*scale))
        columns=max(1,min(4,int(usable/(260*scale))))
        actual= min(usable, columns*round(285*scale))
        offset=max(16,(width-actual)/2)
        window=canvas.create_window(offset,8,window=self.cards_frame,anchor='nw',width=actual)
        for col in range(columns):
            self.cards_frame.columnconfigure(col,weight=1,uniform='books')
        self.book_bounds=[]
        for index,work in enumerate(self.shelf_works):
            row,col=divmod(index,columns)
            self._book_card(work,row,col)
            self.book_bounds.append((offset+col*actual/columns,row*330,offset+(col+1)*actual/columns,(row+1)*330,work))
        def region(_event=None):
            if canvas.winfo_exists():
                canvas.configure(scrollregion=canvas.bbox('all'))
        self.cards_frame.bind('<Configure>',region)
        def wheel_bind(widget):
            widget.bind('<MouseWheel>', lambda e: (canvas.yview_scroll(-int(e.delta/120),'units'), 'break')[1])
            for child in widget.winfo_children(): wheel_bind(child)
        wheel_bind(self.cards_frame)
        if not self.shelf_works:
            canvas.create_text(width/2,100,text='还没有作品，点击「新建作品」开始写作',fill=self.c['muted'],font=('Microsoft YaHei UI',12))
        region()

    def book_at(self, event):
        x, y = self.shelf_canvas.canvasx(event.x), self.shelf_canvas.canvasy(event.y)
        return next((work for x1,y1,x2,y2,work in getattr(self,'book_bounds',[]) if x1 <= x <= x2 and y1 <= y <= y2), None)

    def hover_book(self, event):
        if self.shelf_mode != '实体书架': return
        work = self.book_at(event)
        self.set_book_hover(work['id'] if work else None)

    def set_book_hover(self, work_id):
        if self.book_hover == work_id:
            return
        self.book_hover = work_id
        self.shelf_canvas.configure(cursor='hand2' if work_id else '')
        if not self.book_animation_job:
            self.animate_books()

    def animate_books(self):
        self.book_animation_job = None
        if self.current_work or not self.shelf_canvas.winfo_exists():
            return
        moving = False
        for work in self.shelf_works:
            key = work['id']
            target = 1 if key == self.book_hover else 0
            value = self.book_progress.get(key, 0)
            value += (target-value)*.24
            if abs(value-target) < .01:
                value = target
            else:
                moving = True
            self.book_progress[key] = value
        if self.book_opening:
            work, started = self.book_opening
            if time.perf_counter()-started >= .45:
                self.book_opening = None
                self.open_work(work)
                return
            moving = True
        self.draw_shelf()
        if moving:
            self.book_animation_job = self.root.after(16, self.animate_books)

    def click_book(self, event):
        work = self.book_at(event)
        if not work or self.book_opening:
            return
        if work['status'] == 'archived':
            self.book_menu(event)
            return
        self.book_opening = (work, time.perf_counter())
        if not self.book_animation_job:
            self.animate_books()

    def book_menu(self, event):
        work = self.book_at(event)
        if not work:
            return
        menu = tk.Menu(self.root, tearoff=False)
        if work['status'] != 'archived':
            menu.add_command(label='打开作品', command=lambda: self.open_work(work))
        if work['status'] == 'archived':
            menu.add_command(label='删除作品', command=lambda: self.delete_work(work))
        menu.add_command(label='取消置顶' if work['id'] in self.shelf_pinned else '置顶', command=lambda: self.toggle_work_flag(work['id'], 'works.pinned'))
        menu.add_command(label='取消收藏' if work['id'] in self.shelf_favorites else '收藏', command=lambda: self.toggle_work_flag(work['id'], 'works.favorites'))
        menu.add_command(label='恢复作品' if work['status']=='archived' else '归档作品', command=lambda: self.archive_work(work))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def toggle_work_flag(self, work_id, key):
        values = set(json.loads(self.store.get_setting(key, '[]')))
        values.symmetric_difference_update({work_id})
        self.store.set_setting(key, json.dumps(sorted(values)))
        self.refresh_shelf()

    for name, method in {
        '_build_ai_tab': build_ai, '_build_stats_tab': build_stats,
        '_configure_root': configure_root, 'window_unmapped': window_unmapped,
        'window_mapped': window_mapped, 'dialog': dialog, 'open_settings': settings,
        '_build_workspace': workspace, 'schedule_layout': schedule_layout,
        'choose_panel': choose_panel, 'toggle_focus': toggle_focus,
        'apply_layout': apply_layout, 'show_shelf': show_shelf,
        'refresh_shelf': refresh_shelf, 'schedule_shelf_draw': schedule_shelf_draw,
        'draw_shelf': draw_shelf, 'draw_cards': draw_cards, 'book_at': book_at, 'hover_book': hover_book,
        'set_book_hover': set_book_hover, 'animate_books': animate_books,
        'click_book': click_book, 'book_menu': book_menu, 'toggle_work_flag': toggle_work_flag,
    }.items():
        setattr(App, name, method)
