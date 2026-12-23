"""옷차림마다 버티는 기온과 더워지는 기온, 그날 기온에 맞는지와 그 한마디. 숫자와 근거는 data/degrees.yaml에 있습니다.

이 숫자로 저장된 조합을 그날에 맞춰 입히고 고르는 일은 closet/dress.py가 합니다.
"""
import math

from .data import DATA_DIR, _read
from .labels import DEGREE

THINNEST = 0.3          # 보온도가 아무리 낮아도 그 종류 두께의 3할은 됨


def load(data_dir=DATA_DIR):
    return _read(data_dir, "degrees.yaml")


def _layer(table, item):
    """이 옷 한 겹이 부위마다 더하는 두께 {부위: clo}. 가방·모자처럼 덮지 않는 것은 빈 표."""
    clo = table["clo"]
    row = clo.get(item.get("category")) or clo.get(table["by_slot"].get(item["slot"]), {})
    steps = item.get("warmth", row["at"]) - row["at"] if "at" in row else 0
    times = max(THINNEST, 1 + row.get("step", table["step"]) * steps)
    return {part: v * times for part, v in row.items() if part in table["area"]}


def _pile(*layers):
    """같은 부위에 겹친 옷의 두께를 더합니다."""
    out = {}
    for layer in layers:
        for part, v in layer.items():
            out[part] = out.get(part, 0) + v
    return out


def thickness(table, outfit):
    """이 옷차림이 부위마다 덮은 두께 {부위: clo}. 속옷·티·양말·신발을 포함합니다."""
    return _pile(table["clo"]["under"], *(_layer(table, it) for s, it in outfit.items.items() if s not in outfit.loose))


def limits(table, clo):
    """부위별 두께 -> (버티는 기온, 더워지기 시작하는 기온). 반올림하지 않은 값."""
    area, c, h = table["area"], table["cold"], table["hot"]
    leak = sum(a / (c["air"] + clo.get(part, 0)) for part, a in area.items())
    rest = sum(a * clo.get(part, 0) for part, a in area.items() if part not in ("torso", "feet"))
    return c["start"] - c["loss"] / leak, h["start"] - h["torso"] * clo.get("torso", 0) - h["rest"] * rest


def _whole(x):
    return math.floor(x + 0.5)


def comfort(table, item):
    """옷 하나만 볼 때 그 옷이 쾌적한 기온(℃). 셔츠 한 장과 바지에 이 옷을 입고 걸을 때, 추워지는 기온과 더워지는 기온의 가운데."""
    usual = [{"slot": slot} for slot in ("top", "bottom") if slot != item["slot"]]
    clo = _pile(table["clo"]["under"], *(_layer(table, it) for it in (item, *usual)))
    return _whole(sum(limits(table, clo)) / 2)


def words(temp):
    return (f"영하 {-temp}" if temp < 0 else str(temp)) + DEGREE


def _off(table, outfit, outside):
    """때마다 (추위 쪽, 더위 쪽)으로 어긋난 정도(℃). slack 안은 0."""
    cold, hot = limits(table, thickness(table, outfit))
    slack = table["slack"]
    return [(when, max(0, cold - temp - slack), max(0, temp - hot - slack)) for when, temp in outside]


def _off_that_counts(table, outfit, outside):
    """_off에서 벗으면 그만인 더위를 뺀 것. 속에 겹쳐 입은 것(mid·inner)은 벗기 어려우니 더울 때마다 세고,
    아우터 한 벌은 더워지면 벗거나 열면 되니 가장 추울 때 이미 더운 만큼만 셉니다. 벗을 것이 없으면(셔츠 한 장) 더위는 세지 않습니다."""
    off, worn = _off(table, outfit, outside), set(outfit.items) - set(outfit.loose)
    if worn & {"mid", "inner"}:
        return off
    least = min((hot for _, _, hot in off), default=0) if worn & {"outer", "accessory"} else 0
    return [(when, cold, min(hot, least)) for when, cold, hot in off]


def misses(table, outfit, outside):
    """그날 나가 있을 때의 기온 [(언제, ℃), ...]에 (추위 쪽, 더위 쪽)으로 어긋난 정도(℃). (0, 0)이면 맞는 옷차림."""
    off = _off_that_counts(table, outfit, outside)
    return max((cold for _, cold, _ in off), default=0), max((hot for _, _, hot in off), default=0)


def hot_all_day(table, outfit, outside):
    """나가 있는 내내 "조금"을 넘게 더운 옷차림인지("오늘은 더워요")."""
    off = _off_that_counts(table, outfit, outside)
    cold, hot = misses(table, outfit, outside)
    return not cold and hot > table["near"] and all(warm for _, _, warm in off)


def verdict(table, outfit, outside):
    """그날 입으면 어떤지 한마디: "오늘 딱 좋아요", "아침엔 조금 추워요", "오늘은 더워요".
    견줄 기온이 없거나, 벗을 것이 없는데도 온종일 더운 날(여름)은 빈 글."""
    off = _off_that_counts(table, outfit, outside)
    chilly, warm = [when for when, cold, _ in off if cold], [when for when, _, hot in off if hot]
    if chilly and warm:
        return f"{chilly[0]}엔 춥고 {warm[-1]}엔 더워요"
    if chilly or warm:
        times = chilly or warm
        a_little = "조금 " if max(misses(table, outfit, outside)) <= table["near"] else ""
        return ("오늘은 " if len(times) == len(off) else f"{times[0]}엔 ") + a_little + ("추워요" if chilly else "더워요")
    return "오늘 딱 좋아요" if any(not hot for _, _, hot in _off(table, outfit, outside)) else ""


def tip(table, outfit, outside):
    """추운 날 한 줄: 옷장에 없는 내복을 입으면 되는지. 옷장에 있는 겹은 조합에 이미 더해져 나옵니다(closet/dress.py)."""
    cold, hot = misses(table, outfit, outside)
    coldest = min((temp for _, temp in outside), default=0)
    if not cold or hot or coldest >= 0:
        return ""
    warmer = limits(table, _pile(thickness(table, outfit), table["clo"]["long_johns"]))[0]
    return "내복 바지를 입으면 딱 좋아요." if warmer - coldest <= table["slack"] else "내복 바지를 입어도 추워요."
