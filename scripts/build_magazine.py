"""큐레이션 잡지 한 호를 페이지로 만듭니다. 호의 내용과 사진은 레포 밖에 두고(상품 사진 저작권), 여기에는 틀만 둡니다.

    python3 scripts/build_magazine.py ISSUE_DIR --candidates   후보 목록(products.csv)만. 쇼핑 프로젝트에 먼저 보냅니다
    python3 scripts/build_magazine.py ISSUE_DIR OUT_DIR        잡지. shopping_확인.csv가 있으면 그 값으로 씁니다

ISSUE_DIR에는 issue.json(상품과 코디), pages.py(지면 순서와 글), 사진(raw/ 큰 사진, photo/, cut/ 배경을 지운 webp)이 있습니다.
형식은 docs/curation.md. OUT_DIR에 index.html과 img/가, ISSUE_DIR에 products.csv가 생깁니다. ISSUE_DIR/../fonts에 글꼴(ttf)이
있으면 쓰인 글자만 담아 font/에 넣습니다.
"""
import argparse
import csv
import html
import importlib.util
import json
import re
import sys
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from closet import data  # noqa: E402
from closet.labels import brand_name  # noqa: E402

FONTS = {"l": "NotoSerifKR-300.ttf", "m": "NotoSerifKR-600.ttf", "k": "NotoSerifKR-900.ttf",
         "r": "IBMPlexSansKR-Regular.ttf", "b": "IBMPlexSansKR-SemiBold.ttf"}
CARD_KEYS = ("name", "feel", "text", "size", "mat")
# 쇼핑 프로젝트에 넘기는 상품 목록(products.csv)의 칸. 이름과 순서를 달마다 같게 두고, 새 칸은 맨 뒤에만 더합니다. 모르는 값은 비웁니다.
BUY_NEEDED = ("id", "type", "product_name", "color", "size", "price", "currency", "checked_on")
BUY_COLUMNS = ("id", "issue", "watch", "priority", "type", "brand", "product_name", "color", "sku", "size", "size_in_stock",
               "shop", "url", "other_urls", "list_price", "price", "currency", "checked_on", "need_by", "max_price",
               "used_ok", "substitute_ok", "note", "price_krw", "shipping_krw", "tax", "duty_krw", "vat_krw", "total_krw", "size_stock",
               "ships_to_korea")
# 쇼핑 프로젝트가 확인해 돌려주는 표. 적힌 칸만 issue.json의 값을 대신합니다. size와 note는 쇼핑의 메모라 옮기지 않습니다.
VERIFIED_FILE = "shopping_확인.csv"
VERIFIED = ("shop", "url", "list_price", "price", "currency", "price_krw", "shipping_krw", "tax", "duty_krw", "vat_krw", "total_krw", "size_stock",
            "ships_to_korea")
COSTS = ("shipping_krw", "duty_krw", "vat_krw", "total_krw")
NUMBERS = ("list_price", "price", "price_krw", "shipping_krw", "duty_krw", "vat_krw", "total_krw")
TAX = ("면세", "한도 초과", "판매가에 포함", "해당 없음")   # 해당 없음은 국내 상품
SIGNS = {"GBP": "£", "EUR": "€", "USD": "$", "JPY": "¥"}


def esc(text):
    return html.escape(str(text))


def man(won):
    """12만 원처럼 어림한 원화."""
    return f"약 {round(won / 10000):,}만 원"


def price(buy):
    def one(v):
        return f"{v:,}원" if buy["currency"] == "KRW" else f"{SIGNS.get(buy['currency'], buy['currency'] + ' ')}{v:,}"
    return one(buy["price"]) + (f" (정가 {one(buy['list_price'])})" if buy.get("list_price") else "")


def cost(buy):
    """받아 보기까지 드는 원화 총액(상품값, 배송비, 관세, 부가세). 확인되지 않았으면 None."""
    return buy.get("total_krw") or None


def goods(buy):
    """원화 상품값. 원화로 셈한 값이 없는 외화 상품은 총액밖에 모릅니다."""
    return buy["price"] if buy["currency"] == "KRW" else buy.get("price_krw") or cost(buy)


