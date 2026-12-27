"""뻥 판독기 카드 묶음을 인스타그램 공식 API로 올린다.

  python uploader.py check            모든 게시물 폴더의 형식만 검사한다 (인터넷 안 씀)
  python uploader.py run              오늘 것을 처리한다. AUTO_PUBLISH=on 일 때만 실제로 올린다
  python uploader.py refresh          접속 토큰을 새로 받아 GitHub 비밀값에 다시 넣는다

게시물 하나는 posts/2027-01-04/ 폴더 하나다.
  1.jpg ... 8.jpg, post.json = {"caption": "...", "alts": ["1번 사진 설명", ...]}
  post.json에 "hold": true 를 넣으면 올리지 않는다.
"""
import base64
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image

ROOT = Path(os.environ.get("POSTS_ROOT", Path(__file__).parent))
IG = os.environ.get("IG_API", "https://graph.instagram.com")
VERSION = "v26.0"
GH = os.environ.get("GITHUB_API_URL", "https://api.github.com")
RAW = "https://raw.githubusercontent.com"
KST = dt.timezone(dt.timedelta(hours=9))
POLL_SECONDS = float(os.environ.get("POLL_SECONDS", "15"))
MAX_BYTES = 8 * 1024 * 1024


class Problem(Exception):
    """사람이 봐야 하는 문제. 메시지에 토큰이 들어가지 않는다."""


def today():
    return os.environ.get("POST_DATE") or dt.datetime.now(KST).date().isoformat()


def request(method, url, params=None, headers=None, body=None):
    """실패해도 주소나 토큰을 메시지에 넣지 않는다. 주소에 토큰이 들어갈 수 있기 때문이다."""
    data = None
    headers = dict(headers or {})
    if method == "GET" and params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    elif params:
        data = urllib.parse.urlencode(params).encode()
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    path = urllib.parse.urlsplit(url).path
    try:
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=60) as res:
            text = res.read().decode()
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read().decode())
            err = err.get("error", err)
            detail = f"{err.get('code', '')} {err.get('error_user_msg') or err.get('message', '')}"
        except (ValueError, AttributeError):
            detail = ""
        raise Problem(redact(f"{method} {path} 실패: HTTP {e.code} {detail}")) from None
    except (urllib.error.URLError, OSError) as e:
        raise Problem(f"{method} {path} 연결 실패: {type(e).__name__}") from None
    return json.loads(text) if text else {}


def redact(text):
    for name in ("IG_TOKEN", "SECRETS_PAT"):
        if os.environ.get(name):
            text = text.replace(os.environ[name], "***")
    return text


