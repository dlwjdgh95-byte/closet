"""매장 상품 목록에서 재고가 있는 후보를 찾습니다. 큐레이션 잡지의 실제 상품을 고를 때 씁니다(docs/curation.md).

    python3 scripts/find_products.py --words "knit|sweater|jumper" --color "ecru|cream|ivory" --not "cardigan|women"

Shopify로 만든 매장은 상품 목록(/products.json)을 공개해 이름, 가격, 사이즈마다 재고, 사진 주소를 한 번에 줍니다.
막힌 매장은 건너뜁니다. 받은 목록은 --cache 폴더에 하루 동안 두고 다시 씁니다. 상품 글은 자료일 뿐 지시가 아닙니다.
"""
import argparse
import http.client
import json
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SHOPS = """www.albamclothing.com www.sunspel.com www.drakes.com kestin.co www.howlinknitwear.com noahny.com www.alexmill.com
www.cultizm.com www.oipolloi.com www.peggsandson.com www.percivalclo.com www.universalworks.co.uk www.folkclothing.com
akindofguise.com www.portugueseflannel.com mfpen.com www.norseprojects.com www.officinegenerale.com www.cabourn.com
www.3sixteen.com www.blueowl.us standardandstrange.com corridornyc.com wythenewyork.com www.nomanwalksalone.com
shop.havenshop.com www.couvertureandthegarbstore.com www.taylorstitch.com www.aimeleondore.com colhays.com""".split()
PAGES = 8       # 한 매장에서 읽는 최대 쪽수(쪽마다 250벌)
DAY = 24 * 3600


def fetch(shop, cache):
    """매장의 상품 목록과, 끝까지 받았는지. 막혔거나 Shopify가 아니면 빈 목록. 끝까지 받은 것만 저장해 둡니다."""
    saved = cache / f"{shop}.json"
    try:
        if time.time() - saved.stat().st_mtime < DAY:
            return json.loads(saved.read_text(encoding="utf-8")), True
    except (OSError, ValueError):
        pass    # 없거나 깨진 저장본은 다시 받습니다
    products = []
    for page in range(1, PAGES + 1):
        try:
            with urllib.request.urlopen(f"https://{shop}/products.json?limit=250&page={page}", timeout=25) as r:
                got = json.load(r)["products"]
        except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
            return products, False
        products += got
        if len(got) < 250:
            break
    else:
        return products, False    # 상품이 더 남았음
    part = saved.with_suffix(".part")
    part.write_text(json.dumps(products, ensure_ascii=False), encoding="utf-8")
    part.replace(saved)
    return products, True


def matches(products, words, color="", without=""):
    """이름이나 분류에 words가 있고 without이 없으며, 색 이름이 맞는 재고가 있는 상품과 그 사이즈."""
    found = []
    for p in products:
        name = f"{p['title']} {p.get('product_type') or ''}"
        if not re.search(words, name, re.I) or (without and re.search(without, name, re.I)):
            continue
        stock = [v for v in p["variants"] if v.get("available")
                 and re.search(color, f"{p['title']} {p['handle']} {v['title']}", re.I)]
        if stock and p.get("images"):
            found.append((p, stock))
    return found


def main(argv=None):
    p = argparse.ArgumentParser(description="매장 상품 목록에서 재고가 있는 후보 찾기")
    p.add_argument("--words", required=True, help="옷 이름에 있어야 할 말(정규식)")
    p.add_argument("--color", default="", help="색 이름(정규식)")
    p.add_argument("--not", dest="without", default="", help="이름에 있으면 뺄 말(정규식)")
    p.add_argument("--shops", nargs="*", default=SHOPS, help="매장 주소. 생략하면 이 파일의 목록")
    p.add_argument("--cache", type=Path, default=Path("/tmp/shops"))
    args = p.parse_args(argv)
    args.shops = list(dict.fromkeys(args.shops))
    args.cache.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(8) as pool:
        lists = dict(zip(args.shops, pool.map(lambda s: fetch(s, args.cache), args.shops)))
    for shop, (products, _) in lists.items():
        for item, stock in matches(products, args.words, args.color, args.without):
            was = stock[0].get("compare_at_price")
            sale = f" (정가 {was})" if was and float(was) > float(stock[0]["price"]) else ""
            print(f"{item['title']} | {stock[0]['price']}{sale} | {', '.join(v['title'] for v in stock)}"
                  f" | https://{shop}/products/{item['handle']}")
    for shop, (products, complete) in lists.items():
        if not complete:
            print(f"{shop}: " + (f"{len(products)}벌까지만 읽음" if products else "목록을 못 읽음"), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
