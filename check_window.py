"""Windows desktop smoke test. Temporary library and loopback AI only."""

import json, tempfile, main, webview, time, threading, traceback
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

calls = []


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["content-length"])))
        assert self.headers["Authorization"] == "Bearer local-only-201"
        assert data["model"] == "mock-201"
        calls.append(self.path)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(
            json.dumps({"choices": [{"message": {"content": "模拟点评"}}]}).encode()
        )

    def log_message(self, *args):
        pass


def exercise():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    start = webview.start
    results = []

    def test():
        w = webview.windows[0]
        js = w.evaluate_js

        def wait(expr):
            for _ in range(100):
                if js(expr):
                    return
                time.sleep(0.08)
            raise AssertionError(expr)

        def click(a, scope="", idx=0):
            js(
                f"""document.querySelectorAll('{scope} [data-a="{a}"]')[{idx}].click()"""
            )
            time.sleep(0.24)

        def submit():
            js("document.querySelector('dialog form').requestSubmit()")
            time.sleep(0.36)

        def fill(k, x):
            js(
                f"""document.querySelector('dialog [name="{k}"]').value={json.dumps(x)}"""
            )

        def put(x):
            js(
                f"""document.querySelector('#paper').value={json.dumps(x)};document.querySelector('#paper').dispatchEvent(new Event('input'))"""
            )

        try:
            wait("!!document.querySelector('[data-a=create]')")
            w.resize(548, 422)
            click("profiles")
            fill("secret", "local-only-201")
            fill("base_url", "http://127.0.0.1:" + str(server.server_port) + "/v1")
            fill("model", "mock-201")
            click("test")
            wait("document.querySelector('output').innerText.includes('连接成功')")
            assert js(
                "document.querySelector('form>footer').getBoundingClientRect().bottom<=innerHeight"
            )
            submit()
            wait("!document.querySelector('dialog').open")
            click("profiles")
            assert js("document.querySelector('dialog').innerText.includes('已保存')")
            assert js("document.querySelector('[name=secret]').value") == ""
            for _ in range(4):
                w.minimize()
                time.sleep(0.22)
                w.restore()
                time.sleep(0.22)
            click("close")
            click("create")
            fill("title", "测试")
            fill("category", "征文模式")
            submit()
            wait("!!document.querySelector('#paper')")
            click("contest")
            fill("主题", "春天")
            click("saveBrief")
            click("close")
            click("left")
            click("notes")
            assert "征文要求" in js("document.querySelector('dialog').innerText")
            click("close")
            click("newdoc")
            fill("title", "第二章")
            submit()
            put("今天今天")
            click("chapter")
            wait("document.querySelector('#paper').value===''")
            click("chapter", "#left", 1)
            wait("document.querySelector('#paper').value==='今天今天'")
            click("right")
            click("ai")
            wait("document.querySelector('dialog').innerText.includes('模拟点评')")
            submit()
            click("panel", "#right", 1)
            click("mark")
            fill("content", "标记")
            submit()
            click("done")
            click("panel", "#right", 2)
            click("snapshot")
            click("panel", "#right", 3)
            wait("document.querySelector('#right').innerText.includes('近七天')")
            click("find")
            fill("q", "今天")
            fill("r", "明天")
            click("nextHit")
            click("oneHit")
            click("close")
            assert js("document.querySelector('#paper').value").count("明天") == 1
            click("preview")
            click("preview")
            click("home")
            for _ in range(5):
                click("open")
                wait("!!document.querySelector('#paper')")
                click("home")
            click("open")
            put("退出前新稿")
            w.minimize()
            time.sleep(0.15)
            results.append(True)
            w.destroy()
        except Exception:
            traceback.print_exc()
            print(js("document.body.innerText.slice(-300)"), flush=True)
            w._js_api._exit = True
            w.destroy()

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        webview.start = lambda **kw: start(test, **kw)
        try:
            main.main(Path(tmp))
        finally:
            webview.start = start
            server.shutdown()
            server.server_close()
        app = main.Library(Path(tmp) / "yumo2.db")
        assert results and len(calls) == 2
        assert (
            app._db.conn.execute(
                "select count(*) from documents where plain_text='退出前新稿'"
            ).fetchone()[0]
            == 1
        )
        assert app.request("profiles", {})["value"]["items"][0]["saved"]
        assert "local-only-201" not in app._db.get_setting("ai.profiles")
        app._db.conn.close()
        print("WINDOW PASS", calls)


if __name__ == "__main__":
    exercise()
