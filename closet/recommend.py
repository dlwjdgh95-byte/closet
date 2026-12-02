"""추천 로직: 날씨와 TPO로 먼저 거르고, 남은 조합을 색·격식·핏·무드 점수로 순위 매깁니다."""
from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations, product

from .data import is_mid, shape

CORE_SLOTS = ("outer", "top", "bottom", "shoes")
# 겹쳐 입기: mid는 아우터 안에 받쳐 입는 겉옷(가디건·베스트·인너 다운·블레이저), inner는 니트 안 셔츠
SCORED_SLOTS = ("outer", "mid", "top", "bottom", "shoes")
SHOWN_SLOTS = ("outer", "mid", "top", "inner", "bottom", "shoes", "accessory")
LENGTH_RANK = {"short": 0, "cropped": 0, "regular": 1, "long": 2}
FIT_WIDTH = {"slim": 0, "regular": 1, "relaxed": 2, "oversized": 3}
AXIS_LABELS = {"color": "색", "formality": "격식", "fit": "핏", "mood": "무드"}
TUCK_LABELS = {"tucked": "넣입", "untucked": "빼입"}   # 반넣입은 쓰지 않음(사용자 지시)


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

    @property
    def core(self):
        """점수를 매기는 옷. 니트 안 셔츠(inner)는 깃만 보여서 넣지 않습니다."""
        return [self.items[s] for s in SCORED_SLOTS if s in self.items]


# ---------- 1. 필터 ----------

def target_warmth(closet, temp):
    for row in closet.scoring["warmth_by_temp"]:
        if temp >= row["min_temp"]:
            return row["warmth"]
    return 5


def wearable(closet, ctx):
    """슬롯별로 두께와 상관없이 오늘 입을 수 있는 옷: 지금 맞고, TPO 격식 범위 안이고, 비에 괜찮은 옷."""
    lo, hi = closet.tpo[ctx.tpo]["formality"]
    avoid = set(closet.scoring["rain_avoid_materials"]) if ctx.rain else set()
    out = {}
    for it in closet.items:
        if it.get("fits_now") == "too_small":   # 지금 안 맞는 옷은 후보에서 뺌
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
    if target <= rule["none_until"]:
        return [None]
    if target >= rule["required_from"]:
        return list(outers)
    return [None] + list(outers)


# ---------- 1-2. 겹쳐 입기 ----------

def layering(closet):
    return closet.scoring.get("layering") or {}


def layered_warmth(closet, layers):
    """겹쳐 입은 윗몸의 보온도. 가장 따뜻한 옷을 기준으로, 도톰한 옷이 한 겹 더 있을 때마다 한 단계 올립니다."""
    thick = layering(closet).get("thick")
    extra = max(0, sum(1 for w in layers if w >= thick) - 1) if thick else 0
    return min(5, max(layers) + extra)


def can_take_inner(top, shirt):
    """니트·맨투맨(top) 안에 이 셔츠를 받쳐 입을 수 있는지. 깃이 나오는 목선이고, 셔츠가 얇고 넣어 입을 수 있어야 합니다."""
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
    if mid["category"] == "blazer":           # 블레이저는 코트 안에만
        return bool(layering(closet).get("blazer_under_coat")) and shape(outer)["length"] == "long"
    if is_mid(outer):                         # 받쳐 입는 옷끼리는 블레이저 안 가디건·베스트만
        return outer["category"] == "blazer" and mid["category"] in ("cardigan", "vest")
    return True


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
              if not (o and need_sleeves and o["category"] == "vest")]
    if cfg.get("mid") and target >= cfg.get("mid_from", 4):
        for o in pool.get("outer", []):
            for m in pool.get("outer", []):
                if can_go_under(closet, o, m) and not (need_sleeves and o["category"] == "vest") and \
                        out_lo <= layered_warmth(closet, [o["warmth"], m["warmth"]]) <= out_hi:
                    outers.append((o, m))

    groups = {}
    for (o, m), (t, inner, tw) in product(outers, tops):
        if max(tw, m["warmth"] if m else 0) < top_lo:    # 아우터 안이 너무 얇음
            continue
        layers = [x["warmth"] for x in (o, m) if x] + [tw]
        gap = abs(layered_warmth(closet, layers) - target)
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
        score -= 0.15 * used[s["id"]] + (closet.scoring.get("tight_penalty", 0) if s.get("fits_now") == "tight" else 0)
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


