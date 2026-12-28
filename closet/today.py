"""'오늘의 착장' 페이지와 알림에 나가는 글·데이터·화면. 화면의 모양과 움직임은 web/today.css, web/today.js에 있습니다."""
import html

from . import degrees
from . import presets as ps
from . import weather as wx
from .data import DATA_DIR, _read
from .labels import (COLOR_CHIPS, DEGREE, GROUPS, OTHER_GROUP, SLOT_LABELS, TUCK_LABELS, TUCK_ONLY, WEEKDAYS,
                     brand_name, color_chip, deg, group, kind)
from .web import ASSETS, WEB, data_uri, embed_json, photo_file, photo_html

PAGE_SLOTS = ("outer", "mid", "top", "inner", "bottom", "accessory")


def slot_label(slot, it=None):
    """옷 칸 이름. 액세서리 칸은 옷 종류(머플러), 니트 안에 입는 셔츠는 넣입 전용임을 덧붙입니다."""
    if slot == "accessory":
        return (it or {}).get("kind") or SLOT_LABELS[slot]
    return SLOT_LABELS[slot] + (f" · {TUCK_ONLY}" if slot == "inner" else "")


def date_title(date):
    return f"{date.month}/{date.day} {WEEKDAYS[date.weekday()]}요일"


def headline(weather, rain_probability=wx.RAIN_PROBABILITY):
    """최고·최저 기온과 비 확률 한 줄. 최고·최저가 없으면 체감기온으로 대신합니다."""
    hi = weather.get("high", weather["day_feel"])
    lo = weather.get("low", weather["night_feel"])
    rain = wx.rain_chance(weather)
    return f"최고 {deg(hi)}{DEGREE} 최저 {deg(lo)}{DEGREE} {wx.fall_word(weather, rain_probability)} {rain:.0f}%" + (" 우산" if rain >= rain_probability else "")


def weather_line(weather, rain_probability=wx.RAIN_PROBABILITY):
    """카드 머리줄: 알림·페이지와 같은 최고·최저·비 다음에 낮·밤 체감."""
    return (f"{headline(weather, rain_probability)} · "
            f"체감 낮 {deg(weather['day_feel'])}{DEGREE} · 밤 {deg(weather['night_feel'])}{DEGREE}")


def notify_text(date, weather, rain_probability=wx.RAIN_PROBABILITY):
    """휴대폰 알림 한 줄: 날씨만 짧게. 코디는 눌러서 '오늘의 착장' 페이지에서 봅니다."""
    return f"{date_title(date)} · {headline(weather, rain_probability)} · 오늘 착장 확인"


def failure_notice(date, reason):
    return f"{date_title(date)} · 코디를 만들지 못했습니다 · {reason}"


def search_words(closet, it, words):
    """옷 찾기에서 견줄 글: 이름·브랜드·종류·분류·색·모델명과 달리 부르는 말(data/search.yaml). 띄어쓰기 없이 소문자로, 낱말 사이는 |."""
    color = it.get("color") or {}
    colors = [color[k] for k in ("primary", "secondary") if color.get(k)]
    said = [it["name"], brand_name(it, closet.brands), kind(it), group(it),
            (it.get("label") or {}).get("model", ""), *(closet.colors.get(c, {}).get("label", "") for c in colors),
            *words["brands"].get(it.get("brand"), ()), *words["kinds"].get(it.get("category"), ()), *words["slots"].get(it["slot"], ()),
            *words["items"].get(it["id"], ()), *(w for c in colors for w in words["colors"].get(c, ()))]
    return "|".join(dict.fromkeys("".join(str(w).lower().split()) for w in said if w))