def due(buy):
    """총액을 확인했으면 총액을, 아니면 세금을 더 내는지만 적습니다."""
    tax = buy.get("tax")
    if cost(buy):
        extra = {"한도 초과": "배송비와 예상 세금 포함", "판매가에 포함": "배송비와 세금 포함", "면세": "배송비 포함, 세금 없음"}.get(tax)
        if not extra:
            extra = "배송비 포함" if buy.get("shipping_krw") != 0 else "배송비 무료"
        return f'<p class="due"><b>받아 보기까지 {man(cost(buy))}</b>{extra}</p>'
    return {"한도 초과": '<p class="due tax">면세 한도 초과, 관세와 부가세 별도</p>',
            "판매가에 포함": '<p class="due">판매가에 세금 포함, 배송비 별도</p>',
            "면세": '<p class="due">면세 한도 이하, 관세와 부가세 없음</p>'}.get(tax, "")


def ranking(issue):
    """섹션마다 받아 보기까지 총액이 싼 순서. 추천은 현지 가격이 아니라 이 순서를 보고 정합니다."""
    lines = []
    for sec in issue["sections"]:
        known = sorted((c for c in sec["cards"] if cost(c["buy"])), key=lambda c: cost(c["buy"]))
        if known:
            lines.append(f"{sec['title']}: " + ", ".join(f"{c['id']} {c['brand']} {man(cost(c['buy']))}" for c in known))
    return lines


def find_photo(folder, name):
    """raw/이름.* 이 먼저, 없으면 photo/이름.*"""
    found = [p for sub in ("raw", "photo") for p in sorted((folder / sub).glob(f"{name}.*"))]
    if not found:
        raise FileNotFoundError(f"raw/나 photo/에 {name} 사진이 없습니다")
    return found[0]


def check_products(issue):
    """후보 목록에 넘길 값의 문제: 빠진 칸, 모르는 칸, 겹친 번호, https가 아닌 링크."""
    errors, ids = [] if issue.get("month") else ["month 누락"], []
    for c in (c for sec in issue["sections"] for c in sec["cards"]):
        name, buy = c.get("id", "?"), c.get("buy") or {}
        ids += [c.get("id"), buy.get("id")]
        errors += [f"{name}: {k} 누락" for k in ("id", "brand", "shop", "url") if not c.get(k)]
        errors += [f"{name}: buy.{k} 누락" for k in BUY_NEEDED if buy.get(k) in (None, "", [])]
        errors += [f"{name}: buy에 알 수 없는 칸 {k}" for k in buy if k not in BUY_COLUMNS]
        errors += [f"{name}: buy.{k}는 숫자" for k in NUMBERS if buy.get(k) not in (None, "") and not isinstance(buy[k], (int, float))]
        if buy.get("tax") and buy["tax"] not in TAX:
            errors.append(f"{name}: buy.tax는 {', '.join(TAX)}, 빈칸 가운데 하나")
        if not str(c.get("url", "https://")).startswith("https://"):
            errors.append(f"{name}: 링크는 https")
    return errors + [f"id가 겹침: {i}" for i in sorted({i for i in ids if i and ids.count(i) > 1})]


def check(issue, closet, folder):
    """잡지로 만들 때의 문제: 빠진 글, 없는 사진, 옷장에 없는 옷, 원화 값이 없는 해외 상품."""
    errors, own = [], {it["id"] for it in closet.items}
    slot_of = {it["id"]: it["slot"] for it in closet.items}
    cuts = {p.stem for p in (folder / "cut").glob("*.webp")}
    if not (folder / "pages.py").is_file():
        errors.append("pages.py 없음")
    for sec in issue["sections"]:
        for c in sec["cards"]:
            errors += [f"{c['id']}: {k} 누락" for k in CARD_KEYS if not c.get(k)]
            if c.get("cut") and c["cut"] not in cuts:
                errors.append(f"{c['id']}: cut/{c['cut']}.webp 없음")
            if c["buy"].get("currency") != "KRW" and not (c["buy"].get("price_krw") or cost(c["buy"])):
                errors.append(f"{c['id']}: buy.price_krw 누락 (해외 상품은 원화 값이나 총액이 필요)")
        for look in sec.get("looks", []):
            pieces = len(look["items"]) - bool(look.get("scarf"))
            slots = [slot_of[i] for i in look["items"] if i in slot_of]
            if not 2 <= pieces <= 3 or ("accessory" in slots) > bool(look.get("scarf")):
                errors.append(f"{sec['id']} 코디: 옷은 (아우터) 상의 하의 순서로 두세 벌, 머플러가 있으면 scarf를 1로")
            errors += [f"{sec['id']} 코디: {i} 없음" for i in look["items"] if i not in own | cuts]
    return errors


