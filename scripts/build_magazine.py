"""큐레이션 잡지 한 호를 페이지로 만듭니다. 호의 내용과 사진은 레포 밖에 두고(상품 사진 저작권), 여기에는 틀만 둡니다.

    python3 scripts/build_magazine.py ISSUE_DIR OUT_DIR

ISSUE_DIR에는 issue.json과 거기서 부르는 사진(photo/ 사진 그대로, cut/ 배경을 지운 webp)이 있습니다. 형식은 docs/curation.md.
OUT_DIR에 index.html과 img/가, ISSUE_DIR에 쇼핑 프로젝트에 넘길 products.csv가 생깁니다. ISSUE_DIR/../fonts에 글꼴(ttf)이 있으면 쓰인 글자만 담아 font/에 넣습니다.
"""
import argparse
import csv
import html
import json
import re
import sys
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from closet import data  # noqa: E402

FONTS = {"h": "Hahmlet[wght].ttf", "r": "IBMPlexSansKR-Regular.ttf", "b": "IBMPlexSansKR-SemiBold.ttf"}
CARD_KEYS = ("id", "short", "brand", "name", "feel", "text", "price", "size", "mat", "shop", "url", "sub", "buy")
# 쇼핑 프로젝트에 넘기는 상품 목록(products.csv)의 칸. 이름과 순서를 달마다 같게 둡니다. 모르는 값은 비웁니다.
BUY_NEEDED = ("id", "type", "product_name", "color", "size", "price", "currency", "checked_on")
BUY_COLUMNS = ("id", "issue", "watch", "priority", "type", "brand", "product_name", "color", "sku", "size", "size_in_stock",
               "shop", "url", "other_urls", "list_price", "price", "currency", "checked_on", "need_by", "max_price",
               "used_ok", "substitute_ok", "note")


def esc(text):
    return html.escape(str(text))


