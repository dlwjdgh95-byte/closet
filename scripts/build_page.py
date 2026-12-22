"""추천 페이지 만들기: python3 scripts/build_page.py [출력 경로]

조건(TPO × 목표 보온도 × 비)마다 추천을 미리 계산해 web/template.html에 넣습니다.
페이지는 서버 없이 열리는 HTML 한 장과 그 옆 assets 폴더(옷장 사진과 영상)입니다.
옷장 데이터를 바꾸면 다시 실행합니다.
--standalone 을 붙이면 브라우저에서 바로 열 수 있게 문서 틀을 씌웁니다.
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from closet import data  # noqa: E402
from closet import weather as wx  # noqa: E402
from closet.labels import KIND  # noqa: E402
from closet.recommend import Context, recommend  # noqa: E402

PER_SCENARIO = 10


def representative_temps(closet):
    """기온 구간(warmth_by_temp의 줄)마다 그 구간에 드는 기온 하나. {구간의 아래 끝: 기온}.

    목표 보온도가 같은 구간도 from·top_from 등으로 추천이 달라서, 목표 보온도가 아니라 구간으로 나눕니다."""
    rows = closet.scoring["warmth_by_temp"]
    return {row["min_temp"]: row["min_temp"] + 1 if row["min_temp"] > -50 else rows[i - 1]["min_temp"] - 5
            for i, row in enumerate(rows)}


def weather_payload(closet):
    """AccuWeather 커넥터로 날씨를 불러올 곳, 비 오는 날로 볼 강수확률, 낮·밤 값에서 기온과 비를 고르는 규칙."""
    loc = wx.load_location()
    return {"name": loc["name"], "key": str(loc["accuweather_key"]),
            "rain_probability": closet.scoring["rain_probability"], "rules": wx.load_rules()}


def build():
    closet = data.real_only(data.load())
    scenarios, rotate, used = {}, {}, set()
    margin = closet.scoring.get("variety_margin", 0.03)
    for tpo in closet.tpo:
        for band, temp in representative_temps(closet).items():
            for rain in (False, True):
                outfits = recommend(closet, Context(tpo, temp, rain), PER_SCENARIO)
                key = f"{tpo}|{band}|{int(rain)}"
                # 1등과 비슷하게 좋은 코디가 앞에서 몇 개인지. 페이지가 이 안에서 날마다 시작 순서를 돌립니다.
                rotate[key] = sum(1 for o in outfits if o.weather_gap == outfits[0].weather_gap
                                  and o.total >= outfits[0].total - margin - 1e-9)
                scenarios[key] = [{
                    "items": {slot: it["id"] for slot, it in o.items.items()},
                } for o in outfits]
                used |= {it["id"] for o in outfits for it in o.items.values()}
    keep = ("name", "slot", "category", "brand", "color", "pattern", "fit", "material", "photo")
    payload = {
        "tpo": {k: v["label"] for k, v in closet.tpo.items()},
        "warmth_by_temp": closet.scoring["warmth_by_temp"],
        "colors": {k: {"label": v["label"], "hex": v["hex"]} for k, v in closet.colors.items()},
        "labels": {"kind": KIND},          # 낱말은 closet/labels.py 한 곳에서만 정의합니다
        "brands": {k: v["name"] for k, v in closet.brands.items()},
        "items": {it["id"]: {k: it[k] for k in keep if k in it}
                  for it in closet.items if it["id"] in used},
        "scenarios": scenarios,
        "rotate": rotate,
        "weather": weather_payload(closet),
    }
    template = (ROOT / "web" / "template.html").read_text(encoding="utf-8")
    blob = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return template.replace("/*__DATA__*/null", blob)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--standalone"]
    out = Path(args[0]) if args else ROOT / "web" / "dist" / "closet.html"
    page = build()
    if "--standalone" in sys.argv:
        page = ('<!doctype html><html lang="ko"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width, initial-scale=1">'
                '<style>body{margin:0}[hidden]{display:none!important}</style></head><body>'
                + page + "</body></html>")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    shutil.copytree(ROOT / "web" / "assets", out.parent / "assets", dirs_exist_ok=True)
    print(f"{out} ({len(page) // 1024}KB)")