def apply_verified(issue, path):
    """쇼핑 프로젝트가 확인한 값을 상품에 옮깁니다. 빈칸은 건드리지 않습니다. 돌려주는 값은 문제 목록."""
    cards, errors = {c["buy"].get("id"): c for sec in issue["sections"] for c in sec["cards"]}, []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            c, new = cards.get(row.get("id")), {}
            if not c:
                errors.append(f"{path.name}: {row.get('id')} 상품이 이 호에 없음")
                continue
            for k in VERIFIED:
                v = (row.get(k) or "").strip()
                if v and k in NUMBERS:
                    try:
                        v = float(v.replace(",", ""))
                        v = int(v) if v.is_integer() else v
                    except ValueError:
                        errors.append(f"{path.name}: {row['id']}의 {k}가 숫자가 아님({v})")
                        continue
                if v != "":
                    new[k] = v
            if "currency" in new:
                new["currency"] = new["currency"].upper()
            buy = c["buy"]
            moved = new.get("currency", buy["currency"]) != buy["currency"]
            if moved and "price" not in new:
                errors.append(f"{path.name}: {row['id']}의 통화가 {new['currency']}로 바뀌었는데 price가 없음")
                continue
            other_shop = new.get("shop", c["shop"]) != c["shop"]
            if moved or other_shop or new.get("price", buy["price"]) != buy["price"]:
                # 값이나 매장이 달라지면 옛 총액, 옛 통화로 셈한 값, 새 값보다 높지 않은 정가는 맞지 않습니다
                old, buy = buy, {k: v for k, v in buy.items() if k not in COSTS + ("price_krw", "list_price", "tax")}
                if not moved and old.get("price_krw"):
                    buy["price_krw"] = round(old["price_krw"] * new.get("price", old["price"]) / old["price"])
                if not moved and (old.get("list_price") or 0) > new.get("price", old["price"]) and not other_shop:
                    buy["list_price"] = old["list_price"]
                if other_shop:
                    for k in ("size_stock", "size_in_stock", "ships_to_korea"):
                        buy.pop(k, None)
            c.update({k: new.pop(k) for k in ("shop", "url") if k in new})
            c["buy"] = {**buy, **new}
    return errors + check_products(issue)


def write_products(issue, path):
    """호에 실린 상품을 한 줄에 하나씩. 쇼핑 프로젝트가 값을 확인하고 최저가를 지켜볼 때 씁니다."""
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        out = csv.DictWriter(f, BUY_COLUMNS)
        out.writeheader()
        for c in (c for sec in issue["sections"] for c in sec["cards"]):
            row = {"issue": issue["month"], "brand": c["brand"], "shop": c["shop"], "url": c["url"], "watch": "yes", **c["buy"]}
            out.writerow({k: " | ".join(map(str, v)) if isinstance(v, list) else v for k, v in row.items()})


