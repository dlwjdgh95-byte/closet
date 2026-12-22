"""옷차림마다 쾌적한 기온('몇 도까지'와 '몇 도부터 더움'), 옷마다 쾌적한 기온과 +℃. 숫자와 근거는 data/degrees.yaml에 있습니다.

보여 주기만 합니다. 코디를 고르는 규칙(closet/recommend.py)은 이 숫자를 쓰지 않습니다.
"""
import math
from itertools import combinations

from .data import DATA_DIR, _read
from .labels import DEGREE, kind
from .recommend import BULKY_MIDS, can_go_under, can_take_inner, target_warmth

SHOWN_AT_LEAST = 2      # 쾌적한 폭이 이보다 좁으면 범위로 적지 않음
THINNEST = 0.3          # 보온도가 아무리 낮아도 그 종류 두께의 3할은 됨
REMOVABLE = ("inner", "mid", "accessory")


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


def _worn(table, outfit):
    return {s: _layer(table, it) for s, it in outfit.items.items() if s not in outfit.loose}


def thickness(table, outfit):
    """이 옷차림이 부위마다 덮은 두께 {부위: clo}. 속옷·티·양말·신발을 포함합니다."""
    return _pile(table["clo"]["under"], *_worn(table, outfit).values())


def limits(table, clo):
    """부위별 두께 -> (버티는 기온, 더워지기 시작하는 기온). 반올림하지 않은 값."""
    area, c, h = table["area"], table["cold"], table["hot"]
    leak = sum(a / (c["air"] + clo.get(part, 0)) for part, a in area.items())
    rest = sum(a * clo.get(part, 0) for part, a in area.items() if part not in ("torso", "feet"))
    return c["start"] - c["loss"] / leak, h["start"] - h["torso"] * clo.get("torso", 0) - h["rest"] * rest


def _whole(x):
    return math.floor(x + 0.5)


def _numbers(table, clo):
    return tuple(_whole(x) for x in limits(table, clo))


def until(table, outfit):
    """이 옷차림이 버티는 기온(℃). 이보다 추우면 춥습니다."""
    return _numbers(table, thickness(table, outfit))[0]


def hot_from(table, outfit):
    """이 옷차림이 더워지기 시작하는 기온(℃)."""
    return _numbers(table, thickness(table, outfit))[1]


def comfort(table, item):
    """옷 하나만 볼 때 그 옷이 쾌적한 기온(℃). 셔츠 한 장과 바지에 이 옷을 입고 걸을 때, 추워지는 기온과 더워지는 기온의 가운데."""
    usual = [{"slot": slot} for slot in ("top", "bottom") if slot != item["slot"]]
    clo = _pile(table["clo"]["under"], *(_layer(table, it) for it in (item, *usual)))
    return _whole(sum(limits(table, clo)) / 2)


def plus(table, item):
    """이 옷이 막아 주는 추위(+℃): 티셔츠와 바지에 이 옷 하나를 더했을 때. 하의는 티셔츠만 입은 데서 셉니다."""
    under = table["clo"]["under"]
    base = under if item["slot"] == "bottom" else _pile(under, _layer(table, {"slot": "bottom"}))
    return _numbers(table, base)[0] - _numbers(table, _pile(base, _layer(table, item)))[0]


def shares(table, outfit):
    """이 옷차림 안에서 옷마다 맡은 몫 {칸: +℃}. 그 옷만 벗으면 이만큼 덜 버팁니다. 겹칠수록 한 벌의 몫은 작아집니다.
    1℃가 안 되는 몫(머플러)도 1로 적어 입은 옷에는 모두 숫자가 붙고, 몸을 덮지 않는 것(가방)만 0입니다."""
    worn, under, whole = _worn(table, outfit), table["clo"]["under"], until(table, outfit)

    def share(slot):
        rest = _pile(under, *(layer for other, layer in worn.items() if other != slot))
        return max(1, _numbers(table, rest)[0] - whole) if worn[slot] else 0
    return {slot: share(slot) for slot in worn}


def words(temp):
    return (f"영하 {-temp}" if temp < 0 else str(temp)) + DEGREE


def _span(cold, hot):
    return f"{words(cold)}~{words(hot)}" if hot - cold >= SHOWN_AT_LEAST else f"{words(cold)}까지"


def span(table, outfit):
    """쾌적한 기온 "영하 3℃~1℃". 겹이 몸통에 몰려 쾌적한 폭이 없으면 "영하 4℃까지"."""
    return _span(*_numbers(table, thickness(table, outfit)))


