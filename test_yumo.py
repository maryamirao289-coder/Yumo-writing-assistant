import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from main import database
from bridge import Library
from storage import Store


class Workflow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        old = Store(str(folder / "yumo.db"))
        self.wid = old.create_work("迁移", "", "长篇小说")["id"]
        self.doc = old.get_documents(self.wid)[1]["id"]
        old.update_document(
            self.doc,
            content=json.dumps(dict(text="旧稿", tags={"bold": [["1.0", "1.2"]]})),
            plain_text="旧稿",
        )
        old.conn.close()
        self.app = Library(database(folder))
        self.addCleanup(self.app._db.conn.close)
        self.folder = folder

    def call(self, a, **data):
        result = self.app.request(a, {"wid": self.wid, "id": self.doc, **data})
        self.assertNotIn("error", result)
        return result["value"]

    def test_restore(self):
        self.assertEqual(self.call("doc")["text"], "**旧稿**")
        self.call("replace", q="旧", r="新", all=True)
        self.assertEqual(self.call("doc")["text"], "**新稿**")
        version = next(v for v in self.call("history") if v["reason"] == "替换前")
        self.call("restore", id=version["id"])
        self.assertEqual(self.call("doc")["text"], "**旧稿**")
        old = Store(str(self.folder / "yumo.db"))
        self.assertEqual(old.get_documents(self.wid)[1]["plain_text"], "旧稿")
        self.assertEqual(len(old.list_versions(self.doc)), 1)
        old.conn.close()

    def test_backup(self):
        self.call("mark", type="todo", start=0, end=1, excerpt="旧", content="检查")
        self.call("idea", id=None, fields={"title": "小记"})
        self.app._window = unittest.mock.Mock()
        dest = self.folder / "copy.db"
        self.app._window.create_file_dialog.return_value = str(dest)
        self.call("backup")
        db = Store(str(dest))
        self.assertEqual(db.list_annotations(self.doc)[0]["content"], "检查")
        self.assertEqual(db.list_global_inspirations()[0]["title"], "小记")
        db.conn.close()

    def test_ai(self):
        self.call(
            "profile", id="default", secret="test-key-only", fields={"name": "demo"}
        )
        self.assertNotIn("test-key-only", json.dumps(self.call("profiles")))
        self.assertNotIn("test-key-only", self.app._db.get_setting("ai.profiles"))
        with patch(
            "bridge.AIClient.call", side_effect=["雪", "春天的风吹过田野"]
        ) as mock:
            answer = self.call(
                "ai",
                job="test",
                work="征文",
                brief={
                    "主题": "春天",
                    "最少字数": "4",
                    "最多字数": "20",
                    "必含关键词": "春天",
                    "禁用词": "雪",
                },
            )
            self.assertEqual(answer[2], [])
            self.assertEqual(mock.call_count, 2)
            self.assertEqual(mock.call_args.args[0]["api_key"], "test-key-only")

    def test_large(self):
        for i in range(120):
            self.call("add", title=str(i), type="chapter")
        state = self.call("open")
        self.assertEqual(state["stats"]["chapters"], 121)
        self.assertNotIn("content", state["docs"][1])
        self.call("trash", restore=False)
        self.assertEqual(self.call("open")["stats"]["chapters"], 120)
        self.call("trash", restore=True)
        self.assertEqual(self.call("open")["stats"]["chapters"], 121)
