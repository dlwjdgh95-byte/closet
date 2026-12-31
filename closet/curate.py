"""새 옷 큐레이션: 옷장의 빈틈을 세고, 살까 하는 옷을 가상으로 넣어 봅니다. 쓰는 법과 판단 기준은 docs/curation.md.

옷장 파일은 건드리지 않습니다. 새 옷은 메모리에서만 넣고, 어울리는지는 코디 추천과 같은 규칙(closet/recommend.py)으로 봅니다.
끼는 옷과 겹쳐 입기(니트 안 셔츠, 아우터 안 한 겹)는 셈에서 빼고, 아우터·상의·하의 조합만 셉니다.
"""
import copy
from collections import Counter

from .data import FITS, MATERIALS, PATTERNS, TONES, _check_shape, out_of_use
from .labels import KIND, group
from .presets import ANY, any_tpo
from .presets import ITEM_SLOTS as SLOTS
from .recommend import Context, Outfit, candidates, easy_ok, score_outfit, upper_units

# 계절 이름 -> 그 계절을 대표하는 체감기온(℃, 낮·밤 평균). scoring.yaml의 warmth_by_temp 구간에 듭니다.
SEASONS = {"한겨울": 0, "초겨울": 5, "늦가을·초봄": 8, "봄가을": 12, "초여름·초가을": 19, "한여름": 27}
GOOD_SHARE = .2         # 지금 옷장의 조합 가운데 점수가 이 안에 들면 "좋은 조합"
DEFAULT_MOODS = ["contemporary", "workwear"]    # 옷장에 가장 많은 브랜드(ymc)의 무드
NEEDED = ("name", "slot", "category", "color", "formality", "fit", "warmth", "material", "fabric")


def fitting(closet):
    """지금 편히 맞고 입을 수 있는 옷만 남긴 옷장 사본."""
    view = copy.copy(closet)
    view.items = [it for it in closet.items if it.get("fits_now") != "tight" and not out_of_use(it)]
    return view


def check(closet, spec):
    """새 옷 명세의 문제 목록. 비어 있으면 정상."""
    if not isinstance(spec, dict):
        return ["옷은 사전 형식"]
    errors = [f"{k} 누락" for k in NEEDED if k not in spec]
    if errors:
        return errors
    color, fabric = spec["color"], spec["fabric"]
    if not isinstance(color, dict) or not isinstance(fabric, dict):
        return ["color와 fabric은 사전 형식"]
    allowed = (("slot", spec["slot"], SLOTS), ("category", spec["category"], KIND), ("fit", spec["fit"], FITS),
               ("material", spec["material"], MATERIALS), ("pattern", spec.get("pattern", "solid"), PATTERNS),
               ("color.primary", color.get("primary"), closet.colors), ("color.tone", color.get("tone"), TONES),
               ("fabric.weave", fabric.get("weave"), closet.fabrics))
    errors += [f"{name}: 알 수 없는 값 {value}" for name, value, known in allowed if value not in known]
    if color.get("secondary") is not None and color["secondary"] not in closet.colors:
        errors.append(f"color.secondary: 알 수 없는 값 {color['secondary']}")
    errors += [f"{k}: 1~5 정수" for k in ("formality", "warmth") if spec[k] not in (1, 2, 3, 4, 5)]
    if spec.get("brand") is not None and spec["brand"] not in closet.brands:
        errors.append(f"brand: brands.yaml에 없음 {spec['brand']} (칸을 비우면 됨)")
    moods = spec.get("mood_override")
    if moods is not None and (not isinstance(moods, list) or not moods or any(m not in closet.moods for m in moods)):
        errors.append(f"mood_override: moods.yaml의 무드 목록이어야 함 {moods}")
    errors += _check_shape(spec, {})
    return errors


def new_item(closet, spec, number=1):
    """명세 -> 추천 규칙이 읽는 옷. 브랜드가 없으면 무드는 mood_override나 기본 무드."""
    errors = check(closet, spec)
    if errors:
        raise ValueError(f"{spec.get('name', '새 옷') if isinstance(spec, dict) else '새 옷'}: " + ", ".join(errors))
    moods = spec.get("mood_override") or (closet.brands[spec["brand"]]["moods"] if spec.get("brand") else DEFAULT_MOODS)
    return {"pattern": "solid", **spec, "id": f"new-{number:03d}", "moods": list(moods)}