def _object(word):
    """목적격 조사를 붙입니다. 괄호 속 말은 읽지 않는 것으로 보고 그 앞 글자를 봅니다."""
    last = word.split("(")[0].strip()[-1:]
    batchim = "가" <= last <= "힣" and (ord(last) - ord("가")) % 28
    return word + ("을" if batchim else "를")


def _extras(closet, table, outfit, temp):
    """이 옷차림에 더 껴입을 수 있는 것 [(이름, 두께), ...]. 겹쳐 입는 규칙에 맞고 지금 맞는 옷만, 손이 덜 가는 것부터."""
    worn, clo, out = outfit.items, table["clo"], []
    top, mid, outer = worn["top"], worn.get("mid"), worn.get("outer")
    fits = [it for it in closet.items if it.get("fits_now") != "too_small"]
    if "accessory" not in worn and target_warmth(closet, temp) >= 4:
        out.append(("머플러", clo["muffler"]))
    shirts = [it for it in fits if can_take_inner(top, it)]
    if shirts and "inner" not in worn and not (mid and mid["category"] in BULKY_MIDS):
        out.append((f"{kind(top)} 안에 셔츠", _layer(table, max(shirts, key=lambda it: it["warmth"]))))
    if outer and not mid:
        under = [it for it in fits if it["category"] not in BULKY_MIDS and can_go_under(closet, outer, it)]
        if under:
            best = max(under, key=lambda it: plus(table, it))
            out.append((best["name"], _layer(table, best)))
    if not outer:
        out.append(("가벼운 겉옷", _layer(table, {"slot": "outer", "warmth": 2})))
    if temp < 0:
        out.append(("내복 바지", clo["long_johns"]))
    return out


def _subsets(things):
    return [c for n in range(len(things) + 1) for c in combinations(things, n)]


def advice(closet, table, outfit, outside):
    """그날 나가 있을 때의 기온 [(언제, ℃), ...]에 안 맞으면 무엇을 더하거나 빼면 되는지 한 줄. 맞으면 빈 글."""
    if not outside:
        return ""
    worn, under, slack = _worn(table, outfit), table["clo"]["under"], table["slack"]
    (when_cold, low), (when_hot, high) = min(outside, key=lambda w: w[1]), max(outside, key=lambda w: w[1])
    takeable = [s for s in REMOVABLE + (() if "mid" in worn else ("outer",)) if s in worn]

    def misses(cold, hot):
        """추위와 더위 쪽으로 어긋난 정도(℃). 벗을 것이 없는 옷차림의 더위는 세지 않습니다."""
        return max(0, cold - low - slack), max(0, high - hot - slack) if takeable else 0

    cold, hot = _numbers(table, thickness(table, outfit))
    is_cold, is_hot = misses(cold, hot)
    if not (is_cold or is_hot):
        return ""
    problems = [f"{when_cold} {words(low)}에는 {cold - low}{DEGREE} 모자라"] if is_cold else []
    problems += [f"{when_hot} {words(high)}에는 더워"] if is_hot else []
    line = "고, ".join(problems) + "요."

    options = []
    addable = _subsets(_extras(closet, table, outfit, low))
    for off in _subsets(takeable) if is_hot else [()]:
        kept = [v for s, v in worn.items() if s not in off]
        for on in addable:
            c, h = _numbers(table, _pile(under, *kept, *(v for _, v in on)))
            over = (abs(low - c) if is_cold else 0) + (abs(h - high) if is_hot else 0)      # 필요한 만큼만 바꾸기
            options.append((sum(misses(c, h)), len(off) + len(on), over, off, on, c, h))
    miss, _, _, off, on, c, h = min(options, key=lambda o: o[:3])
    if miss >= is_cold + is_hot:
        return line
    names = {"inner": "안에 받친 셔츠", "accessory": kind(outfit.items.get("accessory", {})),
             **{s: outfit.items[s]["name"] for s in ("mid", "outer") if s in worn}}
    falls_short = miss and not is_hot
    steps = [_object(", ".join(names[s] for s in off)) + (" 빼고" if on else " 빼면")] if off else []
    steps += [_object(", ".join(name for name, _ in on)) + (" 더해도" if falls_short else " 더하면")] if on else []
    return f"{line} {' '.join(steps)} {words(c) + '까지' if falls_short else _span(c, h)}예요."
