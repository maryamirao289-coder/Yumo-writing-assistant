from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from typing import Any, Dict, List

from storage import Store, iso_now, make_id


def install_storage_enhancements() -> None:
    original_schema = Store._schema

    def enhanced_schema(self: Store) -> None:
        original_schema(self)
        self.conn.executescript(
            """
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
            """
        )
        self.conn.commit()

    def list_global_inspirations(self: Store) -> List[Dict[str, Any]]:
        return self._rows(self.conn.execute("SELECT * FROM global_inspirations ORDER BY favorite DESC, updated_at DESC"))

    def create_global_inspiration(self: Store, title: str = "新灵感") -> Dict[str, Any]:
        item_id, now = make_id(), iso_now()
        with self.conn:
            self.conn.execute(
                "INSERT INTO global_inspirations(id,title,content,tags,favorite,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                (item_id, title, "", "", 0, now, now),
            )
        return next(item for item in self.list_global_inspirations() if item["id"] == item_id)

    def update_global_inspiration(self: Store, item_id: str, **values: Any) -> None:
        allowed = {"title", "content", "tags", "favorite"}
        pairs = [(key, value) for key, value in values.items() if key in allowed]
        if not pairs:
            return
        with self.conn:
            sql = ",".join(f"{key}=?" for key, _ in pairs)
            self.conn.execute(f"UPDATE global_inspirations SET {sql},updated_at=? WHERE id=?", [value for _, value in pairs] + [iso_now(), item_id])

    def delete_global_inspiration(self: Store, item_id: str) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM global_inspirations WHERE id=?", (item_id,))

    def list_annotations(self: Store, document_id: str) -> List[Dict[str, Any]]:
        return self._rows(self.conn.execute("SELECT * FROM annotations WHERE document_id=? ORDER BY done,created_at DESC", (document_id,)))

    def create_annotation(self: Store, document_id: str, kind: str, start_index: str, end_index: str, excerpt: str, content: str) -> Dict[str, Any]:
        item_id, now = make_id(), iso_now()
        with self.conn:
            self.conn.execute(
                "INSERT INTO annotations(id,document_id,kind,start_index,end_index,excerpt,content,done,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (item_id, document_id, kind, start_index, end_index, excerpt, content, 0, now, now),
            )
        return next(item for item in self.list_annotations(document_id) if item["id"] == item_id)

    def update_annotation(self: Store, item_id: str, **values: Any) -> None:
        allowed = {"start_index", "end_index", "excerpt", "content", "done"}
        pairs = [(key, value) for key, value in values.items() if key in allowed]
        if not pairs:
            return
        with self.conn:
            sql = ",".join(f"{key}=?" for key, _ in pairs)
            self.conn.execute(f"UPDATE annotations SET {sql},updated_at=? WHERE id=?", [value for _, value in pairs] + [iso_now(), item_id])

    def delete_annotation(self: Store, item_id: str) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM annotations WHERE id=?", (item_id,))

    def writing_trend(self: Store, work_id: str, days: int = 7) -> List[Dict[str, Any]]:
        start = (datetime.now().date() - timedelta(days=days - 1)).isoformat()
        rows = {row["date"]: int(row["words"]) for row in self.conn.execute("SELECT date,words FROM daily_stats WHERE work_id=? AND date>=?", (work_id, start))}
        result = []
        for offset in range(days - 1, -1, -1):
            day = (datetime.now().date() - timedelta(days=offset)).isoformat()
            result.append({"date": day, "words": rows.get(day, 0)})
        return result

    Store._schema = enhanced_schema
    Store.list_global_inspirations = list_global_inspirations
    Store.create_global_inspiration = create_global_inspiration
    Store.update_global_inspiration = update_global_inspiration
    Store.delete_global_inspiration = delete_global_inspiration
    Store.list_annotations = list_annotations
    Store.create_annotation = create_annotation
    Store.update_annotation = update_annotation
    Store.delete_annotation = delete_annotation
    Store.writing_trend = writing_trend