class Magazine:
    """한 호를 찍는 틀. pages.py는 이 클래스의 조각(사진, 상품, 코디, 룩북)을 불러 지면을 짭니다."""

    def __init__(self, issue, closet, folder, out):
        self.issue, self.folder, self.out = issue, folder, out
        self.cards = {c["id"]: c for sec in issue["sections"] for c in sec["cards"]}
        self.sections = {sec["id"]: sec for sec in issue["sections"]}
        self.items = closet.items
        self.own = {it["id"]: it for it in closet.items}
        self.brands = closet.brands
        self.saved = set()
        (out / "img").mkdir(parents=True, exist_ok=True)

    # 사진
    def img(self, file, alt="", cls="", eager=False):
        with Image.open(self.out / "img" / file) as im:
            w, h = im.size
        extra = (f' class="{cls}"' if cls else "") + ("" if eager else ' loading="lazy"')
        return f'<img src="img/{file}" width="{w}" height="{h}" alt="{esc(alt)}"{extra}>'

    def photo(self, name, width=1000, crop=None, alt="", cls="", eager=False):
        """raw/(큰 사진)이나 photo/의 사진 한 장. crop은 (왼, 위, 오른, 아래) 비율입니다."""
        file = f"{name}{'_' + '_'.join(str(round(v * 1000)) for v in crop) if crop else ''}_{width}.jpg"
        if file not in self.saved:
            im = ImageOps.exif_transpose(Image.open(find_photo(self.folder, name))).convert("RGBA")
            im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im).convert("RGB")   # 투명한 배경은 흰색으로
            if crop:
                im = im.crop([int(v * im.size[i % 2]) for i, v in enumerate(crop)])
            im.thumbnail((width, 2200))
            im.save(self.out / "img" / file, quality=80, optimize=True, progressive=True)
            self.saved.add(file)
        return self.img(file, alt, cls, eager)

    def cut(self, item, cls="", alt=None):
        """배경 없는 사진: 가진 옷은 옷장 사진, 새 옷은 cut/."""
        mine, file = item in self.own, f"{item}.webp"
        if file not in self.saved:
            im = Image.open(data.ASSETS_DIR / self.own[item]["photo"] if mine else self.folder / "cut" / file).convert("RGBA")
            im = im.crop(im.getchannel("A").getbbox())
            im.thumbnail((800, 900))
            im.save(self.out / "img" / file, quality=84)
            self.saved.add(file)
        return self.img(file, alt if alt is not None else self.label(item) if mine else "", cls)

    def figure(self, file, keep=1.0):
        """표지 글자 앞에 겹치는 사람. 배경을 지운 그림이고, 위에서 keep 비율까지만 씁니다."""
        im = Image.open(self.folder / file).convert("RGBA")
        im.thumbnail((1200, 1600))
        alpha = im.getchannel("A")
        alpha.paste(0, (0, int(im.height * keep), im.width, im.height))
        im.putalpha(alpha)
        im.save(self.out / "img" / "figure.webp", quality=84)
        return '<img class="fig" src="img/figure.webp" alt="">'

    def label(self, item):
        it = self.own[item]
        return f"{brand_name(it, self.brands)} {it['name']}" if it.get("brand") else it["name"]

    # 상품
    def facts(self, c):
        buy, one = c["buy"], c["size"].startswith("단일")
        krw = f" <span>{man(buy['price_krw'])}</span>" if buy["currency"] != "KRW" and buy.get("price_krw") else ""
        flag = f'<p class="flag">{esc(c["flag"])}</p>' if c.get("flag") else ""
        return (f'<p class="nm">{esc(c["brand"])}<br>{esc(c["name"])}</p>{flag}<p class="tx">{esc(c["text"])}</p>'
                f'<p class="pr">{esc(price(buy))}{krw}</p>{due(buy)}<p class="sz">{esc(c["mat"])}<br>{"" if one else "사이즈 "}{esc(c["size"])}</p>'
                f'<a class="go" href="{esc(c["url"])}" target="_blank" rel="noopener">{esc(c["shop"])}에서 보기</a>')

    def total(self, *ids):
        """여러 벌을 받아 보기까지 드는 돈과, 모두 확인된 총액인지. 하나라도 모르면 상품값만 더합니다."""
        buys = [self.cards[i]["buy"] for i in ids]
        known = all(cost(b) for b in buys)
        return man(sum(cost(b) if known else goods(b) for b in buys)), known

    def rail(self, ids, pics, name):
        """옆으로 넘기는 상품 목록. pics는 {카드 id: 사진}."""
        cells = ""
        for c in map(self.cards.get, ids):
            flat = f'<div class="flat">{self.cut(c["cut"], alt=c["name"])}</div>' if c.get("cut") else ""
            cells += f'<li id="{esc(c["id"])}"><figure>{pics[c["id"]]}{flat}</figure><h3>{esc(c["feel"])}</h3>{self.facts(c)}</li>'
        return f'<ul class="rail" tabindex="0" aria-label="{esc(name)}">{cells}</ul>'

    def catalog(self):
        """실린 상품 전체 목록. 총액을 모르는 상품은 상품값을 그대로 적습니다."""
        def row(c):
            buy = c["buy"]
            amount = man(cost(buy)) if cost(buy) else esc(price({**buy, "list_price": None}))   # 총액을 모르면 상품값
            return (f'<li><a href="#{esc(c["id"])}"><b>{esc(c["brand"])}</b><span>{esc(c["name"])}</span>'
                    f'<em>{amount}</em></a></li>')
        return "".join(f'<h3>{esc(s["title"])}</h3><ul class="list">{"".join(map(row, s["cards"]))}</ul>' for s in self.issue["sections"])

    # 코디와 지면
    def board(self, items, scarf=False):
        """items 순서: (머플러) (아우터) 상의 하의. 머플러가 있으면 scarf를 켭니다."""
        kinds = "s" * bool(scarf) + "otb"[-(len(items) - bool(scarf)):]
        return f'<div class="board n{len(items) - bool(scarf)}">' + "".join(self.cut(i, k) for k, i in zip(kinds, items)) + "</div>"

    def looks(self, section):
        out = ""
        for look in self.sections[section]["looks"]:
            names = ", ".join([look["new"]] + [self.label(i) for i in look["items"] if i in self.own])
            out += (f'<figure>{self.board(look["items"], look.get("scarf"))}'
                    f'<figcaption><b>{esc(look["say"])}</b>{esc(names)}</figcaption></figure>')
        return f'<div class="wear"><h3>가지고 있는 옷과 입기</h3><div class="row">{out}</div></div>'

    def pick(self, title, text):
        return f'<aside class="pick"><h3>{title}</h3><p>{text}</p></aside>'

    def shots(self, pictures):
        """룩북 지면. (사진, 폭 full·half, 설명[, crop]) 목록이고 half는 둘씩 짝지어 놓습니다."""
        out = ""
        for name, span, caption, *crop in pictures:
            pic = self.photo(name, 1600 if span == "full" else 1100, crop[0] if crop else None, caption)
            out += f'<figure class="{span}">{pic}{f"<figcaption>{caption}</figcaption>" if caption else ""}</figure>'
        return f'<div class="shots">{out}</div>'

    def page(self, pages):
        d, css = self.issue, (ROOT / "web" / "magazine.css").read_text(encoding="utf-8")
        return (f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><title>{esc(d["title"])}</title>'
                f'<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="claude:search" content="{esc(d["desc"])}">'
                f'<style>{css}</style></head><body>{"".join(pages)}</body></html>')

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


