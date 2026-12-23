"""매일 아침 '오늘의 코디' 카드.

전날 밤 예보(AccuWeather 낮·밤 체감기온과 강수확률)를 받아 상황(TPO)별로 실제 옷만 써서
하루 2안을 고르고, 카드 PNG와 JSON, '오늘의 착장' 페이지, 휴대폰 알림 문구를 만듭니다. 최근 며칠 추천한 옷은 뒤로 미룹니다.

코디는 그날 새로 조합하지 않고, 날씨·기온 구간별로 미리 만들어 둔 프리셋(data/presets.json, scripts/build_presets.py)에서
꺼냅니다. 페이지의 '이 옷으로 입기'(옷 한 벌을 누르면 그 옷이 든 오늘 날씨의 코디)도 같은 프리셋에서 꺼내
그날 아침·저녁 기온에 맞춰 입힙니다(closet/dress.py: 필요 없는 겹은 빼고, 모자라면 더하고, 맞는 것만).
프리셋이 없거나 낡았으면(옷장·규칙이 바뀐 뒤 다시 만들지 않음) 경고를 내고 예전처럼 그 자리에서 조합합니다(--live로 강제).

    python3 scripts/daily_card.py --date 2026-12-07 --day-feel 12 --night-feel 7 --day-rain 20 --night-rain 10 \\
        [--high 14 --low 5] [--morning 4] [--split commute=3,social=1,date=1] [--history PATH] [--out DIR] [--no-png]
    python3 scripts/daily_card.py --date 2026-12-07 --if-changed (날씨 인자)      # 아침: 새 예보로 알림을 쓰고, 크게 바뀐 날만 착장도 다시
    python3 scripts/daily_card.py --date 2026-12-07 --failed "날씨를 받지 못했습니다"

--date는 늘 필수입니다(전날 밤에 만들 때는 내일 날짜). --failed를 주면 날씨 인자 없이 '코디를 만들지 못했습니다' 페이지와
알림만 쓰고, 기록(history)과 JSON은 건드리지 않습니다(어제 코디가 오늘 것처럼 남지 않게).
쓰는 순서: JSON → 기록 → 페이지 → 알림 → PNG. PNG만 실패하면 경고를 내고 종료 코드 3으로 끝나며 앞의 넷은 남습니다.
종료 코드: 0 정상, 2 인자 오류, 3 PNG만 실패.

배분(하루 2안): 평일 출퇴근 1 + 저녁 약속 1(친목·데이트 번갈아), 주말 친목 1·데이트 1.
기온과 비는 data/weather.yaml의 rules(closet.weather.conditions)로 정합니다.
      출퇴근: 낮·밤 체감 평균, 비는 낮이나 밤 중 하나라도 50%+. 평일 친목·데이트는 퇴근 뒤 저녁이라 밤 체감, 비는 밤 50%+.
      주말 친목·데이트는 낮~저녁이라 낮·밤 평균, 비는 낮이나 밤 50%+.
"""
import argparse
import copy
import datetime as dt
import html
import json
import math
import os
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from closet import data, degrees, dress  # noqa: E402
from closet import presets as ps  # noqa: E402
from closet import weather as wx  # noqa: E402
from closet.labels import (COLOR_CHIPS, DEGREE, GROUPS, OTHER_GROUP, SLOT_LABELS, TUCK_LABELS, TUCK_ONLY,  # noqa: E402
                           color_chip, group, kind)
from closet.recommend import Context, recommend, target_warmth, warmth_range  # noqa: E402

DEFAULT_OUT = Path("/mnt/project-files/daily-outfits")
WEEKDAYS = "월화수목금토일"
# 하루 2안(사용자 지시 12-08). 평일은 출퇴근 1 + 저녁 약속 1(친목·데이트를 하루씩 번갈아), 주말은 친목 1 + 데이트 1.
WEEKDAY_SPLIT = (("commute", 1), ("social", 1))
WEEKDAY_SPLIT_ALT = (("commute", 1), ("date", 1))
WEEKEND_SPLIT = (("social", 1), ("date", 1))
CHANGED_DEGREES = 3                           # 아침 예보가 전날 밤 예보와 이만큼(℃) 다르면 착장도 다시 만듦(--if-changed)
FALLBACK = ("commute", "social", "date")     # 한 상황이 모자라면 이 순서로 남은 칸을 넘김


def daily_settings(scoring):
    """scoring.yaml의 daily 칸. 빠진 값은 예비 기본값(=scoring.yaml 값)으로 채웁니다."""
    return {"history_days": 7, "skip_days": 1, "layered_share": 0.5, "accessory_max": 2, "keep_days": 30,
            "recommend_on_page": True, "prune_days": 14,
            **((scoring or {}).get("daily") or {})}


_DAILY = daily_settings(data._read(data.DATA_DIR, "scoring.yaml"))
HISTORY_DAYS = _DAILY["history_days"]        # 최근 며칠 추천한 옷을 미룰지 (가까운 날일수록 더 미룸)
SKIP_DAYS = _DAILY["skip_days"]              # 어제 카드에 나온 옷은 아예 빼고 고름 (옷이 모자랄 때만 풂)
LAYERED_SHARE = _DAILY["layered_share"]      # 겹쳐 입는 코디(아우터 안 한 겹·니트 안 셔츠)는 카드의 이 비율까지(최소 1개)
ACC_MAX = _DAILY["accessory_max"]            # 같은 머플러는 하루 카드에 이만큼까지
KEEP_DAYS = _DAILY["keep_days"]
PRUNE_DAYS = _DAILY["prune_days"]          # 이보다 오래된 날짜별 파일(코디 JSON·알림·카드)은 지움. 0이면 안 지움
VARIED_SLOTS = ("outer", "mid", "top", "inner", "bottom")
TODAY_WEIGHT = HISTORY_DAYS + 2              # 오늘 이미 고른 옷은 어제 옷보다 더 미룸


def max_layered(closet, n):
    """n안 중 겹쳐 입는 코디 상한."""
    return max(1, int(n * daily_settings(closet.scoring)["layered_share"]))


# ---------- 1. 배분과 날씨 ----------

def parse_split(text):
    out = []
    for part in text.split(","):
        tpo, n = part.split("=")
        out.append((tpo.strip(), int(n)))
    return tuple(out)


def plan(date, weather, rain_probability=50, split=None, rules=None):
    """[(tpo, 개수, 체감기온, 비)]. weather: day_feel, night_feel, day_rain, night_rain.

    기온과 비는 data/weather.yaml의 규칙(wx.conditions)으로 정합니다."""
    rules = rules or wx.load_rules()
    weekend = date.weekday() >= 5
    split = split or (WEEKEND_SPLIT if weekend else
                      WEEKDAY_SPLIT if date.toordinal() % 2 else WEEKDAY_SPLIT_ALT)
    return [(tpo, n, *wx.conditions(rules, tpo, date, weather, rain_probability))
            for tpo, n in split if n > 0]


# ---------- 2. 기록 ----------

def load_history(path):
    """기록 파일이 없거나 깨져 있어도 멈추지 않고 빈 기록으로 시작합니다."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    out = []
    for day in raw:
        if isinstance(day, dict) and isinstance(day.get("date"), str):
            outfits = day.get("outfits") if isinstance(day.get("outfits"), list) else []
            out.append({"date": day["date"], "outfits": [
                o for o in outfits if isinstance(o, dict) and isinstance(o.get("items"), dict)]})
    return out


def _recent_days(history, date, days=HISTORY_DAYS):
    for day in history:
        try:
            ago = (date - dt.date.fromisoformat(day["date"])).days
        except (KeyError, TypeError, ValueError):
            continue
        if 1 <= ago <= days:
            yield ago, day.get("outfits", [])


def recent_avoid(history, date, days=HISTORY_DAYS):
    """최근 며칠 추천한 옷 id와 미루는 세기. 어제 7, 그제 6, … 이레 전 1: 가장 오래 안 나온 옷부터 돌아옵니다."""
    avoid = Counter()
    for ago, outfits in _recent_days(history, date, days):
        for o in outfits:
            for slot, item_id in o.get("items", {}).items():
                if slot in VARIED_SLOTS and isinstance(item_id, str):
                    avoid[item_id] += days + 1 - ago
    return avoid


def recent_items(history, date, days=SKIP_DAYS):
    """며칠 전까지의 카드에 나온 옷 id를 날짜별로. {1: {어제 옷}, 2: {그제 옷}}"""
    out = {}
    for ago, outfits in _recent_days(history, date, days):
        for o in outfits:
            out.setdefault(ago, set()).update(
                i for s, i in o.get("items", {}).items() if s in VARIED_SLOTS and isinstance(i, str))
    return out


def recent_keys(history, date, days=HISTORY_DAYS):
    """최근 며칠 카드에 나온 코디(아우터·상의·하의 등 묶음)."""
    return {frozenset(i for s, i in o.get("items", {}).items() if s in VARIED_SLOTS)
            for _, outfits in _recent_days(history, date, days) for o in outfits}


def save_history(path, history, date, rows):
    today = date.isoformat()
    cutoff = date - dt.timedelta(days=KEEP_DAYS)
    kept = [d for d in history if d.get("date") != today and d.get("date", "") >= cutoff.isoformat()]
    kept.append({"date": today, "outfits": [
        {"tpo": r["tpo"], "items": {s: it["id"] for s, it in r["outfit"].items.items()}} for r in rows]})
    kept.sort(key=lambda d: d["date"])
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(path).with_suffix(".tmp")
    tmp.write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


WORN_FILE = "worn.json"


def load_worn(path):
    """입은 옷 기록 [{date, items: [옷 id]}]. '이 조합으로 결정'한 코디를 밤 작업이 --worn으로 넘겨 쌓습니다."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [{"date": d["date"], "items": [i for i in d["items"] if isinstance(i, str)]}
            for d in raw if isinstance(d, dict) and isinstance(d.get("date"), str)
            and isinstance(d.get("items"), list)] if isinstance(raw, list) else []


