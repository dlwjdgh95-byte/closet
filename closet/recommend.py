"""추천 로직: 날씨와 TPO로 먼저 거르고, 남은 조합을 색·격식·핏·무드 점수로 순위 매깁니다."""
import math
from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations, product

from .data import _LONG_OUTERS, fabric, is_mid, is_sample, out_of_use, shape
from .labels import TUCK_LABELS

CORE_SLOTS = ("outer", "top", "bottom", "shoes")
# 겹쳐 입기: mid는 아우터 안에 받쳐 입는 겉옷(가디건·베스트·이너 다운·블레이저), inner는 니트 안 셔츠
SCORED_SLOTS = ("outer", "mid", "top", "bottom", "shoes")
SHOWN_SLOTS = ("outer", "mid", "top", "inner", "bottom", "shoes", "accessory")
LENGTH_RANK = {"short": 0, "cropped": 0, "regular": 1, "long": 2}
FIT_WIDTH = {"slim": 0, "regular": 1, "relaxed": 2, "oversized": 3}
AXIS_LABELS = {"color": "색", "formality": "격식", "fit": "핏", "fabric": "소재", "mood": "무드"}
BULKY_MIDS = ("cardigan", "blazer")   # 소매가 있어 여러 겹 겹치면 어깨가 뭉치는 받쳐 입는 옷


@dataclass
class Context:
    tpo: str
    temp: float          # 체감기온(℃)
    rain: bool = False


@dataclass
class Outfit:
    items: dict                      # slot -> 옷 (없는 슬롯은 빠짐)
    scores: dict = field(default_factory=dict)
    reasons: dict = field(default_factory=dict)
    total: float = 0.0
    weather_gap: int = 0             # 목표 보온도와의 차이. 0이면 날씨에 딱 맞음
    tuck: str = ""                   # tucked / untucked (점수에는 넣지 않고 표시만)
    needs_inner: bool = False        # 니트 안에 셔츠를 받쳐 입는 조합. 셔츠는 코디를 고른 뒤 정합니다
    loose: tuple = ()                # 점수에 넣지 않는 슬롯(샘플 신발). 코디를 고른 뒤에 붙입니다

    @property
    def core(self):
        """점수를 매기는 옷. 니트 안 셔츠(inner)는 깃만 보여서 넣지 않습니다."""
        return [self.items[s] for s in SCORED_SLOTS if s in self.items and s not in self.loose]


# ---------- 1. 필터 ----------

def _warmth_row(closet, temp):
    for row in closet.scoring["warmth_by_temp"]:
        if temp >= row["min_temp"]:
            return row
    return {"warmth": 5}


def bands(closet):
    """기온 구간의 아래 끝(℃) 목록, 더운 구간부터. 같은 구간 안에서는 기온이 달라도 추천이 같습니다.

    추천은 기온을 warmth_by_temp의 줄로만 쓰므로, 구간마다 코디를 미리 만들어 둘 수 있습니다(closet/presets.py)."""
    return [row["min_temp"] for row in closet.scoring["warmth_by_temp"]]


def band_of(closet, temp):
    """이 기온이 드는 구간의 번호(bands의 자리)."""
    for i, low in enumerate(bands(closet)):
        if temp >= low:
            return i
    return len(bands(closet)) - 1


def target_warmth(closet, temp):
    return _warmth_row(closet, temp)["warmth"]


def warmth_range(closet, temp, layered=False, inner=False):
    """이 기온에 딱 맞는 윗몸 보온도의 범위 (아래, 위).

    목표가 4.5처럼 중간이면 4와 5가 모두 맞습니다. 한 벌씩 입은 코디는 upto까지 맞는 것으로 봅니다
    (추운 날 코트+니트처럼 도톰한 옷 두 겹은 6). 아우터 안에 한 겹 더 받쳐 입은 코디(layered)는
    목표까지만 맞습니다. 그래야 겹쳐 입은 코디가 한 벌씩 입은 코디보다 덥게 나오지 않습니다.
    from이 있는 줄(영하)은 아래 끝이 from이고, 받쳐 입은 코디도 from까지는 맞습니다.
    니트 안에 셔츠를 받쳐 입은 코디(inner)는 from_with_inner가 있으면 그 값이 아래 끝입니다
    (12-19 사용자: 영하엔 자켓+니트에 셔츠 한 장 받쳐 입었으면 좋았겠다).
    """
    row = _warmth_row(closet, temp)
    target = row["warmth"]
    lo = row.get("from", math.floor(target))      # 영하 구간은 목표보다 한 단계 더 두꺼워야 맞음
    if inner and "from_with_inner" in row:
        lo = row["from_with_inner"]
    hi = max(math.ceil(target), lo)
    return lo, hi if layered else max(hi, row.get("upto", 0))


