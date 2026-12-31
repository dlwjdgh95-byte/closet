"""날씨: 낮·밤 값에서 오늘 추천에 쓸 체감기온과 비 여부를 정하는 규칙(data/weather.yaml)과 Open-Meteo 호출."""
import datetime
import json
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

from .data import DATA_DIR, _read
from .labels import DEGREE, deg

SEOUL = (37.5665, 126.9780)
URL = "https://api.open-meteo.com/v1/forecast"
KST = datetime.timezone(datetime.timedelta(hours=9))
RAIN_PROBABILITY = _read(DATA_DIR, "scoring.yaml")["rain_probability"]      # 이 확률(%) 이상이면 비 오는 날
CHANGED_DEGREES = 3                           # 아침 예보가 전날 밤 예보와 이만큼(℃) 다르면 착장도 다시 만듦(--if-changed)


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


def fall_word(w, rain_probability=RAIN_PROBABILITY):
    """그 확률이 무엇인지: "비", "눈", 둘 다 기준 이상이면 "비·눈"."""
    rain = max(w["day_rain"], w["night_rain"])
    snow = max(w.get("day_snow") or 0, w.get("night_snow") or 0)
    if min(rain, snow) >= rain_probability:
        return "비·눈"
    return "눈" if snow > rain else "비"


def conditions(rules, tpo, date, w, rain_probability=RAIN_PROBABILITY):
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


def today(tpo, rules, lat=SEOUL[0], lon=SEOUL[1], rain_probability=RAIN_PROBABILITY, timeout=10):
    query = urllib.parse.urlencode({
        "latitude": lat, "longitude": lon,
        "daily": "apparent_temperature_max,apparent_temperature_min,precipitation_probability_max",
        "timezone": "auto", "forecast_days": 1,
    })
    with urllib.request.urlopen(f"{URL}?{query}", timeout=timeout) as res:
        w = parse(json.load(res))
    return conditions(rules, tpo, datetime.datetime.now(KST).date(), w, rain_probability)


def outside(weather, morning=None):
    """집을 나설 때와 돌아올 때의 기온 [(언제, ℃), ...]. 조합을 이 기온에 맞춰 입히고, 맞는지 말합니다.

    예보의 최저는 그날 밤에 떨어지는 기온이라, 이날 아침은 전날 예보의 최저(morning)를 씁니다. 저녁은 최고와 최저의 가운데.
    12-12~22 김포공항 실측: 아침 8시는 전날 최저와 평균 1.4℃ 차이(그날 최저와는 2.8℃), 저녁 7시는 가운데와 1.6℃(최저와는 3.6℃)."""
    out = [("아침", deg(morning))] if morning is not None else []
    if "high" in weather and "low" in weather:
        out.append(("저녁", deg((weather["high"] + weather["low"]) / 2)))
    return out


def big_change(before, now, rain_probability=RAIN_PROBABILITY):
    """착장을 다시 만들 만큼 예보가 바뀌었으면 그 까닭, 아니면 "".

    낮이나 밤의 비·눈이 우산 기준을 넘나들거나, 우산이 필요한 날 비가 눈으로(또는 거꾸로) 바뀌거나,
    최고·최저·낮 체감·밤 체감 가운데 하나라도 CHANGED_DEGREES 이상 달라졌을 때입니다."""
    def wet(w):
        return [falling(w, when) >= rain_probability for when in ("day", "night")]

    try:
        was, new = wet(before), wet(now)
        if was != new or (any(new) and fall_word(before, rain_probability) != fall_word(now, rain_probability)):
            return "비·눈 예보가 바뀜"
        for key, name in (("high", "최고"), ("low", "최저"), ("day_feel", "낮 체감"), ("night_feel", "밤 체감")):
            if (key in before) != (key in now):
                return f"{name} 기온이 한쪽에만 있음"
            if key in now and abs(before[key] - now[key]) >= CHANGED_DEGREES:
                return f"{name} {deg(before[key])}{DEGREE} → {deg(now[key])}{DEGREE}"
    except (KeyError, TypeError):
        return "저장된 예보를 읽을 수 없음"
    return ""