def save_worn(path, log, day, item_ids):
    """day에 입은 옷을 기록합니다(같은 날은 덮어씀). 돌려주는 값: 새 기록."""
    cutoff = (day - dt.timedelta(days=KEEP_DAYS)).isoformat()
    kept = [d for d in log if d["date"] != day.isoformat() and d["date"] >= cutoff]
    kept.append({"date": day.isoformat(), "items": sorted(set(item_ids))})
    kept.sort(key=lambda d: d["date"])
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(path).with_suffix(".tmp")
    tmp.write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)
    return kept


def worn_ago(log, date, days=HISTORY_DAYS):
    """{옷 id: 며칠 전에 입었는지(1=어제)}. 최근 days일 안에 입은 옷만, 가장 가까운 날로."""
    out = {}
    for d in log:
        try:
            n = (date - dt.date.fromisoformat(d["date"])).days
        except ValueError:
            continue
        if 1 <= n <= days:
            for i in d["items"]:
                out[i] = min(out.get(i, n), n)
    return out


DATED_FILE = re.compile(r"^\d{4}_[월화수목금토일]_(코디|5안)(_알림)?\.(json|txt|png)$")


def prune(out_dir, date, days=None):
    """날짜별로 쌓이는 파일(MMDD_요일_코디.json·_알림.txt·카드 png) 가운데 days일보다 오래된 것을 지웁니다.
    기록(history·spotlight·worn)과 page/는 건드리지 않습니다. 돌려주는 값: 지운 파일 수."""
    days = PRUNE_DAYS if days is None else days
    if not days or days < 1:
        return 0
    cutoff = dt.datetime.combine(date - dt.timedelta(days=days), dt.time()).timestamp()
    n = 0
    for f in Path(out_dir).glob("*"):
        try:
            if f.is_file() and DATED_FILE.match(f.name) and f.stat().st_mtime < cutoff:
                f.unlink()
                n += 1
        except OSError:
            continue
    return n


# ---------- 3. 고르기 ----------

def _key(outfit):
    return frozenset(it["id"] for s, it in outfit.items.items() if s in VARIED_SLOTS)


def pick(closet, rows, avoid=(), recent=(), skip=None):
    """상황별로 차례대로 고르고, 앞에서 고른 옷은 다음 상황에서 뒤로 미룹니다.

    skip({며칠 전: 옷 id들})에 든 최근 카드의 옷은 빼고 고르고, 옷이 모자랄 때만 오래된 날부터 풉니다.
    겹쳐 입는 코디는 카드의 layered_share(scoring.yaml)까지(최소 1개). 최근 카드와 같은 코디, 오늘 이미 고른 코디와 아우터·상의가
    둘 다 같은 코디는 다른 후보가 있는 한 빼고, 한 상황이 개수를 못 채우면 남은 칸을 다른 상황으로 넘깁니다."""
    state = {"used": Counter(avoid), "seen": set(), "pairs": set(), "recent": set(recent), "repeated": 0,
             "skip": dict(skip or {}), "layered": 0, "reused": set(),
             "max_layered": max_layered(closet, sum(r[1] for r in rows))}
    out, short = [], 0
    for tpo, n, temp, rain in rows:
        got = _pick_tpo(closet, Context(tpo, temp, rain), n, state)
        short += n - len(got)
        out += [{"tpo": tpo, "temp": temp, "rain": rain, "outfit": o} for o in got]
    for tpo in FALLBACK:
        if not short:
            break
        row = next((r for r in rows if r[0] == tpo), None)
        if row is None:
            continue
        got = _pick_tpo(closet, Context(tpo, row[2], row[3]), short, state)
        short -= len(got)
        out += [{"tpo": tpo, "temp": row[2], "rain": row[3], "outfit": o} for o in got]
    _trim_accessories(closet, out)
    pick.repeated, pick.reused = state["repeated"], len(state["reused"])
    return out


pick.repeated = pick.reused = 0


def _pair(outfit):
    return (outfit.items.get("outer", {}).get("id"), outfit.items["top"]["id"])


def is_layered(outfit):
    return "mid" in outfit.items or "inner" in outfit.items


def _view(closet, exclude=(), layering=True):
    """옷 몇 벌을 뺀(그리고 겹쳐 입기를 끈) 옷장 사본. 원본은 건드리지 않습니다."""
    view = copy.copy(closet)
    view.items = [it for it in closet.items if it["id"] not in exclude]
    if not layering:
        view.scoring = dict(closet.scoring, layering=dict(closet.scoring.get("layering") or {},
                                                          mid=False, inner_shirt=False))
    return view


def _commit(state, o):
    state["seen"].add(_key(o))
    state["pairs"].add(_pair(o))
    state["repeated"] += _key(o) in state["recent"]
    state["layered"] += is_layered(o)
    skipped = set().union(*state["skip"].values()) if state["skip"] else set()
    for s, it in o.items.items():
        if s in VARIED_SLOTS:
            state["used"][it["id"]] += TODAY_WEIGHT
            if it["id"] in skipped:
                state["reused"].add(it["id"])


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
    """pick과 같은 일을 하되 새로 조합하지 않고 프리셋에서 꺼냅니다.

    상황마다 그 기온 구간의 프리셋 가운데 아래 순서로 가장 나은 것을 고릅니다:
    겹쳐 입는 코디 몫을 안 넘김 → 날씨에 딱 맞음 → 오늘 이미 고른 코디와 아우터·상의가 다름 → 최근 카드와 다른 코디
    → 어제 카드의 옷이 적음 → 최근에(그리고 오늘 이미) 나온 옷이 적음 → 프리셋 순서(점수).
    """
    by_id = {it["id"]: it for it in closet.items}
    recent, skip = set(recent), dict(skip or {})
    skipped = set().union(*skip.values()) if skip else set()
    used, seen, pairs, layered = Counter(avoid), set(), set(), 0
    cap = max_layered(closet, sum(r[1] for r in rows))
    repeated, reused = 0, set()

    def take(tpo, n, temp, rain):
        nonlocal layered, repeated
        pool = [o for o in (ps.to_outfit(closet, rec, by_id) for rec in ps.daily(presets, closet, tpo, temp, rain)) if o]
        got = []
        while len(got) < n:
            left = [(rank, o) for rank, o in enumerate(pool)
                    if _key(o) not in seen and not (is_layered(o) and layered >= cap)]
            if not left:
                break
            _, o = min(left, key=lambda ro: (
                ro[1].weather_gap, _pair(ro[1]) in pairs, _key(ro[1]) in recent, len(_key(ro[1]) & skipped),
                sum(used[i] for i in _key(ro[1])), ro[0]))
            got.append(o)
            seen.add(_key(o))
            pairs.add(_pair(o))
            layered += is_layered(o)
            repeated += _key(o) in recent
            reused.update(_key(o) & skipped)
            for i in _key(o):
                used[i] += TODAY_WEIGHT
        return [{"tpo": tpo, "temp": temp, "rain": rain, "outfit": o} for o in got]

    out, short = [], 0
    for tpo, n, temp, rain in rows:
        got = take(tpo, n, temp, rain)
        short += n - len(got)
        out += got
    for tpo in FALLBACK:
        if not short:
            break
        row = next((r for r in rows if r[0] == tpo), None)
        if row is None:
            continue
        got = take(tpo, short, row[2], row[3])
        short -= len(got)
        out += got
    _trim_accessories(closet, out)
    pick.repeated, pick.reused = repeated, len(reused)
    return out


BY_ITEM_SLOTS = ("outer", "top", "bottom")


def by_item(closet, presets, date, weather, rain_probability=50, rules=None, worn=None, outside=(), shown=None):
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
        if it["slot"] not in BY_ITEM_SLOTS:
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
                                    if s in VARIED_SLOTS and x["id"] != me and x["id"] in yesterday))
        if rows:
            out[me] = rows
    return out


def _trim_accessories(closet, rows, count=True):
    """머플러는 쌀쌀한 날(목표 보온도 4 이상)에만, 같은 것은 하루에 accessory_max번까지만 보여 줍니다."""
    acc_max = daily_settings(closet.scoring)["accessory_max"]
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


# ---------- 3-1. 오늘의 한 벌 ----------

SPOTLIGHT_DAYS = 7          # 최근 이만큼 '오늘의 한 벌'로 나온 옷은 다시 고르지 않음(모자라면 오래된 것부터 돌아옴)
SPOTLIGHT_FILE = "spotlight.json"
# 목표 보온도별 한 줄(오늘 날씨는 이러니까). 목표 보온도는 scoring.yaml warmth_by_temp.
SPOTLIGHT_MOOD = ((5, "따뜻한 아우터가 필요한 추운 날"), (4.5, "두툼한 아우터가 필요한 쌀쌀한 날"),
                  (4, "도톰한 아우터 하나 걸치기 좋은 날"), (3, "가벼운 자켓이 어울리는 날"),
                  (2, "셔츠 한 장이면 충분한 날"), (0, "가볍게 입어도 되는 더운 날"))