def warmth_gap(closet, upper, temp, layered=False, inner=False):
    """윗몸 보온도가 맞는 범위에서 몇 단계 벗어났는지. 0이면 딱 맞음, 음수 없이 크기만."""
    lo, hi = warmth_range(closet, temp, layered, inner)
    return math.ceil(max(lo - upper, upper - hi, 0))


def wearable(closet, ctx):
    """슬롯별로 두께와 상관없이 오늘 입을 수 있는 옷: 지금 맞고, TPO 격식 범위 안이고, 비에 괜찮은 옷."""
    lo, hi = closet.tpo[ctx.tpo]["formality"]
    avoid = set(closet.scoring["rain_avoid_materials"]) if ctx.rain else set()
    out = {}
    for it in closet.items:
        # 지금 안 맞는 옷(too_small)과 쉬는 옷(on_hold)은 후보에서 뺌. unchecked(아직 체크 안 한 새 옷)는 맞는 옷과 같게 다룸
        if out_of_use(it):
            continue
        if not lo <= it["formality"] <= hi:
            continue
        if it["material"] in avoid:
            continue
        out.setdefault(it["slot"], []).append(it)
    return out


def candidates(closet, ctx):
    """슬롯별로 오늘 입을 수 있는 옷만 남깁니다(한 벌만 입을 때 기온에 맞는 두께까지)."""
    target = target_warmth(closet, ctx.temp)
    out = {}
    for slot, items in wearable(closet, ctx).items():
        below, above = closet.scoring["warmth_tolerance"][slot]
        keep = [it for it in items
                if "warmth" not in it or target + below <= it["warmth"] <= target + above]
        if keep:
            out[slot] = keep
    return out


def outer_options(closet, ctx, outers):
    """아우터 선택지. None은 아우터 없이 입는 경우입니다."""
    target = target_warmth(closet, ctx.temp)
    rule = closet.scoring["outer"]
    if target <= rule["none_until"] or _warmth_row(closet, ctx.temp).get("no_outer"):
        return [None]
    if target >= rule["required_from"]:
        return list(outers)
    return [None] + list(outers)


# ---------- 1-2. 겹쳐 입기 ----------

def layering(closet):
    return closet.scoring.get("layering") or {}


def layered_warmth(closet, layers, mid=None):
    """겹쳐 입은 윗몸의 보온도. 가장 따뜻한 옷을 기준으로, 도톰한 옷이 한 겹 더 있을 때마다 한 단계 올립니다.

    5에서 자르지 않습니다. 코트+블레이저+니트(7)가 코트+니트(6)와 같은 두께로 보이면
    겹쳐 입은 코디가 한 벌씩 입은 코디보다 덥게 나옵니다.
    """
    cfg = layering(closet)
    thick = cfg.get("thick")
    extra = max(0, sum(1 for w in layers if w >= thick) - 1) if thick else 0
    if thick and mid is not None and mid < thick:    # 아우터 안에 받쳐 입은 얇은 겉옷(나일론 자켓·얇은 베스트)도 한 겹
        extra += cfg.get("thin_mid", 0)
    return max(layers) + extra


def can_take_inner(top, shirt):
    """니트·맨투맨(top) 안에 이 셔츠를 받쳐 입을 수 있는지. 깃이 나오는 목선이고, 셔츠가 얇고 넣입이 가능해야 합니다."""
    return (top["category"] in ("knit", "sweatshirt") and shape(top)["neck"] in ("crew", "v", "half_zip")
            and shirt["category"] == "shirt" and shirt["warmth"] <= 2 and shirt.get("tuck") != "never"
            and FIT_WIDTH[shirt["fit"]] <= FIT_WIDTH[top["fit"]] + 1)


def can_go_under(closet, outer, mid):
    """아우터(outer) 안에 이 옷(mid)을 받쳐 입을 수 있는지. 품이 더 넓거나 기장이 더 길어 밖으로 나오면 안 됩니다."""
    if mid["id"] == outer["id"] or not is_mid(mid):
        return False
    if FIT_WIDTH[mid["fit"]] > FIT_WIDTH[outer["fit"]]:
        return False
    if LENGTH_RANK[shape(mid)["length"]] > LENGTH_RANK[shape(outer)["length"]]:
        return False
    if mid["category"] == "blazer":           # 블레이저는 코트 안에만 (긴 셔츠 자켓처럼 기장만 긴 자켓 안은 제외)
        return bool(layering(closet).get("blazer_under_coat")) and shape(outer)["length"] == "long" \
            and outer["category"] in _LONG_OUTERS
    if is_mid(outer):                         # 받쳐 입는 옷끼리는 블레이저 안 가디건·베스트만
        return outer["category"] == "blazer" and mid["category"] in ("cardigan", "vest")
    return True


EASY_TOPS = ("shirt", "knit")
EASY_BOTTOM_FITS = ("relaxed", "oversized")


