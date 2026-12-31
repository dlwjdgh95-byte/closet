"""화면과 알림에 나가는 낱말의 유일한 정의. 화면·스크립트는 여기서 가져다 씁니다."""

# 옷 종류(category) -> 한글. web/template.html과 scripts/build_check.py의 KIND를 합친 것.
KIND = {
    "coat": "코트", "peacoat": "피코트", "padding": "패딩", "down": "다운", "jacket": "자켓", "bomber": "봄버",
    "blouson": "블루종", "blazer": "블레이저", "shell": "바람막이", "cardigan": "가디건", "vest": "베스트", "shirt": "셔츠",
    "knit": "니트", "sweatshirt": "맨투맨", "tshirt": "티셔츠", "hoodie": "후디", "polo": "피케 셔츠", "slacks": "슬랙스",
    "denim": "데님", "chino": "치노", "sweatpants": "스웨트팬츠", "workpants": "워크팬츠", "shorts": "쇼츠", "corduroy": "코듀로이",
    "trousers": "트라우저", "bedford": "베드포드 자켓", "loiter": "로이터 자켓", "fatigue": "퍼티그 팬츠", "carlyle": "칼라일 팬츠",
    "easypants": "이지팬츠", "alva": "알바 팬츠", "sylvian": "실비안 팬츠", "painter": "페인터 팬츠", "cargo": "카고",
    "derby": "더비", "sneakers": "스니커즈", "boots": "부츠", "loafer": "로퍼", "sandals": "샌들", "muffler": "머플러",
    "bag": "가방", "cap": "모자",
}

# '이 옷으로 입기'에서 옷을 묶어 보여 주는 분류(위에서부터 차례로). 여기에 없는 종류는 OTHER_GROUP에 들어갑니다.
GROUPS = (
    ("코트·패딩", ("coat", "peacoat", "padding", "down")),
    ("자켓", ("jacket", "bedford", "loiter", "bomber", "blouson", "shell")),
    ("블레이저", ("blazer",)),
    ("가디건·베스트", ("cardigan", "vest")),
    ("니트", ("knit",)),
    ("셔츠", ("shirt", "polo")),
    ("맨투맨·티셔츠", ("sweatshirt", "hoodie", "tshirt")),
    ("슬랙스", ("slacks", "trousers")),
    ("데님", ("denim",)),
    ("치노·워크 팬츠", ("chino", "fatigue", "painter", "workpants", "cargo", "corduroy")),
    ("이지 팬츠", ("alva", "easypants", "carlyle", "sylvian", "sweatpants", "shorts")),
)
OTHER_GROUP = "그 밖"


def group(item):
    """옷이 드는 분류 이름."""
    return next((name for name, cats in GROUPS if item.get("category") in cats), OTHER_GROUP)


# '이 옷으로 입기'에서 색으로 고르는 단추(차례대로). 옷의 대표 색(color.primary)으로 묶습니다. 카키는 올리브와 다른 색입니다(사용자 지시).
COLOR_CHIPS = (
    ("블랙", ("black",)),
    ("그레이", ("gray", "charcoal")),
    ("화이트", ("white", "ivory")),
    ("베이지", ("beige", "khaki")),
    ("브라운", ("brown",)),
    ("네이비", ("navy", "indigo")),
    ("블루", ("blue", "skyblue")),
    ("올리브", ("olive", "green")),
    ("옐로", ("yellow", "orange")),
    ("레드", ("red", "burgundy", "pink", "purple")),
)


def color_chip(item):
    """옷이 드는 색 단추 이름."""
    primary = (item.get("color") or {}).get("primary")
    return next((name for name, keys in COLOR_CHIPS if primary in keys), "")


SLOT_LABELS = {"outer": "아우터", "mid": "아우터 안에", "top": "상의", "inner": "니트 안 셔츠",
               "bottom": "하의", "shoes": "신발", "accessory": "액세서리"}
TUCK_LABELS = {"tucked": "넣입", "untucked": "빼입"}   # 반넣입은 쓰지 않음(사용자 지시)
TUCK_ONLY = "넣입 전용"
DEGREE = "℃"
WEEKDAYS = "월화수목금토일"


def kind(item):
    """옷 종류의 한글 이름. 사전에 없으면 category 그대로."""
    return KIND.get(item.get("category"), item.get("category", ""))


def brand_name(item, brands):
    """브랜드의 화면 이름. brands(brands.yaml)에 없으면 적힌 그대로, 브랜드가 없는 옷은 빈 글."""
    key = item.get("brand") or ""
    return brands.get(key, {}).get("name", key)


def deg(x):
    """반올림(0.5는 올림)하고 -0은 0으로."""
    n = int(abs(x) + 0.5)
    return n if x >= 0 or n == 0 else -n
