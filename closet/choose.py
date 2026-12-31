"""오늘의 착장에 올릴 것 고르기: 상황(TPO)별 코디, '이 옷으로 입기'의 조합, 오늘의 한 벌.

상황별 코디는 저장된 프리셋에서 꺼내거나(pick_presets) 그 자리에서 조합합니다(pick). 후보를 가져오는 길만 다르고 나머지는 _fill이 함께 합니다.

배분(하루 2안): 평일 출퇴근 1 + 저녁 약속 1(친목·데이트 번갈아), 주말 친목 1·데이트 1.
기온과 비는 data/weather.yaml의 rules(closet.weather.conditions)로 정합니다.
      출퇴근: 낮·밤 체감 평균, 비는 낮이나 밤 중 하나라도 50%+. 평일 친목·데이트는 퇴근 뒤 저녁이라 밤 체감, 비는 밤 50%+.
      주말 친목·데이트는 낮~저녁이라 낮·밤 평균, 비는 낮이나 밤 50%+.
"""
import copy
import math
from collections import Counter

from . import dress
from . import presets as ps
from . import weather as wx
from .labels import DEGREE, deg
from .recommend import Context, recommend, target_warmth, warmth_range
from .records import HISTORY_DAYS, days_since

# 하루 2안(사용자 지시 12-08). 평일은 출퇴근 1 + 저녁 약속 1(친목·데이트를 하루씩 번갈아), 주말은 친목 1 + 데이트 1.
WEEKDAY_SPLIT = (("commute", 1), ("social", 1))
WEEKDAY_SPLIT_ALT = (("commute", 1), ("date", 1))
WEEKEND_SPLIT = (("social", 1), ("date", 1))
FALLBACK = ("commute", "social", "date")     # 한 상황이 모자라면 이 순서로 남은 칸을 넘김
TODAY_WEIGHT = HISTORY_DAYS + 2              # 오늘 이미 고른 옷은 어제 옷보다 더 미룸


def max_layered(closet, n):
    """n안 중 겹쳐 입는 코디 상한."""
    return max(1, int(n * closet.scoring["daily"]["layered_share"]))


def plan(date, weather, rain_probability=wx.RAIN_PROBABILITY, split=None, rules=None):
    """[(tpo, 개수, 체감기온, 비)]. weather: day_feel, night_feel, day_rain, night_rain.

    기온과 비는 data/weather.yaml의 규칙(wx.conditions)으로 정합니다."""
    rules = rules or wx.load_rules()
    weekend = date.weekday() >= 5
    split = split or (WEEKEND_SPLIT if weekend else
                      WEEKDAY_SPLIT if date.toordinal() % 2 else WEEKDAY_SPLIT_ALT)
    return [(tpo, n, *wx.conditions(rules, tpo, date, weather, rain_probability))
            for tpo, n in split if n > 0]


def _key(outfit):
    return frozenset(it["id"] for s, it in outfit.items.items() if s in ps.CLOTHES)


def _pair(outfit):
    return (outfit.items.get("outer", {}).get("id"), outfit.items["top"]["id"])


def is_layered(outfit):
    return "mid" in outfit.items or "inner" in outfit.items


def _view(closet, exclude=(), layering=True):
    """옷 몇 벌을 뺀(그리고 겹쳐 입기를 끈) 옷장 사본. 원본은 건드리지 않습니다."""
    view = copy.copy(closet)
    view.items = [it for it in closet.items if it["id"] not in exclude]
    return view if layering else ps.single_layer(view)


def _fill(closet, rows, avoid, recent, skip, take):
    """상황별로 차례대로 고르고, 한 상황이 개수를 못 채우면 남은 칸을 다른 상황으로 넘깁니다. 앞에서 고른 옷은 다음 상황에서 뒤로 밀립니다.

    take(상황, 기온, 비, 개수, state)가 코디를 골라 하나마다 _commit합니다.
    skip({며칠 전: 옷 id들}): 최근 카드에 나와 피할 옷. 겹쳐 입는 코디는 카드의 layered_share(scoring.yaml)까지(최소 1개)."""
    state = {"used": Counter(avoid), "seen": set(), "pairs": set(), "recent": set(recent), "repeated": 0,
             "skip": dict(skip or {}), "layered": 0, "reused": set(),
             "max_layered": max_layered(closet, sum(r[1] for r in rows))}
    out, short = [], 0

    def add(tpo, n, temp, rain):
        got = take(tpo, temp, rain, n, state)
        out.extend({"tpo": tpo, "temp": temp, "rain": rain, "outfit": o} for o in got)
        return n - len(got)

    for row in rows:
        short += add(*row)
    for tpo in FALLBACK:
        row = next((r for r in rows if r[0] == tpo), None)
        if short and row:
            short = add(tpo, short, row[2], row[3])
    _trim_accessories(closet, out)
    pick.repeated, pick.reused = state["repeated"], len(state["reused"])
    return out