def easy_ok(outer, mid, top, bottom):
    """입기 어려운 옷(easy_only, 예: 부클 자켓)은 무지 셔츠·니트(하프집 제외), 넉넉한 하의하고만 묶습니다."""
    if not any(o and o.get("easy_only") for o in (outer, mid)):
        return True
    return (top["category"] in EASY_TOPS and top["pattern"] == "solid" and shape(top)["neck"] != "half_zip"
            and bottom["fit"] in EASY_BOTTOM_FITS)


def upper_units(closet, ctx):
    """윗몸 조합(아우터, 받쳐 입는 겉옷, 상의, 셔츠를 받칠지)을 날씨와의 차이별로 묶어 돌려줍니다.

    {차이: [(outer|None, mid|None, top, needs_inner), ...]}. 차이 0이 기온에 딱 맞는 조합입니다.
    한 벌씩만 입는 조합은 예전 규칙 그대로이고, 겹친 조합은 겹친 뒤의 보온도로 같은 허용 범위를 봅니다.
    """
    cfg, target = layering(closet), target_warmth(closet, ctx.temp)
    pool, cands = wearable(closet, ctx), candidates(closet, ctx)
    tol = closet.scoring["warmth_tolerance"]
    top_lo, top_hi = target + tol["top"][0], target + tol["top"][1]
    out_lo, out_hi = target + tol["outer"][0], target + tol["outer"][1]

    tops = [(t, False, t["warmth"]) for t in pool.get("top", []) if t["warmth"] <= top_hi]
    if cfg.get("inner_shirt") and target >= cfg.get("inner_from", 3):
        for t in pool.get("top", []):
            w = min(5, t["warmth"] + 1)
            if top_lo <= w <= top_hi and any(can_take_inner(t, s) for s in pool.get("top", [])):
                tops.append((t, True, w))

    need_sleeves = target >= closet.scoring["outer"]["required_from"]   # 추운 날 베스트만 걸치는 조합은 뺌
    outers = [(o, None) for o in outer_options(closet, ctx, cands.get("outer", []))
              if not (o and need_sleeves and o["category"] == "vest") and not (o and o.get("mid_only"))]
    if cfg.get("mid") and target >= cfg.get("mid_from", 4):
        for o in pool.get("outer", []):
            for m in pool.get("outer", []):
                if can_go_under(closet, o, m) and not o.get("mid_only") and \
                        not (need_sleeves and o["category"] == "vest") and \
                        out_lo <= layered_warmth(closet, [o["warmth"], m["warmth"]]) <= out_hi:
                    outers.append((o, m))

    groups = {}
    four = cfg.get("four_layers", False)
    top_from = _warmth_row(closet, ctx.temp).get("top_from", 0)   # 추운 날 셔츠 한 장만 입는 조합은 뺌
    for (o, m), (t, inner, tw) in product(outers, tops):
        if max(tw, m["warmth"] if m else 0) < top_lo:    # 아우터 안이 너무 얇음
            continue
        if tw < top_from:
            continue
        if inner and m and m["category"] in BULKY_MIDS and not four:   # 셔츠+니트+가디건+아우터: 소매가 네 겹
            continue
        layers = [x["warmth"] for x in (o, m) if x] + [tw]
        gap = warmth_gap(closet, layered_warmth(closet, layers, m["warmth"] if m else None), ctx.temp, bool(m), inner)
        groups.setdefault(gap, []).append((o, m, t, inner))
    return groups


def pick_inner(closet, outfit, shirts, used):
    """니트 안에 받쳐 입을 셔츠 하나. 깃만 보이므로 니트와 명암이 다르고 색·패턴이 조용한 셔츠를 고릅니다."""
    core, top = outfit.core, outfit.items["top"]
    families = {closet.colors[it["color"]["primary"]].get("family") for it in core
                if not closet.colors[it["color"]["primary"]]["neutral"]}
    patterned = sum(1 for it in core if it["pattern"] != "solid")
    best, best_score = None, None
    for s in shirts:
        if not can_take_inner(top, s) or any(s["id"] == it["id"] for it in outfit.items.values()):
            continue
        color = closet.colors[s["color"]["primary"]]
        contrast = 1.0 if s["color"]["tone"] != top["color"]["tone"] else 0.6
        harmony = 1.0 if color["neutral"] or color.get("family") in families else 0.9 if not families else 0.3
        pattern = 1.0 if s["pattern"] == "solid" else 0.9 if patterned == 0 else 0.3
        formality = max(0.0, 1 - abs(s["formality"] - top["formality"]) / 2)
        score = 0.4 * contrast + 0.3 * harmony + 0.15 * pattern + 0.15 * formality
        score -= 0.15 * min(used[s["id"]], 3) + (closet.scoring.get("tight_penalty", 0.05) if s.get("fits_now") == "tight" else 0)
        if best_score is None or score > best_score:
            best, best_score = s, score
    return best


