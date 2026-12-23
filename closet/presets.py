"""날씨·기온 구간별로 미리 만들어 둔 코디(프리셋).

추천은 기온을 구간(scoring.yaml의 warmth_by_temp 줄)으로만 쓰므로, 구간 × 상황(TPO)마다 코디를 미리 만들어
data/presets.json에 저장해 두고 매일은 그중 하나를 꺼내기만 합니다. 옷 한 벌을 지정했을 때의 코디도 같은 방식으로 저장합니다.

    daily[상황][구간]        그 구간의 코디 목록(좋은 순). 매일 카드가 여기서 꺼냅니다.
    items[옷 id][구간]       그 옷이 든 코디 목록(상황 구분 없음, 점수가 item_min_score 이상인 것만). '이 옷으로 입기'가 여기서 꺼냅니다.

비 오는 날은 따로 만들지 않고, 비에 약한 소재가 든 코디(wet)만 꺼낼 때 건너뜁니다.
옷장이나 규칙을 바꾸면 `python3 scripts/build_presets.py`로 다시 만듭니다(scripts/sync.py가 함께 실행).
"""
import copy
import hashlib
import json
from pathlib import Path

from .data import DATA_DIR
from .recommend import Context, Outfit, bands, band_of, recommend

PATH = DATA_DIR / "presets.json"
VERSION = 2
SOURCES = ("wardrobe.yaml", "scoring.yaml", "tpo.yaml", "brands.yaml", "colors.yaml", "fabrics.yaml", "moods.yaml")
CODE = ("recommend.py", "data.py")
DAILY_EACH = 12      # 구간마다: 겹쳐 입기를 켠 것 12개 + 한 벌씩 입는 것 12개(겹치는 것은 한 번만)
ITEM_EACH = 8        # 옷 한 벌마다 구간별로 저장하는 코디 수(점수가 모자라면 그보다 적음)
ANY = "any"          # 옷을 지정했을 때는 상황을 나누지 않음: 모든 상황의 격식 범위를 합친 가상의 상황
ITEM_SLOTS = ("outer", "top", "bottom")
CLOTHES = ("outer", "mid", "top", "inner", "bottom")
ORDER = ("top", "bottom", "shoes", "outer", "mid", "inner", "accessory")   # 그 자리에서 조합할 때와 같은 순서


def source_hash(data_dir=DATA_DIR):
    """프리셋을 만든 재료(옷장·규칙 파일과 추천 코드)의 지문. 다르면 프리셋이 낡은 것입니다."""
    h = hashlib.sha256()
    for path in [Path(data_dir) / n for n in SOURCES] + [Path(__file__).parent / n for n in CODE]:
        h.update(path.name.encode())
        h.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]


def _record(closet, outfit):
    wet = set(closet.scoring.get("rain_avoid_materials") or ())
    rec = {"items": {s: it["id"] for s, it in outfit.items.items()}, "tuck": outfit.tuck,
           "gap": outfit.weather_gap, "weather": outfit.reasons.get("weather", ""), "score": round(outfit.total, 3)}
    if outfit.loose:
        rec["loose"] = list(outfit.loose)
    if any(it.get("material") in wet for it in outfit.items.values()):
        rec["wet"] = True
    return rec


def key(rec):
    return frozenset(i for s, i in rec["items"].items() if s in CLOTHES)


def _single_layer(closet):
    view = copy.copy(closet)
    view.scoring = dict(closet.scoring, layering=dict(closet.scoring.get("layering") or {},
                                                      mid=False, inner_shirt=False))
    return view


def _daily_bucket(args):
    closet, tpo, temp, each = args
    ctx = Context(tpo, temp, False)
    out, seen = [], set()
    for view in (closet, _single_layer(closet)):
        for o in recommend(view, ctx, each):
            rec = _record(closet, o)
            if key(rec) not in seen:
                seen.add(key(rec))
                out.append(rec)
    return out


def any_tpo(closet):
    """상황을 나누지 않는 옷장 사본: 모든 상황의 격식 범위를 합치고 목표는 그 가운데."""
    lo = min(t["formality"][0] for t in closet.tpo.values())
    hi = max(t["formality"][1] for t in closet.tpo.values())
    view = copy.copy(closet)
    view.tpo = dict(closet.tpo, **{ANY: {"label": "", "formality": [lo, hi], "target": (lo + hi) / 2}})
    return view


