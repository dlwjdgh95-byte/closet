"""착용 체크 결과를 옷장에 옮기기: python3 scripts/apply_checks.py <checks 폴더>

착용 체크 페이지의 저장소(checks/<옷 id>)를 옷마다 JSON 파일로 내려받은 폴더를 받습니다.
파일 내용은 { "fit": "tight" | "no", "tuck": true } 이고, 기본값(맞음, 넣입 전용 아님)인 옷은 파일이 없습니다.

- fit: tight → fits_now: tight / fit: no → fits_now: too_small / 없으면 fits_now 칸을 지움
- 넣입/빼입을 고를 수 있는 셔츠만: tuck: true → tuck: prefer / 없으면 tuck: prefer를 지움
체크 페이지에 있는 옷(누끼 사진이 있는 하의·상의·아우터)만 건드립니다.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WARDROBE = ROOT / "data" / "wardrobe.yaml"
FITS_NOW = {"tight": "tight", "no": "too_small"}


def apply(checks, text):
    """checks: {옷 id: {fit, tuck}}. 바뀐 wardrobe.yaml 본문과 바뀐 옷 수를 돌려줍니다."""
    blocks = re.split(r"(?m)^(?=  - id: )", text)
    changed = 0
    for i, block in enumerate(blocks):
        head = re.match(r"  - id: (\S+)", block)
        slot = re.search(r"(?m)^    slot: (\S+)", block)
        if not head or not slot or slot.group(1) not in ("top", "bottom", "outer"):
            continue
        if not re.search(r"(?m)^    photo: ", block):
            continue
        check = checks.get(head.group(1), {})
        new = re.sub(r"(?m)^    fits_now: .*\n", "", block)
        fits = FITS_NOW.get(check.get("fit"))
        if fits:
            new = re.sub(r"(?m)^(    fit: .*\n)", rf"\1    fits_now: {fits}\n", new, count=1)
        shirt = slot.group(1) == "top" and re.search(r"(?m)^    category: shirt$", new)
        if shirt and not re.search(r"(?m)^    tuck: never$", new):
            new = re.sub(r"(?m)^    tuck: prefer\n", "", new)
            if check.get("tuck") is True:
                new = re.sub(r"(?m)^(    warmth: )", r"    tuck: prefer\n\1", new, count=1)
        if new != block:
            blocks[i] = new
            changed += 1
    return "".join(blocks), changed


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    checks = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in folder.glob("*.json")}
    text, changed = apply(checks, WARDROBE.read_text(encoding="utf-8"))
    WARDROBE.write_text(text, encoding="utf-8")
    print(f"체크 {len(checks)}건을 읽어 옷 {changed}벌을 고쳤습니다.")