def check(issue, closet, folder):
    """호의 문제 목록: 빠진 칸, 없는 사진, 옷장에 없는 옷, http가 아닌 링크."""
    errors, own, ids = [], {it["id"] for it in closet.items}, []
    slot_of = {it["id"]: it["slot"] for it in closet.items}
    cuts = {p.stem for p in (folder / "cut").glob("*.webp")}
    if not issue.get("month"):
        errors.append("month 누락")
    for sec in issue["sections"]:
        ids.append(sec["id"])
        for c in sec["cards"]:
            missing = [k for k in CARD_KEYS if not c.get(k)]
            if missing:
                errors.append(f"{c.get('id', sec['id'])}: {', '.join(missing)} 누락")
                continue
            ids += [c["id"], c["buy"].get("id")]
            errors += [f"{c['id']}: buy.{k} 누락" for k in BUY_NEEDED if c["buy"].get(k) in (None, "", [])]
            errors += [f"{c['id']}: buy에 알 수 없는 칸 {k}" for k in c["buy"] if k not in BUY_COLUMNS]
            if not c["url"].startswith("https://"):
                errors.append(f"{c['id']}: 링크는 https")
            if c.get("cut") and c["cut"] not in cuts:
                errors.append(f"{c['id']}: cut/{c['cut']}.webp 없음")
            for photo in [c["sub"]] + ([] if c.get("cut") else [c.get("main", "main")]):
                if not (folder / "photo" / photo).is_file():
                    errors.append(f"{c['id']}: photo/{photo} 없음")
        for look in sec["looks"]:
            pieces = len(look["items"]) - bool(look.get("scarf"))
            slots = [slot_of[i] for i in look["items"] if i in slot_of]
            if not 2 <= pieces <= 3 or ("accessory" in slots) > bool(look.get("scarf")):
                errors.append(f"{sec['id']} 코디: 옷은 (아우터) 상의 하의 순서로 두세 벌, 머플러가 있으면 scarf를 1로")
        errors += [f"{sec['id']} 코디: {i} 없음" for look in sec["looks"] for i in look["items"] if i not in own | cuts]
    errors += [f"cut/{c}.webp 없음 (표지)" for c in issue["cover_items"].values() if c not in cuts]
    errors += [f"id가 겹침: {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    return errors


def write_products(issue, path):
    """호에 실린 상품을 한 줄에 하나씩. 쇼핑 프로젝트가 판매처를 더 찾고 최저가를 지켜볼 때 씁니다."""
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        out = csv.DictWriter(f, BUY_COLUMNS)
        out.writeheader()
        for c in (c for sec in issue["sections"] for c in sec["cards"]):
            row = {"issue": issue["month"], "brand": c["brand"], "shop": c["shop"], "url": c["url"], "watch": "yes", **c["buy"]}
            out.writerow({k: " | ".join(map(str, v)) if isinstance(v, list) else v for k, v in row.items()})


class Magazine:
    def __init__(self, issue, closet, folder, out):
        self.issue, self.folder, self.out = issue, folder, out
        self.own = {it["id"]: it for it in closet.items}
        self.brands = closet.brands
        (out / "img").mkdir(parents=True, exist_ok=True)

    def photo(self, src, name, crop=None):
        im = ImageOps.exif_transpose(Image.open(self.folder / "photo" / src)).convert("RGBA")
        im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im).convert("RGB")   # 투명한 배경은 흰색으로
        if crop:
            im = im.crop(crop)
        im.thumbnail((760, 1140))
        im.save(self.out / "img" / f"{name}.jpg", quality=80)
        return f"img/{name}.jpg"

    def item(self, item_id):
        """코디에 놓을 배경 없는 사진: 가진 옷은 옷장 사진, 새 옷은 cut/."""
        mine = item_id in self.own
        im = Image.open(data.ASSETS_DIR / self.own[item_id]["photo"] if mine else self.folder / "cut" / f"{item_id}.webp")
        im.thumbnail((420, 520) if mine else (700, 700))
        im.save(self.out / "img" / f"{item_id}.webp", quality=82)
        return f"img/{item_id}.webp"

    def label(self, item_id):
        it = self.own[item_id]
        return f"{self.brands[it['brand']].get('name', it['brand'])} {it['name']}" if it.get("brand") else it["name"]

    def card(self, c):
        name = f"{esc(c['brand'])} {esc(c['name'])}"
        main = self.item(c["cut"]) if c.get("cut") else self.photo(c["main"], c["id"], c.get("main_crop"))
        sub = self.photo(c["sub"], c["id"] + "_b", c.get("crop"))
        flag = f'<p class="flag">{esc(c["flag"])}</p>' if c.get("flag") else ""
        won = f"<br>{esc(c['won'])}" if c.get("won") else ""
        return f"""<li class="card" id="{esc(c['id'])}">
<div class="wall{'' if c.get('cut') else ' full'}"><img src="{main}" alt="{name}" loading="lazy"></div>
<img class="sub" src="{sub}" alt="{name} 착용 또는 소재 사진" loading="lazy">
<h3>{esc(c['feel'])}</h3>{flag}<p class="nu">{esc(c['text'])}</p>
<dl><dt>옷</dt><dd>{esc(c['brand'])}, {esc(c['name'])}</dd><dt>가격</dt><dd><b>{esc(c['price'])}</b>{won}</dd>
<dt>남은 사이즈</dt><dd>{esc(c['size'])}</dd><dt>소재</dt><dd>{esc(c['mat'])}</dd></dl>
<a class="go" href="{esc(c['url'])}" target="_blank" rel="noopener">{esc(c['shop'])}에서 보기</a></li>"""

    def look(self, look):
        """items 순서: (머플러) (아우터) 상의 하의. 머플러가 있으면 scarf를 켭니다."""
        items = look["items"]
        scarf = int(bool(look.get("scarf")))
        kinds = "s" * scarf + "otb"[-(len(items) - scarf):]
        pieces = "".join(f'<img class="{k}" src="{self.item(i)}" alt="{esc(self.label(i) if i in self.own else look["new"])}" loading="lazy">'
                         for k, i in zip(kinds, items))
        mine = ", ".join(self.label(i) for i in items if i in self.own)
        return (f'<figure class="look n{len(items)}"><div class="board">{pieces}</div><figcaption><b>{esc(look["new"])}</b> '
                f'{esc(mine)}<span>{esc(look["say"])}</span></figcaption></figure>')

    def section(self, s):
        links = "".join(f'<a href="#{esc(c["id"])}">{esc(c["short"])}</a>' for c in s["cards"])
        return f"""<section class="feat" id="{esc(s['id'])}" style="--wall:{esc(s['wall'])};--on:{esc(s['on'])}">
<header><div class="in"><h2>{esc(s['title'])}</h2><p class="lede">{esc(s['lede'])}</p><p>{esc(s['why'])}</p></div></header>
<div class="axis in"><span>{esc(s['axis'][0])}</span><i></i><span>{esc(s['axis'][1])}</span><nav aria-label="후보 바로 가기">{links}</nav></div>
<ul class="cards" tabindex="0" aria-label="{esc(s['title'])} 후보 {len(s['cards'])}벌">{''.join(map(self.card, s['cards']))}</ul>
<div class="in"><h4>내 옷으로 입으면</h4><div class="looks">{''.join(map(self.look, s['looks']))}</div>
<div class="pick"><h4>저라면</h4><p>{esc(s['pick'])}</p></div></div></section>"""

    def page(self):
        d = self.issue
        cover = "".join(f'<img class="c-{esc(slot)}" src="{self.item(i)}" alt="">' for slot, i in d["cover_items"].items())
        index = "".join(f'<li><a href="#{esc(s["id"])}"><b>{esc(s["title"])}</b><span>{esc(s["verdict"])}</span></a></li>'
                        for s in d["sections"])
        css = (ROOT / "web" / "magazine.css").read_text(encoding="utf-8")
        return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><title>{esc(d['title'])}</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="claude:search" content="{esc(d['desc'])}"><style>{css}</style></head><body>