SUBZERO_MOOD = "0℃ 언저리로 떨어지는 추운 날, 내복이나 니트 안에 셔츠 한 장 받쳐 입기 좋은 날"   # scoring.yaml의 from 줄(평균 체감 3℃ 아래)
SNAP_MOOD = "한파라 가장 따뜻하게 껴입을 날"                                                     # 평균 체감 -5℃ 아래(scoring.yaml 마지막 줄)


def load_spotlight(path):
    """'오늘의 한 벌' 기록 [{date, id}]. 없거나 깨져 있으면 빈 기록."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [d for d in raw if isinstance(d, dict) and isinstance(d.get("date"), str)
            and isinstance(d.get("id"), str)] if isinstance(raw, list) else []


def save_spotlight(path, log, date, item_id):
    today = date.isoformat()
    cutoff = (date - dt.timedelta(days=KEEP_DAYS)).isoformat()
    kept = [d for d in log if d["date"] != today and d["date"] >= cutoff] + [{"date": today, "id": item_id}]
    kept.sort(key=lambda d: d["date"])
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(path).with_suffix(".tmp")
    tmp.write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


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
    ago = {}
    for d in log:
        try:
            n = (date - dt.date.fromisoformat(d["date"])).days if date else 0
        except ValueError:
            continue
        if 1 <= n <= SPOTLIGHT_DAYS:
            ago[d["id"]] = min(ago.get(d["id"], 99), n)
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


# ---------- 4. 카드 ----------

CARD_SLOTS = ("outer", "mid", "top", "inner", "bottom", "accessory")


def slot_label(slot, it):
    """옷 칸 이름. 액세서리 칸은 옷 종류(머플러), 니트 안에 입는 셔츠는 넣입 전용임을 덧붙입니다."""
    if slot == "accessory":
        return it.get("kind") or SLOT_LABELS[slot]
    return SLOT_LABELS[slot] + (f" · {TUCK_ONLY}" if slot == "inner" else "")


def deg(x):
    """반올림(0.5는 올림)하고 -0은 0으로."""
    n = int(abs(x) + 0.5)
    return n if x >= 0 or n == 0 else -n


def outside(weather, morning=None):
    """집을 나설 때와 돌아올 때의 기온 [(언제, ℃), ...]. 조합을 이 기온에 맞춰 입히고, 맞는지 말합니다.

    예보의 최저는 그날 밤에 떨어지는 기온이라, 이날 아침은 전날 예보의 최저(morning)를 씁니다. 저녁은 최고와 최저의 가운데.
    12-12~22 김포공항 실측: 아침 8시는 전날 최저와 평균 1.4℃ 차이(그날 최저와는 2.8℃), 저녁 7시는 가운데와 1.6℃(최저와는 3.6℃)."""
    out = [("아침", deg(morning))] if morning is not None else []
    if "high" in weather and "low" in weather:
        out.append(("저녁", deg((weather["high"] + weather["low"]) / 2)))
    return out


def file_stem(date):
    return f"{date:%m%d}_{WEEKDAYS[date.weekday()]}_코디"


def previous_low(out_dir, date):
    """전날 파일에 저장된 최저 기온(이날 새벽에 떨어지는 기온). 없으면 None."""
    try:
        saved = json.loads((Path(out_dir) / f"{file_stem(date - dt.timedelta(days=1))}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    low = saved.get("low") if isinstance(saved, dict) else None
    return low if isinstance(low, (int, float)) else None


def saved_forecast(out_dir, date):
    """그날 착장을 만들 때 쓴 예보. 파일이 없거나(밤에 실패한 날 포함) 예보가 적혀 있지 않으면 None."""
    try:
        saved = json.loads((Path(out_dir) / f"{file_stem(date)}.json").read_text(encoding="utf-8"))
        return saved["forecast"] if saved["date"] == date.isoformat() and isinstance(saved["forecast"], dict) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def big_change(before, now, rain_probability=50):
    """착장을 다시 만들 만큼 예보가 바뀌었으면 그 까닭, 아니면 "".

    낮이나 밤의 비·눈이 우산 기준을 넘나들거나, 우산이 필요한 날 비가 눈으로(또는 거꾸로) 바뀌거나,
    최고·최저·낮 체감·밤 체감 가운데 하나라도 CHANGED_DEGREES 이상 달라졌을 때입니다."""
    def wet(w):
        return [wx.falling(w, when) >= rain_probability for when in ("day", "night")]

    try:
        was, new = wet(before), wet(now)
        if was != new or (any(new) and wx.fall_word(before, rain_probability) != wx.fall_word(now, rain_probability)):
            return "비·눈 예보가 바뀜"
        for key, name in (("high", "최고"), ("low", "최저"), ("day_feel", "낮 체감"), ("night_feel", "밤 체감")):
            if (key in before) != (key in now):
                return f"{name} 기온이 한쪽에만 있음"
            if key in now and abs(before[key] - now[key]) >= CHANGED_DEGREES:
                return f"{name} {deg(before[key])}{DEGREE} → {deg(now[key])}{DEGREE}"
    except (KeyError, TypeError):
        return "저장된 예보를 읽을 수 없음"
    return ""


def shown_before(out_dir, date, days=HISTORY_DAYS):
    """요 며칠 페이지의 '이 옷으로 입기'에서 보여 준 조합 {옷 id: {ps.look: 며칠 전}}. 날짜별 파일에서 읽으므로 같은 날을 다시 만들어도 됩니다."""
    out = {}
    for ago in range(1, days + 1):
        day = date - dt.timedelta(days=ago)
        try:
            saved = json.loads((Path(out_dir) / f"{file_stem(day)}.json").read_text(encoding="utf-8"))
            if saved["date"] != day.isoformat():
                continue
            looks = {i: [ps.look(r["items"]) for r in rows] for i, rows in saved["by_item"].items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        for item_id, seen in looks.items():
            for clothes in seen:
                out.setdefault(item_id, {}).setdefault(clothes, ago)
    return out


def weather_line(weather, rain_probability=50):
    """카드 머리줄: 알림·페이지와 같은 최고·최저·비 다음에 낮·밤 체감."""
    return (f"{headline(weather, rain_probability)} · "
            f"체감 낮 {deg(weather['day_feel'])}{DEGREE} · 밤 {deg(weather['night_feel'])}{DEGREE}")


def date_title(date):
    return f"{date.month}/{date.day} {WEEKDAYS[date.weekday()]}요일"


def search_words(closet, it, words):
    """옷 찾기에서 견줄 글: 이름·브랜드·종류·분류·색·모델명과 달리 부르는 말(data/search.yaml). 띄어쓰기 없이 소문자로, 낱말 사이는 |."""
    color = it.get("color") or {}
    colors = [color[k] for k in ("primary", "secondary") if color.get(k)]
    said = [it["name"], closet.brands.get(it.get("brand"), {}).get("name", ""), kind(it), group(it),
            (it.get("label") or {}).get("model", ""), *(closet.colors.get(c, {}).get("label", "") for c in colors),
            *words["brands"].get(it.get("brand"), ()), *words["kinds"].get(it.get("category"), ()), *words["slots"].get(it["slot"], ()),
            *words["items"].get(it["id"], ()), *(w for c in colors for w in words["colors"].get(c, ()))]
    return "|".join(dict.fromkeys("".join(str(w).lower().split()) for w in said if w))


def to_json(closet, date, weather, rows, rain_probability=50, repeated=0, reused=0, planned=0, picker=None,
            source="live", spot=None, worn=None, outside=()):
    """outside: 조합과 견줄 그날 기온 [(언제, ℃), ...]. 비어 있으면 맞는다거나 춥다는 말을 하지 않습니다."""
    table = degrees.load()

    def item(it):
        brand = closet.brands.get(it.get("brand"), {}).get("name", it.get("brand", ""))
        return {"id": it["id"], "brand": brand, "name": it["name"], "photo": it.get("photo"),
                "kind": kind(it), "sample": not it.get("photo")}

    def feels(o):
        return {"verdict": degrees.verdict(table, o, outside), "note": degrees.tip(table, o, outside)}

    def short(r):
        o = r["outfit"]
        return {"temp": r["temp"], "rain": r["rain"], "score": round(o.total * 100),
                "tuck_label": TUCK_LABELS.get(o.tuck, ""), **feels(o),
                "items": {s: it["id"] for s, it in o.items.items() if s not in o.loose}}

    picker, words = picker or {}, data._read(data.DATA_DIR, "search.yaml")

    def found_by(it):
        return {"find": search_words(closet, it, words), "chip": color_chip(it)}

    shown = {it["id"]: it for rs in picker.values() for r in rs for it in r["outfit"].items.values()}
    return {
        "worn": sorted(i for i, n in (worn or {}).items() if n == 1),     # 어제 입은 옷(페이지에 '어제 입음' 표시)
        "spotlight": spot,                     # 오늘의 한 벌(페이지 맨 위에 하나만 제안). 없으면 None
        "source": source,                      # preset: 미리 만든 프리셋에서 꺼냄 / live: 그 자리에서 조합
        "min_score": round(ps.item_min_score(closet) * 100),
        "by_item": {item_id: [short(r) for r in rs] for item_id, rs in picker.items()},
        "catalog": {i: {**item(it), "slot": it["slot"], "group": group(it), **found_by(it)}
                    for i, it in shown.items()},
        # 몸에 맞지만 오늘 날씨에 맞는 조합이 없는 옷. 찾을 때만 이름을 보여 줌("왜 없지?"가 되지 않게)
        "resting": [{"brand": item(it)["brand"], "name": it["name"], **found_by(it)} for it in closet.items
                    if picker and it["slot"] in BY_ITEM_SLOTS and it["id"] not in picker
                    and it.get("fits_now") != "too_small"],
        "fall": wx.fall_word(weather, rain_probability),
        "recommend": daily_settings(closet.scoring)["recommend_on_page"],
        "date": date.isoformat(),
        "title": date_title(date),
        "weather": weather_line(weather, rain_probability),
        "forecast": dict(weather),             # 이 착장을 만든 예보. 아침에 새 예보와 견줌(big_change)
        "low": weather.get("low"),             # 다음 날 밤 작업이 그날 아침 기온으로 씀(previous_low)
        "outside": list(outside),              # 조합을 맞춘 기온 [(언제, ℃), ...]
        "planned": planned,
        "repeated": repeated,
        "reused": reused,
        "cold": min(weather["day_feel"], weather["night_feel"]) <= -5,
        "outfits": [{
            "tpo": r["tpo"], "tpo_label": closet.tpo[r["tpo"]]["label"],
            "temp": r["temp"], "rain": r["rain"],
            "tuck": r["outfit"].tuck, "tuck_label": TUCK_LABELS.get(r["outfit"].tuck, ""),
            "weather_gap": r["outfit"].weather_gap,
            "weather_note": r["outfit"].reasons.get("weather", ""), **feels(r["outfit"]),
            "loose": list(r["outfit"].loose),
            "items": {s: item(it) for s, it in r["outfit"].items.items()},
        } for r in rows],
    }


def headline(weather, rain_probability=50):
    """최고·최저 기온과 비 확률 한 줄. 최고·최저가 없으면 체감기온으로 대신합니다."""
    hi = weather.get("high", weather["day_feel"])
    lo = weather.get("low", weather["night_feel"])
    rain = wx.rain_chance(weather)
    return f"최고 {deg(hi)}{DEGREE} 최저 {deg(lo)}{DEGREE} {wx.fall_word(weather, rain_probability)} {rain:.0f}%" + (" 우산" if rain >= rain_probability else "")


def notify_text(date, weather, rain_probability=50):
    """휴대폰 알림 한 줄: 날씨만 짧게. 코디는 눌러서 '오늘의 착장' 페이지에서 봅니다."""
    return f"{date_title(date)} · {headline(weather, rain_probability)} · 오늘 착장 확인"


PAGE_SLOTS = ("outer", "mid", "top", "inner", "bottom", "accessory")


SPOT_CSS = """
.spot{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,6fr);gap:16px;align-items:center;padding:22px 0;border-bottom:1px solid #d8cbb8}
.spot.done{display:none}
.spot .ph{aspect-ratio:4/5;background:#f7f1e8;border-radius:10px}
.spot .eyebrow{margin:0 0 6px;font-size:12px;letter-spacing:.08em;color:#8a4a22;font-weight:700}
.spot .why{margin:0 0 10px;font-size:14px;color:#4a3f38;line-height:1.5;word-break:keep-all}
.spot h2{font-family:'Noto Serif KR',serif;font-weight:500;font-size:21px;line-height:1.35;margin:0 0 4px;word-break:keep-all}
.spot .brand{font-size:13px;font-weight:700;color:#8a4a22;margin:0}
.spot .ask{margin:8px 0 12px;font-size:14px;color:#4a3f38}
.spot button{font:inherit;font-size:14px;font-weight:700;color:#fff;background:#8a4a22;border:0;border-radius:22px;padding:10px 16px;cursor:pointer;word-break:keep-all}
"""

PICKER_CSS = """
.pick h2,.mine h2{font-family:'Noto Serif KR',serif;font-weight:500;font-size:22px;margin:0}
.pick h2{margin-bottom:14px}
.pick,.mine{border-bottom:0}
.mine{display:none;border-bottom:1px solid #d8cbb8}
.mine.on{display:block}
.mine header{justify-content:space-between}
.mine .sub{margin:0 0 8px}
.mine .redo{border:1.5px solid #c9b9a3;background:none;border-radius:20px;padding:5px 12px;font:inherit;font-size:13px;color:#6b5d52}
details{border-top:1px solid #d8cbb8}
details:last-of-type{border-bottom:1px solid #d8cbb8}
summary{list-style:none;display:flex;align-items:center;gap:8px;padding:14px 2px;font-size:16px;font-weight:700;cursor:pointer}
summary::-webkit-details-marker{display:none}
summary i{font-style:normal;font-weight:400;font-size:13px;color:#8b7d70}
summary::after{content:'+';margin-left:auto;font-weight:400;font-size:22px;line-height:1;color:#8a4a22}
details[open] summary::after{content:'\\2212'}
.items{display:grid;grid-template-columns:repeat(3,1fr);align-items:start;gap:10px;padding:0 0 16px}
@media(min-width:560px){.items{grid-template-columns:repeat(5,1fr)}}
.items button{border:0;background:none;padding:0;font:inherit;color:inherit;text-align:left;min-width:0;cursor:pointer}
.items .ph{border-radius:8px}
.items span{display:block;font-size:11px;line-height:1.3;margin-top:4px;color:#4a3f38;word-break:keep-all}
.items b{color:#8a4a22;font-weight:700}
.sheet{position:fixed;inset:0;background:rgba(43,36,32,.45);display:none;z-index:10}
.sheet.on{display:block}
.sheet>div{position:absolute;left:0;right:0;bottom:0;max-height:88%;overflow:auto;background:#efe5d6;border-radius:16px 16px 0 0;padding:18px 18px 28px;max-width:720px;margin:0 auto}
.sheet h3{font-family:'Noto Serif KR',serif;font-weight:500;font-size:19px;margin:0 40px 2px 0;word-break:keep-all}
.sheet .close{position:sticky;float:right;top:-6px;margin:-8px -8px 0 0;width:44px;height:44px;border:0;border-radius:50%;background:#efe5d6;font-size:26px;line-height:1;color:#6b5d52;padding:0;z-index:2;cursor:pointer}
.find{padding:0 0 14px}
.find input{display:block;width:100%;height:44px;border:1px solid #cdbda6;border-radius:22px;background:#f7f1e8;color:inherit;font:inherit;font-size:16px;padding:0 18px;-webkit-appearance:none;appearance:none}
.find input::placeholder{color:#8b7d70}
.chips{display:flex;flex-wrap:wrap;margin:8px -5px 0}
.chips button{width:40px;height:44px;border:0;background:none;padding:0;display:grid;place-items:center;cursor:pointer}
.chips i{width:26px;height:26px;border-radius:50%;border:1px solid rgba(43,36,32,.3)}
.chips [aria-pressed=true] i{outline:2px solid #8a4a22;outline-offset:3px}
.none{color:#6b5d52;font-size:14px;margin:16px 2px}
.resting{padding:16px 2px 0;font-size:13px;color:#6b5d52}
.resting ul{margin:6px 0 0;padding:0;list-style:none;line-height:1.7}
.swap{display:flex;gap:8px;margin:0 0 10px}
.swap button{flex:1;min-height:44px;border:1.5px solid #8a4a22;border-radius:24px;background:none;color:#8a4a22;font:inherit;font-size:14px;font-weight:700;padding:0 8px;cursor:pointer}
.unsaved{margin:0 0 10px;font-size:13px;color:#a0522d}
.unsaved button{border:0;background:none;padding:6px;font:inherit;font-weight:700;color:#8a4a22;text-decoration:underline;cursor:pointer}
[hidden]{display:none!important}
.combo{border-top:1px solid #d8cbb8;padding:14px 0 2px;margin-top:14px}
.combo header{display:flex;align-items:center;gap:10px;margin-bottom:10px}
.combo h4{margin:0;font-size:16px;white-space:nowrap}
.combo .score{font-size:13px;color:#8b7d70;white-space:nowrap}
.combo .badge{margin-left:auto}
.combo .grid,.mine .grid{grid-template-columns:repeat(3,1fr);gap:10px}
.combo .name,.mine .name{font-size:12px}
.combo figure{margin-bottom:10px}
.me .ph{outline:2px solid #8a4a22}
.ph{position:relative}
.worn{position:absolute;left:5px;top:5px;font-style:normal;font-size:10px;font-weight:700;color:#fff;background:rgba(43,36,32,.72);border-radius:10px;padding:2px 7px;z-index:1}
.verdict{font-size:15px;font-weight:700;color:#8a4a22;word-break:keep-all}
.note{margin:0 0 12px;font-size:13px;line-height:1.5;color:#4a3f38;word-break:keep-all}
.link{cursor:pointer}
.link .ph{position:relative}
.link .ph::after{content:'\\203A';position:absolute;right:6px;bottom:4px;font-size:18px;line-height:1;color:#8a4a22}
.back{border:0;background:none;padding:0 0 8px;font:inherit;font-size:13px;color:#8a4a22;cursor:pointer;max-width:80%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;display:block}
.choose{display:block;width:100%;border:0;border-radius:24px;background:#8a4a22;color:#fff;font:inherit;font-size:15px;font-weight:700;padding:12px 0;margin:2px 0 12px;cursor:pointer}
"""

CHIP_HEX = {name: data._read(data.DATA_DIR, "colors.yaml")["colors"][keys[0]]["hex"] for name, keys in COLOR_CHIPS}

PICKER_JS = """
(function(){
  var D=JSON.parse(document.getElementById('picker-data').textContent),C=D.catalog,B=D.by_item,L=D.labels;
  var sheet=document.querySelector('.sheet'),body=sheet.querySelector('.body'),mine=document.querySelector('.mine');
  var store=null,DOC='picks/'+D.date,LS='closet-pick:'+D.date;
  function el(t,c,x){var n=document.createElement(t);if(c)n.className=c;if(x!=null)n.textContent=x;return n}
  var W={};(D.worn||[]).forEach(function(i){W[i]=1});
  function ph(id){var d=el('div','ph');if(W[id])d.appendChild(el('em','worn','어제 입음'));if(C[id].img){var i=el('img');i.alt='';i.loading='lazy';i.src=C[id].img;d.appendChild(i)}else d.appendChild(el('div','nophoto','사진 없음'));return d}
  function grid(items,me){
    var g=el('div','grid');
    D.slots.forEach(function(slot){var i=items[slot];if(!i||!C[i])return;
      var f=el('figure',i===me?'me':''),c=el('figcaption');f.appendChild(ph(i));
      if(i!==me&&B[i]){f.classList.add('link');f.tabIndex=0;f.setAttribute('role','button');f.setAttribute('aria-label',C[i].brand+' '+C[i].name+' 조합 보기');
        f.onclick=function(){open(i,true)};f.onkeydown=function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();open(i,true)}}}
      c.appendChild(el('span','slot',slot==='accessory'?C[i].kind:L[slot]));c.appendChild(el('span','brand',C[i].brand));
      c.appendChild(el('span','name',C[i].name));f.appendChild(c);g.appendChild(f)});
    return g;
  }
  document.querySelectorAll('.items').forEach(function(box){
    box.dataset.ids.split(' ').forEach(function(id){
      var b=el('button');b.type='button';b.appendChild(ph(id));
      var s=el('span');s.appendChild(el('b',null,C[id].brand));s.appendChild(document.createTextNode(' '+C[id].name));b.appendChild(s);
      b.dataset.id=id;b.onclick=function(){open(id)};box.appendChild(b)});
  });
  var field=document.querySelector('.find input'),chip='',was=null,none=document.querySelector('.none'),rest=document.querySelector('.resting');
  function hit(it,words){return(!chip||it.chip===chip)&&words.every(function(w){return it.find.indexOf(w)>=0})}
  function filter(){
    var words=field.value.toLowerCase().split(/\\s+/).filter(Boolean),on=!!(words.length||chip),any=0;
    var all=[].slice.call(document.querySelectorAll('.pick details'));
    if(on&&!was)was=all.map(function(d){return d.open});
    all.forEach(function(d,k){
      var n=0;d.querySelectorAll('.items button').forEach(function(b){var ok=hit(C[b.dataset.id],words);b.hidden=!ok;if(ok)n++});
      d.hidden=!n;d.querySelector('summary i').textContent=n+'벌';any+=n;
      if(on)d.open=true;else if(was)d.open=was[k]});
    if(!on)was=null;
    var off=words.length?(D.resting||[]).filter(function(it){return hit(it,words)}):[],ul=rest.querySelector('ul');
    ul.textContent='';off.forEach(function(it){ul.appendChild(el('li',null,it.brand+' '+it.name))});
    rest.hidden=!off.length;none.hidden=!!(any||off.length);
  }
  field.addEventListener('input',filter);
  field.addEventListener('keydown',function(e){if(e.key==='Enter')field.blur()});
  document.querySelectorAll('.chips button').forEach(function(b){b.onclick=function(){
    chip=chip===b.dataset.chip?'':b.dataset.chip;
    document.querySelectorAll('.chips button').forEach(function(x){x.setAttribute('aria-pressed',String(x.dataset.chip===chip))});filter()}});
  // 조합에서 상의나 하의만 바꾸기: 페이지에 든(오늘 날씨에 맞춘) 조합 가운데 나머지 옷이 똑같은 것끼리 돌려 봅니다
  var looks=null,KEEP={top:['outer','mid','bottom'],bottom:['outer','mid','top','inner']},SWAP=[['top','상의 바꾸기'],['bottom','하의 바꾸기']];
  function key(items,slots){return slots.map(function(s){return items[s]||''}).join('|')}
  function ring(o,slot){
    if(!looks){looks=[];var seen={};Object.keys(B).forEach(function(i){B[i].forEach(function(x){var k=key(x.items,D.slots);if(!seen[k]){seen[k]=1;looks.push(x)}})})}
    var same=key(o.items,KEEP[slot]),mine=key(o.items,D.slots),by={};
    looks.forEach(function(x){if(key(x.items,KEEP[slot])!==same)return;var i=x.items[slot],b=by[i];
      if(key(x.items,D.slots)===mine)by[i]=x;
      else if(!b||(key(b.items,D.slots)!==mine&&x.score>b.score))by[i]=x});
    return Object.keys(by).sort().map(function(i){return by[i]});
  }
  var trail=[];
  document.querySelectorAll('[data-open]').forEach(function(b){b.onclick=function(){if(B[b.dataset.open])open(b.dataset.open)}});
  function open(id,push){
    if(push&&trail.length){if(trail[trail.length-1]!==id)trail.push(id)}else trail=[id];
    body.textContent='';
    if(trail.length>1){var back=el('button','back','‹ '+C[trail[trail.length-2]].name);back.type='button';
      back.onclick=function(){trail.pop();var prev=trail[trail.length-1];trail.pop();open(prev,trail.length>0)};body.appendChild(back)}
    body.appendChild(el('h3',null,C[id].brand+' '+C[id].name));
    B[id].forEach(function(first,n){var sec=el('div','combo');draw(sec,first,n);body.appendChild(sec)});
    function draw(sec,o,n,focus){
      sec.textContent='';var h=el('header');
      h.appendChild(el('h4',null,'조합 '+(n+1)));if(o.verdict)h.appendChild(el('span','verdict',o.verdict));h.appendChild(el('span','score',o.score+'점'));
      if(o.tuck_label)h.appendChild(el('span','badge',o.tuck_label));sec.appendChild(h);
      if(o.note)sec.appendChild(el('p','note',o.note));
      sec.appendChild(grid(o.items,id));
      var swap=el('div','swap');
      SWAP.forEach(function(s){if(o.items[s[0]]===id)return;var r=ring(o,s[0]);if(r.length<2)return;
        var at=r.map(function(x){return x.items[s[0]]}).indexOf(o.items[s[0]]),w=el('button',null,s[1]+' ('+(r.length-1)+'벌 더)');w.type='button';
        w.onclick=function(){draw(sec,r[(at+1)%r.length],n,s[0])};w.dataset.swap=s[0];swap.appendChild(w)});
      if(swap.firstChild)sec.appendChild(swap);
      var b=el('button','choose','이 조합으로 결정');b.type='button';
      b.onclick=function(){decide({items:o.items,tuck_label:o.tuck_label,score:o.score,verdict:o.verdict,note:o.note});close();mine.scrollIntoView({behavior:'smooth'})};
      sec.appendChild(b);
      if(focus){var f=sec.querySelector('[data-swap='+focus+']');if(f)f.focus({preventScroll:true})}
    }
    sheet.classList.add('on');sheet.querySelector('div').scrollTop=0;document.body.style.overflow='hidden';
  }
  function close(){sheet.classList.remove('on');document.body.style.overflow='';trail=[]}
  sheet.addEventListener('click',function(e){if(e.target===sheet||e.target.classList.contains('close'))close()});
  document.addEventListener('keydown',function(e){if(e.key==='Escape'&&sheet.classList.contains('on'))close()});
  function valid(p){return p&&p.items&&p.items.top&&p.items.bottom&&Object.keys(p.items).every(function(s){return C[p.items[s]]})}
  var spot=document.querySelector('.spot');
  function show(p){
    var box=mine.querySelector('.body');box.textContent='';
    if(spot)spot.classList.toggle('done',!!valid(p));
    if(!valid(p)){mine.classList.remove('on');return}
    var head=el('p','sub');if(p.verdict)head.appendChild(el('span','verdict',p.verdict));
    if(p.tuck_label)head.appendChild(document.createTextNode((p.verdict?' · ':'')+p.tuck_label));
    box.appendChild(head);if(p.note)box.appendChild(el('p','note',p.note));
    box.appendChild(grid(p.items));mine.classList.add('on');
  }
  // 고른 것은 바로 브라우저에 적고 페이지 db로 보냅니다. db가 늦게 열리거나 한 번 실패해도 want에 남겨 두었다가 다시 보냅니다
  var want=null,busy=false,late=null,lost=mine.querySelector('.unsaved');
  function local(p,sent){try{if(p)localStorage.setItem(LS,JSON.stringify({pick:p,sent:!!sent}));else localStorage.removeItem(LS)}catch(e){}}
  function read(){try{var v=JSON.parse(localStorage.getItem(LS));return v&&(v.pick?v:v.items?{pick:v,sent:false}:null)}catch(e){return null}}
  function keep(p){want={pick:p};lost.hidden=true;clearTimeout(late);late=setTimeout(function(){lost.hidden=!want},10000);send()}
  function send(){
    if(!store||!want||busy)return;
    var w=want,p=w.pick,doc=store.doc(DOC);busy=true;
    (p?doc.set({date:D.date,items:p.items,tuck_label:p.tuck_label||'',score:p.score||0,verdict:p.verdict||'',note:p.note||'',at:new Date().toISOString()}):doc.delete())
      .then(function(){busy=false;if(want!==w)return send();want=null;lost.hidden=true;clearTimeout(late);if(p)local(p,true)},
            function(){busy=false;if(want!==w)return send();lost.hidden=false});
  }
  lost.querySelector('button').onclick=function(){if(want)keep(want.pick)};
  function decide(p){show(p);local(p,false);keep(p)}
  mine.querySelector('.redo').onclick=function(){
    show(null);local(null);keep(null);
    document.querySelector('.pick').scrollIntoView({behavior:'smooth'});
  };
  var saved=read();if(saved)show(saved.pick);
  if(window.claude&&window.claude.use)window.claude.use('db').then(function(db){
    if(!db)return;store=db;
    if(want)return send();
    return db.doc(DOC).get().then(function(snap){
      if(want)return;
      if(snap.exists)show(snap.data());
      else if(saved&&!saved.sent&&valid(saved.pick))keep(saved.pick);
      else if(saved&&!(snap.metadata&&snap.metadata.fromCache)){local(null);show(null)}
    });
  }).catch(function(){});
})();
"""


def render_picker(payload, assets=ROOT / "web" / "assets"):
    """'이 옷으로 입기': 종류별로 접었다 펴는 옷 목록. 옷을 누르면 그 옷이 든 오늘 날씨의 코디(점수가 기준 이상인 것만)가 뜨고,
    마음에 드는 조합을 눌러 오늘 코디로 정합니다. 정한 코디는 페이지 맨 위에 보이고, 페이지의 db(picks/날짜)와 브라우저에 남습니다.
    사진은 축소본(web/assets/thumbs)을 안에 담습니다."""
    import base64
    by_item_rows = payload.get("by_item")
    if not by_item_rows:
        return "", ""
    catalog = {}
    for i, it in payload["catalog"].items():
        thumb = assets / "thumbs" / f"{i}.webp"
        src = thumb if thumb.is_file() else (assets / it["photo"] if it.get("photo") else None)
        img = ""
        if src and src.is_file():
            mime = "webp" if src.suffix == ".webp" else "jpeg" if src.suffix in (".jpg", ".jpeg") else "png"
            img = f"data:image/{mime};base64,{base64.b64encode(src.read_bytes()).decode()}"
        catalog[i] = {"brand": it["brand"], "name": it["name"], "kind": it["kind"], "slot": it["slot"], "img": img,
                      "find": it.get("find", ""), "chip": it.get("chip", "")}
    labels = {s: SLOT_LABELS[s] + (f" · {TUCK_ONLY}" if s == "inner" else "") for s in PAGE_SLOTS}
    blob = json.dumps({"date": payload["date"], "catalog": catalog, "by_item": by_item_rows, "labels": labels,
                       "slots": PAGE_SLOTS, "worn": payload.get("worn") or [], "resting": payload.get("resting") or []},
                      ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    groups = []
    for name in [g for g, _ in GROUPS] + [OTHER_GROUP]:
        ids = [i for i in by_item_rows if payload["catalog"][i]["group"] == name]
        if ids:
            groups.append(f'<details><summary>{html.escape(name)} <i>{len(ids)}벌</i></summary>'
                          f'<div class="items" data-ids="{html.escape(" ".join(ids))}"></div></details>')
    mine = ('<section class="mine"><header><h2>오늘 입을 코디</h2>'
            '<button type="button" class="redo">다시 고르기</button></header>'
            '<p class="unsaved" role="status" hidden>저장하지 못했어요 <button type="button">다시 저장</button></p>'
            '<div class="body"></div></section>')
    have = {catalog[i]["chip"] for i in by_item_rows}
    chips = "".join(f'<button type="button" data-chip="{name}" aria-label="{name}" aria-pressed="false">'
                    f'<i style="background:{CHIP_HEX[name]}"></i></button>' for name, _ in COLOR_CHIPS if name in have)
    find = ('<div class="find"><input type="search" placeholder="브랜드, 색, 이름으로 찾기" aria-label="옷 찾기" '
            f'autocomplete="off" enterkeyhint="search"><div class="chips">{chips}</div></div>')
    pick = (f'<section class="pick"><h2>이 옷으로 입기</h2>{find}{"".join(groups)}'
            f'<p class="none" role="status" hidden>찾는 옷이 없어요</p>'
            f'<div class="resting" hidden><b>오늘 날씨에 맞는 조합이 없는 옷</b><ul></ul></div></section>'
            f'<div class="sheet" role="dialog" aria-modal="true"><div><button type="button" class="close" aria-label="닫기">×</button>'
            f'<div class="body"></div></div></div>'
            f'<script type="application/json" id="picker-data">{blob}</script><script>{PICKER_JS}</script>')
    return mine, pick


def render_spotlight(payload, assets=ROOT / "web" / "assets"):
    """페이지 맨 위 '오늘의 한 벌': 오늘 날씨 한 줄 + 옷 하나 + 그 옷의 조합을 여는 단추."""
    import base64
    spot = payload.get("spotlight")
    it = (payload.get("catalog") or {}).get(spot["id"]) if spot else None
    if not it:
        return ""
    e = html.escape
    photo = assets / it["photo"] if it.get("photo") else None
    if photo and photo.is_file():
        mime = "webp" if photo.suffix == ".webp" else "jpeg" if photo.suffix in (".jpg", ".jpeg") else "png"
        img = f'<img alt="" src="data:image/{mime};base64,{base64.b64encode(photo.read_bytes()).decode()}">'
    else:
        img = '<div class="nophoto">사진 없음</div>'
    return (f'<section class="spot"><div class="ph">{img}</div><div>'
            f'<p class="eyebrow">오늘의 한 벌</p><p class="why">{e(spot["reason"])}.</p>'
            f'<p class="brand">{e(it["kind"])} · {e(it["brand"])}</p><h2>{e(it["name"])}</h2>'
            f'<p class="ask">이 옷은 어떠세요?</p>'
            f'<button type="button" data-open="{e(spot["id"])}">조합 {spot["combos"]}가지 보기</button>'
            f'</div></section>')


def render_page(payload, weather, rain_probability=50, assets=ROOT / "web" / "assets"):
    """휴대폰에서 보는 '오늘의 착장' 페이지. 사진을 안에 담은 HTML 한 장이라 그대로 게시합니다."""
    import base64
    e = html.escape
    mine, picker = render_picker(payload, assets)
    recommend = payload.get("recommend", True) or not picker     # 옷 고르기가 없으면(프리셋 없음) 추천은 늘 보여 줌
    rain, fall = wx.rain_chance(weather), wx.fall_word(weather, rain_probability)
    sections = []
    for i, o in enumerate(payload["outfits"], 1):
        cells = []
        for slot in PAGE_SLOTS:
            it = o["items"].get(slot)
            if not it or slot in o["loose"]:
                continue
            photo = assets / it["photo"] if it.get("photo") else None
            if photo and photo.is_file():
                kind = "webp" if photo.suffix == ".webp" else "jpeg" if photo.suffix in (".jpg", ".jpeg") else "png"
                img = f'<img alt="" src="data:image/{kind};base64,{base64.b64encode(photo.read_bytes()).decode()}">'
            else:
                img = '<div class="nophoto">사진 없음</div>'
            cells.append(f'<figure><div class="ph">{img}</div><figcaption><span class="slot">{slot_label(slot, it)}</span>'
                         f'<span class="brand">{e(it["brand"])}</span><span class="name">{e(it["name"])}</span>'
                         f'</figcaption></figure>')
        sub = f'체감 {deg(o["temp"])}{DEGREE}' + (f" · {fall}" if o["rain"] else "") + (f' · {o["verdict"]}' if o["verdict"] else "")
        badge = f'<span class="badge">{TUCK_LABELS.get(o["tuck"], "")}</span>' if o["tuck"] else ""
        warn = f'<p class="warn">{e(o["weather_note"])}</p>' if o["weather_gap"] else ""
        warn += f'<p class="note">{e(o["note"])}</p>' if o["note"] else ""
        sections.append(f'<section><header><span class="n">{i}</span><div><h2>{e(o["tpo_label"])}</h2>'
                        f'<p class="sub">{e(sub)}</p></div>{badge}</header>{warn}<div class="grid">{"".join(cells)}</div></section>')
    hi = weather.get("high", weather["day_feel"])
    lo = weather.get("low", weather["night_feel"])
    umbrella = '<p class="umbrella">우산 챙기세요</p>' if rain >= rain_probability else ""
    title = f'오늘의 착장 · {payload["title"]}'
    return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="claude:search" content="오늘 날씨와 그 날씨에 맞춘 코디를 보여 주는 페이지. 최고·최저 기온과 비 확률을 보고, 종류별로 묶인 옷 가운데 하나를 누르면 그 옷으로 짠 조합이 옷 사진과 함께 나와 오늘 입을 것을 정한다. 베이지 바탕의 세로 카드 모양. 오늘의 아웃핏, 데일리 룩.">
<link href="https://fonts.googleapis.com/css2?family=Noto+Serif+KR:wght@500&family=Noto+Sans+KR:wght@400;500;700&display=swap" rel="stylesheet">
<style>
*{{box-sizing:border-box}}
body{{margin:0;background:#efe5d6;font-family:'Noto Sans KR',system-ui,sans-serif;color:#2b2420;-webkit-text-size-adjust:100%}}
main{{max-width:720px;margin:0 auto;padding:28px 18px 40px}}
.date{{font-family:'Noto Serif KR',serif;font-weight:500;font-size:30px;margin:0 0 14px}}
.wx{{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;border-top:2px solid #2b2420;border-bottom:1px solid #d8cbb8;padding:14px 0}}
.wx div{{text-align:center}}
.wx b{{display:block;font-family:'Noto Serif KR',serif;font-weight:500;font-size:34px;color:#8a4a22;line-height:1.1}}
.wx span{{font-size:13px;color:#6b5d52}}
.feel{{font-size:13px;color:#6b5d52;margin:10px 0 0;text-align:center}}
.umbrella{{margin:12px 0 0;text-align:center;font-weight:700;color:#8a4a22}}
section{{padding:22px 0 6px;border-bottom:1px solid #d8cbb8}}
section header{{display:flex;align-items:center;gap:12px;margin-bottom:14px}}
.n{{font-family:'Noto Serif KR',serif;font-size:40px;color:#8a4a22;line-height:1}}
h2{{font-size:18px;margin:0;font-weight:700}}
.sub{{margin:2px 0 0;font-size:13px;color:#6b5d52}}
.badge{{margin-left:auto;border:1.5px solid #8a4a22;color:#8a4a22;border-radius:20px;padding:4px 12px;font-size:13px;white-space:nowrap}}
.warn{{font-size:13px;color:#a0522d;margin:0 0 10px}}
.grid{{display:grid;grid-template-columns:repeat(2,1fr);gap:14px}}
@media(min-width:560px){{.grid{{grid-template-columns:repeat(3,1fr)}}}}
figure{{margin:0 0 14px;min-width:0}}
.ph{{aspect-ratio:1/1;background:#f7f1e8;border-radius:8px;display:flex;align-items:center;justify-content:center;overflow:hidden}}
.ph img{{max-width:92%;max-height:92%;object-fit:contain}}
.nophoto{{color:#a99;font-size:13px}}
figcaption span{{display:block}}
.slot{{font-size:12px;color:#8b7d70;margin-top:8px;word-break:keep-all}}
.brand{{font-size:12px;font-weight:700;color:#8a4a22;margin-top:2px}}
.name{{font-size:14px;margin-top:2px;line-height:1.35;word-break:keep-all}}
{SPOT_CSS}{PICKER_CSS}</style></head><body><main data-date="{payload["date"]}">
<h1 class="date">{e(payload["title"])}</h1>
<div class="wx"><div><b>{deg(hi)}{DEGREE}</b><span>최고</span></div><div><b>{deg(lo)}{DEGREE}</b><span>최저</span></div><div><b>{rain:.0f}%</b><span>{fall}</span></div></div>
<p class="feel">체감 낮 {deg(weather["day_feel"])}{DEGREE} · 밤 {deg(weather["night_feel"])}{DEGREE}</p>{umbrella}
{render_spotlight(payload, assets) if picker else ""}{mine}{"".join(sections) if recommend else ""}
{picker}
</main></body></html>"""


def render_failure_page(date, reason):
    """코디를 못 만든 날의 '오늘의 착장' 페이지. 어제 코디가 오늘 것처럼 남지 않게 같은 자리에 덮어씁니다."""
    e = html.escape
    title = date_title(date)
    return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e("오늘의 착장 · " + title)}</title>
<style>
*{{box-sizing:border-box}}
body{{margin:0;background:#efe5d6;font-family:'Noto Sans KR',system-ui,sans-serif;color:#2b2420;-webkit-text-size-adjust:100%}}
main{{max-width:720px;margin:0 auto;padding:28px 18px 40px;word-break:keep-all}}
.date{{font-family:'Noto Serif KR',serif;font-weight:500;font-size:30px;margin:0 0 14px;border-bottom:2px solid #2b2420;padding-bottom:14px}}
.failed{{font-size:20px;font-weight:700;color:#a0522d;margin:22px 0 8px}}
.reason{{font-size:15px;color:#4a3f38;margin:0;line-height:1.6}}
</style></head><body><main data-date="{date.isoformat()}" data-failed="1">
<h1 class="date">{e(title)}</h1>
<p class="failed">오늘 코디를 만들지 못했습니다</p>
<p class="reason">{e(reason)}</p>
</main></body></html>"""


def failure_notice(date, reason):
    return f"{date_title(date)} · 코디를 만들지 못했습니다 · {reason}"


def render_html(payload, assets=ROOT / "web" / "assets"):
    e = html.escape
    rows_html = []
    no_shoes = False
    k = max([4] + [sum(1 for s in CARD_SLOTS if s in o["items"] and s not in o["loose"])
                   for o in payload["outfits"]])
    for i, o in enumerate(payload["outfits"], 1):
        cells = []
        for slot in CARD_SLOTS:
            it = o["items"].get(slot)
            if not it or slot in o["loose"]:
                continue
            photo = assets / it["photo"] if it.get("photo") else None
            img = (f'<img src="{photo.as_uri()}">' if photo and photo.is_file()
                   else '<div class="nophoto">사진 없음</div>')
            note = f'<div class="note">{e(slot_label(slot, it))}</div>'
            cells.append(f'<div class="cell"><div class="ph">{img}</div>{note}'
                         f'<div class="brand">{e(it["brand"])}</div><div class="name">{e(it["name"])}</div></div>')
        if "shoes" in o["loose"] or "shoes" not in o["items"]:
            no_shoes = True
        sub = f'{o["tpo_label"]} · 체감 {deg(o["temp"])}{DEGREE}' + (f' · {payload["fall"]}' if o["rain"] else "")
        warn = f'<div class="warn">{e(o["weather_note"])}</div>' if o["weather_gap"] else ""
        badge = f'<div class="badge">{TUCK_LABELS.get(o["tuck"], "")}</div>' if o["tuck"] else ""
        rows_html.append(
            f'<section class="row"><div class="num"><div class="n">{i}</div><div class="tpo">{e(sub)}</div>'
            f'{badge}{warn}</div><div class="cells" style="--k:{k}">{"".join(cells)}</div></section>')
    foot_left = "실제 옷만 · 지금 맞는 옷만 · 어제 카드에 나온 옷은 빼고 · 최근 7일 옷은 뒤로"
    if payload.get("reused"):
        foot_left += f' (맞는 옷이 모자라 {payload["reused"]}벌은 다시 나옴)'
    if payload.get("repeated"):
        foot_left += f' · 이 기온에 맞는 옷이 적어 {payload["repeated"]}안은 최근과 같음'
    if payload.get("cold"):
        foot_left += " · 한파: 머플러·장갑 챙기기"
    foot_right = "신발은 아직 옷장에 없음" if no_shoes else ""
    if len(payload["outfits"]) < payload.get("planned", 0):
        foot_right = f'오늘 조건에서는 {len(payload["outfits"])}안만 가능 · ' + foot_right
    return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Noto+Serif+KR:wght@500&family=Noto+Sans+KR:wght@400;500;700&display=swap" rel="stylesheet">
<style>
body{{margin:0;background:#efe5d6;font-family:'Noto Sans KR',sans-serif;color:#2b2420}}
.card{{width:1200px;padding:48px 52px 40px;box-sizing:border-box}}
header{{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:2px solid #2b2420;padding-bottom:22px}}
h1{{font-family:'Noto Serif KR',serif;font-weight:500;font-size:44px;margin:0}}
.wx{{font-size:18px;color:#4a3f38}}
.row{{display:flex;gap:24px;padding:24px 0;border-bottom:1px solid #d8cbb8}}
.num{{width:150px;flex:none;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px}}
.n{{font-family:'Noto Serif KR',serif;font-size:64px;color:#8a4a22;line-height:1}}
.tpo{{font-size:15px;color:#4a3f38;text-align:center}}
.badge{{border:1.5px solid #8a4a22;color:#8a4a22;border-radius:20px;padding:4px 14px;font-size:14px}}
.warn{{font-size:12px;color:#a0522d;text-align:center}}
.cells{{flex:1;display:grid;grid-template-columns:repeat(var(--k),1fr);gap:18px}}
.ph{{aspect-ratio:1/1;background:#f7f1e8;border-radius:6px;display:flex;align-items:center;justify-content:center;overflow:hidden}}
.ph img{{max-width:92%;max-height:92%;object-fit:contain}}
.nophoto{{color:#a99;font-size:14px}}
.note{{font-size:13px;color:#8b7d70;margin-top:10px}}
.brand{{font-size:13px;font-weight:700;color:#8a4a22;margin-top:10px}}
.note+.brand{{margin-top:2px}}
.name{{font-size:15px;margin-top:4px;word-break:keep-all}}
footer{{display:flex;justify-content:space-between;font-size:14px;color:#6b5d52;padding-top:18px}}
</style></head><body><div class="card">
<header><h1>{e(payload["title"])} · 오늘의 {len(payload["outfits"])}안</h1><div class="wx">{e(payload["weather"])}</div></header>
{"".join(rows_html)}
<footer><div>{e(foot_left)}</div><div>{e(foot_right)}</div></footer>
</div></body></html>"""


SHOT_JS = """
const {chromium} = require('playwright');
(async () => {
  const [src, out] = process.argv.slice(1);
  const browser = await chromium.launch();
  const page = await browser.newPage({viewport: {width: 1200, height: 800}, deviceScaleFactor: 2});
  await page.goto('file://' + src, {waitUntil: 'networkidle', timeout: 30000}).catch(() => {});
  await page.evaluate(() => document.fonts.ready);
  await page.locator('.card').screenshot({path: out});
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
"""


def to_png(html_text, path):
    """Playwright(Node, 미리 설치됨)로 카드만 찍습니다. 사진은 file:// 로 읽으므로 HTML도 파일로 씁니다."""
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "card.html"
        src.write_text(html_text, encoding="utf-8")
        subprocess.run(["node", "-e", SHOT_JS, str(src), str(Path(path).resolve())], check=True, timeout=120)


def main(argv=None):
    p = argparse.ArgumentParser(description="오늘의 코디 카드")
    p.add_argument("--date", type=dt.date.fromisoformat, required=True,
                   help="카드의 날짜(YYYY-MM-DD). 전날 밤에 만들 때는 내일 날짜를 넣습니다")
    p.add_argument("--failed", metavar="사유", default=None,
                   help="코디를 만들지 못한 날: 날씨 인자 없이 실패 페이지와 알림만 씁니다(기록·JSON은 그대로)")
    p.add_argument("--day-feel", type=float, help="낮 체감기온(AccuWeather RealFeel)")
    p.add_argument("--night-feel", type=float, help="밤 체감기온")
    p.add_argument("--day-rain", type=float, help="낮 강수확률(%%)")
    p.add_argument("--night-rain", type=float, help="밤 강수확률(%%)")
    p.add_argument("--day-snow", type=float, default=0, help="낮 눈 확률(%%). AccuWeather의 비 확률에는 눈이 들어 있지 않습니다")
    p.add_argument("--night-snow", type=float, default=0, help="밤 눈 확률(%%)")
    p.add_argument("--high", type=float, default=None, help="최고 기온(알림·페이지 표시, 저녁 기온 어림)")
    p.add_argument("--low", type=float, default=None, help="최저 기온(알림·페이지 표시, 저녁과 다음 날 아침 기온 어림)")
    p.add_argument("--morning", type=float, default=None,
                   help="나설 때(아침) 기온. 생략하면 OUT에 있는 전날 파일의 최저를 씁니다. 조합을 이 기온과 저녁 기온에 맞춥니다")
    p.add_argument("--split", type=parse_split, default=None, help="예: commute=3,social=1,date=1")
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    p.add_argument("--history", type=Path, default=None, help="기본: OUT/history.json")
    p.add_argument("--no-png", action="store_true")
    p.add_argument("--worn", default=None, metavar="ID,ID,...",
                   help="--date 전날에 실제로 입은 옷('이 조합으로 결정'한 코디의 옷 id들). 기록해 두고 오늘 제안에서 미룹니다")
    p.add_argument("--if-changed", action="store_true",
                   help="이미 만든 착장이 있으면 새 예보로 알림만 고쳐 쓰고, 예보가 크게 바뀌었을 때만 착장도 다시 만듭니다(아침용)")
    p.add_argument("--live", action="store_true", help="프리셋을 쓰지 않고 그 자리에서 조합합니다")
    p.add_argument("--presets", type=Path, default=ps.PATH, help="프리셋 파일(기본 data/presets.json)")
    args = p.parse_args(argv)

    date = args.date
    stem = file_stem(date)
    page = args.out / "page" / "index.html"          # 매일 같은 자리에 덮어씀: '오늘의 착장' 페이지로 게시

    if args.failed is not None:
        page.parent.mkdir(parents=True, exist_ok=True)
        reason = args.failed.strip() or "이유를 알 수 없습니다"
        page.write_text(render_failure_page(date, reason), encoding="utf-8")
        print(page)
        notice = failure_notice(date, reason)
        (args.out / f"{stem}_알림.txt").write_text(notice + "\n", encoding="utf-8")
        print("알림:", notice)
        return 0

    names = ("day_feel", "night_feel", "day_rain", "night_rain")
    missing = [f"--{n.replace('_', '-')}" for n in names if getattr(args, n) is None]
    if missing:
        p.error(f"날씨 인자가 필요합니다(또는 --failed): {', '.join(missing)}")
    weather = {n: getattr(args, n) for n in (*names, "day_snow", "night_snow")}
    if args.high is not None:
        weather["high"] = args.high
    if args.low is not None:
        weather["low"] = args.low
    history_path = args.history or args.out / "history.json"

    closet = data.real_only(data.load())
    for tpo, _ in args.split or ():
        if tpo not in closet.tpo:
            p.error(f"--split: 모르는 상황 {tpo} (가능: {', '.join(closet.tpo)})")
    rain_p = closet.scoring.get("rain_probability", 50)
    if args.if_changed:
        before = saved_forecast(args.out, date)
        why = big_change(before, weather, rain_p) if before else "전날 밤에 만든 착장이나 그 예보가 없음"
        if not why:
            print("착장: 그대로")
            notice = notify_text(date, weather, rain_p)
            (args.out / f"{stem}_알림.txt").write_text(notice + "\n", encoding="utf-8")
            print("알림:", notice)
            return 0
        print(f"착장: 다시 만듦 ({why})")
    history = load_history(history_path)
    todo = plan(date, weather, rain_p, args.split)
    presets = None if args.live else ps.load(args.presets)
    if presets is not None and not ps.is_fresh(presets, closet):
        print("경고: 프리셋이 낡았습니다(옷장·규칙이 바뀜). 이번에는 그 자리에서 조합합니다. "
              "python3 scripts/build_presets.py 로 다시 만들어 주십시오.", file=sys.stderr)
        presets = None
    elif presets is None and not args.live:
        print("경고: 프리셋이 없습니다. 이번에는 그 자리에서 조합합니다.", file=sys.stderr)
    recent = (recent_avoid(history, date), recent_keys(history, date), recent_items(history, date))
    known = {it["id"] for it in closet.items}
    worn_path = args.out / WORN_FILE
    worn_log = load_worn(worn_path)
    if args.worn:
        ids = [i.strip() for i in args.worn.split(",") if i.strip()]
        unknown = [i for i in ids if i not in known]
        if unknown:
            print(f"경고: --worn에 옷장에 없는 id는 건너뜁니다: {', '.join(unknown)}", file=sys.stderr)
        ids = [i for i in ids if i in known]
        if ids:
            worn_log = save_worn(worn_path, worn_log, date - dt.timedelta(days=1), ids)
    worn = worn_ago(worn_log, date)
    morning = args.morning if args.morning is not None else previous_low(args.out, date)
    out_there = outside(weather, morning)
    picker = by_item(closet, presets, date, weather, rain_p, worn=worn, outside=out_there,
                     shown=shown_before(args.out, date)) if presets else {}
    show_rows = daily_settings(closet.scoring)["recommend_on_page"] or not picker
    pick.repeated = pick.reused = 0
    if not show_rows:                                # 페이지에 안 보이는 상황별 2안은 만들지 않음
        rows = []
    else:
        rows = pick_presets(closet, presets, todo, *recent) if presets else pick(closet, todo, *recent)
    spot_path = args.out / SPOTLIGHT_FILE
    spot_log = load_spotlight(spot_path)
    spot = spotlight(closet, picker, *wx.conditions(wx.load_rules(), "commute", date, weather, rain_p), spot_log, date, worn,
                     wx.fall_word(weather, rain_p))
    payload = to_json(closet, date, weather, rows, rain_p, pick.repeated, pick.reused, sum(r[1] for r in todo),
                      picker, "preset" if presets else "live", spot, worn, out_there)

    # 쓰는 순서: json → history → page → 알림 → png. png만 실패해도 앞의 넷은 남습니다.
    page.parent.mkdir(parents=True, exist_ok=True)
    (args.out / f"{stem}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    if payload["recommend"] or not picker:           # 추천을 페이지에 안 보여 주는 날은 '추천한 옷' 기록도 남기지 않음
        save_history(history_path, history, date, rows)
    if spot:
        save_spotlight(spot_path, spot_log, date, spot["id"])
        print("오늘의 한 벌:", spot["id"], spot["reason"])
    page.write_text(render_page(payload, weather, rain_p), encoding="utf-8")
    print(page)
    notice = notify_text(date, weather, rain_p)
    (args.out / f"{stem}_알림.txt").write_text(notice + "\n", encoding="utf-8")
    print("알림:", notice)
    for i, o in enumerate(payload["outfits"], 1):
        names_text = " / ".join(f'{it["brand"]} {it["name"]}' for s, it in o["items"].items() if s not in o["loose"])
        print(f'{i}. [{o["tpo_label"]} {o["temp"]}{DEGREE}{" 비" if o["rain"] else ""}] {o["tuck_label"]} | {names_text}')
    removed = prune(args.out, date)
    if removed:
        print(f"오래된 날짜별 파일 {removed}개를 지웠습니다({PRUNE_DAYS}일 지난 것).")
    code = 0
    if not args.no_png and rows:
        try:
            to_png(render_html(payload), args.out / f"{stem}.png")
            print(args.out / f"{stem}.png")
        except Exception as exc:                     # 브라우저가 없거나 시간 초과 등
            print(f"경고: 카드 PNG를 만들지 못했습니다({exc}). JSON·기록·페이지·알림은 저장했습니다.", file=sys.stderr)
            code = 3
    return code


if __name__ == "__main__":
    sys.exit(main())