def score_color(closet, core):
    families = {}
    for it in core:
        for key in ("primary", "secondary"):
            c = it["color"].get(key)
            if c and not closet.colors[c]["neutral"]:
                families.setdefault(closet.colors[c].get("family", c), c)
    n = len(families)
    points = ", ".join(_label(closet, c) for c in families.values())
    if n == 0:
        palette, why = 0.85, "기본색으로만 구성"
    elif n == 1:
        palette, why = 1.0, f"기본색 바탕에 포인트 색 하나({points})"
    elif n == 2:
        palette, why = 0.5, f"유채색이 두 계열({points})"
    else:
        palette, why = 0.2, f"유채색이 너무 많음({points})"

    by_slot = _roles(core)
    top, bottom, outer = by_slot["top"], by_slot["bottom"], by_slot.get("outer")
    if top["color"]["tone"] != bottom["color"]["tone"]:
        contrast = 1.0
        why += ", 위아래 명암 대비"
    elif outer and outer["color"]["tone"] != top["color"]["tone"]:
        contrast = 0.8
    else:
        contrast = 0.6

    patterned = sum(1 for it in core if it["pattern"] != "solid")
    pattern = 1.0 if patterned <= 1 else 0.4 if patterned == 2 else 0.1
    if patterned >= 2:
        why += f", 패턴 {patterned}개가 겹침"
    return 0.5 * palette + 0.3 * contrast + 0.2 * pattern, why


def score_formality(closet, core, tpo):
    levels = [it["formality"] for it in core]
    spread = max(levels) - min(levels)
    consistency = {0: 1.0, 1: 0.85, 2: 0.4}.get(spread, 0.0)
    mean = sum(levels) / len(levels)
    spec = closet.tpo[tpo]
    target = spec.get("target", sum(spec["formality"]) / 2)
    closeness = max(0.0, 1 - abs(mean - target) / 1.5)
    why = "격식이 고름" if spread <= 1 else f"격식 차이가 큼({min(levels)}~{max(levels)})"
    return 0.7 * consistency + 0.3 * closeness, f"{why}, 평균 {mean:.1f}"


def score_fit(core):
    by_slot = _roles(core)
    top, bottom = FIT_WIDTH[by_slot["top"]["fit"]], FIT_WIDTH[by_slot["bottom"]["fit"]]
    diff = abs(top - bottom)
    if diff in (1, 2):
        score = 1.0 if diff == 1 else 0.9
        why = "상의가 여유 있고 하의가 정돈됨" if top > bottom else "상의가 단정하고 하의가 여유 있음"
    elif diff == 3:
        score, why = 0.7, "위아래 실루엣 차이가 큼"
    else:
        score, why = {0: (0.6, "위아래 모두 슬림"), 1: (0.85, "위아래 모두 레귤러"),
                      2: (0.8, "위아래 모두 여유 있는 핏"), 3: (0.5, "위아래 모두 오버핏")}[top]
    over = [FIT_WIDTH[by_slot[s]["fit"]] for s in ("outer", "mid") if s in by_slot]
    if over:
        gap = top - min(over)   # 아우터가 상의보다 좁으면 불편
        if gap >= 2:
            score, why = score * 0.5, why + ", 아우터가 상의보다 많이 좁음"
        elif gap == 1:
            score, why = score * 0.8, why + ", 아우터가 상의보다 좁음"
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
    upper = layered_warmth(closet, layers)
    if upper < target:
        why = "조금 춥게 느껴질 수 있음"
    elif upper > target:
        why = "조금 덥게 느껴질 수 있음"
    else:
        why = "기온에 맞는 두께"
    if by_slot["bottom"]["warmth"] <= target - 2:
        why += ", 하의는 얇은 편"
    return abs(upper - target), why


