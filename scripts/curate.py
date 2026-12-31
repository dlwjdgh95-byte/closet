"""새 옷 큐레이션 도구. 매달의 제안과 "이거 살까?"에 답할 때 씁니다(docs/curation.md). 옷장은 바꾸지 않습니다.

    python3 scripts/curate.py                          # 옷장 진단
    python3 scripts/curate.py --try 새옷.yaml           # 살까 하는 옷을 넣어 봄
"""
import argparse
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from closet import curate, data  # noqa: E402
from closet.labels import SLOT_LABELS  # noqa: E402

FITS_NOTE = {"tight": " (지금 끼임)", "too_small": " (지금 작음)"}


def print_diagnosis(closet, base):
    found = curate.diagnose(closet, base)
    print("계절: 좋은 조합 수 (편히 맞고 쓸 수 있는 아우터/상의/하의)")
    for name, row in found["seasons"].items():
        print(f"  {name}: {row['good']} ({row['outer']}/{row['top']}/{row['bottom']})")
    for slot, row in found["slots"].items():
        print(f"{SLOT_LABELS[slot]}: 편히 맞는 옷 {row['fits']}벌 / 전체 {row['all']}벌")
        for label, key in (("종류", "kinds"), ("색", "colors"), ("명암", "tones"), ("소재", "materials")):
            print(f"  {label}: " + ", ".join(f"{k} {n}" for k, n in row[key]))


def print_try(closet, item, result, base):
    print(f"\n[{item['name']}]")
    print("  느는 좋은 조합: " + (", ".join(f"{name} {base['good'][name]}→{base['good'][name] + n}"
                                     for name, n in result["added"].items() if n) or "없음"))
    print(f"  어울리는 가진 옷: {result['partners']}벌")
    names = [it["name"] + FITS_NOTE.get(it.get("fits_now"), "") + (" (쉬는 중)" if "on_hold" in it else "") for it in result["stand_ins"]]
    print("  대신할 만한 가진 옷: " + (", ".join(names) or "없음"))
    for n, o in enumerate(result["looks"], 1):
        print(f"  코디 {n}: " + " + ".join(f"{it['name']}({it['id']})" for it in o.items.values()))


def main(argv=None):
    p = argparse.ArgumentParser(description="새 옷 큐레이션: 옷장 진단과 가상 착용")
    p.add_argument("--try", dest="specs", metavar="YAML", help="살까 하는 옷 목록(items)")
    args = p.parse_args(argv)
    closet = data.real_only(data.load())
    items = []
    if args.specs:
        try:
            specs = (yaml.safe_load(Path(args.specs).read_text(encoding="utf-8")) or {})["items"]
            items = [curate.new_item(closet, spec, n) for n, spec in enumerate(specs, 1)]
        except (OSError, KeyError, TypeError, ValueError, yaml.YAMLError) as e:
            p.error(f"{args.specs}: {e}")
    base = curate.baseline(closet)
    if not items:
        print_diagnosis(closet, base)
    for item in items:
        print_try(closet, item, curate.try_on(closet, item, base), base)
    return 0


if __name__ == "__main__":
    sys.exit(main())
