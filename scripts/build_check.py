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
from closet import labels  # noqa: E402

SLOTS = ("bottom", "top", "outer")


def build():
    closet = data.load()
    items = []
    for it in closet.items:
        if not it.get("photo") or it["slot"] not in SLOTS:
            continue
        size = (it.get("label") or {}).get("size")
        items.append({
            "id": it["id"], "slot": it["slot"], "name": it["name"], "photo": it["photo"],
            "kind": labels.kind(it),
            "brand": closet.brands.get(it.get("brand"), {}).get("name", it.get("brand", "")),
            "size": str(size) if size else "",
            # 옷장에 이미 적힌 상태. 저장소에 문서가 없을 때 화면이 여기서 시작합니다.
            "fits_now": it.get("fits_now", ""), "tuck": it.get("tuck", ""),
            # 넣입/빼입을 고를 수 있는 셔츠만. 항상 빼입는 옷(tuck: never)은 묻지 않습니다.
            "tuckable": it["slot"] == "top" and it["category"] == "shirt" and it.get("tuck") != "never",
        })
    items.sort(key=lambda it: (SLOTS.index(it["slot"]), it["kind"], it["brand"], it["id"]))
    template = (ROOT / "web" / "check.html").read_text(encoding="utf-8")
    payload = {"items": items, "labels": {"slots": {s: labels.SLOT_LABELS[s] for s in SLOTS},
                                          "tuck_only": labels.TUCK_ONLY}}
    blob = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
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