def item_min_score(closet):
    return ((closet.scoring.get("daily") or {}).get("item_min_score", 0.9))


def _item_bucket(args):
    closet, item_id, each = args
    view, least, out = any_tpo(closet), item_min_score(closet), {}
    for band, temp in enumerate(bands(closet)):
        got = [o for o in recommend(view, Context(ANY, temp, False), each, must=item_id)
               if o.weather_gap == 0 and o.total >= least]
        if got:
            out[str(band)] = [_record(closet, o) for o in got]
    return item_id, out


def build(closet, daily_each=DAILY_EACH, item_each=ITEM_EACH, jobs=None, data_dir=DATA_DIR):
    """프리셋 전체를 만듭니다(실제 옷 120벌 기준 1~2분). jobs: 함께 돌릴 프로세스 수."""
    from multiprocessing import Pool
    lows = bands(closet)
    daily_jobs = [(closet, tpo, temp, daily_each) for tpo in closet.tpo for temp in lows]
    item_jobs = [(closet, it["id"], item_each) for it in closet.items if it["slot"] in ITEM_SLOTS]
    with Pool(jobs) as pool:
        daily_out = pool.map(_daily_bucket, daily_jobs)
        item_out = pool.map(_item_bucket, item_jobs, chunksize=4)
    daily = {tpo: [] for tpo in closet.tpo}
    for (_, tpo, _, _), recs in zip(daily_jobs, daily_out):
        daily[tpo].append(recs)
    return {"version": VERSION, "source": source_hash(data_dir), "bands": lows, "daily": daily,
            "items": {item_id: by_tpo for item_id, by_tpo in item_out if by_tpo}}


def save(presets, path=PATH):
    Path(path).write_text(json.dumps(presets, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n",
                          encoding="utf-8")


def load(path=PATH):
    """저장된 프리셋. 파일이 없거나 깨졌으면 None."""
    try:
        presets = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return presets if isinstance(presets, dict) and presets.get("version") == VERSION else None


def is_fresh(presets, closet=None, data_dir=DATA_DIR):
    """지금 옷장·규칙으로 만든 프리셋인지."""
    return bool(presets) and presets.get("source") == source_hash(data_dir) and \
        (closet is None or presets.get("bands") == bands(closet))


def _dry(recs, rain):
    return [r for r in recs if not (rain and r.get("wet"))]


def daily(presets, closet, tpo, temp, rain=False):
    """이 상황·기온(·비)에 꺼낼 수 있는 코디 기록 목록(좋은 순)."""
    by_band = presets["daily"].get(tpo) or []
    band = band_of(closet, temp)
    return _dry(by_band[band], rain) if band < len(by_band) else []


def for_item(presets, closet, item_id, temp, rain=False, colder=0):
    """이 옷이 든 코디 기록 목록(좋은 순). 이 날씨에 못 입는 옷이면 빈 목록.
    colder: 그 뒤에 이만큼 더 추운 구간의 것까지 붙입니다(closet/dress.py가 오늘 기온에 맞는 것만 남김)."""
    by_band, band = presets["items"].get(item_id, {}), band_of(closet, temp)
    if str(band) not in by_band:
        return []
    return _dry([rec for b in range(band, band + colder + 1) for rec in by_band.get(str(b), [])], rain)


def to_outfit(closet, rec, by_id=None):
    """저장된 기록 → Outfit. 옷장에 없는 옷이 들어 있으면 None(낡은 프리셋)."""
    by_id = by_id or {it["id"]: it for it in closet.items}
    try:
        items = {s: by_id[rec["items"][s]] for s in sorted(rec["items"], key=ORDER.index)}
    except KeyError:
        return None
    return Outfit(items=items, reasons={"weather": rec.get("weather", "")}, weather_gap=rec.get("gap", 0),
                  total=rec.get("score", 0.0), needs_inner="inner" in items,
                  tuck=rec.get("tuck", ""), loose=tuple(rec.get("loose", ())))
