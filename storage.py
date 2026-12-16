from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional


def iso_now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def word_count(text: str) -> int:
    text = re.sub(r"!\[[^\]]*\]\(data:image/[^)]+\)", "", text)
    chinese = len(re.findall(r"[\u3400-\u9fff\uf900-\ufaff]", text))
    western = len(
        re.findall(
            r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*",
            re.sub(r"[\u3400-\u9fff\uf900-\ufaff]", " ", text),
        )
    )
    return chinese + western


def make_id() -> str:
    return str(uuid.uuid4())


class Store:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.execute("PRAGMA busy_timeout=5000")
        self._schema()
        self._extras()

    def _schema(self) -> None:
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS works(
              id TEXT PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
              category TEXT NOT NULL DEFAULT '长篇小说', status TEXT NOT NULL DEFAULT 'active',
              cover_color TEXT NOT NULL DEFAULT '#315f62', created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL, last_opened_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS documents(
              id TEXT PRIMARY KEY, work_id TEXT NOT NULL REFERENCES works(id) ON DELETE CASCADE,
              parent_id TEXT REFERENCES documents(id) ON DELETE CASCADE, type TEXT NOT NULL,
              title TEXT NOT NULL, content TEXT NOT NULL DEFAULT '', plain_text TEXT NOT NULL DEFAULT '',
              status TEXT NOT NULL DEFAULT 'draft', sort_order INTEGER NOT NULL DEFAULT 0,
              word_count INTEGER NOT NULL DEFAULT 0, summary TEXT NOT NULL DEFAULT '',
              created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
            );
            CREATE TABLE IF NOT EXISTS notes(
              id TEXT PRIMARY KEY, work_id TEXT NOT NULL REFERENCES works(id) ON DELETE CASCADE,
              type TEXT NOT NULL, title TEXT NOT NULL, content TEXT NOT NULL DEFAULT '',
              tags TEXT NOT NULL DEFAULT '', linked_document_id TEXT REFERENCES documents(id) ON DELETE SET NULL,
              created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS versions(
              id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
              content TEXT NOT NULL, word_count INTEGER NOT NULL DEFAULT 0,
              reason TEXT NOT NULL DEFAULT '自动版本', created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS daily_stats(
              date TEXT NOT NULL, work_id TEXT NOT NULL REFERENCES works(id) ON DELETE CASCADE,
              words INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(date, work_id)
            );
            CREATE INDEX IF NOT EXISTS idx_docs_work ON documents(work_id, sort_order);
            CREATE INDEX IF NOT EXISTS idx_notes_work ON notes(work_id, type);
            CREATE INDEX IF NOT EXISTS idx_versions_doc ON versions(document_id, created_at DESC);
            """)
        self.conn.commit()

    @staticmethod
    def _rows(cursor: sqlite3.Cursor) -> List[Dict[str, Any]]:
        return [dict(row) for row in cursor.fetchall()]

    def list_works(self, include_archived: bool = False) -> List[Dict[str, Any]]:
        where = "" if include_archived else "WHERE w.status='active'"
        rows = self._rows(self.conn.execute(f"""
            SELECT w.*,
              COALESCE((SELECT SUM(d.word_count) FROM documents d WHERE d.work_id=w.id AND d.type='chapter' AND d.deleted_at IS NULL),0) word_count,
              COALESCE((SELECT COUNT(*) FROM documents d WHERE d.work_id=w.id AND d.type='chapter' AND d.deleted_at IS NULL),0) chapter_count
            FROM works w {where} ORDER BY w.last_opened_at DESC
            """))
        return rows

    def create_work(
        self, title: str, description: str, category: str
    ) -> Dict[str, Any]:
        work_id, volume_id, chapter_id = make_id(), make_id(), make_id()
        now = iso_now()
        colors = ["#315f62", "#73564a", "#415b78", "#6c596e", "#596548"]
        color = colors[len(self.list_works(True)) % len(colors)]
        with self.conn:
            self.conn.execute(
                "INSERT INTO works VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    work_id,
                    title.strip() or "未命名作品",
                    description.strip(),
                    category,
                    "active",
                    color,
                    now,
                    now,
                    now,
                ),
            )
            self.conn.execute(
                "INSERT INTO documents(id,work_id,parent_id,type,title,content,plain_text,status,sort_order,word_count,summary,created_at,updated_at,deleted_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    volume_id,
                    work_id,
                    None,
                    "volume",
                    "第一卷",
                    "",
                    "",
                    "draft",
                    0,
                    0,
                    "",
                    now,
                    now,
                    None,
                ),
            )
            self.conn.execute(
                "INSERT INTO documents(id,work_id,parent_id,type,title,content,plain_text,status,sort_order,word_count,summary,created_at,updated_at,deleted_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    chapter_id,
                    work_id,
                    volume_id,
                    "chapter",
                    "第一章",
                    json.dumps({"text": "", "tags": {}}, ensure_ascii=False),
                    "",
                    "draft",
                    0,
                    0,
                    "",
                    now,
                    now,
                    None,
                ),
            )
            self.conn.execute(
                "INSERT INTO notes(id,work_id,type,title,content,tags,linked_document_id,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (make_id(), work_id, "outline", "故事大纲", "", "", None, now, now),
            )
        return next(w for w in self.list_works(True) if w["id"] == work_id)

    def update_work(self, work_id: str, **values: Any) -> None:
        allowed = {"title", "description", "category", "status", "cover_color"}
        pairs = [(key, value) for key, value in values.items() if key in allowed]
        if not pairs:
            return
        sql = ",".join(f"{key}=?" for key, _ in pairs)
        with self.conn:
            self.conn.execute(
                f"UPDATE works SET {sql},updated_at=?,last_opened_at=? WHERE id=?",
                [v for _, v in pairs] + [iso_now(), iso_now(), work_id],
            )

    def delete_work(self, work_id: str) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM works WHERE id=?", (work_id,))

    def get_documents(
        self, work_id: str, include_deleted: bool = False
    ) -> List[Dict[str, Any]]:
        clause = "" if include_deleted else "AND deleted_at IS NULL"
        return self._rows(
            self.conn.execute(
                f"SELECT * FROM documents WHERE work_id=? {clause} ORDER BY type='volume' DESC,sort_order,created_at",
                (work_id,),
            )
        )

    def create_document(
        self, work_id: str, doc_type: str, title: str, parent_id: Optional[str] = None
    ) -> Dict[str, Any]:
        doc_id, now = make_id(), iso_now()
        max_row = self.conn.execute(
            "SELECT COALESCE(MAX(sort_order),-1) FROM documents WHERE work_id=? AND ((parent_id IS NULL AND ? IS NULL) OR parent_id=?)",
            (work_id, parent_id, parent_id),
        ).fetchone()
        content = (
            json.dumps({"text": "", "tags": {}}, ensure_ascii=False)
            if doc_type == "chapter"
            else ""
        )
        with self.conn:
            self.conn.execute(
                "INSERT INTO documents(id,work_id,parent_id,type,title,content,plain_text,status,sort_order,word_count,summary,created_at,updated_at,deleted_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    doc_id,
                    work_id,
                    parent_id,
                    doc_type,
                    title,
                    content,
                    "",
                    "draft",
                    int(max_row[0]) + 1,
                    0,
                    "",
                    now,
                    now,
                    None,
                ),
            )
        return next(d for d in self.get_documents(work_id, True) if d["id"] == doc_id)

    def update_document(
        self, doc_id: str, snapshot_reason: str = "", **values: Any
    ) -> None:
        current_row = self.conn.execute(
            "SELECT * FROM documents WHERE id=?", (doc_id,)
        ).fetchone()
        if not current_row:
            raise ValueError("文档不存在")
        current = dict(current_row)
        allowed = {
            "title",
            "content",
            "plain_text",
            "status",
            "summary",
            "parent_id",
            "sort_order",
        }
        pairs = [(key, value) for key, value in values.items() if key in allowed]
        if not pairs:
            return
        new_wc = current["word_count"]
        text_changed = (
            "plain_text" in values and values["plain_text"] != current["plain_text"]
        )
        with self.conn:
            if text_changed:
                new_wc = word_count(values["plain_text"])
                if snapshot_reason or self._should_auto_snapshot(doc_id):
                    self._insert_version(
                        doc_id,
                        current["content"],
                        current["word_count"],
                        snapshot_reason or "自动版本",
                    )
                delta = max(0, new_wc - int(current["word_count"]))
                if delta:
                    day = datetime.now().date().isoformat()
                    self.conn.execute(
                        "INSERT INTO daily_stats(date,work_id,words) VALUES(?,?,?) ON CONFLICT(date,work_id) DO UPDATE SET words=words+excluded.words",
                        (day, current["work_id"], delta),
                    )
            sql = ",".join(f"{key}=?" for key, _ in pairs)
            self.conn.execute(
                f"UPDATE documents SET {sql},word_count=?,updated_at=? WHERE id=?",
                [v for _, v in pairs] + [new_wc, iso_now(), doc_id],
            )
            self.conn.execute(
                "UPDATE works SET updated_at=?,last_opened_at=? WHERE id=?",
                (iso_now(), iso_now(), current["work_id"]),
            )

    def reorder_documents(self, updates: List[Dict[str, Any]]) -> None:
        with self.conn:
            for item in updates:
                self.conn.execute(
                    "UPDATE documents SET parent_id=?,sort_order=?,updated_at=? WHERE id=?",
                    (item.get("parent_id"), item["sort_order"], iso_now(), item["id"]),
                )

    def trash_document(self, doc_id: str, restore: bool = False) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE documents SET deleted_at=?,updated_at=? WHERE id=?",
                (None if restore else iso_now(), iso_now(), doc_id),
            )

    def delete_document(self, doc_id: str) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM documents WHERE id=?", (doc_id,))

    def list_notes(self, work_id: str) -> List[Dict[str, Any]]:
        return self._rows(
            self.conn.execute(
                "SELECT * FROM notes WHERE work_id=? ORDER BY type,updated_at DESC",
                (work_id,),
            )
        )

    def create_note(self, work_id: str, note_type: str, title: str) -> Dict[str, Any]:
        note_id, now = make_id(), iso_now()
        with self.conn:
            self.conn.execute(
                "INSERT INTO notes(id,work_id,type,title,content,tags,linked_document_id,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (note_id, work_id, note_type, title, "", "", None, now, now),
            )
        return next(n for n in self.list_notes(work_id) if n["id"] == note_id)

    def update_note(self, note_id: str, **values: Any) -> None:
        allowed = {"title", "content", "tags", "linked_document_id", "type"}
        pairs = [(key, value) for key, value in values.items() if key in allowed]
        if not pairs:
            return
        with self.conn:
            sql = ",".join(f"{key}=?" for key, _ in pairs)
            self.conn.execute(
                f"UPDATE notes SET {sql},updated_at=? WHERE id=?",
                [v for _, v in pairs] + [iso_now(), note_id],
            )

    def delete_note(self, note_id: str) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM notes WHERE id=?", (note_id,))

    def search(self, work_id: str, query: str) -> List[Dict[str, Any]]:
        needle = f"%{query.strip()}%"
        if not query.strip():
            return []
        results: List[Dict[str, Any]] = []
        for row in self.conn.execute(
            "SELECT id,title,type,plain_text FROM documents WHERE work_id=? AND deleted_at IS NULL AND type='chapter' AND (title LIKE ? OR plain_text LIKE ?) LIMIT 40",
            (work_id, needle, needle),
        ):
            results.append(
                {
                    "id": row["id"],
                    "kind": "document",
                    "title": row["title"],
                    "type": row["type"],
                    "excerpt": self._excerpt(row["plain_text"], query),
                }
            )
        for row in self.conn.execute(
            "SELECT id,title,type,content FROM notes WHERE work_id=? AND (title LIKE ? OR content LIKE ? OR tags LIKE ?) LIMIT 40",
            (work_id, needle, needle, needle),
        ):
            results.append(
                {
                    "id": row["id"],
                    "kind": "note",
                    "title": row["title"],
                    "type": row["type"],
                    "excerpt": self._excerpt(row["content"], query),
                }
            )
        return results

    @staticmethod
    def _excerpt(text: str, query: str) -> str:
        clean = re.sub(r"\s+", " ", text)
        at = clean.lower().find(query.lower())
        start = max(0, at - 30) if at >= 0 else 0
        result = clean[start : start + 100]
        return (
            ("…" if start else "") + result + ("…" if len(clean) > start + 100 else "")
        )

    def create_snapshot(self, doc_id: str, reason: str = "手动快照") -> None:
        row = self.conn.execute(
            "SELECT content,word_count FROM documents WHERE id=?", (doc_id,)
        ).fetchone()
        if not row:
            raise ValueError("文档不存在")
        with self.conn:
            self._insert_version(doc_id, row["content"], row["word_count"], reason)

    def _insert_version(
        self, doc_id: str, content: str, count: int, reason: str
    ) -> None:
        self.conn.execute(
            "INSERT INTO versions(id,document_id,content,word_count,reason,created_at) VALUES(?,?,?,?,?,?)",
            (make_id(), doc_id, content, count, reason, iso_now()),
        )

    def _should_auto_snapshot(self, doc_id: str) -> bool:
        row = self.conn.execute(
            "SELECT created_at FROM versions WHERE document_id=? ORDER BY created_at DESC LIMIT 1",
            (doc_id,),
        ).fetchone()
        if not row:
            return True
        try:
            return datetime.fromisoformat(row[0]) < datetime.now() - timedelta(
                minutes=5
            )
        except ValueError:
            return True

    def list_versions(self, doc_id: str) -> List[Dict[str, Any]]:
        return self._rows(
            self.conn.execute(
                "SELECT * FROM versions WHERE document_id=? ORDER BY created_at DESC LIMIT 100",
                (doc_id,),
            )
        )

    def restore_version(self, version_id: str) -> None:
        version = self.conn.execute(
            "SELECT * FROM versions WHERE id=?", (version_id,)
        ).fetchone()
        if not version:
            raise ValueError("版本不存在")
        doc = self.conn.execute(
            "SELECT * FROM documents WHERE id=?", (version["document_id"],)
        ).fetchone()
        if not doc:
            raise ValueError("文档不存在")
        try:
            text = json.loads(version["content"]).get("text", "")
        except (json.JSONDecodeError, AttributeError):
            text = version["content"]
        with self.conn:
            self._insert_version(
                doc["id"], doc["content"], doc["word_count"], "恢复前自动快照"
            )
            self.conn.execute(
                "UPDATE documents SET content=?,plain_text=?,word_count=?,updated_at=? WHERE id=?",
                (version["content"], text, word_count(text), iso_now(), doc["id"]),
            )

    def stats(self, work_id: str) -> Dict[str, int]:
        row = self.conn.execute(
            "SELECT COALESCE(SUM(word_count),0),COALESCE(SUM(CASE WHEN status='final' THEN 1 ELSE 0 END),0),COUNT(*) FROM documents WHERE work_id=? AND type='chapter' AND deleted_at IS NULL",
            (work_id,),
        ).fetchone()
        today = self.conn.execute(
            "SELECT words FROM daily_stats WHERE work_id=? AND date=?",
            (work_id, datetime.now().date().isoformat()),
        ).fetchone()
        return {
            "today": int(today[0]) if today else 0,
            "total": int(row[0]),
            "final": int(row[1]),
            "chapters": int(row[2]),
        }

    def get_setting(self, key: str, default: str = "") -> str:
        row = self.conn.execute(
            "SELECT value FROM settings WHERE key=?", (key,)
        ).fetchone()
        return row[0] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )

    def export_payload(self, work_id: str) -> Dict[str, Any]:
        work = next((w for w in self.list_works(True) if w["id"] == work_id), None)
        if not work:
            raise ValueError("作品不存在")
        return {
            "format": "yumo-backup",
            "version": 2,
            "annotations": self._rows(
                self.conn.execute(
                    "SELECT a.* FROM annotations a JOIN documents d ON a.document_id=d.id WHERE d.work_id=?",
                    (work_id,),
                )
            ),
            "rules": self.get_setting("work.rules." + work_id, ""),
            "goal": self.get_setting("daily_goal." + work_id, "1000"),
            "exported_at": iso_now(),
            "work": work,
            "documents": self.get_documents(work_id, True),
            "notes": self.list_notes(work_id),
        }

    def import_payload(self, payload: Dict[str, Any]) -> str:
        if payload.get("format") != "yumo-backup" or not isinstance(
            payload.get("documents"), list
        ):
            raise ValueError("不是有效的羽墨备份")
        work_id, now = make_id(), iso_now()
        mapping = {str(doc["id"]): make_id() for doc in payload["documents"]}
        work = payload["work"]
        with self.conn:
            self.conn.execute(
                "INSERT INTO works VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    work_id,
                    f"{work.get('title','未命名')}（导入）",
                    work.get("description", ""),
                    work.get("category", "长篇小说"),
                    "active",
                    work.get("cover_color", "#315f62"),
                    now,
                    now,
                    now,
                ),
            )
            for doc in sorted(
                payload["documents"], key=lambda x: x["type"] != "volume"
            ):
                self.conn.execute(
                    "INSERT INTO documents(id,work_id,parent_id,type,title,content,plain_text,status,sort_order,word_count,summary,created_at,updated_at,deleted_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        mapping[str(doc["id"])],
                        work_id,
                        (
                            mapping.get(str(doc.get("parent_id")))
                            if doc.get("parent_id")
                            else None
                        ),
                        doc["type"],
                        doc["title"],
                        doc.get("content", ""),
                        doc.get("plain_text", ""),
                        doc.get("status", "draft"),
                        doc.get("sort_order", 0),
                        doc.get("word_count", 0),
                        doc.get("summary", ""),
                        now,
                        now,
                        doc.get("deleted_at"),
                    ),
                )
            for note in payload.get("notes", []):
                self.conn.execute(
                    "INSERT INTO notes(id,work_id,type,title,content,tags,linked_document_id,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
                    (
                        make_id(),
                        work_id,
                        note["type"],
                        note["title"],
                        note.get("content", ""),
                        note.get("tags", ""),
                        (
                            mapping.get(str(note.get("linked_document_id")))
                            if note.get("linked_document_id")
                            else None
                        ),
                        now,
                        now,
                    ),
                )
            for mark in payload.get("annotations", []):
                self.conn.execute(
                    "INSERT INTO annotations VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (
                        make_id(),
                        mapping[mark["document_id"]],
                        mark["kind"],
                        mark["start_index"],
                        mark["end_index"],
                        mark["excerpt"],
                        mark["content"],
                        int(mark["done"]),
                        now,
                        now,
                    ),
                )
            for name, field in [("daily_goal.", "goal"), ("work.rules.", "rules")]:
                if field in payload:
                    self.conn.execute(
                        "INSERT INTO settings VALUES(?,?)",
                        (name + work_id, str(payload[field])),
                    )
        return work_id

    def _extras(self: Store) -> None:
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS pending_drafts(
              document_id TEXT PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
              content TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS global_inspirations(
              id TEXT PRIMARY KEY, title TEXT NOT NULL, content TEXT NOT NULL DEFAULT '',
              tags TEXT NOT NULL DEFAULT '', favorite INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS annotations(
              id TEXT PRIMARY KEY,
              document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
              kind TEXT NOT NULL DEFAULT 'comment', start_index TEXT NOT NULL DEFAULT '',
              end_index TEXT NOT NULL DEFAULT '', excerpt TEXT NOT NULL DEFAULT '',
              content TEXT NOT NULL DEFAULT '', done INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_annotations_document ON annotations(document_id, done, created_at);
            """)
        self.conn.commit()

    def list_global_inspirations(self: Store) -> List[Dict[str, Any]]:
        return self._rows(
            self.conn.execute(
                "SELECT * FROM global_inspirations ORDER BY favorite DESC, updated_at DESC"
            )
        )

    def create_global_inspiration(self: Store, title: str = "新灵感") -> Dict[str, Any]:
        item_id, now = make_id(), iso_now()
        with self.conn:
            self.conn.execute(
                "INSERT INTO global_inspirations(id,title,content,tags,favorite,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                (item_id, title, "", "", 0, now, now),
            )
        return next(
            item for item in self.list_global_inspirations() if item["id"] == item_id
        )

    def update_global_inspiration(self: Store, item_id: str, **values: Any) -> None:
        allowed = {"title", "content", "tags", "favorite"}
        pairs = [(key, value) for key, value in values.items() if key in allowed]
        if not pairs:
            return
        with self.conn:
            sql = ",".join(f"{key}=?" for key, _ in pairs)
            self.conn.execute(
                f"UPDATE global_inspirations SET {sql},updated_at=? WHERE id=?",
                [value for _, value in pairs] + [iso_now(), item_id],
            )

    def delete_global_inspiration(self: Store, item_id: str) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM global_inspirations WHERE id=?", (item_id,))

    def list_annotations(self: Store, document_id: str) -> List[Dict[str, Any]]:
        return self._rows(
            self.conn.execute(
                "SELECT * FROM annotations WHERE document_id=? ORDER BY done,created_at DESC",
                (document_id,),
            )
        )

    def create_annotation(
        self: Store,
        document_id: str,
        kind: str,
        start_index: str,
        end_index: str,
        excerpt: str,
        content: str,
    ) -> Dict[str, Any]:
        item_id, now = make_id(), iso_now()
        with self.conn:
            self.conn.execute(
                "INSERT INTO annotations(id,document_id,kind,start_index,end_index,excerpt,content,done,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    item_id,
                    document_id,
                    kind,
                    start_index,
                    end_index,
                    excerpt,
                    content,
                    0,
                    now,
                    now,
                ),
            )
        return next(
            item for item in self.list_annotations(document_id) if item["id"] == item_id
        )

    def update_annotation(self: Store, item_id: str, **values: Any) -> None:
        allowed = {"start_index", "end_index", "excerpt", "content", "done"}
        pairs = [(key, value) for key, value in values.items() if key in allowed]
        if not pairs:
            return
        with self.conn:
            sql = ",".join(f"{key}=?" for key, _ in pairs)
            self.conn.execute(
                f"UPDATE annotations SET {sql},updated_at=? WHERE id=?",
                [value for _, value in pairs] + [iso_now(), item_id],
            )

    def delete_annotation(self: Store, item_id: str) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM annotations WHERE id=?", (item_id,))

    def writing_trend(self: Store, work_id: str, days: int = 7) -> List[Dict[str, Any]]:
        start = (datetime.now().date() - timedelta(days=days - 1)).isoformat()
        rows = {
            row["date"]: int(row["words"])
            for row in self.conn.execute(
                "SELECT date,words FROM daily_stats WHERE work_id=? AND date>=?",
                (work_id, start),
            )
        }
        result = []
        for offset in range(days - 1, -1, -1):
            day = (datetime.now().date() - timedelta(days=offset)).isoformat()
            result.append({"date": day, "words": rows.get(day, 0)})
        return result
