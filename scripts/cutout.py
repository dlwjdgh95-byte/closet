"""옷 사진 누끼 따기: python3 scripts/cutout.py <사진> <옷 id> [<사진> <옷 id> ...]

배경을 지우고 옷만 잘라 web/assets/clothes/<옷 id>.webp로 저장합니다.
wardrobe.yaml에는 photo: clothes/<옷 id>.webp 로 연결합니다.
처음 한 번: pip install "rembg[cpu]" (모델 약 180MB를 내려받습니다)
"""
import sys
from pathlib import Path

try:
    import numpy as np
    from PIL import Image, ImageOps
    from rembg import new_session, remove
except ImportError:
    sys.exit('rembg가 없습니다. 먼저 pip install "rembg[cpu]" 를 실행해 주세요.')

OUT = Path(__file__).resolve().parent.parent / "web" / "assets" / "clothes"


def cutout(src, item_id, session):
    im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    im.thumbnail((1200, 1600))
    rgba = np.array(remove(im, session=session))
    alpha = rgba[..., 3].astype(float)
    rgba[..., 3] = (np.clip((alpha - 110) / 90, 0, 1) * 255).astype("uint8")  # 흐릿한 배경 잔상 제거
    out = Image.fromarray(rgba)
    out = out.crop(out.getbbox())
    out.thumbnail((700, 900))
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{item_id}.webp"
    out.save(path, "WEBP", quality=82, method=6)
    return path


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args or len(args) % 2:
        sys.exit(__doc__)
    session = new_session("isnet-general-use")
    for src, item_id in zip(args[::2], args[1::2]):
        print(cutout(src, item_id, session))