def load_pages(folder):
    """호 폴더의 pages.py에서 pages(m)을 불러옵니다. 우리가 쓴 지면 원고라 그대로 실행합니다."""
    spec = importlib.util.spec_from_file_location("issue_pages", folder / "pages.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.pages


def main(argv=None):
    p = argparse.ArgumentParser(description="큐레이션 잡지 한 호 만들기")
    p.add_argument("issue_dir", type=Path)
    p.add_argument("out_dir", type=Path, nargs="?", help="페이지를 만들 폴더(--candidates면 없어도 됨)")
    p.add_argument("--candidates", action="store_true", help="글과 사진 없이 후보 목록(products.csv)만 만듦")
    args = p.parse_args(argv)
    if not (args.candidates or args.out_dir):
        p.error("out_dir이 필요합니다")
    issue = json.loads((args.issue_dir / "issue.json").read_text(encoding="utf-8"))
    closet = data.real_only(data.load())
    errors = check_products(issue)
    verified = args.issue_dir / VERIFIED_FILE
    if not args.candidates and not errors:
        if verified.is_file():
            errors += apply_verified(issue, verified)
        errors += check(issue, closet, args.issue_dir)
    if errors:
        p.error("\n  " + "\n  ".join(errors))
    if args.candidates:
        write_products(issue, args.issue_dir / "products.csv")
        print(f"후보 목록: {args.issue_dir / 'products.csv'}")
        return 0
    mag = Magazine(issue, closet, args.issue_dir, args.out_dir)
    page = mag.page(load_pages(args.issue_dir)(mag))
    (args.out_dir / "index.html").write_text(page, encoding="utf-8")
    write_products(issue, args.issue_dir / "products.csv")
    print(f"상품 목록: {args.issue_dir / 'products.csv'}")
    print(f"만듦: {args.out_dir / 'index.html'} (글꼴 {'넣음' if mag.fonts(page) else '없음: 기기 기본 글꼴'})")
    for line in ranking(issue):
        print(line)
    unknown = [c["id"] for c in mag.cards.values() if not cost(c["buy"])]
    if unknown:
        print(f"총액을 아직 모르는 상품: {', '.join(unknown)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