def _skipped(state):
    return set().union(*state["skip"].values())


def _commit(state, o):
    state["seen"].add(_key(o))
    state["pairs"].add(_pair(o))
    state["repeated"] += _key(o) in state["recent"]
    state["layered"] += is_layered(o)
    state["reused"] |= _key(o) & _skipped(state)
    for i in _key(o):
        state["used"][i] += TODAY_WEIGHT


def pick(closet, rows, avoid=(), recent=(), skip=None):
    """그 자리에서 조합합니다(프리셋이 없거나 낡았을 때).

    skip에 든 옷은 빼고 고르고, 옷이 모자랄 때만 오래된 날부터 풉니다. 최근 카드와 같은 코디, 오늘 이미 고른 코디와
    아우터·상의가 둘 다 같은 코디는 다른 후보가 있는 한 뺍니다."""
    return _fill(closet, rows, avoid, recent, skip,
                 lambda tpo, temp, rain, n, state: _pick_tpo(closet, Context(tpo, temp, rain), n, state))


pick.repeated = pick.reused = 0


def _pick_tpo(closet, ctx, n, state):
    """최근 카드의 옷을 뺀 옷장에서 먼저 고르고, n개가 안 되면 오래된 날 옷부터 풉니다.

    한 번에 한 코디씩 고르고 고른 옷을 바로 '오늘 쓴 옷'으로 세어, 같은 날 같은 옷이 되도록 안 겹치게 합니다.
    날씨에 덜 맞는 코디, 오늘 이미 고른 코디와 아우터·상의가 같은 코디, 최근 카드와 같은 코디는
    모든 단계를 다 본 뒤에도 칸이 남을 때에만 씁니다.
    """
    days = sorted(state["skip"], reverse=True)             # 오래된 날부터 풂
    levels = [set().union(*(state["skip"][d] for d in days[i:])) for i in range(len(days))] + [set()]
    got, spare = [], []
    for exclude in levels:
        while len(got) < n:
            o = _next(closet, ctx, state, exclude, spare)
            if o is None:
                break
            got.append(o)
            _commit(state, o)
        if len(got) >= n:
            break
    spare.sort(key=lambda o: (o.weather_gap, _key(o) in state["recent"], _pair(o) in state["pairs"], -o.total))
    for o in spare:
        if len(got) >= n:
            break
        if _key(o) in state["seen"] or (is_layered(o) and state["layered"] >= state["max_layered"]):
            continue
        got.append(o)
        _commit(state, o)
    return got


def _next(closet, ctx, state, exclude, spare):
    """이 옷장에서 다음 코디 하나. 겹쳐 입는 코디 몫이 남았으면 함께 보고, 다 썼으면 한 벌씩 입는 코디만 봅니다."""
    avoid = list(state["used"].elements())
    for layering in ([True, False] if state["layered"] < state["max_layered"] else [False]):
        for o in recommend(_view(closet, exclude, layering), ctx, 3, avoid=avoid):
            if _key(o) in state["seen"]:
                continue
            if is_layered(o) and state["layered"] >= state["max_layered"]:
                continue
            if o.weather_gap or _pair(o) in state["pairs"] or _key(o) in state["recent"]:
                if all(_key(o) != _key(x) for x in spare):
                    spare.append(o)
                continue
            return o
    return None