# ---------- 2. 점수 (각 0~1) ----------

def _roles(core):
    """옷 목록을 역할별로 나눕니다. 아우터가 둘이면 앞의 것이 겉옷, 뒤의 것이 받쳐 입는 옷(mid)입니다."""
    roles = {}
    for it in core:
        slot = "mid" if it["slot"] == "outer" and "outer" in roles else it["slot"]
        roles.setdefault(slot, it)
    return roles


def _label(closet, color):
    return closet.colors[color]["label"]


def _step(values, n):
    """단계별 값 목록에서 n번째. 목록보다 크면 마지막 값."""
    return values[min(n, len(values) - 1)]


def score_color(closet, core):
    families = {}
    for it in core:
        for key in ("primary", "secondary"):
            if key == "secondary" and it["color"].get("secondary_hidden"):   # 안감처럼 겉에서 안 보이는 색
                continue
            c = it["color"].get(key)
            if c and not closet.colors[c]["neutral"]:
                families.setdefault(closet.colors[c].get("family", c), c)
    cfg = closet.scoring.get("color") or {}
    n = len(families)
    points = ", ".join(_label(closet, c) for c in families.values())
    palette = _step(cfg.get("palette", (1.0, 1.0, 0.5, 0.2)), n)
    why = ("기본색으로만 구성" if n == 0 else f"기본색 바탕에 포인트 색 하나({points})" if n == 1
           else f"유채색이 두 계열({points})" if n == 2 else f"유채색이 너무 많음({points})")

    by_slot = _roles(core)
    top, bottom, outer = by_slot["top"], by_slot["bottom"], by_slot.get("outer")
    levels = cfg.get("contrast", (1.0, 0.9, 0.8))
    if top["color"]["tone"] != bottom["color"]["tone"]:
        contrast = levels[0]
        why += ", 위아래 명암 대비"
    elif outer and outer["color"]["tone"] != top["color"]["tone"]:
        contrast = levels[1]
    else:
        contrast = levels[2]
        why += ", 톤온톤"

    patterned = sum(1 for it in core if it["pattern"] != "solid")
    pattern = _step(cfg.get("pattern", (1.0, 1.0, 0.4, 0.1)), patterned)
    if patterned >= 2:
        why += f", 패턴 {patterned}개가 겹침"
    return 0.5 * palette + 0.3 * contrast + 0.2 * pattern, why


def score_formality(closet, core, tpo):
    cfg = closet.scoring.get("formality") or {}
    levels = [it["formality"] for it in core]
    spread = max(levels) - min(levels)
    bottom_item = _roles(core)["bottom"]
    bottom = bottom_item["formality"]
    upper = max(it["formality"] for it in core if it is not bottom_item)
    if spread <= 1:
        consistency, why = _step(cfg.get("even", (1.0, 0.95)), spread), "격식이 고름"
    elif spread == 2 and bottom < max(levels):
        # 윗옷이 더 차려입은 쪽(자켓에 편한 바지). 격식을 일부러 섞는 드레스 다운으로 봅니다.
        consistency, why = cfg.get("dress_down", 0.85), f"격식을 섞음({min(levels)}~{max(levels)}, 윗옷이 단정)"
    elif spread == 2 and upper == max(levels):
        # 바지와 윗옷 한 벌이 함께 단정하고 나머지만 편한 옷(코트·블레이저에 슬랙스, 안에 캐주얼 셔츠). 이것도 드레스 다운입니다.
        consistency, why = cfg.get("dress_down", 0.85), f"격식을 섞음({min(levels)}~{max(levels)}, 윗옷과 바지가 함께 단정)"
    elif spread == 2:
        consistency, why = cfg.get("dressy_bottom", 0.8), f"격식을 섞음({min(levels)}~{max(levels)}, 바지만 단정)"
    else:
        consistency, why = cfg.get("far", 0.0), f"격식 차이가 큼({min(levels)}~{max(levels)})"
    mean = sum(levels) / len(levels)
    spec = closet.tpo[tpo]
    target = spec.get("target", sum(spec["formality"]) / 2)
    closeness = max(0.0, 1 - abs(mean - target) / 1.5)
    return 0.7 * consistency + 0.3 * closeness, f"{why}, 평균 {mean:.1f}"


SAME_FIT = {"slim": (0.6, "위아래 모두 슬림"), "regular": (0.9, "위아래 모두 레귤러"),
            "relaxed": (1.0, "위아래 모두 여유 있는 핏"), "oversized": (0.6, "위아래 모두 오버핏")}


