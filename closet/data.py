"""데이터 파일 읽기와 형식 검증."""
import re
from dataclasses import dataclass, replace
from pathlib import Path

import yaml

from .labels import KIND

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
ASSETS_DIR = DATA_DIR.parent / "web" / "assets"   # 옷의 photo는 이 폴더 기준 경로

SLOTS = ("outer", "top", "bottom", "shoes", "accessory")
FITS = ("slim", "regular", "relaxed", "oversized")
SILHOUETTES = ("slim", "regular", "relaxed")
TONES = ("light", "medium", "dark")
PATTERNS = ("solid", "stripe", "check", "dot", "graphic", "other")
MATERIALS = ("cotton", "wool", "cashmere", "linen", "denim", "leather",
             "suede", "nylon", "polyester", "knit_blend", "other")
REQUIRED = ("id", "name", "slot", "category", "color", "formality", "pattern", "material")
# 액세서리는 핏이 없고, 가방·모자처럼 계절을 타지 않으면 보온도도 생략합니다.
REQUIRED_WEARABLE = ("fit", "warmth")

# 넣입/빼입 판단용 모양 속성. 옷에 shape가 없으면 카테고리 기본값을 씁니다.
SHAPE_FIELDS = {
    "top": {"length": ("short", "regular", "long"), "hem": ("straight", "curved", "rib"),
            "neck": ("crew", "v", "turtle", "half_zip", "collar", "hood")},
    "bottom": {"rise": ("low", "mid", "high"), "waist": ("belted", "elastic")},
    "outer": {"length": ("cropped", "regular", "long")},
}
TUCK_OVERRIDES = ("never", "prefer")
# 지금 몸에 맞는지(착용 체크 결과). 칸이 없으면 맞는 옷. too_small은 추천에서 뺍니다.
# unchecked는 아직 착용 체크를 안 한 새 옷으로, 추천에서는 맞는 옷과 똑같이 다룹니다.
FITS_NOW = ("tight", "too_small", "unchecked")
# 출처: 실제 옷(photo가 있는 옷)은 사진과 라벨 값이 어디서 왔는지 적습니다.
SOURCE_PHOTO = ("own", "online")
SOURCE_LABEL = ("label", "online", "user", "sibling", "none")
SOURCE_KEYS = ("photo", "label", "unverified")
# 혼용률 섬유 표기는 한 가지로: 왼쪽 별칭 대신 오른쪽을 씁니다.
FIBER_ALIASES = {"polyamide": "nylon", "spandex": "polyurethane", "elastane": "polyurethane", "viscose": "rayon"}
COMPOSITION_PARTS = ("shell", "lining", "sleeve_lining", "pocket_lining", "knee_lining", "fill", "rib",
                     "trim", "cuffs", "patch", "contrasting_detail", "button", "attached_fabric")
ITEM_KEYS = ("id", "name", "slot", "category", "brand", "color", "formality", "warmth", "fit", "fits_now", "on_hold",
             "pattern", "material", "fabric", "shape", "tuck", "mid", "mid_only", "easy_only", "setup_with",
             "mood_override", "photo", "label", "source", "notes")
ID_PREFIX = {"outer": "outer", "top": "top", "bottom": "bottom", "shoes": "shoes", "accessory": "acc"}
# 소재 조합용 속성. 직조 사전은 data/fabrics.yaml.
SURFACES = ("smooth", "textured", "napped", "sheen")
SCALES = ("fine", "medium", "bold")
FABRIC_KEYS = ("weave", "weight", "scale", "guess")
_RIB_TOPS = {"knit", "sweatshirt", "hoodie"}
_STRAIGHT_TOPS = {"tshirt", "polo"}
_ELASTIC_BOTTOMS = {"alva", "sylvian", "easypants", "sweatpants"}
_COLLAR_TOPS = {"shirt", "polo"}
# 다른 아우터 안에 받쳐 입을 수 있는 아우터(겹쳐 입기의 중간 겹). 옷의 mid 값이 있으면 그것이 우선합니다.
_MID_OUTERS = {"cardigan", "vest", "blazer"}
_LONG_OUTERS = {"coat", "peacoat"}
_CROPPED_OUTERS = {"bomber", "blouson"}