def pick_presets(closet, presets, rows, avoid=(), recent=(), skip=None):
    """새로 조합하지 않고 프리셋에서 꺼냅니다.

    상황마다 그 기온 구간의 프리셋 가운데 아래 순서로 가장 나은 것을 고릅니다:
    겹쳐 입는 코디 몫을 안 넘김 → 날씨에 딱 맞음 → 오늘 이미 고른 코디와 아우터·상의가 다름 → 최근 카드와 다른 코디
    → 어제 카드의 옷이 적음 → 최근에(그리고 오늘 이미) 나온 옷이 적음 → 프리셋 순서(점수).
    """
    by_id = {it["id"]: it for it in closet.items}

    def take(tpo, temp, rain, n, state):
        pool = [o for o in (ps.to_outfit(closet, rec, by_id) for rec in ps.daily(presets, closet, tpo, temp, rain)) if o]
        skipped, got = _skipped(state), []
        while len(got) < n:
            left = [(rank, o) for rank, o in enumerate(pool)
                    if _key(o) not in state["seen"] and not (is_layered(o) and state["layered"] >= state["max_layered"])]
            if not left:
                break
            _, o = min(left, key=lambda ro: (
                ro[1].weather_gap, _pair(ro[1]) in state["pairs"], _key(ro[1]) in state["recent"], len(_key(ro[1]) & skipped),
                sum(state["used"][i] for i in _key(ro[1])), ro[0]))
            got.append(o)
            _commit(state, o)
        return got

    return _fill(closet, rows, avoid, recent, skip, take)


def by_item(closet, presets, date, weather, rain_probability=wx.RAIN_PROBABILITY, rules=None, worn=None, outside=(), shown=None):
    """'이 옷으로 입기'에 넣을 것: {옷 id: [코디, ...]}. 오늘 날씨에 입을 수 있는 옷만 들어갑니다.

    상황(출퇴근·친목·데이트)은 나누지 않습니다(사용자 지시 12-14). 기온은 낮·밤 체감 평균, 비는 낮이나 밤 하나라도
    기준 이상이면 비입니다(data/weather.yaml의 commute 규칙). 코디는 프리셋에 든, 점수가 item_min_score 이상인 것만입니다.
    outside([(언제, ℃), ...]): 나가 있을 때의 기온. 주면 저장된 코디를 그 기온에 맞춰 입히고 맞는 것만 남깁니다(closet/dress.py).
    shown({옷 id: {조합: 며칠 전}}, shown_before): 요 며칠 보여 준 조합은 뒤로 미룹니다. 같은 날씨가 이어져도 새 조합이 뜹니다.
    worn({옷 id: 며칠 전}): 어제 입은 옷이 (고른 옷 말고) 든 코디는 뒤로 보냅니다. 같은 날씨가 이어져도 어제와 다른 조합이 먼저 뜹니다."""
    yesterday = {i for i, n in (worn or {}).items() if n == 1}
    rules = rules or wx.load_rules()
    temp, rain = wx.conditions(rules, "commute", date, weather, rain_probability)
    by_id = {it["id"]: it for it in closet.items}
    day, shown = dress.Day(closet, temp, rain, outside) if outside else None, shown or {}
    out = {}
    for it in closet.items:
        if it["slot"] not in ps.ITEM_SLOTS:
            continue
        me = it["id"]
        recs = ps.for_item(presets, closet, me, temp, rain, colder=1 if day and day.cold else 0)
        rows = [{"tpo": ps.ANY, "temp": temp, "rain": rain, "outfit": o}
                for o in (ps.to_outfit(closet, rec, by_id) for rec in recs) if o]
        _trim_accessories(closet, rows, count=False)
        if rows:
            found, seen = [r["outfit"] for r in rows], shown.get(me)
            rows = [dict(rows[0], outfit=o) for o in (day.combos(found, me, seen) if day else
                                                      ps.new_first(closet, found, ps.ITEM_EACH, me, seen))]
        rows.sort(key=lambda r: sum(1 for s, x in r["outfit"].items.items()
                                    if s in ps.CLOTHES and x["id"] != me and x["id"] in yesterday))
        if rows:
            out[me] = rows
    return out


def _trim_accessories(closet, rows, count=True):
    """머플러는 쌀쌀한 날(목표 보온도 4 이상)에만, 같은 것은 하루에 accessory_max번까지만 보여 줍니다."""
    acc_max = closet.scoring["daily"]["accessory_max"]
    seen = Counter()
    for r in rows:
        o = r["outfit"]
        acc = o.items.get("accessory")
        if not acc:
            continue
        if target_warmth(closet, r["temp"]) < 4 or (count and seen[acc["id"]] >= acc_max):
            del o.items["accessory"]
        else:
            seen[acc["id"]] += 1


# ---------- 오늘의 한 벌 ----------