def proportion(by_slot, tuck, cfg):
    """기장·밑위·넣입이 만드는 비율. (점수, 이유). tuck을 모르면 None."""
    if not tuck:
        return None
    top, bottom, outer = by_slot["top"], by_slot["bottom"], by_slot.get("outer")
    if outer and outer["category"] == "vest":
        outer = None
    t, b = shape(top), shape(bottom)
    if tuck == "tucked" and b["waist"] != "belted":
        return cfg.get("tucked_elastic", 0.4), "밴딩 허리에 넣입"
    if tuck == "untucked" and t["length"] == "long" and t["hem"] != "rib" \
            and not (outer and shape(outer)["length"] == "long"):   # 립 밑단 니트·맨투맨은 길어도 빼입는 옷
        return cfg.get("long_untucked", 0.4), "긴 상의를 빼입"
    waist_shown = tuck == "tucked" or t["length"] == "short" or (outer and shape(outer)["length"] == "cropped")
    if b["rise"] == "high" and waist_shown:
        return cfg.get("high_waist", 1.0), "허리선이 높아 비율이 좋음"
    return cfg.get("plain", 0.9), ""


def score_fit(core, tuck=None, cfg=None):
    """위아래 품의 균형에, 넣입/빼입이 정해져 있으면(tuck) 기장·밑위가 만드는 비율을 더합니다."""
    cfg = cfg or {}
    by_slot = _roles(core)
    top, bottom = FIT_WIDTH[by_slot["top"]["fit"]], FIT_WIDTH[by_slot["bottom"]["fit"]]
    diff = abs(top - bottom)
    if diff:
        score = _step(cfg.get("apart", (1.0, 0.9, 0.7)), diff - 1)
        why = "위아래 실루엣 차이가 큼" if diff == 3 else \
            "상의가 여유 있고 하의가 정돈됨" if top > bottom else "상의가 단정하고 하의가 여유 있음"
    else:
        name = by_slot["top"]["fit"]
        score, why = (cfg.get("same") or {}).get(name, SAME_FIT[name][0]), SAME_FIT[name][1]
    ratio = proportion(by_slot, tuck, cfg)
    if ratio:
        w = cfg.get("proportion_weight", 0.4)
        score = (1 - w) * score + w * ratio[0]
        why += f", {ratio[1]}" if ratio[1] else ""
    over = [FIT_WIDTH[by_slot[s]["fit"]] for s in ("outer", "mid") if s in by_slot]
    if over:
        gap = top - min(over)   # 아우터가 상의보다 좁으면 불편
        if gap >= 2:
            score, why = score * 0.5, why + ", 아우터가 상의보다 많이 좁음"
        elif gap == 1:
            score, why = score * 0.8, why + ", 아우터가 상의보다 좁음"
    return score, why


def fabric_pairs(by_slot):
    """소재가 맞닿아 보이는 옷 쌍: 윗몸에서 바로 겹친 옷끼리, 그리고 윗옷 하나하나와 하의. 셋업 한 벌은 뺍니다."""
    upper = [by_slot[s] for s in ("outer", "mid", "top") if s in by_slot]
    pairs = list(zip(upper, upper[1:])) + [(u, by_slot["bottom"]) for u in upper]
    return [(a, b) for a, b in pairs if a.get("setup_with") != b["id"] and b.get("setup_with") != a["id"]]


def score_fabric(closet, core):
    """소재: 맞닿는 옷끼리 표면과 조직 크기가 다르면 좋고, 셋업이 아닌데 위아래가 같은 소재면 유니폼처럼 보여 깎습니다."""
    cfg = closet.scoring.get("fabric") or {}
    by_slot = _roles(core)
    seen = [(by_slot[s], fabric(by_slot[s], closet.fabrics)) for s in ("outer", "mid", "top", "bottom") if s in by_slot]
    known = {it["id"]: f for it, f in seen if f}
    pairs = [(known[a["id"]], known[b["id"]]) for a, b in fabric_pairs(by_slot) if a["id"] in known and b["id"] in known]
    if len(known) < 2:
        return cfg.get("unknown", 0.85), "소재 정보 없음"
    if not pairs:                                      # 셋업 위아래만 입은 경우
        return 1.0, "셋업"
    # 한 쌍마다 표면·조직 크기 중 다른 것의 수(0~2)로 단계를 정하고, 모든 쌍을 평균합니다.
    steps = cfg.get("contrast", (0.85, 0.95, 1.0))
    levels = [(a["surface"] != b["surface"]) + (a["scale"] != b["scale"]) for a, b in pairs]
    score = sum(_step(steps, n) for n in levels) / len(levels)
    flat = levels.count(0)
    why = ("소재 결이 모두 비슷함" if flat == len(levels) else "맞닿는 옷마다 소재 결이 다름" if flat == 0
           else "소재 결이 일부만 다름")
    bottom, fb = by_slot["bottom"], fabric(by_slot["bottom"], closet.fabrics)
    for it, f in seen:
        if it is bottom or not f or not fb or f["weave"] != fb["weave"]:
            continue
        if it.get("setup_with") == bottom["id"] or bottom.get("setup_with") == it["id"]:
            continue                                   # 셋업은 같은 소재가 의도
        if it["color"]["primary"] == bottom["color"]["primary"]:
            return min(score, cfg.get("same_weave_same_colour", 0.3)), f"셋업이 아닌데 위아래가 같은 색 {fb['label']}"
        if f["surface"] != "smooth":
            score, why = min(score, cfg.get("same_weave", 0.6)), f"위아래가 같은 소재({fb['label']})"
    return score, why


