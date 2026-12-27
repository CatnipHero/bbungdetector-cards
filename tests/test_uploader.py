"""가짜 인스타그램·GitHub 서버를 띄워 uploader.py를 실제 명령처럼 돌려 본다."""
import base64
import json
import os
import subprocess
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from nacl import public
from PIL import Image

SCRIPT = Path(__file__).parent.parent / "uploader.py"
TOKEN, PAT, DAY = "SECRET-IG-TOKEN", "SECRET-PAT", "2027-01-20"


class Fake:
    def __init__(self):
        self.containers, self.live, self.calls = {}, [], []
        self.publish_mode = "ok"
        self.status = "FINISHED"
        self.key = public.PrivateKey.generate()
        self.stored = None
        self.fail_key = False
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, code, obj):
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def handle_any(self):
                url = urllib.parse.urlsplit(self.path)
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
                q = dict(urllib.parse.parse_qsl(url.query))
                self.reply(*fake.answer(self.command, url.path, q, body, self.headers))

            do_GET = do_POST = do_PUT = handle_any

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def answer(self, method, path, q, body, headers):
        self.calls.append((method, path))
        if path == "/refresh_access_token":
            if q["access_token"] != TOKEN:
                return 400, {"error": {"code": 190, "message": f"bad {q['access_token']}"}}
            return 200, {"access_token": "NEW-TOKEN", "expires_in": 5183944}
        if path.endswith("/actions/secrets/public-key"):
            if self.fail_key:
                return 403, {"message": "no access"}
            return 200, {"key_id": "k1", "key": base64.b64encode(bytes(self.key.public_key)).decode()}
        if path.endswith("/actions/secrets/IG_TOKEN"):
            self.stored = json.loads(body)
            return 201, {}
        if headers.get("Authorization") != f"Bearer {TOKEN}":
            return 401, {"error": {"code": 190, "message": f"Invalid token {headers.get('Authorization')}"}}
        p = path.removeprefix("/v26.0/")
        form = dict(urllib.parse.parse_qsl(body))
        if p == "me/media" and method == "GET":
            return 200, {"data": self.live}
        if p == "me/media":
            cid = str(len(self.containers) + 100)
            self.containers[cid] = form
            return 200, {"id": cid}
        if p == "me/media_publish":
            caption = self.containers[form["creation_id"]]["caption"]
            if self.publish_mode in ("ok", "lost"):
                self.live.append({"id": "900", "caption": caption, "permalink": "https://insta/p/900"})
            return (200, {"id": "900"}) if self.publish_mode == "ok" else (500, {"error": {"code": 2, "message": "x"}})
        if p in self.containers:
            return 200, {"status_code": self.status}
        return 200, {"permalink": "https://insta/p/900"}

    def published(self):
        return sum(p.endswith("media_publish") for _, p in self.calls)


@pytest.fixture
def fake():
    f = Fake()
    yield f
    f.server.shutdown()


@pytest.fixture
def root(tmp_path):
    folder = tmp_path / "posts" / DAY
    folder.mkdir(parents=True)
    for n in range(1, 9):
        Image.new("RGB", (1080, 1350), (n * 20, 0, 0)).save(folder / f"{n}.jpg")
    write(tmp_path, {"caption": "진짜일까 뻥일까? #뻥판독기", "alts": [f"설명 {n}" for n in range(1, 9)]})
    return tmp_path


def write(root, post):
    (root / "posts" / DAY / "post.json").write_text(json.dumps(post), encoding="utf-8")


def go(fake, root, command="run", **extra):
    env = {**os.environ, "IG_API": fake.url, "GITHUB_API_URL": fake.url, "POSTS_ROOT": str(root),
           "IG_TOKEN": TOKEN, "SECRETS_PAT": PAT, "GITHUB_REPOSITORY": "me/cards", "GITHUB_SHA": "abc",
           "POST_DATE": DAY, "POLL_SECONDS": "0", "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1", **extra}
    env.pop("GITHUB_ACTIONS", None)
    r = subprocess.run([sys.executable, str(SCRIPT), command], env=env, capture_output=True, text=True)
    out = r.stdout + r.stderr
    assert "Traceback" not in out, out
    assert TOKEN not in out and PAT not in out and "NEW-TOKEN" not in out
    return r.returncode, out


