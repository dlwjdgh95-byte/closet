"""저장된 조합을 그날 기온에 맞춰 입힙니다: 필요 없는 겹은 빼고, 모자라면 한 겹 더하고, 그래도 안 맞는 것은 내놓지 않습니다.

저장된 조합(closet/presets.py)은 낮·밤 체감의 평균이 드는 구간마다 만들어 둔 것이라, 아침과 저녁에 실제로 나가 보면 덥거나 추운 것이
섞여 있었습니다(사용자 12-23: "그럼 왜나왔지? 이너다운이 빠져야하잖아 추천에서"). 기온에 맞는지는 closet/degrees.py로 봅니다.
더하고 뺄 때도 겹쳐 입는 규칙(closet/recommend.py), 윗몸 전체의 두께 규칙(weather_fit), 점수 기준(item_min_score)은 그대로 지킵니다.
옷 한 벌씩의 두께 범위(warmth_tolerance)는 따로 보지 않습니다: 이너 다운을 빼면 두꺼운 자켓 안에 셔츠 한 장이 되는데, 그것으로 되는지는 기온으로 잽니다.
"""
import math
from collections import Counter
from itertools import combinations, product

from . import degrees
from . import presets as ps
from .recommend import (BULKY_MIDS, Context, Outfit, can_go_under, easy_ok, layering, pick_accessory, pick_inner,
                        score_outfit, target_warmth, wearable, weather_fit)

CLOSEST = ps.FEWEST                                  # 맞는 조합이 하나도 없으면 가장 덜 어긋나는 것을 이만큼까지
TAKEN_OFF = ("accessory", "inner", "mid")    # 뺄 수 있는 것. 똑같이 맞으면 앞의 것부터


class Day:
    """하루의 날씨. outside는 나가 있을 때의 기온 [(언제, ℃), ...]."""

    def __init__(self, closet, temp, rain, outside):
        self.closet, self.temp, self.outside = closet, temp, outside
        self.table, self.view, self.ctx = degrees.load(), ps.any_tpo(closet), Context(ps.ANY, temp, rain)
        self.pool = wearable(self.view, self.ctx)
        self.cold = target_warmth(closet, temp) >= layering(closet).get("mid_from", 4)     # 겹쳐 입는 날
        self._cache = {}

    def combos(self, outfits, keep=None, shown=None):
        """오늘 보여 줄 조합. 맞는 것이 하나라도 있으면 맞는 것만이고, 요 며칠 보여 주지 않은 것부터입니다(ps.new_first).
        keep: 고른 옷의 id(빼지 않음). shown: 이 옷에 요 며칠 보여 준 조합.
        맞는 것이 없으면 가장 덜 어긋나는 것 몇 개. 다른 겹을 다 빼도 온종일 더운 것은 내놓지 않습니다(그 옷은 오늘 입을 옷이 아님)."""
        best = {}
        for o in filter(None, (self._dressed(o, keep) for o in outfits)):
            clothes = frozenset(it["id"] for slot, it in o.items.items() if slot != "accessory")
            if clothes not in best or o.weather_gap < best[clothes].weather_gap:
                best[clothes] = o
        rows = sorted(best.values(), key=lambda o: (o.weather_gap, -o.total))
        fits = [o for o in rows if o.weather_gap == 0]
        if fits:
            return ps.new_first(self.closet, fits, ps.ITEM_EACH, keep, shown)
        rows = [o for o in rows if not degrees.hot_all_day(self.table, o, self.outside)]
        return ps.new_first(self.closet, [o for o in rows if o.weather_gap <= rows[0].weather_gap + 1], CLOSEST, keep, shown)

    def _dressed(self, outfit, keep):
        """기온에 맞게 되도록 적게 바꾼 옷차림. 맞출 수 없으면 가장 덜 어긋나는 것. weather_gap에는 남은 차이(℃)를 적습니다.
        그대로도, 빼고 나서도 오늘 구간의 두께 규칙(weather_fit)에 어긋나는 것(추운 구간에서 가져온 조합)은 None."""
        cold, hot = degrees.misses(self.table, outfit, self.outside)
        best, found = (math.inf, 0, 0), None
        if not weather_fit(self.closet, outfit, self.temp)[0]:
            best, found = (cold + hot, 0, -outfit.total), outfit
        tries = ()
        if self.cold and bool(cold) != bool(hot):                # 아침엔 춥고 저녁엔 더운 것은 겹으로 못 맞춤
            tries = self._lighter(outfit, keep) if hot else self._warmer(outfit) if found else ()
        least = ps.item_min_score(self.closet)
        for changed, o in tries:
            chilly, warm = degrees.misses(self.table, o, self.outside)
            miss = chilly + warm
            if (chilly and warm) or (miss, changed) > best[:2]:  # 아침 추위를 막으려다 저녁에 더워지는 것은 고친 것이 아님
                continue
            score_outfit(self.view, self.ctx, o, self._cache)
            if o.total < least or (hot and o.weather_gap):
                continue
            if (miss, changed, -o.total) < best:
                best, found = (miss, changed, -o.total), o
        if found:
            found.weather_gap = math.ceil(best[0])
        return found

    def _lighter(self, outfit, keep):
        """겹쳐 입은 것을 뺀 옷차림들 (뺀 수, Outfit)."""
        takeable = [s for s in TAKEN_OFF if s in outfit.items and outfit.items[s]["id"] != keep]
        for n in range(1, len(takeable) + 1):
            for off in combinations(takeable, n):
                yield n, self._outfit({s: it for s, it in outfit.items.items() if s not in off}, outfit)

    def _warmer(self, outfit):
        """옷장에 있는 것을 더 입은 옷차림들 (더한 수, Outfit): 머플러, 니트 안에 셔츠, 아우터 안에 한 겹.
        아우터 안에 한 겹 더 입는 것은 반 벌 더 칩니다: 똑같이 맞으면 머플러나 셔츠 한 장이 먼저입니다(사용자 12-19: "셔츠 한 장 받쳐 입었으면 좋았겠다")."""
        worn, pool, more = outfit.items, self.pool, []
        outer, top, bottom = worn.get("outer"), worn["top"], worn["bottom"]
        if "accessory" not in worn:
            more.append([("accessory", pick_accessory(self.closet, outfit, pool.get("accessory", [])))])
        if "inner" not in worn:
            more.append([("inner", pick_inner(self.closet, outfit, pool.get("top", []), Counter()))])
        if outer and "mid" not in worn:
            more.append([("mid", it) for it in pool.get("outer", [])
                         if can_go_under(self.closet, outer, it) and easy_ok(outer, it, top, bottom)])
        more = [found for things in more if (found := [(slot, it) for slot, it in things if it])]
        sleeves = not layering(self.closet).get("four_layers", False)
        for n in range(1, len(more) + 1):
            for kinds in combinations(more, n):
                for on in product(*kinds):
                    items = {**worn, **dict(on)}
                    if sleeves and "inner" in items and items.get("mid", {}).get("category") in BULKY_MIDS:
                        continue                                 # 셔츠+니트+가디건(블레이저)+아우터: 소매가 네 겹
                    yield n + ("mid" in dict(on)) / 2, self._outfit(items, outfit)

    @staticmethod
    def _outfit(items, was):
        return Outfit(items=items, needs_inner="inner" in items, loose=was.loose)