def shape_defaults(item):
    """카테고리로 정한 모양 기본값. 사진으로 정한 shape 값이 있으면 그것이 우선합니다."""
    slot, cat = item.get("slot"), item.get("category")
    if slot == "top":
        hem = "rib" if cat in _RIB_TOPS else "straight" if cat in _STRAIGHT_TOPS else "curved"
        neck = "collar" if cat in _COLLAR_TOPS else "hood" if cat == "hoodie" else "crew"
        return {"length": "regular", "hem": hem, "neck": neck}
    if slot == "bottom":
        return {"rise": "mid", "waist": "elastic" if cat in _ELASTIC_BOTTOMS else "belted"}
    if slot == "outer":
        return {"length": "long" if cat in _LONG_OUTERS else "cropped" if cat in _CROPPED_OUTERS else "regular"}
    return {}


def shape(item):
    return {**shape_defaults(item), **{k: v for k, v in (item.get("shape") or {}).items() if k != "guess"}}


def is_mid(item):
    """다른 아우터 안에 받쳐 입을 수 있는 아우터인지(가디건·베스트·블레이저·이너 다운)."""
    return item.get("slot") == "outer" and item.get("mid", item.get("category") in _MID_OUTERS)


def is_sample(item):
    """사진이 없는 옷은 실제 옷을 등록하기 전에 넣어 둔 샘플입니다."""
    return not item.get("photo")


def fabric(item, fabrics):
    """옷의 소재 속성: 직조 사전의 표면·조직 크기에 옷의 무게감과 덮어쓴 값을 합칩니다. 없으면 None."""
    fb = item.get("fabric")
    if not fb or fb.get("weave") not in fabrics:
        return None
    base = fabrics[fb["weave"]]
    return {"weave": fb["weave"], "label": base["label"], "surface": base["surface"],
            "scale": fb.get("scale", base["scale"]), "weight": fb.get("weight")}


@dataclass
class Closet:
    items: list      # 옷 dict 목록. 각 옷에 계산된 "moods" 키가 추가됩니다.
    brands: dict
    moods: dict
    mood_pairs: dict  # {"good": {frozenset, ...}, "clash": {frozenset, ...}}
    colors: dict
    fabrics: dict    # 직조 사전 (fabrics.yaml)
    tpo: dict
    scoring: dict


def _read(data_dir, name):
    return yaml.safe_load((Path(data_dir) / name).read_text(encoding="utf-8"))


def load(data_dir=DATA_DIR):
    moods_file = _read(data_dir, "moods.yaml")
    brands = _read(data_dir, "brands.yaml")["brands"]
    items = _read(data_dir, "wardrobe.yaml")["items"]
    for it in items:
        # 무드 결정 순서: 옷의 mood_override → 브랜드 moods
        it["moods"] = list(it.get("mood_override")
                           or brands.get(it.get("brand"), {}).get("moods") or [])
    return Closet(
        items=items,
        brands=brands,
        moods=moods_file["moods"],
        mood_pairs={k: {frozenset(p) for p in moods_file["pairs"][k]} for k in ("good", "clash")},
        colors=_read(data_dir, "colors.yaml")["colors"],
        fabrics=_read(data_dir, "fabrics.yaml")["weaves"],
        tpo=_read(data_dir, "tpo.yaml")["tpo"],
        scoring=_read(data_dir, "scoring.yaml"),
    )


def out_of_use(it):
    """추천에 내지 않는 옷: 지금 안 맞거나(too_small), 수선 등으로 쉬는 옷(on_hold)."""
    return it.get("fits_now") == "too_small" or "on_hold" in it


def real_only(closet):
    """사진이 없는 샘플 옷을 전부 뺀 새 Closet. 원본은 그대로입니다."""
    return replace(closet, items=[it for it in closet.items if not is_sample(it)])


LABEL_KEYS = ("size", "model", "fit_name", "code", "season", "composition", "made_in", "fabric_from", "care")