def score_outfit(closet, ctx, outfit, cache=None):
    """코디 하나의 점수. cache는 recommend가 한 번 도는 동안 같은 계산을 다시 하지 않으려고 넘기는 사전입니다."""
    cache = {} if cache is None else cache
    core = outfit.core
    parts = {
        "color": score_color(closet, core),
        "formality": score_formality(closet, core, ctx.tpo),
        "fit": score_fit(core),
        "mood": score_mood(closet, core, cache),
    }
    weights = closet.scoring["weights"]
    outfit.scores = {k: round(v[0], 3) for k, v in parts.items()}
    outfit.reasons = {k: v[1] for k, v in parts.items()}
    total = sum(weights[k] * v[0] for k, v in parts.items()) / sum(weights[k] for k in parts)
    # 끼는 옷(fits_now: tight)은 한 벌마다 점수를 조금 깎습니다. 편한 옷이 먼저 나오고, 대안이 없을 때만 올라옵니다.
    tight = [it for it in core if it.get("fits_now") == "tight"]
    if tight:
        total -= closet.scoring.get("tight_penalty", 0) * len(tight)
        outfit.reasons["fits_now"] = "끼는 옷: " + ", ".join(it["name"] for it in tight)
    outfit.total = round(max(total, 0.0), 4)
    outfit.weather_gap, outfit.reasons["weather"] = weather_fit(closet, outfit, ctx.temp)
    if "mid" in outfit.items:
        outfit.reasons["layer"] = f"아우터 안에 {outfit.items['mid']['name']}"
    top, bottom, outer = outfit.items["top"], outfit.items["bottom"], outfit.items.get("outer")
    key = ("tuck", top["id"], bottom["id"], outer and outer["id"])
    if key not in cache:
        cache[key] = tuck_style(top, bottom, outer)
    outfit.tuck, outfit.reasons["tuck"] = cache[key]
    return outfit


# ---------- 3. 넣입/빼입 ----------

def tuck_style(top, bottom, outer=None):
    """상의를 넣어 입을지 정합니다. (tucked | untucked, 이유). 위 규칙부터 먼저 적용합니다.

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

def pick_accessory(closet, outfit, accessories):
    """코어 코디에 가장 잘 맞는 액세서리 하나. 맞는 것이 없으면 None."""
    core = outfit.core
    mean = sum(it["formality"] for it in core) / len(core)
    used = {closet.colors[it["color"]["primary"]].get("family") for it in core}
    best, best_score = None, 0.6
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
    서로 한 벌만 다른 코디(신발만 바꾼 것 등)는 언제나 건너뜁니다.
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
    for o in outfits:
        if len(picked) == n:
            break
        if id(o) not in taken and far(o):
            picked.append(o)
    picked.sort(key=lambda o: (o.weather_gap, -o.total))
    return picked


def recommend(closet, ctx, n=3, avoid=()):
    """상위 n개 코디.

    날씨가 최우선입니다. 기온에 딱 맞는 조합(weather_gap 0)을 먼저 다 보고,
    그것만으로 n개가 안 될 때에만 한 단계 덜 맞는 조합으로 넓힙니다.
    1등과 비슷하게 좋은 조합(variety_margin 안) 중에서는 옷이 겹치지 않게 고릅니다.
    avoid에 옷 id를 넣으면(어제 입은 옷 등) 그 옷이 든 조합은 뒤로 미룹니다.
    """
    cands, pool = candidates(closet, ctx), wearable(closet, ctx)
    groups = upper_units(closet, ctx)
    margin = closet.scoring.get("variety_margin", 0)
    outfits, picked, cache = [], [], {}
    for gap in sorted(groups):          # 날씨에 잘 맞는 묶음부터 점수를 매김
        scored = []
        for (outer, mid, top, inner), bottom, shoes in product(
                groups[gap], cands.get("bottom", []), cands.get("shoes", [])):
            items = {"top": top, "bottom": bottom, "shoes": shoes}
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
                o.reasons.get("layer"), f"{o.items['top']['name']} 안에 {shirt['name']}(넣어 입기)"]))
        acc = pick_accessory(closet, o, cands.get("accessory", []))
        if acc:
            o.items["accessory"] = acc
    return picked