def mood_relation(closet, a, b):
    """두 옷의 무드 궁합: 1 같은 무드 / 0.75 어울림 / 0.5 중립 / 0 충돌"""
    if set(a) & set(b):
        return 1.0
    pairs = {frozenset((x, y)) for x in a for y in b}
    if pairs & closet.mood_pairs["good"]:
        return 0.75
    if pairs & closet.mood_pairs["clash"]:
        return 0.0
    return 0.5


def score_mood(closet, core, cache=None):
    cache = {} if cache is None else cache   # recommend는 같은 옷 쌍을 수십만 번 보므로 기억해 둠
    rels = []
    for a, b in combinations(core, 2):
        key = (a["id"], b["id"])
        if key not in cache:
            cache[key] = mood_relation(closet, a["moods"], b["moods"])
        rels.append((cache[key], a, b))
    score = sum(r for r, _, _ in rels) / len(rels)
    clashes = [f"{a['name']}와 {b['name']}" for r, a, b in rels if r == 0.0]
    if clashes:
        return score, "무드 충돌: " + ", ".join(clashes)
    counts = {}
    for it in core:
        for m in it["moods"]:
            counts[m] = counts.get(m, 0) + 1
    main = max(counts, key=counts.get)
    name = closet.moods[main].split(" (")[0]
    return score, f"{name} 무드 중심" if counts[main] >= len(core) - 1 else "무드가 무난하게 섞임"


def weather_fit(closet, outfit, temp):
    """날씨는 점수가 아니라 필터입니다. 목표 보온도와의 차이(0이면 딱 맞음)를 돌려줍니다."""
    target = target_warmth(closet, temp)
    by_slot = outfit.items
    layers = [by_slot[s]["warmth"] for s in ("outer", "mid") if s in by_slot]
    layers.append(min(5, by_slot["top"]["warmth"] + (1 if outfit.needs_inner else 0)))
    upper = layered_warmth(closet, layers, by_slot["mid"]["warmth"] if "mid" in by_slot else None)
    lo, hi = warmth_range(closet, temp, "mid" in by_slot, outfit.needs_inner)
    if upper < lo:
        why = "조금 춥게 느껴질 수 있음"
    elif upper > hi:
        why = "조금 덥게 느껴질 수 있음"
    else:
        why = "기온에 맞는 두께"     # 목표가 4.5처럼 중간이면 4와 5가 모두 맞는 두께
    if by_slot["bottom"]["warmth"] <= target - 2:
        why += ", 하의는 얇은 편"
    return warmth_gap(closet, upper, temp, "mid" in by_slot, outfit.needs_inner), why


def score_outfit(closet, ctx, outfit, cache=None):
    """코디 하나의 점수. cache는 recommend가 한 번 도는 동안 같은 계산을 다시 하지 않으려고 넘기는 사전입니다."""
    cache = {} if cache is None else cache
    core = outfit.core
    top, bottom, outer = outfit.items["top"], outfit.items["bottom"], outfit.items.get("outer")
    key = ("tuck", top["id"], bottom["id"], outer and outer["id"])
    if key not in cache:
        cache[key] = tuck_style(top, bottom, outer)
    tuck = cache[key]
    parts = {
        "color": score_color(closet, core),
        "formality": score_formality(closet, core, ctx.tpo),
        "fit": score_fit(core, tuck[0], closet.scoring.get("fit")),
        "fabric": score_fabric(closet, core),
        "mood": score_mood(closet, core, cache),
    }
    weights = {k: w for k, w in closet.scoring["weights"].items() if k in parts}
    parts = {k: v for k, v in parts.items() if k in weights}
    outfit.scores = {k: round(v[0], 3) for k, v in parts.items()}
    outfit.reasons = {k: v[1] for k, v in parts.items()}
    total = sum(weights[k] * v[0] for k, v in parts.items()) / sum(weights[k] for k in parts)
    # 끼는 옷(fits_now: tight)은 한 벌마다 점수를 조금 깎습니다. 편한 옷이 먼저 나오고, 대안이 없을 때만 올라옵니다.
    tight = [it for it in core if it.get("fits_now") == "tight"]
    if tight:
        total -= closet.scoring.get("tight_penalty", 0.05) * len(tight)
        outfit.reasons["fits_now"] = "끼는 옷: " + ", ".join(it["name"] for it in tight)
    outfit.total = round(max(total, 0.0), 4)
    outfit.weather_gap, outfit.reasons["weather"] = weather_fit(closet, outfit, ctx.temp)
    if "mid" in outfit.items:
        outfit.reasons["layer"] = f"아우터 안에 {outfit.items['mid']['name']}"
    outfit.tuck, outfit.reasons["tuck"] = tuck
    return outfit


