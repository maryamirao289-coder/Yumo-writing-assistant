import json
import threading
from pathlib import Path
from datetime import date
import webview
from storage import Store, make_id
from services import (
    AIClient,
    DEFAULT_AI,
    protect_secret,
    unprotect_secret,
    decode_document,
)
from contest import TEMPLATES, generate_article, audit_article
from exporters import export_docx, export_pdf, export_text


class Library:
    def __init__(self, path):
        self._db = Store(str(path))
        self._lock = threading.RLock()
        self._jobs = {}
        self._ready = False

    def exit_app(self):
        self._exit = True
        self._window.destroy()

    def _profiles(self):
        db = self._db
        profiles = json.loads(db.get_setting("ai.profiles", "[]"))
        if not profiles:
            profiles = [
                dict(DEFAULT_AI, **json.loads(db.get_setting("ai.settings", "{}")))
            ]
            profiles[0]["id"] = "default"
        for p in profiles:
            p.pop("api_key", None)
        active = db.get_setting("ai.active_profile", "")
        return profiles, next((p for p in profiles if p["id"] == active), profiles[0])

    def request(self, action, data):
        try:
            if action == "ai":
                return dict(value=self._ai(data))
            with self._lock:
                return dict(value=self._dispatch(action, data))
        except Exception as error:
            return dict(error=str(error)[:500] or "操作失败")

    def _dispatch(self, a, d):
        db = self._db
        wid = d.get("wid")
        key = d.get("id")
        if a == "image":
            import base64

            paths = self._window.create_file_dialog(
                webview.FileDialog.OPEN,
                file_types=("图片 (*.png;*.jpg;*.jpeg;*.gif;*.webp)",),
            )
            if not paths:
                return None
            path = Path(paths[0])
            fmt = path.suffix[1:].lower()
            if (
                fmt not in ["png", "jpg", "jpeg", "gif", "webp"]
                or path.stat().st_size > 2_000_000
            ):
                raise ValueError("请选择不超过 2 MB 的 PNG、JPEG、GIF 或 WebP")
            return (
                "data:image/"
                + ("jpeg" if fmt == "jpg" else fmt)
                + ";base64,"
                + base64.b64encode(path.read_bytes()).decode()
            )
        if a == "backup":
            import sqlite3

            path = self._window.create_file_dialog(
                webview.FileDialog.SAVE,
                save_filename="Yumo-" + date.today().isoformat() + ".db",
            )
            if not path:
                return False
            dest = Path(path if isinstance(path, str) else path[0])
            if dest.exists():
                raise ValueError("请使用新文件名以保留已有备份")
            con = sqlite3.connect(dest)
            try:
                db.conn.backup(con)
            finally:
                con.close()
            return True
        if a == "preferences":
            self._ready = True
            return json.loads(db.get_setting("ui2", "{}"))
        if a == "preferencesSave":
            return db.set_setting("ui2", json.dumps(d["prefs"]))
        if a == "replace":
            total = 0
            for row in db.get_documents(wid):
                if row["type"] != "chapter" or (not d["all"] and row["id"] != key):
                    continue
                source = markdown(row["content"])
                n = source.count(d["q"])
                if n and d["q"]:
                    text = source.replace(d["q"], d["r"])
                    db.update_document(
                        row["id"],
                        snapshot_reason="替换前",
                        plain_text=text,
                        content=json.dumps(
                            {"text": text, "tags": {}}, ensure_ascii=False
                        ),
                    )
                    total += n
            return total
        if a == "home":
            return dict(
                works=db.list_works(True),
                ideas=db.list_global_inspirations(),
                prefs={
                    k: json.loads(db.get_setting(k, "[]"))
                    for k in ["works.pinned", "works.favorites"]
                },
                templates=TEMPLATES,
                today=db.conn.execute(
                    "select coalesce(sum(words),0) from daily_stats where date=?",
                    (date.today().isoformat(),),
                ).fetchone()[0],
            )
        if a == "flag":
            name = "works." + d["type"]
            values = set(json.loads(db.get_setting(name, "[]")))
            values.symmetric_difference_update({wid})
            db.set_setting(name, json.dumps(list(values)))
        elif a == "idea":
            key = key or db.create_global_inspiration()["id"]
            db.update_global_inspiration(key, **d["fields"])
        elif a == "dropIdea":
            db.delete_global_inspiration(key)
        elif a == "create":
            work = db.create_work(d["title"], d["description"], d["category"])
            if d["category"] in ["技术文档", "征文模式"]:
                doc = next(
                    x for x in db.get_documents(work["id"]) if x["type"] == "chapter"
                )
                db.update_document(doc["id"], title=d["title"])
            return work["id"]
        elif a == "editWork":
            db.update_work(wid, **d["fields"])
        elif a == "open":
            return dict(
                work=next(w for w in db.list_works(True) if w["id"] == wid),
                docs=db._rows(
                    db.conn.execute(
                        "select id,parent_id,title,word_count,status,type,sort_order,summary,deleted_at from documents where work_id=? order by sort_order,created_at",
                        (wid,),
                    )
                ),
                notes=db.list_notes(wid),
                trend=db.writing_trend(wid),
                stats=db.stats(wid),
                goal=db.get_setting("daily_goal." + wid, "1000"),
                rules=db.get_setting("work.rules." + wid, ""),
                last=db.get_setting("last." + wid, ""),
            )
        elif a == "prefs":
            db.set_setting("work.rules." + wid, d["rules"])
            db.set_setting("daily_goal." + wid, str(max(1, int(d["goal"]))))
        elif a == "doc":
            row = db.conn.execute(
                "select * from documents where id=? and work_id=?", (key, wid)
            ).fetchone()
            if not row:
                raise ValueError("找不到章节")
            db.set_setting("last." + wid, key)
            return dict(
                text=markdown(row["content"]),
                cursor=db.get_setting("cursor2." + key, "0"),
                marks=db.list_annotations(key),
            )
        elif a == "save":
            values = dict(
                title=d["title"] or "未命名", status=d["status"], summary=d["summary"]
            )
            if d["changed"]:
                values.update(
                    content=json.dumps(
                        {"text": d["text"], "tags": {}}, ensure_ascii=False
                    ),
                    plain_text=d["text"],
                )
            db.update_document(key, **values)
            db.set_setting("cursor2." + key, str(d["cursor"]))
        elif a == "add":
            doc = db.create_document(wid, d["type"], d["title"], d.get("parent"))
            if d.get("text"):
                db.update_document(
                    doc["id"],
                    plain_text=d["text"],
                    content=json.dumps(
                        {"text": d["text"], "tags": {}}, ensure_ascii=False
                    ),
                )
            return doc["id"]
        elif a == "trash":
            db.trash_document(key, d["restore"])
        elif a == "move":
            db.reorder_documents(d["updates"])
        elif a == "rename":
            db.update_document(key, title=d["title"])
        elif a == "note":
            key = key or db.create_note(wid, d["type"], d["title"])["id"]
            db.update_note(
                key,
                title=d["title"],
                content=d["content"],
                tags=d["tags"],
                linked_document_id=d.get("link"),
            )
        elif a == "dropNote":
            db.delete_note(key)
        elif a == "mark":
            db.create_annotation(
                key,
                d["type"],
                str(d["start"]),
                str(d["end"]),
                d["excerpt"],
                d["content"],
            )
        elif a == "done":
            db.update_annotation(key, done=int(d["done"]))
        elif a == "dropMark":
            db.delete_annotation(key)
        elif a == "marks":
            return db.list_annotations(key)
        elif a == "search":
            return db.search(wid, d["query"])
        elif a == "snapshot":
            db.create_snapshot(key, d["reason"])
        elif a == "history":
            return [
                {**v, "content": markdown(v["content"])} for v in db.list_versions(key)
            ]
        elif a == "restore":
            db.restore_version(key)
        elif a == "profiles":
            profiles, p = self._profiles()
            return dict(
                active=p["id"],
                items=[
                    {
                        **{k: v for k, v in x.items() if k != "api_key_encrypted"},
                        "saved": bool(x.get("api_key_encrypted")),
                    }
                    for x in profiles
                ],
            )
        elif a == "profile":
            profiles, p = self._profiles()
            item = next((x for x in profiles if x["id"] == key), None)
            if not item:
                item = {"id": make_id()}
                profiles.append(item)
            if d.get("remove"):
                if len(profiles) <= 1:
                    raise ValueError("请保留至少一套配置")
                profiles.remove(item)
                item = p if p in profiles else profiles[0]
            else:
                if not d["secret"].strip() and item.get("api_key_encrypted") and item.get("base_url") != d["fields"].get("base_url"):
                    raise ValueError("修改 API 地址后请重新输入密钥")
                if d["secret"].strip():
                    item["api_key_encrypted"] = protect_secret(d["secret"].strip())
                item.update(d["fields"])
            with db.conn:
                db.conn.executemany(
                    "insert or replace into settings values(?,?)",
                    [
                        ("ai.profiles", json.dumps(profiles)),
                        ("ai.active_profile", item["id"]),
                    ],
                )
        elif a == "cancel":
            if key in self._jobs:
                self._jobs[key].set()
        elif a == "check":
            return audit_article(d["text"], d["brief"])
        elif a == "export":
            fmt = d["format"]
            payload = db.export_payload(wid)
            path = self._window.create_file_dialog(
                webview.FileDialog.SAVE, save_filename="羽墨作品." + fmt
            )
            if not path:
                return False
            path = Path(path if isinstance(path, str) else path[0])
            if path.suffix.lower() != "." + fmt:
                path = path.with_suffix("." + fmt)
                if path.exists():
                    raise ValueError("同名目标已存在，请选用其他名称")
            if fmt == "json":
                path.write_text(json.dumps(payload, ensure_ascii=False), "utf8")
            elif fmt == "md":
                path.write_bytes(d["text"].encode("utf8"))
            else:
                {"docx": export_docx, "pdf": export_pdf, "txt": export_text}[fmt](
                    str(path), payload["work"], payload["documents"]
                )
            return True
        elif a == "import":
            paths = self._window.create_file_dialog(
                webview.FileDialog.OPEN, file_types=("文稿 (*.md;*.txt;*.json;*.csv)",)
            )
            if not paths:
                return None
            path = Path(paths[0])
            content = path.read_text("utf-8-sig")
            if path.suffix.lower() == ".json" and not d.get("material"):
                return dict(wid=db.import_payload(json.loads(content)))
            return dict(title=path.stem, text=content)
        else:
            raise ValueError("未知操作")

    def _ai(self, d):
        with self._lock:
            profiles, p = self._profiles()
            settings = dict(DEFAULT_AI, **p)
            settings["api_key"] = unprotect_secret(p.get("api_key_encrypted", ""))
            if not settings["api_key"]:
                raise ValueError("请先在 AI 设置中填写密钥并启用配置")
            settings["style_guide"] += "\n" + d.get("rules", "")
            stop = self._jobs[d["job"]] = threading.Event()
        try:
            if d.get("brief"):
                return generate_article(settings, d["brief"], d["work"], stop)
            answer = AIClient.call(
                settings,
                d["task"],
                d["text"],
                d["instruction"],
                d["context"],
                d["work"],
                d["chapter"],
            )
            return None if stop.is_set() else answer
        finally:
            with self._lock:
                self._jobs.pop(d["job"], None)


def markdown(content):
    data = decode_document(content)
    text = data["text"]
    if not data.get("tags"):
        return text
    lines = text.split("\n")
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line) + 1)

    def index(pos):
        line, col = map(int, pos.split("."))
        return offsets[line - 1] + col

    edits = []
    for tag, (left, right) in {
        "bold": ("**", "**"),
        "italic": ("*", "*"),
        "heading": ("## ", ""),
        "quote": ("> ", ""),
    }.items():
        for start, end in data["tags"].get(tag, []):
            try:
                edits.extend([(index(start), left), (index(end), right)])
            except (ValueError, IndexError):
                continue
    for offset, marker in sorted(edits, reverse=True):
        text = text[:offset] + marker + text[offset:]
    return text
