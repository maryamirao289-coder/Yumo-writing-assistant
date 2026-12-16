import json, zipfile, unittest, tempfile
from pathlib import Path
from unittest.mock import Mock, patch
from bridge import Library


class Audit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.lib = Library(self.dir / "test.db")
        self.addCleanup(self.lib._db.conn.close)
        self.lib._window = Mock()
        self.d = {}
        self.d["wid"] = self.call(
            "create", title="书", description="", category="技术文档"
        )
        self.d["id"] = next(
            x["id"] for x in self.call("open")["docs"] if x["type"] == "chapter"
        )
        self.call(
            "save",
            text="# 你好\n\n正文",
            cursor=2,
            status="draft",
            title="甲",
            summary="摘要",
            changed=True,
        )

    def call(self, a, **kw):
        r = self.lib.request(a, {**self.d, **kw})
        self.assertNotIn("error", r)
        return r["value"]

    def test_all_exports(self):
        for fmt in ("md", "json", "txt", "docx", "pdf"):
            with self.subTest(format=fmt):
                f = self.dir / ("作品." + fmt)
                self.lib._window.create_file_dialog.return_value = str(f)
                self.assertTrue(
                    self.call("export", format=fmt, text=self.call("doc")["text"])
                )
                self.assertTrue(f.stat().st_size)
                if fmt == "docx":
                    with zipfile.ZipFile(f) as z:
                        self.assertIn("正文", z.read("word/document.xml").decode())
                elif fmt == "pdf":
                    self.assertTrue(f.read_bytes().startswith(b"%PDF"))
                else:
                    self.assertIn("正文", f.read_text("utf-8-sig"))

    def test_roundtrip(self):
        self.call("mark", start=0, end=2, type="todo", content="改", excerpt="标题")
        self.call(
            "note", id=None, type="character", content="配角", tags="旧", title="人"
        )
        key = next(n["id"] for n in self.call("open")["notes"] if n["title"] == "人")
        self.call("note", id=key, type="setting", content="配角", tags="新", title="人")
        self.call("prefs", rules="简练", goal="777")
        payload = self.lib._db.export_payload(self.d["wid"])
        payload["documents"].reverse()
        w = self.lib._db.import_payload(payload)
        b = self.call("open", wid=w)
        self.assertEqual(
            [
                b["goal"],
                b["rules"],
                next(n["type"] for n in b["notes"] if n["title"] == "人"),
            ],
            ["777", "简练", "setting"],
        )
        doc = next(x for x in b["docs"] if x["type"] == "chapter")
        self.assertEqual(
            self.call("doc", wid=w, id=doc["id"])["marks"][0]["content"], "改"
        )

    def test_library(self):
        self.call("flag", type="favorites")
        self.call("flag", type="pinned")
        for values in self.call("home")["prefs"].values():
            self.assertIn(self.d["wid"], values)
        self.call(
            "idea", id=None, fields={"title": "思路", "content": "一", "tags": "甲"}
        )
        self.assertTrue(self.call("home")["ideas"])
        self.call("dropIdea", id=self.call("home")["ideas"][0]["id"])
        self.assertFalse(self.call("home")["ideas"])
        self.assertIn(
            "error", self.lib.request("deleteWork", dict(self.d, confirm="书"))
        )
        self.call("editWork", fields={"status": "archived"})
        self.call("deleteWork", confirm="书")
        self.assertFalse(self.call("home")["works"])

    def test_chapters(self):
        v = self.call("add", title="新卷", type="volume")
        self.call("move", updates=[dict(id=self.d["id"], parent_id=v, sort_order=0)])
        self.call("cursor", cursor=5)
        self.assertEqual(int(self.call("doc")["cursor"]), 5)
        self.assertEqual(self.call("search", query="正文")[0]["title"], "甲")
        self.call("snapshot", reason="手动")
        item = self.call("history", light=True)[0]
        self.assertNotIn("content", item)
        self.assertIn("正文", self.call("versionText", id=item["id"]))
        self.assertEqual(self.call("replace", q="正文", r="新稿", all=False), 1)
        self.call("restore", id=item["id"])
        self.assertIn("正文", self.call("doc")["text"])

    def test_crash_recovery(self):
        self.call("draft", text="模拟中断时未保存的正文")
        self.lib._recover_drafts()
        self.assertTrue(self.call("doc")["recovery"])
        self.assertIn("正文", self.call("doc")["text"])
        v = next(x for x in self.call("history") if x["reason"] == "异常退出草稿")
        self.call("restore", id=v["id"])
        self.assertEqual(self.call("doc")["text"], "模拟中断时未保存的正文")

    def test_slow_ai_does_not_block_close(self):
        import threading

        self.call("profile", id="default", fields={"name": "甲"}, secret="key")
        entered = threading.Event()
        release = threading.Event()

        def slow(*a):
            entered.set()
            release.wait(5)
            return "ok"

        with patch("bridge.AIClient.call", side_effect=slow):
            t = threading.Thread(
                target=self.lib.request,
                args=(
                    "ai",
                    dict(
                        job="slow",
                        task="综合点评",
                        text="a",
                        instruction="",
                        context="",
                        work="",
                        chapter="",
                    ),
                ),
            )
            t.start()
            try:
                self.assertTrue(entered.wait(2))
                self.assertTrue(self.call("home")["works"])
                self.lib._exit = True
                t.join(1)
                self.assertFalse(t.is_alive())
            finally:
                release.set()

    def test_keys(self):
        fields = dict(base_url="https://a.invalid", model="mock", name="甲")
        self.call("profile", id=None, fields=fields, secret="local-key")
        key = self.call("profiles")["active"]
        self.call("profile", id=key, fields=fields, secret="")
        self.assertIn(
            "error",
            self.lib.request(
                "profile",
                dict(
                    id=key, fields=dict(fields, base_url="https://b.invalid"), secret=""
                ),
            ),
        )
        self.assertNotIn("local-key", json.dumps(self.call("profiles")))
        self.assertNotIn("local-key", self.lib._db.get_setting("ai.profiles"))
        with patch("bridge.AIClient.call", return_value="OK") as client:
            self.call(
                "ai",
                job="a",
                task="综合点评",
                text="正文",
                instruction="",
                context="",
                work="作品",
                chapter="章",
            )
            self.assertEqual(client.call_args.args[0]["api_key"], "local-key")
        self.call("profile", id=key, remove=True)
        self.assertNotEqual(self.call("profiles")["active"], key)