SPOTLIGHT_DAYS = 7          # 최근 이만큼 '오늘의 한 벌'로 나온 옷은 다시 고르지 않음(모자라면 오래된 것부터 돌아옴)
# 목표 보온도별 한 줄(오늘 날씨는 이러니까). 목표 보온도는 scoring.yaml warmth_by_temp.
SPOTLIGHT_MOOD = ((5, "따뜻한 아우터가 필요한 추운 날"), (4.5, "두툼한 아우터가 필요한 쌀쌀한 날"),
                  (4, "도톰한 아우터 하나 걸치기 좋은 날"), (3, "가벼운 자켓이 어울리는 날"),
                  (2, "셔츠 한 장이면 충분한 날"), (0, "가볍게 입어도 되는 더운 날"))
SUBZERO_MOOD = "0℃ 언저리로 떨어지는 추운 날, 내복이나 니트 안에 셔츠 한 장 받쳐 입기 좋은 날"   # scoring.yaml의 from 줄(평균 체감 3℃ 아래)
SNAP_MOOD = "한파라 가장 따뜻하게 껴입을 날"                                                     # 평균 체감 -5℃ 아래(scoring.yaml 마지막 줄)


def spotlight(closet, picker, temp, rain, log=(), date=None, worn=None, fall="비"):
    """오늘 날씨에 맞춘 '오늘의 한 벌'(사용자 지시 12-17): 페이지 맨 위에 옷 하나만 콕 집어 제안합니다.

    - 후보: '이 옷으로 입기'에 든 옷(오늘 날씨에 입을 수 있고, 점수 기준 이상 조합이 있는 옷)뿐이라 누르면 바로 조합이 나옵니다.
    - 어느 칸: 목표 보온도 3 이상(자켓이 필요한 날)이면 아우터, 그보다 따뜻하면 상의. 받쳐 입는 옷(mid_only)과 입기 어려운 옷(easy_only)은 빼고,
      조합에서 그 칸에 들어가는 옷만.
    - 순서: 오늘 기온에 맞는 조합이 있는 옷(없으면 가장 덜 어긋나는 옷) → 최근 SPOTLIGHT_DAYS일 안에 제안했거나 실제로 입은(worn: {옷 id: 며칠 전})
      옷은 뒤로(오래된 것부터 돌아옴) → 보온도가 오늘 목표에 가까운 옷 → 조합 최고 점수 → 조합 개수 → id. 매일 같은 옷이 나오지 않습니다.
    돌려주는 값: {"id", "slot", "mood", "reason", "combos", "best"} 또는 후보가 없으면 None."""
    if not picker:
        return None
    target = target_warmth(closet, temp)
    slot = "outer" if target >= 3 else "top"
    want = min(5, math.ceil(target))
    by_id = {it["id"]: it for it in closet.items}
    ago = days_since(log, date, SPOTLIGHT_DAYS)
    for i, n in (worn or {}).items():
        if 1 <= n <= SPOTLIGHT_DAYS:
            ago[i] = min(ago.get(i, 99), n)
    cands = []
    for i, rows in picker.items():
        it = by_id.get(i)
        if not it or it["slot"] != slot or it.get("mid_only") or it.get("easy_only"):
            continue
        mine = [r for r in rows if r["outfit"].items.get(slot, {}).get("id") == i]
        if not mine:
            continue
        best = max(r["outfit"].total for r in mine)
        off = min(r["outfit"].weather_gap for r in mine)
        recent = SPOTLIGHT_DAYS + 1 - ago[i] if i in ago else 0     # 어제 7 … 이레 전 1
        cands.append(((off, recent, abs(it.get("warmth", want) - want), -round(best, 3), -len(mine), i), it, best, len(mine)))
    if not cands:
        return None
    _, it, best, n = min(cands, key=lambda c: c[0])
    mood = SNAP_MOOD if temp < -5 else SUBZERO_MOOD if warmth_range(closet, temp)[0] > math.ceil(target) else \
        next(text for w, text in SPOTLIGHT_MOOD if target >= w)
    reason = f"낮·밤 평균 체감 {deg(temp)}{DEGREE}, {mood}" + (f"에 {fall} 소식까지 있어요" if rain else "이에요")
    return {"id": it["id"], "slot": slot, "mood": mood, "reason": reason, "combos": n, "best": round(best * 100)}