# ---------- 3. 넣입/빼입 ----------

def tuck_style(top, bottom, outer=None):
    """상의를 넣입으로 할지 빼입으로 할지 정합니다. (tucked | untucked, 이유). 위 규칙부터 먼저 적용합니다.

    표시만 하고 점수에는 넣지 않습니다. 모양 속성 대부분이 사진 추정값이라 순위를 흔들지 않게 합니다.
    """
    t, b = shape(top), shape(bottom)
    if outer and outer["category"] == "vest":     # 베스트는 상의 밑단 판단에 영향 없음
        outer = None
    o = shape(outer) if outer else {}
    belted = b["waist"] == "belted"
    if top.get("tuck") == "never":
        return "untucked", "빼입는 옷"
    if top.get("tuck") == "prefer":
        return "tucked", "넣입는 옷"
    if top["category"] == "shirt" and t["length"] == "long" and top["fit"] != "oversized":
        return "tucked", "긴 셔츠"                  # 사용자 기준: 긴 셔츠는 빼입으면 어색함
    if t["hem"] == "rib":
        return "untucked", "밑단이 립(시보리)"
    if top.get("warmth", 0) >= 4:
        return "untucked", "두꺼운 상의"
    if t["length"] == "short" and t["hem"] == "straight":
        return "untucked", "짧은 일자 밑단"
    if not belted:
        return "untucked", "밴딩 허리"
    if outer and outer.get("setup_with") == bottom["id"]:
        return "tucked", "셋업"
    if outer and outer["category"] == "blazer":
        return "tucked", "블레이저에 벨트 허리 하의"
    if top["category"] == "shirt" and top["fit"] != "oversized":
        if bottom["formality"] >= 4:
            return "tucked", "단정한 하의"
        if b["rise"] == "high":
            return "tucked", "밑위가 높은 하의"
        if t["length"] == "long" and bottom["category"] == "slacks":
            return "tucked", "긴 셔츠에 슬랙스"
    if o.get("length") == "cropped" and t["length"] == "long":
        return "tucked", "짧은 아우터 아래 긴 셔츠"
    if top["fit"] == "oversized":
        return "untucked", "오버핏 상의"
    return "untucked", "기본"


# ---------- 4. 액세서리 ----------

def pick_accessory(closet, outfit, accessories, least=0.6):
    """코어 코디에 가장 잘 맞는 액세서리 하나. 점수가 least를 넘는 것이 없으면 None."""
    core = outfit.core
    mean = sum(it["formality"] for it in core) / len(core)
    used = {closet.colors[it["color"]["primary"]].get("family") for it in core}
    best, best_score = None, least
    for acc in accessories:
        mood = sum(mood_relation(closet, acc["moods"], it["moods"]) for it in core) / len(core)
        formality = max(0.0, 1 - abs(acc["formality"] - mean) / 2)
        color = closet.colors[acc["color"]["primary"]]
        # 기본색이거나 이미 쓴 계열이면 안전, 코디에 유채색이 없으면 포인트로 허용
        harmony = 1.0 if color["neutral"] or color.get("family") in used else \
            0.9 if used == {None} else 0.3
        score = 0.4 * mood + 0.3 * formality + 0.3 * harmony
        if score > best_score:
            best, best_score = acc, score
    return best


# ---------- 5. 순위 ----------

def _clothes(outfit):
    """신발을 뺀 옷(아우터·받쳐 입는 옷·상의·하의)의 id. 신발은 몇 켤레 안 돼 겹쳐도 됩니다."""
    return [it["id"] for it in outfit.core if it["slot"] != "shoes"]