def test_practice_never_publishes(fake, root):
    code, out = go(fake, root)
    assert code == 0 and "연습 성공" in out
    assert fake.published() == 0 and not (root / "published.json").exists()


def test_publishes_in_order_once(fake, root):
    assert go(fake, root, AUTO_PUBLISH="on")[0] == 0
    kids = [c for c in fake.containers.values() if "image_url" in c]
    assert [k["alt_text"] for k in kids] == [f"설명 {n}" for n in range(1, 9)]
    assert kids[0]["image_url"] == f"https://raw.githubusercontent.com/me/cards/abc/posts/{DAY}/1.jpg"
    parent = [c for c in fake.containers.values() if c.get("media_type") == "CAROUSEL"][0]
    assert parent["children"].split(",") == [str(n) for n in range(100, 108)]
    assert json.loads((root / "published.json").read_text())[DAY]["permalink"] == "https://insta/p/900"
    assert go(fake, root, AUTO_PUBLISH="on")[0] == 0
    assert fake.published() == 1


def test_lost_record_does_not_post_twice(fake, root):
    go(fake, root, AUTO_PUBLISH="on")
    (root / "published.json").unlink()
    assert go(fake, root, AUTO_PUBLISH="on")[0] == 0
    assert fake.published() == 1 and (root / "published.json").exists()


def test_error_reply_but_actually_posted(fake, root):
    fake.publish_mode = "lost"
    assert go(fake, root, AUTO_PUBLISH="on")[0] == 0
    assert fake.published() == 1 and (root / "published.json").exists()


def test_real_publish_failure_stops(fake, root):
    fake.publish_mode = "fail"
    assert go(fake, root, AUTO_PUBLISH="on")[0] == 1
    assert fake.published() == 1 and not (root / "published.json").exists()


def test_processing_error_stops(fake, root):
    fake.status = "ERROR"
    assert go(fake, root, AUTO_PUBLISH="on")[0] == 1
    assert fake.published() == 0


def test_hold_and_missing_day(fake, root):
    write(root, {"caption": "a", "alts": ["x"] * 8, "hold": True})
    assert "보류" in go(fake, root, AUTO_PUBLISH="on")[1]
    assert go(fake, root, AUTO_PUBLISH="on", POST_DATE="2027-01-21")[0] == 1
    assert go(fake, root, POST_DATE="2027-01-21")[0] == 0
    assert fake.published() == 0


def test_bad_posts_are_caught_offline(fake, root):
    folder = root / "posts" / DAY
    assert go(fake, root, "check")[0] == 0
    Image.new("RGB", (1080, 1350)).save(folder / "3.jpg", format="PNG")
    Image.new("RGB", (1080, 1080)).save(folder / "4.jpg")
    write(root, {"caption": "가" * 2201, "alts": ["x"] * 7})
    code, out = go(fake, root, "check")
    assert code == 1
    for text in ("PNG", "크기가 서로 다르다", "2200자", "설명이 하나씩"):
        assert text in out
    assert fake.calls == []


def test_bad_token_is_not_printed(fake, root):
    code, out = go(fake, root, IG_TOKEN="WRONG-TOKEN")
    assert code == 1 and "WRONG-TOKEN" not in out and "401" in out


def test_refresh_stores_sealed_token(fake, root):
    assert go(fake, root, "refresh")[0] == 0
    sealed = base64.b64decode(fake.stored["encrypted_value"])
    assert public.SealedBox(fake.key).decrypt(sealed) == b"NEW-TOKEN"


def test_refresh_checks_github_first(fake, root):
    fake.fail_key = True
    assert go(fake, root, "refresh")[0] == 1
    assert ("GET", "/refresh_access_token") not in fake.calls