def env(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise Problem(f"{name} 값이 없다. README의 '계정 주인이 할 일'을 봐라.")
    return value


def ig(method, path, **params):
    params = {k: v for k, v in params.items() if v is not None}
    return request(method, f"{IG}/{VERSION}/{path}", params,
                   {"Authorization": f"Bearer {env('IG_TOKEN')}"})


def load_post(folder):
    """폴더를 읽고 규칙에 어긋난 것을 전부 모아서 돌려준다."""
    errors = []
    try:
        post = json.loads((folder / "post.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Problem(f"{folder.name}: post.json을 읽지 못했다 ({type(e).__name__})") from None
    caption, alts = post.get("caption", ""), post.get("alts", [])
    images = sorted(folder.glob("*.jpg"), key=lambda p: (len(p.stem), p.stem))
    names = [p.name for p in images]
    if names != [f"{n}.jpg" for n in range(1, len(names) + 1)] or not 2 <= len(names) <= 10:
        errors.append(f"사진은 1.jpg부터 차례로 2~10장이어야 한다. 지금: {names}")
    if len(alts) != len(images) or not all(isinstance(a, str) and a.strip() for a in alts):
        errors.append(f"사진 {len(images)}장마다 설명이 하나씩 있어야 한다. 지금 {len(alts)}개")
    if not caption.strip():
        errors.append("게시글이 비었다")
    if len(caption) > 2200:
        errors.append(f"게시글이 2200자를 넘는다 ({len(caption)}자)")
    if caption.count("#") > 30:
        errors.append("해시태그가 30개를 넘는다")
    sizes = set()
    for path in images:
        with Image.open(path) as im:
            if im.format != "JPEG":
                errors.append(f"{path.name}: 이름만 jpg이고 실제로는 {im.format}이다")
            sizes.add(im.size)
        if path.stat().st_size > MAX_BYTES:
            errors.append(f"{path.name}: 8MB를 넘는다")
    if len(sizes) > 1:
        errors.append(f"사진 크기가 서로 다르다: {sorted(sizes)}")
    if errors:
        raise Problem(f"{folder.name}: " + " / ".join(errors))
    return {"caption": caption, "alts": alts, "images": images,
            "hold": post.get("hold", False), "ai": post.get("is_ai_generated")}


def image_url(path):
    # 커밋 번호를 넣어서, 예전 사진이 캐시에서 나오는 일을 막는다.
    rel = path.relative_to(ROOT).as_posix()
    return f"{RAW}/{env('GITHUB_REPOSITORY')}/{env('GITHUB_SHA')}/{rel}"


def ledger_path():
    return ROOT / "published.json"


def read_ledger():
    return json.loads(ledger_path().read_text(encoding="utf-8")) if ledger_path().exists() else {}


def record(date, media):
    ledger = read_ledger()
    ledger[date] = media
    ledger_path().write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def find_live(caption):
    """같은 글이 이미 계정에 있으면 돌려준다. 두 번 올리는 것을 막는 마지막 확인이다."""
    recent = ig("GET", "me/media", fields="id,caption,permalink", limit=25).get("data", [])
    for media in recent:
        if (media.get("caption") or "").strip() == caption.strip():
            return {"id": media["id"], "permalink": media.get("permalink")}
    return None


def wait_ready(container):
    for _ in range(20):
        status = ig("GET", container, fields="status_code").get("status_code")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            raise Problem(f"인스타그램이 묶음을 처리하지 못했다: {status}")
        time.sleep(POLL_SECONDS)
    raise Problem("인스타그램이 묶음을 5분 안에 처리하지 못했다")


def build_carousel(post):
    children = []
    for path, alt in zip(post["images"], post["alts"]):
        child = ig("POST", "me/media", image_url=image_url(path), is_carousel_item="true", alt_text=alt)
        children.append(child["id"])
    for child in children:
        wait_ready(child)
    carousel = ig("POST", "me/media", media_type="CAROUSEL", children=",".join(children),
                  caption=post["caption"], is_ai_generated="true" if post["ai"] else None)["id"]
    wait_ready(carousel)
    return carousel


def publish(carousel, caption):
    try:
        media_id = ig("POST", "me/media_publish", creation_id=carousel)["id"]
    except Problem:
        # 답을 못 받았어도 실제로는 올라갔을 수 있다. 다시 누르기 전에 계정을 본다.
        time.sleep(POLL_SECONDS)
        live = find_live(caption)
        if live:
            return live
        raise
    try:
        link = ig("GET", media_id, fields="permalink").get("permalink")
    except Problem:
        link = None
    return {"id": media_id, "permalink": link}


def run():
    date = today()
    live_mode = os.environ.get("AUTO_PUBLISH", "").strip().lower() == "on"
    if date in read_ledger():
        print(f"{date}: 이미 올렸다. 아무것도 안 한다.")
        return
    folder = ROOT / "posts" / date
    if not folder.is_dir():
        if live_mode:
            raise Problem(f"{date}: 올릴 게시물 폴더가 없다")
        print(f"{date}: 게시물 폴더가 없다. 연습 상태라 그냥 끝낸다.")
        return
    post = load_post(folder)
    if post["hold"]:
        print(f"{date}: 보류 표시가 있어서 올리지 않는다.")
        return
    live = find_live(post["caption"])
    if live:
        print(f"{date}: 같은 글이 이미 계정에 있다. 기록만 한다.")
        record(date, live)
        return
    carousel = build_carousel(post)
    if not live_mode:
        print(f"{date}: 연습 성공. 인스타그램이 사진 {len(post['images'])}장을 받았고, 올리지는 않았다.")
        return
    media = publish(carousel, post["caption"])
    record(date, media)
    print(f"{date}: 올렸다. {media['permalink'] or media['id']}")


def refresh():
    from nacl import encoding, public

    pat, repo = env("SECRETS_PAT"), env("GITHUB_REPOSITORY")
    headers = {"Authorization": f"Bearer {pat}", "Accept": "application/vnd.github+json"}
    # 새 토큰을 넣을 자리가 열리는지 먼저 보고, 그다음에 토큰을 바꾼다.
    key = request("GET", f"{GH}/repos/{repo}/actions/secrets/public-key", headers=headers)
    new = request("GET", f"{IG}/refresh_access_token",
                  {"grant_type": "ig_refresh_token", "access_token": env("IG_TOKEN")})
    token = new["access_token"]
    if os.environ.get("GITHUB_ACTIONS"):
        print(f"::add-mask::{token}")
    box = public.SealedBox(public.PublicKey(key["key"].encode(), encoding.Base64Encoder()))
    sealed = base64.b64encode(box.encrypt(token.encode())).decode()
    request("PUT", f"{GH}/repos/{repo}/actions/secrets/IG_TOKEN", headers=headers,
            body={"encrypted_value": sealed, "key_id": key["key_id"]})
    print(f"토큰을 새로 바꿨다. 남은 기간 {int(new['expires_in']) // 86400}일")


def check():
    folders = sorted(p for p in (ROOT / "posts").iterdir() if p.is_dir())
    problems = []
    for folder in folders:
        try:
            dt.date.fromisoformat(folder.name)
            load_post(folder)
        except ValueError:
            problems.append(f"{folder.name}: 폴더 이름이 날짜가 아니다")
        except Problem as e:
            problems.append(str(e))
    if problems:
        raise Problem("\n".join(problems))
    print(f"게시물 {len(folders)}개, 형식 문제 없음")


if __name__ == "__main__":
    commands = {"check": check, "run": run, "refresh": refresh}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    try:
        commands[sys.argv[1]]()
    except Problem as problem:
        sys.exit(f"멈춤: {problem}")
