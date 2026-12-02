"""착용 체크 페이지 만들기: python3 scripts/build_check.py [출력 경로]

실제 옷(누끼 사진 있는 옷)을 한 화면에 깔아, 지금 맞는지와 넣어서만 입는 셔츠인지를 누르는 페이지입니다.
옷 목록을 web/check.html에 넣어 web/dist/check.html을 만들고, 옷 사진은 그 옆 clothes/ 폴더에서 읽습니다.
누른 내용은 페이지 저장소(checks/<옷 id>)에 쌓이고, 그 값을 wardrobe.yaml로 옮깁니다.
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from closet import data  # noqa: E402

SLOTS = ("bottom", "top", "outer")
KIND = {
    "coat": "코트", "peacoat": "피코트", "padding": "패딩", "down": "다운", "jacket": "자켓", "bomber": "봄버",
    "blouson": "블루종", "blazer": "블레이저", "shell": "바람막이", "cardigan": "가디건", "vest": "베스트",
    "shirt": "셔츠", "knit": "니트", "sweatshirt": "맨투맨", "tshirt": "티셔츠", "hoodie": "후디", "polo": "피케 셔츠",
    "slacks": "슬랙스", "denim": "데님", "chino": "치노", "sweatpants": "스웨트팬츠", "workpants": "워크팬츠",
    "shorts": "쇼츠", "corduroy": "코듀로이", "trousers": "트라우저", "bedford": "베드포드 자켓",
    "loiter": "로이터 자켓", "fatigue": "퍼티그 팬츠", "carlyle": "칼라일 팬츠", "easypants": "이지팬츠",
    "alva": "알바 팬츠", "sylvian": "실비안 팬츠", "painter": "페인터 팬츠", "cargo": "카고",
}


def build():
    closet = data.load()
    items = []
    for it in closet.items:
        if not it.get("photo") or it["slot"] not in SLOTS:
            continue
        size = (it.get("label") or {}).get("size")
        items.append({
            "id": it["id"], "slot": it["slot"], "name": it["name"], "photo": it["photo"],
            "kind": KIND.get(it["category"], it["category"]),
            "brand": closet.brands.get(it.get("brand"), {}).get("name", it.get("brand", "")),
            "size": str(size) if size else "",
            # 넣입/빼입을 고를 수 있는 셔츠만. 항상 빼입는 옷(tuck: never)은 묻지 않습니다.
            "tuckable": it["slot"] == "top" and it["category"] == "shirt" and it.get("tuck") != "never",
        })
    items.sort(key=lambda it: (SLOTS.index(it["slot"]), it["kind"], it["brand"], it["id"]))
    template = (ROOT / "web" / "check.html").read_text(encoding="utf-8")
    blob = json.dumps({"items": items}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return template.replace("/*__DATA__*/null", blob), items


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "web" / "dist" / "check.html"
    page, items = build()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    (out.parent / "clothes").mkdir(exist_ok=True)
    for it in items:
        shutil.copy(ROOT / "web" / "assets" / it["photo"], out.parent / it["photo"])
    print(f"{out} (옷 {len(items)}벌, {len(page) // 1024}KB)")
