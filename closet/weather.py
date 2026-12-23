"""날씨: 낮·밤 값에서 오늘 추천에 쓸 체감기온과 비 여부를 정하는 규칙(data/weather.yaml)과 Open-Meteo 호출."""
import datetime
import json
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

from .data import DATA_DIR

SEOUL = (37.5665, 126.9780)
URL = "https://api.open-meteo.com/v1/forecast"
KST = datetime.timezone(datetime.timedelta(hours=9))


def load_rules(data_dir=DATA_DIR):
    """data/weather.yaml의 rules 블록. 빌드·카드·CLI가 같은 파일을 읽습니다."""
    cfg = yaml.safe_load((Path(data_dir) / "weather.yaml").read_text(encoding="utf-8"))
    return cfg["rules"]


def load_location(data_dir=DATA_DIR):
    return yaml.safe_load((Path(data_dir) / "weather.yaml").read_text(encoding="utf-8"))["location"]


def rule_for(rules, tpo, date):
    """출퇴근은 commute, 그 밖의 약속은 주말이면 weekend, 평일이면 evening."""
    if tpo == "commute":
        return rules["commute"]
    return rules["weekend"] if date.weekday() >= 5 else rules["evening"]


def falling(w, when):
    """when(day | night)에 비나 눈이 올 확률. 눈(day_snow·night_snow)은 없으면 0으로 봅니다."""
    return max(w[f"{when}_rain"], w.get(f"{when}_snow") or 0)


def rain_chance(w):
    """알림·화면에 보이는 비(눈) 확률: 낮·밤 중 큰 값."""
    return max(falling(w, "day"), falling(w, "night"))


def fall_word(w, rain_probability=50):
    """그 확률이 무엇인지: "비", "눈", 둘 다 기준 이상이면 "비·눈"."""
    rain = max(w["day_rain"], w["night_rain"])
    snow = max(w.get("day_snow") or 0, w.get("night_snow") or 0)
    if min(rain, snow) >= rain_probability:
        return "비·눈"
    return "눈" if snow > rain else "비"


def conditions(rules, tpo, date, w, rain_probability=50):
    """(체감기온, 비 여부). w = day_feel, night_feel, day_rain, night_rain, (있으면) day_snow, night_snow. 눈도 비로 셉니다."""
    rule = rule_for(rules, tpo, date)
    if rule["temp"] == "avg":
        temp = round((w["day_feel"] + w["night_feel"]) / 2, 1)
    elif rule["temp"] == "night":
        temp = round(w["night_feel"], 1)
    else:
        temp = round(w["day_feel"], 1)
    day, night = falling(w, "day") >= rain_probability, falling(w, "night") >= rain_probability
    rain = {"any": day or night, "day": day, "night": night}[rule["rain"]]
    return temp, rain


def parse(payload):
    """Open-Meteo 응답 → 낮·밤 값. 체감 최고는 낮, 체감 최저는 밤, 강수확률 최대는 둘 다."""
    daily = payload["daily"]
    rain = daily["precipitation_probability_max"][0] or 0
    return {"day_feel": daily["apparent_temperature_max"][0], "night_feel": daily["apparent_temperature_min"][0],
            "day_rain": rain, "night_rain": rain}


def today(tpo, rules, lat=SEOUL[0], lon=SEOUL[1], rain_probability=50, timeout=10):
    query = urllib.parse.urlencode({
        "latitude": lat, "longitude": lon,
        "daily": "apparent_temperature_max,apparent_temperature_min,precipitation_probability_max",
        "timezone": "auto", "forecast_days": 1,
    })
    with urllib.request.urlopen(f"{URL}?{query}", timeout=timeout) as res:
        w = parse(json.load(res))
    return conditions(rules, tpo, datetime.datetime.now(KST).date(), w, rain_probability)