def _check_label(label):
    """케어라벨: 사이즈·품번·부위별 혼용률(합 100)·생산국·세탁법."""
    if label is None:
        return []
    if not isinstance(label, dict):
        return ["label은 사전 형식"]
    errors = [f"label에 알 수 없는 칸 {k}" for k in label if k not in LABEL_KEYS]
    made_in = label.get("made_in")
    if made_in is not None and (not isinstance(made_in, str) or re.search(r"[A-Za-z]", made_in)):
        errors.append(f"label.made_in은 한글 국가명 (현재 {made_in!r})")
    comp = label.get("composition")
    if comp is not None and not isinstance(comp, dict):
        errors.append("label.composition은 부위별 사전")
        comp = {}
    for part, fibers in (comp or {}).items():
        where = f"label.composition.{part}"
        if part not in COMPOSITION_PARTS:
            errors.append(f"{where}: 알 수 없는 부위 {part} (쓸 수 있는 부위: {list(COMPOSITION_PARTS)})")
        if not isinstance(fibers, dict) or not fibers:
            errors.append(f"{where}: 섬유별 비율 사전이어야 함")
            continue
        for fiber, pct in fibers.items():
            if fiber in FIBER_ALIASES:
                errors.append(f"{where}: {fiber}는 {FIBER_ALIASES[fiber]}로 적음")
            if isinstance(pct, bool) or not isinstance(pct, (int, float)) or pct <= 0:
                errors.append(f"{where}.{fiber}: 혼용률은 0보다 큰 숫자 (현재 {pct!r})")
        if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in fibers.values()) \
                and abs(sum(fibers.values()) - 100) > 1e-6:
            errors.append(f"{where} 혼용률 합이 100이 아님")
    if "care" in label and not isinstance(label["care"], list):
        errors.append("label.care는 목록")
    return errors


def _check_source(src):
    """source: 사진과 라벨 값의 출처, 확인하지 못한 label 칸."""
    if not isinstance(src, dict):
        return ["source는 사전 형식"]
    errors = [f"source에 알 수 없는 칸 {k}" for k in src if k not in SOURCE_KEYS]
    if src.get("photo") not in SOURCE_PHOTO:
        errors.append(f"source.photo는 {list(SOURCE_PHOTO)} 중 하나")
    if src.get("label") not in SOURCE_LABEL:
        errors.append(f"source.label은 {list(SOURCE_LABEL)} 중 하나")
    unverified = src.get("unverified", [])
    if not isinstance(unverified, list) or any(u not in LABEL_KEYS for u in unverified):
        errors.append(f"source.unverified는 {list(LABEL_KEYS)} 중에서 고른 목록")
    return errors


def _check_shape(it, ids):
    """shape(모양), tuck(넣입 오버라이드), mid(받쳐 입는 아우터), setup_with(셋업 짝)."""
    errors = []
    fields = SHAPE_FIELDS.get(it["slot"], {}) if _in(it.get("slot"), SHAPE_FIELDS) else {}
    sh = it.get("shape")
    if sh is not None:
        if not fields or not isinstance(sh, dict):
            return ["shape는 상의·하의·아우터의 사전"]
        for k, v in sh.items():
            if k == "guess":
                if not isinstance(v, list):
                    errors.append("shape.guess는 목록")
                else:
                    errors += [f"shape.guess에 알 수 없는 칸 {g}" for g in v if not _in(g, fields)]
            elif k not in fields:
                errors.append(f"shape에 알 수 없는 칸 {k}")
            elif not _in(v, fields[k]):
                errors.append(f"shape.{k}는 {list(fields[k])} 중 하나")
    if "tuck" in it and (it.get("slot") != "top" or not _in(it["tuck"], TUCK_OVERRIDES)):
        errors.append(f"tuck은 상의에만, {list(TUCK_OVERRIDES)} 중 하나")
    if "mid" in it and (it.get("slot") != "outer" or not isinstance(it["mid"], bool)):
        errors.append("mid는 아우터에만, true 또는 false")
    if "mid_only" in it and not isinstance(it["mid_only"], bool):
        errors.append("mid_only는 true 또는 false")
    if "easy_only" in it and not isinstance(it["easy_only"], bool):
        errors.append("easy_only는 true 또는 false")
    if "on_hold" in it and not (isinstance(it["on_hold"], str) and it["on_hold"].strip()):
        errors.append("on_hold는 추천에서 쉬는 까닭(글)")
    if "setup_with" in it:
        mate = ids.get(it["setup_with"]) if isinstance(it["setup_with"], str) else None
        if not mate or mate.get("setup_with") != it.get("id"):
            errors.append("setup_with는 서로를 가리키는 짝이어야 함")
    return errors


