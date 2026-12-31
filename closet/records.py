"""오늘의 착장이 남기는 기록: 보여 준 코디(history.json), 입은 옷(worn.json), 오늘의 한 벌(spotlight.json), 날짜별 파일(MMDD_요일_코디.json).

기록은 [{"date": "YYYY-MM-DD", ...}] 모양의 JSON 목록입니다. 파일이 없거나 깨져 있어도 멈추지 않고 빈 기록으로 봅니다.
"""
import datetime as dt
import json
import os
import re
from collections import Counter
from pathlib import Path

from . import presets as ps
from .data import DATA_DIR, _read
from .labels import WEEKDAYS

_DAILY = _read(DATA_DIR, "scoring.yaml")["daily"]
HISTORY_DAYS = _DAILY["history_days"]        # 최근 며칠 추천한 옷을 미룰지 (가까운 날일수록 더 미룸)
SKIP_DAYS = _DAILY["skip_days"]              # 어제 카드에 나온 옷은 아예 빼고 고름 (옷이 모자랄 때만 풂)
KEEP_DAYS = _DAILY["keep_days"]
PRUNE_DAYS = _DAILY["prune_days"]          # 이보다 오래된 날짜별 파일(코디 JSON·알림·카드)은 지움. 0이면 안 지움
WORN_FILE = "worn.json"
SPOTLIGHT_FILE = "spotlight.json"


# ---------- 읽고 쓰기 ----------

def _load(path):
    """JSON 파일의 내용. 없거나 깨져 있으면 None."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _load_log(path):
    """날짜가 적힌 기록만."""
    raw = _load(path)
    return [d for d in raw if isinstance(d, dict) and isinstance(d.get("date"), str)] if isinstance(raw, list) else []


def _save_log(path, log, date, **entry):
    """date의 기록을 넣고(같은 날은 덮어씀) KEEP_DAYS보다 오래된 것은 버립니다. 돌려주는 값: 새 기록."""
    today, cutoff = date.isoformat(), (date - dt.timedelta(days=KEEP_DAYS)).isoformat()
    kept = [d for d in log if d["date"] != today and d["date"] >= cutoff] + [{"date": today, **entry}]
    kept.sort(key=lambda d: d["date"])
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(path).with_suffix(".tmp")
    tmp.write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)
    return kept


def _recent(log, date, days):
    """최근 days일의 기록 (며칠 전(1=어제), 기록). 날짜를 못 읽는 것은 건너뜁니다."""
    for d in log:
        try:
            ago = (date - dt.date.fromisoformat(d["date"])).days
        except ValueError:
            continue
        if 1 <= ago <= days:
            yield ago, d


# ---------- 보여 준 코디 ----------

def load_history(path):
    out = []
    for day in _load_log(path):
        outfits = day.get("outfits") if isinstance(day.get("outfits"), list) else []
        out.append({"date": day["date"], "outfits": [
            o for o in outfits if isinstance(o, dict) and isinstance(o.get("items"), dict)]})
    return out


def save_history(path, history, date, rows):
    return _save_log(path, history, date, outfits=[
        {"tpo": r["tpo"], "items": {s: it["id"] for s, it in r["outfit"].items.items()}} for r in rows])


def _recent_clothes(history, date, days):
    """최근 days일 카드의 코디마다 (며칠 전, 그 옷 id들)."""
    for ago, day in _recent(history, date, days):
        for o in day["outfits"]:
            yield ago, frozenset(i for s, i in o["items"].items() if s in ps.CLOTHES and isinstance(i, str))


def recent_avoid(history, date, days=HISTORY_DAYS):
    """최근 며칠 추천한 옷 id와 미루는 세기. 어제 7, 그제 6, … 이레 전 1: 가장 오래 안 나온 옷부터 돌아옵니다."""
    avoid = Counter()
    for ago, clothes in _recent_clothes(history, date, days):
        for i in clothes:
            avoid[i] += days + 1 - ago
    return avoid


def recent_items(history, date, days=SKIP_DAYS):
    """며칠 전까지의 카드에 나온 옷 id를 날짜별로. {1: {어제 옷}, 2: {그제 옷}}"""
    out = {}
    for ago, clothes in _recent_clothes(history, date, days):
        out.setdefault(ago, set()).update(clothes)
    return out


def recent_keys(history, date, days=HISTORY_DAYS):
    """최근 며칠 카드에 나온 코디(아우터·상의·하의 등 묶음)."""
    return {clothes for _, clothes in _recent_clothes(history, date, days)}


# ---------- 입은 옷, 오늘의 한 벌 ----------

def load_worn(path):
    """입은 옷 기록 [{date, items: [옷 id]}]. '이 조합으로 결정'한 코디를 밤 작업이 --worn으로 넘겨 쌓습니다."""
    return [{"date": d["date"], "items": [i for i in d["items"] if isinstance(i, str)]}
            for d in _load_log(path) if isinstance(d.get("items"), list)]


def save_worn(path, log, day, item_ids):
    """day에 입은 옷을 기록합니다. 돌려주는 값: 새 기록."""
    return _save_log(path, log, day, items=sorted(set(item_ids)))


def load_spotlight(path):
    """'오늘의 한 벌' 기록 [{date, id}]."""
    return [d for d in _load_log(path) if isinstance(d.get("id"), str)]


def save_spotlight(path, log, date, item_id):
    return _save_log(path, log, date, id=item_id)


def days_since(log, date, days=HISTORY_DAYS):
    """{옷 id: 며칠 전 기록에 있는지(1=어제)}. 입은 옷이나 오늘의 한 벌 기록에서 최근 days일 안의 것만, 가장 가까운 날로."""
    out = {}
    for ago, d in _recent(log, date, days):
        for i in d["items"] if "items" in d else [d["id"]]:
            out[i] = min(out.get(i, ago), ago)
    return out


# ---------- 날짜별 파일 ----------

def file_stem(date):
    return f"{date:%m%d}_{WEEKDAYS[date.weekday()]}_코디"


def load_day(out_dir, date):
    """그날 만든 코디 파일의 내용. 없거나 깨졌거나 다른 해의 같은 날짜 것이면 빈 사전."""
    saved = _load(Path(out_dir) / f"{file_stem(date)}.json")
    return saved if isinstance(saved, dict) and saved.get("date") == date.isoformat() else {}


def previous_low(out_dir, date):
    """전날 파일에 저장된 최저 기온(이날 새벽에 떨어지는 기온). 없으면 None."""
    low = load_day(out_dir, date - dt.timedelta(days=1)).get("low")
    return low if isinstance(low, (int, float)) else None


def saved_forecast(out_dir, date):
    """그날 착장을 만들 때 쓴 예보. 파일이 없거나(밤에 실패한 날 포함) 예보가 적혀 있지 않으면 None."""
    forecast = load_day(out_dir, date).get("forecast")
    return forecast if isinstance(forecast, dict) else None


def shown_before(out_dir, date, days=HISTORY_DAYS):
    """요 며칠 페이지의 '이 옷으로 입기'에서 보여 준 조합 {옷 id: {ps.look: 며칠 전}}. 날짜별 파일에서 읽으므로 같은 날을 다시 만들어도 됩니다."""
    out = {}
    for ago in range(1, days + 1):
        try:
            looks = {i: [ps.look(r["items"]) for r in rows]
                     for i, rows in load_day(out_dir, date - dt.timedelta(days=ago)).get("by_item", {}).items()}
        except (KeyError, TypeError, AttributeError):
            continue
        for item_id, seen in looks.items():
            for clothes in seen:
                out.setdefault(item_id, {}).setdefault(clothes, ago)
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