<div class="cover"><div class="cwrap">{cover}</div><div class="ctext"><p>{esc(d['issue'])}</p><h1>{'<br>'.join(map(esc, d['headline']))}</h1><p class="cl">{esc(d['cover'])}</p></div></div>
<main><div class="in intro"><p>{esc(d['intro'])}</p><ol class="index">{index}</ol></div>{''.join(map(self.section, d['sections']))}
<footer class="in"><h2>사기 전에</h2>{''.join(f'<p>{esc(t)}</p>' for t in d['notes'])}<p>상품 사진의 권리는 각 브랜드와 매장에 있습니다.</p></footer></main></body></html>"""

    def fonts(self, page):
        """쓰인 글자만 담은 글꼴. 글꼴 파일이나 fonttools가 없으면 기기의 기본 글꼴로 보입니다."""
        source = self.folder.parent / "fonts"
        try:
            from fontTools import subset
        except ImportError:
            return False
        if not all((source / f).is_file() for f in FONTS.values()):
            return False
        text = re.sub(r"<style.*?</style>|<[^>]+>", "", html.unescape(page), flags=re.S)
        (self.out / "font").mkdir(exist_ok=True)
        for name, file in FONTS.items():
            subset.main([str(source / file), f"--text={text}", "--flavor=woff2", f"--output-file={self.out / 'font' / name}.woff2"])
        return True


def main(argv=None):
    p = argparse.ArgumentParser(description="큐레이션 잡지 한 호 만들기")
    p.add_argument("issue_dir", type=Path)
    p.add_argument("out_dir", type=Path)
    args = p.parse_args(argv)
    issue = json.loads((args.issue_dir / "issue.json").read_text(encoding="utf-8"))
    closet = data.real_only(data.load())
    errors = check(issue, closet, args.issue_dir)
    if errors:
        p.error("\n  " + "\n  ".join(errors))
    mag = Magazine(issue, closet, args.issue_dir, args.out_dir)
    page = mag.page()
    (args.out_dir / "index.html").write_text(page, encoding="utf-8")
    write_products(issue, args.issue_dir / "products.csv")
    print(f"상품 목록: {args.issue_dir / 'products.csv'}")
    print(f"만듦: {args.out_dir / 'index.html'} (글꼴 {'넣음' if mag.fonts(page) else '없음: 기기 기본 글꼴'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