def to_json(closet, date, weather, rows, rain_probability=wx.RAIN_PROBABILITY, repeated=0, reused=0, planned=0, picker=None,
            source="live", spot=None, worn=None, outside=()):
    """outside: 조합과 견줄 그날 기온 [(언제, ℃), ...]. 비어 있으면 맞는다거나 춥다는 말을 하지 않습니다."""
    table = degrees.load()

    def item(it):
        return {"id": it["id"], "brand": brand_name(it, closet.brands), "name": it["name"], "photo": it.get("photo"),
                "kind": kind(it)}

    def feels(o):
        return {"verdict": degrees.verdict(table, o, outside), "note": degrees.tip(table, o, outside)}

    def short(r):
        o = r["outfit"]
        return {"temp": r["temp"], "rain": r["rain"], "score": round(o.total * 100),
                "tuck_label": TUCK_LABELS.get(o.tuck, ""), **feels(o),
                "items": {s: it["id"] for s, it in o.items.items() if s not in o.loose}}

    picker, words = picker or {}, _read(DATA_DIR, "search.yaml")

    def found_by(it):
        return {"find": search_words(closet, it, words), "chip": color_chip(it)}

    shown = {it["id"]: it for rs in picker.values() for r in rs for it in r["outfit"].items.values()}
    return {
        "worn": sorted(i for i, n in (worn or {}).items() if n == 1),     # 어제 입은 옷(페이지에 '어제 입음' 표시)
        "spotlight": spot,                     # 오늘의 한 벌(페이지 맨 위에 하나만 제안). 없으면 None
        "source": source,                      # preset: 미리 만든 프리셋에서 꺼냄 / live: 그 자리에서 조합
        "by_item": {item_id: [short(r) for r in rs] for item_id, rs in picker.items()},
        "catalog": {i: {**item(it), "slot": it["slot"], "group": group(it), **found_by(it)}
                    for i, it in shown.items()},
        # 몸에 맞지만 오늘 날씨에 맞는 조합이 없는 옷. 찾을 때만 이름을 보여 줌("왜 없지?"가 되지 않게)
        "resting": [{"brand": brand_name(it, closet.brands), "name": it["name"], **found_by(it)} for it in closet.items
                    if picker and it["slot"] in ps.ITEM_SLOTS and it["id"] not in picker
                    and it.get("fits_now") != "too_small"],
        "fall": wx.fall_word(weather, rain_probability),
        "recommend": closet.scoring["daily"]["recommend_on_page"],
        "date": date.isoformat(),
        "title": date_title(date),
        "weather": weather_line(weather, rain_probability),
        "forecast": dict(weather),             # 이 착장을 만든 예보. 아침에 새 예보와 견줌(weather.big_change)
        "low": weather.get("low"),             # 다음 날 밤 작업이 그날 아침 기온으로 씀(records.previous_low)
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


_COLORS = _read(DATA_DIR, "colors.yaml")["colors"]
CHIP_HEX = {name: _COLORS[keys[0]]["hex"] for name, keys in COLOR_CHIPS}


def _photo_uri(it, assets):
    path = photo_file(it, assets)
    return data_uri(path) if path else ""


def render_picker(payload, assets=ASSETS):
    """'이 옷으로 입기': 종류별로 접었다 펴는 옷 목록. 옷을 누르면 그 옷이 든 오늘 날씨의 코디(점수가 기준 이상인 것만)가 뜨고,
    마음에 드는 조합을 눌러 오늘 코디로 정합니다. 정한 코디는 페이지 맨 위에 보이고, 페이지의 db(picks/날짜)와 브라우저에 남습니다.
    사진은 축소본(web/assets/thumbs)을 안에 담습니다."""
    by_item_rows = payload.get("by_item")
    if not by_item_rows:
        return "", ""
    catalog = {}
    for i, it in payload["catalog"].items():
        thumb = assets / "thumbs" / f"{i}.webp"
        img = data_uri(thumb) if thumb.is_file() else _photo_uri(it, assets)
        catalog[i] = {"brand": it["brand"], "name": it["name"], "kind": it["kind"], "slot": it["slot"], "img": img,
                      "find": it.get("find", ""), "chip": it.get("chip", "")}
    labels = {s: slot_label(s) for s in PAGE_SLOTS}
    blob = embed_json({"date": payload["date"], "catalog": catalog, "by_item": by_item_rows, "labels": labels,
                       "slots": PAGE_SLOTS, "worn": payload.get("worn") or [], "resting": payload.get("resting") or []})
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
            f'<script type="application/json" id="picker-data">{blob}</script><script>{(WEB / "today.js").read_text(encoding="utf-8")}</script>')
    return mine, pick


def render_spotlight(payload, assets=ASSETS):
    """페이지 맨 위 '오늘의 한 벌': 오늘 날씨 한 줄 + 옷 하나 + 그 옷의 조합을 여는 단추."""
    spot = payload.get("spotlight")
    it = (payload.get("catalog") or {}).get(spot["id"]) if spot else None
    if not it:
        return ""
    e = html.escape
    img = photo_html(_photo_uri(it, assets))
    return (f'<section class="spot"><div class="ph">{img}</div><div>'
            f'<p class="eyebrow">오늘의 한 벌</p><p class="why">{e(spot["reason"])}.</p>'
            f'<p class="brand">{e(it["kind"])} · {e(it["brand"])}</p><h2>{e(it["name"])}</h2>'
            f'<p class="ask">이 옷은 어떠세요?</p>'
            f'<button type="button" data-open="{e(spot["id"])}">조합 {spot["combos"]}가지 보기</button>'
            f'</div></section>')


def render_page(payload, weather, rain_probability=wx.RAIN_PROBABILITY, assets=ASSETS):
    """휴대폰에서 보는 '오늘의 착장' 페이지. 사진을 안에 담은 HTML 한 장이라 그대로 게시합니다."""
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
            img = photo_html(_photo_uri(it, assets))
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
{(WEB / "today.css").read_text(encoding="utf-8")}</style></head><body><main data-date="{payload["date"]}">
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
