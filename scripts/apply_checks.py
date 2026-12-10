"""착용 체크 결과를 옷장에 옮기기: python3 scripts/apply_checks.py <checks 폴더> [--write]

착용 체크 페이지의 저장소(checks/<옷 id>)를 옷마다 JSON 파일로 내려받은 폴더를 받습니다.
파일 내용은 { "fit": "ok" | "tight" | "no", "tuck": true | false } 이고, 키는 없을 수 있습니다.

- 폴더에 파일이 있는 옷만 바꿉니다. 파일이 없는 옷은 한 글자도 건드리지 않습니다.
- fit: ok → fits_now 칸 삭제(unchecked 포함) / tight → fits_now: tight / no → fits_now: too_small. 키가 없으면 그대로
- tuck(넣입/빼입을 고를 수 있는 셔츠만): true → tuck: prefer / false → tuck: prefer 삭제. 키가 없으면 그대로
- 기본은 미리보기입니다. --write를 주면 data/wardrobe.yaml.bak을 남기고 씁니다.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WARDROBE = ROOT / "data" / "wardrobe.yaml"
FITS_NOW = {"tight": "tight", "no": "too_small"}
CHECKABLE_SLOTS = ("top", "bottom", "outer")


def _get(block, key):
    m = re.search(rf"(?m)^    {key}: (.*)$", block)
    return m.group(1).strip() if m else None


def _remove(block, key):
    return re.sub(rf"(?m)^    {key}: .*\n", "", block)


def _insert(block, line, before=None, after=None):
    """before/after 칸 앞뒤에 줄을 넣습니다. 둘 다 없으면 옷 블록 끝(뒤의 빈 줄 앞)에 넣습니다."""
    if before and re.search(rf"(?m)^    {before}: ", block):
        return re.sub(rf"(?m)^(    {before}: )", lambda m: line + m.group(1), block, count=1)
    if after and re.search(rf"(?m)^    {after}: .*\n", block):
        return re.sub(rf"(?m)^(    {after}: .*\n)", lambda m: m.group(1) + line, block, count=1)
    body = block.rstrip("\n")
    return body + "\n" + line + block[len(body) + 1:]


def apply(checks, text):
    """checks: {옷 id: {fit, tuck}}. (새 본문, 바뀐 내용 줄 목록, 경고 목록)을 돌려줍니다."""
    blocks = re.split(r"(?m)^(?=  - id: )", text)
    index = {}
    for i, block in enumerate(blocks):
        head = re.match(r"  - id: (\S+)", block)
        if head:
            index[head.group(1)] = i
    changes, warnings = [], []
    for item_id, check in checks.items():
        if item_id not in index:
            warnings.append(f"{item_id}: 옷장에 없는 id라 건너뜁니다")
            continue
        if not isinstance(check, dict):
            warnings.append(f"{item_id}: 내용이 {{...}} 형식이 아니라 건너뜁니다")
            continue
        i = index[item_id]
        block = blocks[i]
        slot, category = _get(block, "slot"), _get(block, "category")
        if slot not in CHECKABLE_SLOTS:
            warnings.append(f"{item_id}: 착용 체크 대상(상의·하의·아우터)이 아니라 건너뜁니다")
            continue
        new = block
        if "fit" in check:
            fit = check["fit"]
            if fit == "ok":
                new = _remove(new, "fits_now")
            elif fit in FITS_NOW:
                new = _insert(_remove(new, "fits_now"), f"    fits_now: {FITS_NOW[fit]}\n", after="fit")
            else:
                warnings.append(f"{item_id}: fit {fit!r}는 ok·tight·no가 아니라 무시합니다")
        if "tuck" in check:
            tuck = check["tuck"]
            if not isinstance(tuck, bool):
                warnings.append(f"{item_id}: tuck {tuck!r}는 true·false가 아니라 무시합니다")
            elif slot != "top" or category != "shirt" or _get(new, "tuck") == "never":
                warnings.append(f"{item_id}: 넣입/빼입을 고를 수 있는 셔츠가 아니라 tuck을 무시합니다")
            else:
                new = _remove(new, "tuck") if _get(new, "tuck") == "prefer" else new
                if tuck:
                    new = _insert(new, "    tuck: prefer\n", before="warmth")
        if new != block:
            for key in ("fits_now", "tuck"):
                was, now = _get(block, key), _get(new, key)
                if was != now:
                    changes.append(f"{item_id}: {key} {was or '(없음)'} -> {now or '(없음)'}")
            blocks[i] = new
    return "".join(blocks), changes, warnings


def main(argv=None):
    p = argparse.ArgumentParser(description="착용 체크 JSON 폴더를 옷장(wardrobe.yaml)에 반영")
    p.add_argument("folder", type=Path, help="옷마다 <옷 id>.json 이 든 폴더")
    p.add_argument("--write", action="store_true", help="실제로 씁니다(없으면 미리보기). wardrobe.yaml.bak을 남깁니다")
    args = p.parse_args(argv)

    files = sorted(args.folder.glob("*.json")) if args.folder.is_dir() else []
    if not files:
        print(f"{args.folder}에 체크 파일(*.json)이 없습니다. 아무것도 바꾸지 않았습니다.", file=sys.stderr)
        return 1
    checks, warnings = {}, []
    for f in files:
        try:
            checks[f.stem] = json.loads(f.read_text(encoding="utf-8"))
        except ValueError as e:
            warnings.append(f"{f.stem}: JSON을 읽지 못해 건너뜁니다({e})")
    if not checks:
        for w in warnings:
            print(f"경고: {w}")
        print("읽을 수 있는 체크 파일이 하나도 없습니다. 아무것도 바꾸지 않았습니다.", file=sys.stderr)
        return 1
    text, changes, more = apply(checks, WARDROBE.read_text(encoding="utf-8"))
    for w in warnings + more:
        print(f"경고: {w}")
    for line in changes:
        print(line)
    n_items = len({c.split(":")[0] for c in changes})
    print(f"체크 {len(checks)}건을 읽어 옷 {n_items}벌이 바뀝니다.")
    if not args.write:
        print("미리보기입니다. 반영하려면 --write를 붙이십시오.")
        return 0
    if changes:
        WARDROBE.with_name(WARDROBE.name + ".bak").write_text(WARDROBE.read_text(encoding="utf-8"), encoding="utf-8")
        WARDROBE.write_text(text, encoding="utf-8")
        print(f"{WARDROBE.name}에 썼고, 이전 본문은 {WARDROBE.name}.bak에 남겼습니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
