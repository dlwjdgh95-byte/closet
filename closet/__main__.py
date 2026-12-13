"""실행: python3 -m closet --tpo commute --temp 8"""
import argparse
import json
import sys

from . import data, llm, weather
from .labels import SLOT_LABELS
from .recommend import AXIS_LABELS, SHOWN_SLOTS, TUCK_LABELS, Context, recommend, target_warmth


def _count(text):
    try:
        n = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r}는 정수가 아닙니다")
    if not 1 <= n <= 50:
        raise argparse.ArgumentTypeError("1~50 사이여야 합니다")
    return n



def main(argv=None):
    closet = data.load()
    p = argparse.ArgumentParser(prog="closet", description="오늘의 코디 추천")
    p.add_argument("--tpo", required=True, choices=list(closet.tpo),
                   help=", ".join(f"{k}={v['label']}" for k, v in closet.tpo.items()))
    p.add_argument("--with-samples", action="store_true",
                   help="사진 없는 샘플 옷도 함께 씁니다(기본은 실제 옷만)")
    p.add_argument("--temp", type=float, help="체감기온(℃). 생략하면 오늘 날씨를 가져옵니다")
    p.add_argument("--rain", action="store_true", help="비 오는 날")
    p.add_argument("--lat", type=float, default=weather.SEOUL[0])
    p.add_argument("--lon", type=float, default=weather.SEOUL[1])
    p.add_argument("-n", type=_count, default=3, help="추천 개수(1~50)")
    p.add_argument("--with", dest="must", metavar="옷ID", default=None,
                   help="이 옷(아우터·상의·하의)이 든 코디만. 예: --with outer-028")
    p.add_argument("--json", action="store_true", help="JSON으로 출력")
    p.add_argument("--prompt", action="store_true", help="LLM에 넘길 프롬프트 출력")
    args = p.parse_args(argv)

    if not args.with_samples:
        closet = data.real_only(closet)
    temp, rain = args.temp, args.rain
    if temp is None:
        try:
            temp, auto_rain = weather.today(args.tpo, weather.load_rules(), args.lat, args.lon,
                                            closet.scoring["rain_probability"])
        except Exception as e:  # 네트워크 오류 등
            sys.exit(f"날씨를 가져오지 못했습니다({e}). --temp로 기온을 직접 넣어 주십시오.")
        rain = rain or auto_rain

    ctx = Context(tpo=args.tpo, temp=temp, rain=rain)
    if args.must is not None and not any(it["id"] == args.must for it in closet.items):
        sys.exit(f"옷장에 없는 옷입니다: {args.must}")
    outfits = recommend(closet, ctx, args.n, must=args.must)

    if args.prompt:
        print(llm.build_prompt(closet, ctx, outfits))
    elif args.json:
        print(json.dumps([{
            "total": o.total, "scores": o.scores, "reasons": o.reasons,
            "weather_gap": o.weather_gap, "tuck": o.tuck,
            "items": {slot: it["id"] for slot, it in o.items.items()},
        } for o in outfits], ensure_ascii=False, indent=2))
    else:
        print(f"{closet.tpo[ctx.tpo]['label']} / 체감 {temp}℃" + (" / 비" if rain else "")
              + f" / 목표 보온도 {target_warmth(closet, temp)}")
        if not outfits:
            print("이 날씨·상황에는 그 옷으로 짤 수 있는 코디가 없습니다." if args.must else "조건에 맞는 코디가 없습니다.")
        for i, o in enumerate(outfits, 1):
            print(f"\n{i}. 점수 {o.total:.2f}")
            for slot in SHOWN_SLOTS:
                it = o.items.get(slot)
                if it:
                    brand = closet.brands.get(it.get("brand"), {}).get("name", "")
                    print(f"   {SLOT_LABELS[slot]:<7} {it['name']}" + (f" ({brand})" if brand else ""))
            print(f"   - 상의: {TUCK_LABELS[o.tuck]} ({o.reasons['tuck']})")
            if "layer" in o.reasons:
                print(f"   - 겹쳐 입기: {o.reasons['layer']}")
            print(f"   - 날씨: {o.reasons['weather']}")
            for axis, score in o.scores.items():
                print(f"   - {AXIS_LABELS[axis]} {score:.2f}: {o.reasons[axis]}")


if __name__ == "__main__":
    main()