def _check_fabric(fb, weaves):
    """fabric(소재 속성): 직조, 무게감 1~3, 조직 크기 덮어쓰기."""
    if fb is None:
        return []
    if not isinstance(fb, dict):
        return ["fabric은 사전 형식"]
    errors = [f"fabric에 알 수 없는 칸 {k}" for k in fb if k not in FABRIC_KEYS]
    if not _in(fb.get("weave"), weaves):
        errors.append(f"fabric.weave {fb.get('weave')}는 fabrics.yaml에 없음")
    w = fb.get("weight")
    if not (isinstance(w, int) and not isinstance(w, bool) and 1 <= w <= 3):
        errors.append("fabric.weight는 1~3 정수")
    if "scale" in fb and not _in(fb["scale"], SCALES):
        errors.append(f"fabric.scale은 {list(SCALES)} 중 하나")
    guess = fb.get("guess") or []
    if not isinstance(guess, list):
        errors.append("fabric.guess는 목록")
    else:
        errors += [f"fabric.guess에 알 수 없는 칸 {g}" for g in guess if g not in ("weave", "weight", "scale")]
    return errors


def _in(v, options):
    """v in options. 목록·사전 같은 안 해시되는 값이 와도 예외 대신 False."""
    try:
        return v in options
    except TypeError:
        return False


def _is_range(v):
    return (isinstance(v, list) and len(v) == 2
            and all(isinstance(x, int) and 1 <= x <= 5 for x in v) and v[0] <= v[1])


def _is_level(v):
    return isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 5