def pick_varied(outfits, n, margin=0.0, avoid=()):
    """점수순으로 줄 세운 조합에서 n개를 고릅니다.

    1등과 점수 차이가 margin 안인 조합은 똑같이 좋은 것으로 보고, 그 안에서는
    이미 고른 코디(와 avoid에 든 옷)와 옷이 가장 덜 겹치는 조합부터 고릅니다.
    그것만으로 n개가 안 되면 나머지를 점수순으로 채웁니다.
    서로 한 벌만 다른 코디(신발만 바꾼 것 등)는 건너뛰고, 그러고도 n개가 안 될 때에만 채웁니다.
    """
    if not outfits:
        return []
    picked, used = [], Counter(avoid)

    def far(o):
        ids = {it["id"] for it in o.core}
        return all(len(ids & {it["id"] for it in p.core}) < max(len(ids), len(p.core)) - 1
                   for p in picked)

    first = outfits[0]
    pool = [o for o in outfits
            if o.weather_gap == first.weather_gap and o.total >= first.total - margin - 1e-9]
    while len(picked) < n:
        pool = [o for o in pool if far(o)]
        if not pool:
            break
        best = min(pool, key=lambda o: sum(used[i] for i in _clothes(o)))   # 같으면 점수 높은 쪽
        picked.append(best)
        used.update(_clothes(best))
    taken = {id(o) for o in picked}
    for strict in (True, False):        # 그래도 모자라면(한여름 데이트처럼 후보가 적을 때) 한 벌만 다른 코디도 채움
        for o in outfits:
            if len(picked) == n:
                break
            if id(o) not in taken and (far(o) if strict else True):
                picked.append(o)
                taken.add(id(o))
    picked.sort(key=lambda o: (o.weather_gap, -o.total))
    return picked


def recommend(closet, ctx, n=3, avoid=(), must=None):
    """상위 n개 코디.

    날씨가 최우선입니다. 기온에 딱 맞는 조합(weather_gap 0)을 먼저 다 보고,
    그것만으로 n개가 안 될 때에만 한 단계 덜 맞는 조합으로 넓힙니다.
    1등과 비슷하게 좋은 조합(variety_margin 안) 중에서는 옷이 겹치지 않게 고릅니다.
    avoid에 옷 id를 넣으면(어제 입은 옷 등) 그 옷이 든 조합은 뒤로 미룹니다.
    must에 옷 id를 넣으면 그 옷(아우터·받쳐 입는 겉옷·상의·하의)이 든 조합만 봅니다. 오늘 날씨에 그 옷을 못 입으면 빈 목록입니다.
    """
    cands, pool = candidates(closet, ctx), wearable(closet, ctx)
    groups = upper_units(closet, ctx)
    bottoms = cands.get("bottom", [])
    if must is not None:
        slot = next((it["slot"] for it in closet.items if it["id"] == must), None)
        if slot == "bottom":
            bottoms = [b for b in bottoms if b["id"] == must]
        elif slot in ("outer", "top"):
            groups = {gap: kept for gap, units in groups.items()
                      if (kept := [u for u in units if any(x and x["id"] == must for x in u[:3])])}
        else:
            return []
    margin = closet.scoring.get("variety_margin", 0.03)
    # 샘플 신발은 실제 신발이 아니라서 점수에 넣지 않습니다. 실제 신발이 없으면 코디를 고른 뒤 어울리는 것을 붙입니다.
    # 신발이 하나도 없으면(실제 옷만 쓸 때) 신발 없는 코디를 만듭니다.
    shoes_all = cands.get("shoes", [])
    if not closet.scoring.get("score_sample_shoes", False):
        shoes_all = [s for s in shoes_all if not is_sample(s)]
    spare = [] if shoes_all else cands.get("shoes", [])
    outfits, picked, cache = [], [], {}
    for gap in sorted(groups):          # 날씨에 잘 맞는 묶음부터 점수를 매김
        scored = []
        for (outer, mid, top, inner), bottom, shoes in product(
                groups[gap], bottoms, shoes_all or [None]):
            if not easy_ok(outer, mid, top, bottom):
                continue
            items = {"top": top, "bottom": bottom}
            if shoes:
                items["shoes"] = shoes
            if outer:
                items["outer"] = outer
            if mid:
                items["mid"] = mid
            scored.append(score_outfit(closet, ctx, Outfit(items=items, needs_inner=inner), cache))
        scored.sort(key=lambda o: -o.total)
        outfits += scored
        picked = pick_varied(outfits, n, margin, avoid)
        if len(picked) == n:
            break

    used = Counter(avoid)
    for o in picked:
        used.update(_clothes(o))
    for o in picked:
        if o.needs_inner:               # 니트 안 셔츠는 코디가 정해진 뒤, 다른 코디와 겹치지 않게 고름
            shirt = pick_inner(closet, o, pool.get("top", []), used)
            if not shirt:
                continue
            o.items["inner"] = shirt
            used[shirt["id"]] += 1
            o.reasons["layer"] = " · ".join(filter(None, [
                o.reasons.get("layer"), f"{o.items['top']['name']} 안에 {shirt['name']}(넣입)"]))
        if spare:
            o.items["shoes"], o.loose = pick_accessory(closet, o, spare, least=-1), ("shoes",)
        acc = pick_accessory(closet, o, cands.get("accessory", []))
        if acc:
            o.items["accessory"] = acc
    return picked
