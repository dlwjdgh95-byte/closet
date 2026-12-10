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

SLOT_LABELS = {"outer": "아우터", "mid": "아우터 안에", "top": "상의", "inner": "니트 안 셔츠",
               "bottom": "하의", "shoes": "신발", "accessory": "액세서리"}
TUCK_LABELS = {"tucked": "넣입", "untucked": "빼입"}   # 반넣입은 쓰지 않음(사용자 지시)
TUCK_ONLY = "넣입 전용"
DEGREE = "℃"


def kind(item):
    """옷 종류의 한글 이름. 사전에 없으면 category 그대로."""
    return KIND.get(item.get("category"), item.get("category", ""))


def tag(item, brands):
    """옷 꼬리표: "종류: 브랜드" (브랜드 이름은 brands.yaml의 name 그대로). 브랜드가 없으면 종류만."""
    brand = item.get("brand")
    if not brand:
        return kind(item)
    return f"{kind(item)}: {brands.get(brand, {}).get('name', brand)}"