def validate(data_dir=DATA_DIR, assets_dir=ASSETS_DIR):
    """문제 목록을 돌려줍니다. 빈 목록이면 정상입니다. assets_dir은 사진 폴더(web/assets)."""
    errors = []
    moods_file = _read(data_dir, "moods.yaml")
    moods = set(moods_file["moods"])
    colors = set(_read(data_dir, "colors.yaml")["colors"])
    brands = _read(data_dir, "brands.yaml")["brands"]
    items = _read(data_dir, "wardrobe.yaml")["items"]
    weaves = _read(data_dir, "fabrics.yaml")["weaves"]

    for key, w in weaves.items():
        if not w.get("label") or w.get("surface") not in SURFACES or w.get("scale") not in SCALES:
            errors.append(f"fabrics.{key}: label, surface {list(SURFACES)}, scale {list(SCALES)} 필요")

    for kind in ("good", "clash"):
        for pair in moods_file["pairs"][kind]:
            errors += [f"moods.pairs.{kind}: 알 수 없는 무드 {m}" for m in pair if m not in moods]

    for key, tpo in _read(data_dir, "tpo.yaml")["tpo"].items():
        if not _is_range(tpo.get("formality")):
            errors.append(f"tpo.{key}: formality는 [최소, 최대] (1~5)")
        elif "target" in tpo and not tpo["formality"][0] <= tpo["target"] <= tpo["formality"][1]:
            errors.append(f"tpo.{key}: target은 formality 범위 안")

    for key, b in brands.items():
        where = f"brands.{key}"
        bm = b.get("moods") or []
        if not 1 <= len(bm) <= 3:
            errors.append(f"{where}: moods는 1~3개")
        errors += [f"{where}: 알 수 없는 무드 {m}" for m in bm if m not in moods]
        if not _is_range(b.get("formality")):
            errors.append(f"{where}: formality는 [최소, 최대] (1~5)")
        if b.get("silhouette") not in SILHOUETTES:
            errors.append(f"{where}: silhouette는 {list(SILHOUETTES)} 중 하나")

    seen = set()
    items = items if isinstance(items, list) else []
    ids = {it["id"]: it for it in items if isinstance(it, dict) and isinstance(it.get("id"), str)}
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            errors.append(f"items[{i}]: 옷은 사전 형식")
            continue
        where = f"items[{i}] {it.get('id', '?')}"
        wearable = it.get("slot") != "accessory"
        required = REQUIRED + (REQUIRED_WEARABLE if wearable else ())
        errors += [f"{where}: {f} 누락" for f in required if f not in it]
        errors += [f"{where}: 알 수 없는 칸 {k}" for k in it if k not in ITEM_KEYS]
        iid = str(it.get("id", ""))
        if not re.fullmatch(r"[a-z]+-\d{3}", iid):
            errors.append(f"{where}: id 형식은 <접두어>-<세 자리 숫자>")
        elif _in(it.get("slot"), ID_PREFIX) and iid.split("-")[0] != ID_PREFIX[it["slot"]]:
            errors.append(f"{where}: id 접두어는 {ID_PREFIX[it['slot']]} (slot {it['slot']})")
        if "category" in it and not _in(it["category"], KIND):
            errors.append(f"{where}: 알 수 없는 category {it['category']} (labels.KIND에 없음)")
        if not is_sample(it):   # 실제 옷은 출처와 소재 속성이 필수
            errors += [f"{where}: {f} 누락" for f in ("source", "fabric") if f not in it]
        if "source" in it:
            errors += [f"{where}: {e}" for e in _check_source(it["source"])]
        src = it.get("source")
        if not is_sample(it) and isinstance(src, dict) and _in(src.get("label"), SOURCE_LABEL):
            has_label = bool(it.get("label"))
            if src["label"] == "none" and "label" in it:
                errors.append(f"{where}: source.label이 none이면 label 칸이 없어야 함")
            elif src["label"] != "none" and not has_label:
                errors.append(f"{where}: label 칸이 비어 있음 (source.label이 none이 아니면 라벨 내용 필요)")
        if isinstance(it.get("id"), str):
            if it["id"] in seen:
                errors.append(f"{where}: id 중복")
            seen.add(it["id"])
        if it.get("slot") not in SLOTS:
            errors.append(f"{where}: slot은 {list(SLOTS)} 중 하나")
        if "fit" in it and it["fit"] not in FITS:
            errors.append(f"{where}: fit은 {list(FITS)} 중 하나")
        if "fits_now" in it and (not wearable or it["fits_now"] not in FITS_NOW):
            errors.append(f"{where}: fits_now는 {list(FITS_NOW)} 중 하나 (맞는 옷은 칸을 비움)")
        if "pattern" in it and it["pattern"] not in PATTERNS:
            errors.append(f"{where}: pattern은 {list(PATTERNS)} 중 하나")
        if "material" in it and it["material"] not in MATERIALS:
            errors.append(f"{where}: material은 {list(MATERIALS)} 중 하나")
        if "photo" in it and not (Path(assets_dir) / str(it["photo"])).is_file():
            errors.append(f"{where}: web/assets/{it['photo']} 사진이 없음")
        errors += [f"{where}: {e}" for e in _check_label(it.get("label"))]
        errors += [f"{where}: {e}" for e in _check_shape(it, ids)]
        errors += [f"{where}: {e}" for e in _check_fabric(it.get("fabric"), weaves)]
        for f in ("formality", "warmth"):
            if f in it and not _is_level(it[f]):
                errors.append(f"{where}: {f}는 1~5 정수")
        c = it.get("color") or {}
        if "color" in it and not isinstance(c, dict):
            errors.append(f"{where}: color는 사전 형식 (primary, tone)")
        elif "color" in it:
            if "primary" not in c:
                errors.append(f"{where}: color.primary 누락")
            errors += [f"{where}: 알 수 없는 색 {c[f]}"
                       for f in ("primary", "secondary") if f in c and not _in(c[f], colors)]
            if c.get("tone") not in TONES:
                errors.append(f"{where}: color.tone은 {list(TONES)} 중 하나")
            if "secondary_hidden" in c and (c["secondary_hidden"] is not True or "secondary" not in c):
                errors.append(f"{where}: color.secondary_hidden은 secondary가 있을 때 true만")
        brand = it.get("brand")
        if brand is not None and not _in(brand, brands):
            errors.append(f"{where}: brands.yaml에 없는 브랜드 {brand}")
        override = it.get("mood_override")
        if override is not None and not isinstance(override, list):
            errors.append(f"{where}: mood_override는 목록")
        elif override is not None:
            errors += [f"{where}: 알 수 없는 무드 {m}" for m in override if not _in(m, moods)]
        if brand is None and not override:
            errors.append(f"{where}: 브랜드가 없으면 mood_override 필요")

    items = [it for it in items if isinstance(it, dict)]
    used = {str(it["photo"]) for it in items if it.get("photo")}
    no_photo = {str(it["id"]): it for it in items if not it.get("photo") and it.get("id") is not None}
    clothes = Path(assets_dir) / "clothes"
    if clothes.is_dir():
        for f in sorted(clothes.iterdir()):
            if f.is_file() and f"clothes/{f.name}" not in used:
                if f.stem in no_photo:
                    errors.append(f"{f.stem}: photo 칸이 빠져 샘플로 취급됩니다 (web/assets/clothes/{f.name} 있음)")
                else:
                    errors.append(f"web/assets/clothes/{f.name}: 어느 옷의 photo도 아닌 사진")
    return errors
