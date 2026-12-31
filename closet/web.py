"""웹 페이지에 데이터와 사진을 넣는 일. 옷장·체크·오늘의 착장 페이지가 함께 씁니다."""
import base64
import json
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "web"
ASSETS = WEB / "assets"
_MIME = {".webp": "webp", ".jpg": "jpeg", ".jpeg": "jpeg"}


def embed_json(payload):
    """<script> 안에 그대로 넣어도 되는 JSON. "<"를 바꿔 두어 옷 이름에 태그가 있어도 문서가 끊기지 않습니다."""
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def fill_template(name, payload):
    """web/<name>의 데이터 자리에 payload를 넣은 페이지."""
    return (WEB / name).read_text(encoding="utf-8").replace("/*__DATA__*/null", embed_json(payload))


def photo_file(it, assets=ASSETS):
    """옷 사진 파일. 없으면 None."""
    path = Path(assets) / it["photo"] if it.get("photo") else None
    return path if path and path.is_file() else None


def data_uri(path):
    """사진을 페이지 안에 담을 때 쓰는 주소."""
    return f"data:image/{_MIME.get(path.suffix, 'png')};base64,{base64.b64encode(path.read_bytes()).decode()}"


def photo_html(src):
    """사진 한 칸. src(주소)가 없으면 '사진 없음'."""
    return f'<img alt="" src="{src}">' if src else '<div class="nophoto">사진 없음</div>'
