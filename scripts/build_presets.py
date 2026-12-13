"""날씨·기온 구간별 코디 프리셋과 옷 사진 축소본을 만듭니다.

    python3 scripts/build_presets.py            # data/presets.json + web/assets/thumbs/
    python3 scripts/build_presets.py --check    # 프리셋이 지금 옷장·규칙으로 만든 것인지만 확인(낡았으면 종료 코드 1)

옷장(wardrobe.yaml)이나 규칙(scoring.yaml 등), 추천 코드를 바꾸면 다시 실행합니다. 실제 옷(사진 있는 옷)만 씁니다.
매일 카드(scripts/daily_card.py)는 여기서 만든 프리셋에서 꺼내기만 합니다.
"""
import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from closet import data, presets  # noqa: E402

ASSETS = ROOT / "web" / "assets"
THUMBS = ASSETS / "thumbs"
THUMB_SIZE = 240


def build_thumbs(closet, assets=ASSETS, out=THUMBS, size=THUMB_SIZE):
    """'이 옷으로 입기' 화면에 넣을 작은 사진(webp). 원본보다 새것이 있으면 건너뜁니다. 만든 개수를 돌려줍니다."""
    from PIL import Image
    out.mkdir(parents=True, exist_ok=True)
    made, keep = 0, set()
    for it in closet.items:
        src = assets / it["photo"] if it.get("photo") else None
        if not src or not src.is_file():
            continue
        dst = out / f'{it["id"]}.webp'
        keep.add(dst.name)
        if dst.is_file() and dst.stat().st_mtime >= src.stat().st_mtime:
            continue
        with Image.open(src) as im:
            im = im.convert("RGBA")
            im.thumbnail((size, size))
            im.save(dst, "WEBP", quality=72, method=6)
        made += 1
    for old in out.glob("*.webp"):          # 옷장에서 빠진 옷의 축소본은 지움
        if old.name not in keep:
            old.unlink()
    return made


def main(argv=None):
    p = argparse.ArgumentParser(description="코디 프리셋 만들기")
    p.add_argument("--check", action="store_true", help="만들지 않고 낡았는지만 확인")
    p.add_argument("--jobs", type=int, default=None)
    p.add_argument("--no-thumbs", action="store_true")
    args = p.parse_args(argv)
    closet = data.real_only(data.load())
    if args.check:
        ok = presets.is_fresh(presets.load(), closet)
        print("프리셋이 최신입니다." if ok else "프리셋이 낡았습니다. python3 scripts/build_presets.py 를 실행해 주십시오.")
        return 0 if ok else 1
    start = time.time()
    built = presets.build(closet, jobs=args.jobs)
    presets.save(built)
    n_daily = sum(len(b) for by in built["daily"].values() for b in by)
    print(f"프리셋: 구간 {len(built['bands'])}개 × 상황 {len(built['daily'])}개에 코디 {n_daily}개, "
          f"옷 {len(built['items'])}벌의 지정 코디 ({time.time() - start:.0f}초) → {presets.PATH.relative_to(ROOT)}")
    if not args.no_thumbs:
        print(f"축소 사진 {build_thumbs(closet)}장 새로 만듦 → {THUMBS.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