def combos(closet, temp, must=None):
    """이 기온에 꼭 맞는 아우터·상의·하의 조합을 점수순으로. must가 있으면 그 옷이 든 것만."""
    view, ctx, cache = any_tpo(closet), Context(ANY, temp), {}
    units = [(o, t) for o, m, t, inner in upper_units(view, ctx).get(0, []) if m is None and not inner]
    bottoms = candidates(view, ctx).get("bottom", [])
    if must and must["slot"] == "bottom":
        bottoms = [b for b in bottoms if b["id"] == must["id"]]
    elif must:
        units = [u for u in units if any(x and x["id"] == must["id"] for x in u)]
    out = []
    for outer, top in units:
        for bottom in bottoms:
            if easy_ok(outer, None, top, bottom):
                items = {"outer": outer, "top": top, "bottom": bottom}
                out.append(score_outfit(view, ctx, Outfit({s: it for s, it in items.items() if it}), cache))
    return sorted(out, key=lambda o: -o.total)


def baseline(closet):
    """지금 옷장(편히 맞는 옷): 계절마다 조합, "좋은 조합"의 점수 선, 계절마다 좋은 조합 수."""
    view = fitting(closet)
    by_season = {name: combos(view, temp) for name, temp in SEASONS.items()}
    scores = sorted((o.total for outfits in by_season.values() for o in outfits), reverse=True)
    line = scores[int(len(scores) * GOOD_SHARE)] if scores else 0
    good = {name: sum(o.total >= line for o in outfits) for name, outfits in by_season.items()}
    return {"closet": view, "line": line, "good": good, "combos": by_season}


def diagnose(closet, base=None):
    """옷장의 빈틈을 볼 숫자: 계절마다 좋은 조합 수와 쓸 수 있는 옷 수, 칸마다 종류·색·명암."""
    base = base or baseline(closet)
    seasons = {name: {"good": base["good"][name],
                      **{s: len({o.items[s]["id"] for o in outfits if s in o.items}) for s in SLOTS}}
               for name, outfits in base["combos"].items()}
    slots = {}
    for slot in SLOTS:
        items = [it for it in base["closet"].items if it["slot"] == slot]
        slots[slot] = {"fits": len(items), "all": sum(it["slot"] == slot for it in closet.items),
                       "kinds": Counter(group(it) for it in items).most_common(),
                       "colors": Counter(closet.colors[it["color"]["primary"]]["label"] for it in items).most_common(),
                       "tones": Counter(it["color"]["tone"] for it in items).most_common(),
                       "materials": Counter(it["material"] for it in items).most_common()}
    return {"seasons": seasons, "slots": slots}


def stand_ins(closet, item):
    """이미 가진 옷 가운데 새 옷을 대신할 만한 옷: 같은 분류, 같은 명암, 보온도 차이 1 이하, 같은 색이거나 둘 다 기본색.
    지금 작거나 끼는 옷도 넣습니다(감량하면 돌아올 옷)."""
    def neutral(it):
        return closet.colors[it["color"]["primary"]]["neutral"]
    return [it for it in closet.items
            if it["slot"] == item["slot"] and group(it) == group(item) and it["color"]["tone"] == item["color"]["tone"]
            and abs(it["warmth"] - item["warmth"]) <= 1
            and (it["color"]["primary"] == item["color"]["primary"] or (neutral(it) and neutral(item)))]


def try_on(closet, item, base=None, looks=3):
    """새 옷 한 벌을 넣어 본 결과: 계절마다 느는 좋은 조합 수, 어울리는 가진 옷 수, 서로 옷이 겹치지 않는 코디, 대신할 옷."""
    base = base or baseline(closet)
    view = copy.copy(base["closet"])
    view.items = view.items + [item]
    added, partners, best = {}, set(), []
    for name, temp in SEASONS.items():
        good = [o for o in combos(view, temp, item) if o.total >= base["line"]]
        added[name] = len(good)
        partners |= {it["id"] for o in good for it in o.items.values()} - {item["id"]}
        best += good
    best.sort(key=lambda o: -o.total)
    picked, used = [], set()
    for o in best:
        others = {it["id"] for it in o.items.values()} - {item["id"]}
        if not others & used and len(picked) < looks:
            picked.append(o)
            used |= others
    return {"added": added, "partners": len(partners), "looks": picked, "stand_ins": stand_ins(closet, item)}
