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

하는 일은 closet/에 나뉘어 있습니다: 고르기 choose.py, 기록 records.py, 페이지와 알림 today.py, 예보 weather.py.
이 파일은 인자를 받아 차례대로 부르고, 카드 PNG를 찍습니다.
"""
import argparse
import datetime as dt
import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from closet import choose, data, records, today  # noqa: E402
from closet import presets as ps  # noqa: E402
from closet import weather as wx  # noqa: E402
from closet.labels import DEGREE, TUCK_LABELS, deg  # noqa: E402
from closet.web import ASSETS, photo_file  # noqa: E402

DEFAULT_OUT = Path("/mnt/project-files/daily-outfits")


def parse_split(text):
    out = []
    for part in text.split(","):
        tpo, n = part.split("=")
        out.append((tpo.strip(), int(n)))
    return tuple(out)


def render_html(payload, assets=ASSETS):
    e = html.escape
    rows_html = []
    no_shoes = False
    k = max([4] + [sum(1 for s in today.PAGE_SLOTS if s in o["items"] and s not in o["loose"])
                   for o in payload["outfits"]])
    for i, o in enumerate(payload["outfits"], 1):
        cells = []
        for slot in today.PAGE_SLOTS:
            it = o["items"].get(slot)
            if not it or slot in o["loose"]:
                continue
            photo = photo_file(it, assets)
            img = (f'<img src="{photo.as_uri()}">' if photo
                   else '<div class="nophoto">사진 없음</div>')
            note = f'<div class="note">{e(today.slot_label(slot, it))}</div>'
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
    stem = records.file_stem(date)
    page = args.out / "page" / "index.html"          # 매일 같은 자리에 덮어씀: '오늘의 착장' 페이지로 게시

    if args.failed is not None:
        page.parent.mkdir(parents=True, exist_ok=True)
        reason = args.failed.strip() or "이유를 알 수 없습니다"
        page.write_text(today.render_failure_page(date, reason), encoding="utf-8")
        print(page)
        notice = today.failure_notice(date, reason)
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
    rain_p = closet.scoring["rain_probability"]
    if args.if_changed:
        before = records.saved_forecast(args.out, date)
        why = wx.big_change(before, weather, rain_p) if before else "전날 밤에 만든 착장이나 그 예보가 없음"
        if not why:
            print("착장: 그대로")
            notice = today.notify_text(date, weather, rain_p)
            (args.out / f"{stem}_알림.txt").write_text(notice + "\n", encoding="utf-8")
            print("알림:", notice)
            return 0
        print(f"착장: 다시 만듦 ({why})")
    history = records.load_history(history_path)
    todo = choose.plan(date, weather, rain_p, args.split)
    presets = None if args.live else ps.load(args.presets)
    if presets is not None and not ps.is_fresh(presets, closet):
        print("경고: 프리셋이 낡았습니다(옷장·규칙이 바뀜). 이번에는 그 자리에서 조합합니다. "
              "python3 scripts/build_presets.py 로 다시 만들어 주십시오.", file=sys.stderr)
        presets = None
    elif presets is None and not args.live:
        print("경고: 프리셋이 없습니다. 이번에는 그 자리에서 조합합니다.", file=sys.stderr)
    recent = (records.recent_avoid(history, date), records.recent_keys(history, date), records.recent_items(history, date))
    known = {it["id"] for it in closet.items}
    worn_path = args.out / records.WORN_FILE
    worn_log = records.load_worn(worn_path)
    if args.worn:
        ids = [i.strip() for i in args.worn.split(",") if i.strip()]
        unknown = [i for i in ids if i not in known]
        if unknown:
            print(f"경고: --worn에 옷장에 없는 id는 건너뜁니다: {', '.join(unknown)}", file=sys.stderr)
        ids = [i for i in ids if i in known]
        if ids:
            worn_log = records.save_worn(worn_path, worn_log, date - dt.timedelta(days=1), ids)
    worn = records.days_since(worn_log, date)
    morning = args.morning if args.morning is not None else records.previous_low(args.out, date)
    out_there = wx.outside(weather, morning)
    picker = choose.by_item(closet, presets, date, weather, rain_p, worn=worn, outside=out_there,
                     shown=records.shown_before(args.out, date)) if presets else {}
    show_rows = closet.scoring["daily"]["recommend_on_page"] or not picker
    choose.pick.repeated = choose.pick.reused = 0
    if not show_rows:                                # 페이지에 안 보이는 상황별 2안은 만들지 않음
        rows = []
    else:
        rows = choose.pick_presets(closet, presets, todo, *recent) if presets else choose.pick(closet, todo, *recent)
    spot_path = args.out / records.SPOTLIGHT_FILE
    spot_log = records.load_spotlight(spot_path)
    spot = choose.spotlight(closet, picker, *wx.conditions(wx.load_rules(), "commute", date, weather, rain_p), spot_log, date, worn,
                     wx.fall_word(weather, rain_p))
    payload = today.to_json(closet, date, weather, rows, rain_p, choose.pick.repeated, choose.pick.reused, sum(r[1] for r in todo),
                      picker, "preset" if presets else "live", spot, worn, out_there)

    # 쓰는 순서: json → history → page → 알림 → png. png만 실패해도 앞의 넷은 남습니다.
    page.parent.mkdir(parents=True, exist_ok=True)
    (args.out / f"{stem}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    if payload["recommend"] or not picker:           # 추천을 페이지에 안 보여 주는 날은 '추천한 옷' 기록도 남기지 않음
        records.save_history(history_path, history, date, rows)
    if spot:
        records.save_spotlight(spot_path, spot_log, date, spot["id"])
        print("오늘의 한 벌:", spot["id"], spot["reason"])
    page.write_text(today.render_page(payload, weather, rain_p), encoding="utf-8")
    print(page)
    notice = today.notify_text(date, weather, rain_p)
    (args.out / f"{stem}_알림.txt").write_text(notice + "\n", encoding="utf-8")
    print("알림:", notice)
    for i, o in enumerate(payload["outfits"], 1):
        names_text = " / ".join(f'{it["brand"]} {it["name"]}' for s, it in o["items"].items() if s not in o["loose"])
        print(f'{i}. [{o["tpo_label"]} {o["temp"]}{DEGREE}{" 비" if o["rain"] else ""}] {o["tuck_label"]} | {names_text}')
    removed = records.prune(args.out, date)
    if removed:
        print(f"오래된 날짜별 파일 {removed}개를 지웠습니다({records.PRUNE_DAYS}일 지난 것).")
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
