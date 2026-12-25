# 새 옷 큐레이션

옷장의 빈틈을 찾아 실제로 살 수 있는 옷을 여러 벌 견주어 제안합니다. 두 가지로 돕니다(12-25 사용자 결정).

- **매달 한 번** 잡지처럼 넘겨 보는 새 호를 만듭니다. 예약 작업이 아래 "매달 새 호 만들기"를 따릅니다.
- **"이거 살까?"** 하고 물으면 바로 답합니다.

싸게 사는 곳을 찾는 일(최저가·핫딜)은 shopping 프로젝트 몫입니다. 여기서는 결제, 로그인, 장바구니 담기를 하지 않습니다.

## 도구

| 명령 | 하는 일 |
|---|---|
| `python3 scripts/curate.py` | 옷장 진단: 계절마다 좋은 조합 수, 칸마다 종류·색·명암 |
| `python3 scripts/curate.py --try 새옷.yaml` | 살까 하는 옷을 메모리에서만 넣어 봄: 느는 조합, 어울리는 가진 옷, 대신할 옷, 코디 세 벌 |
| `python3 scripts/find_products.py --words .. --color .. --not ..` | 공개된 상품 목록에서 재고가 있는 후보 찾기 |
| `python3 scripts/build_magazine.py ISSUE_DIR OUT_DIR` | 한 호를 페이지로 만듦 |

"좋은 조합"은 지금 편히 맞는 옷으로 만든 조합 가운데 점수가 위 20%에 드는 것입니다. 끼는 옷과 겹쳐 입기는 셈에서 뺍니다. 이 숫자는 순위를 정할 때 참고만 하고, 최종 판단은 아래 다섯 가지로 합니다. 신발과 머플러는 셈에 들지 않으니 눈으로 봅니다.

`--try`의 YAML은 옷장 데이터(docs/data-model.md)와 같은 칸을 씁니다.

```yaml
items:
  - name: 도톰한 에크루 니트
    slot: top            # outer | top | bottom
    category: knit
    color: { primary: ivory, tone: light }
    formality: 3
    fit: relaxed
    warmth: 4
    material: wool
    fabric: { weave: knit_mid, weight: 3 }
```

## 살지 말지 보는 다섯 가지

1. 대신할 옷이 옷장에 없는가. 지금 작아진 옷도 봅니다(감량하면 돌아옵니다).
2. 지금 편히 맞는 옷만으로 코디가 세 벌 나오는가.
3. 몸이 바뀌어도 입는가. 하의는 밴딩이나 조절 끈이 있는 것, 아우터와 니트는 넉넉한 것.
4. 두 달 안에 입을 계절인가. 아니면 살 때를 알려 줍니다.
5. 유행이 지나도 입을 옷인가.

## "이거 살까?"에 답하기

1. 받은 링크나 사진에서 색, 소재, 핏, 사이즈, 가격을 확인합니다. 못 읽으면 무엇을 못 읽었는지 말합니다.
2. 명세를 적어 `curate.py --try`를 돌립니다.
3. **사세요 / 기다리세요 / 사지 마세요** 가운데 하나로 먼저 답하고, 이유 한두 줄, 입을 코디 세 벌, 권하는 사이즈를 붙입니다.
4. 비슷한 옷이 여럿이면 더 나은 후보를 두세 벌 보여 주고 느낌이 어떻게 다른지 견줍니다.

## 매달 새 호 만들기

자료는 레포 밖 `/mnt/project-files/curation/YYYY-MM/`에 둡니다(상품 사진 저작권). 지난 호가 가장 좋은 본보기입니다.
메모리의 wardrobe-gap.md에서 지난 제안과 사용자의 답(샀다, 싫다)을 먼저 읽습니다. 산 옷과 싫다고 한 옷은 다시 내지 않습니다.

1. **진단**: `curate.py`. 새로 등록된 옷이 채운 빈틈을 봅니다.
2. **흐름**: 요즘 유행을 웹에서 찾아 두 곳 이상에서 겹치는 것만 씁니다. 옷장에 맞지 않는 유행은 싣지 않습니다.
3. **아이템 3~5개**: 진단과 유행이 만나는 곳을 `--try`로 견주어 고릅니다. 한 달 뒤가 아니라 지금부터 두 달 안에 입을 것이 먼저입니다. 새로 낼 것이 없으면 억지로 채우지 않습니다.
4. **실제 상품**: 아이템마다 3~5벌. `find_products.py`와 국내 매장에서 찾습니다. 재고, 가격, 소재는 상품 페이지에서 확인한 것만 적고, 안 적혀 있으면 안 적혀 있다고 씁니다. 가격대와 느낌이 서로 다른 것으로 고릅니다. 이름과 소재가 다른 옷(울 코트라는데 울이 없음)은 `flag`로 알립니다.
   - 국내에서 검색이 열린 곳: slowsteadyclub.com, www.eastlogue.com, www.etcseoul.com, www.heights-store.com, beslow.co.kr, unaffected.co.kr. `/product/search.html?keyword=`는 영어가 잘 나옵니다. 상품 페이지의 `option_stock_data`에서 `stock_number`가 0이면 품절입니다.
   - 막힌 곳(무신사, 29CM, 8division 등)은 뚫지 않습니다.
5. **사진**: 상품 앞모습과 착용 또는 소재 사진을 내려받아 눈으로 봅니다. 앞모습은 배경을 지워 `cut/`에(`rembg`, 모델 isnet-general-use), 나머지는 `photo/`에 둡니다.
6. **글**: `issue.json`을 씁니다. 후보는 느낌의 축(예: 반듯하게 → 투박하게)을 따라 놓고, 한 줄 느낌과 차이를 적습니다. 짧은 존댓말 문장으로 쓰고 점수나 내부 용어는 쓰지 않습니다. 아이템마다 "저라면" 하나를 고릅니다.
7. **만들기**: `build_magazine.py`. 휴대폰 폭(390px)으로 찍어 보고 넘치거나 깨진 곳이 없는지 확인합니다.
8. **게시**: 새 아티팩트로 만듭니다(지난 호는 그대로 둠). 게시 도구는 `/tmp` 파일을 못 올리니 OUT_DIR은 `/home/user` 아래로 합니다. 제목은 "내 옷장 큐레이션 YYYY년 M월호".

9. **상품 목록 넘기기**: 7에서 `products.csv`가 함께 생깁니다. 게시 알림에 이 파일을 붙이고, `message_coordinator`로 shopping 프로젝트에 넘겨 달라고 합니다(12-25 사용자 지시: 매달 목록을 넘기면 shopping이 판매처를 더 찾고 최저가를 지켜봄).

### 상품 목록(products.csv)

한 줄에 상품 하나이고, 칸 이름과 순서는 달마다 같습니다(`build_magazine.py`의 `BUY_COLUMNS`). 내용은 카드의 `buy`에 적습니다.

- `id`: `2026-12-01`처럼 호와 번호. 한번 정하면 바꾸지 않습니다. 다음 호에 같은 상품을 또 실어도 처음 번호를 씁니다.
- `size`: 맞는 사이즈를 판매처 표기 그대로. `size_in_stock`은 확인한 날 재고가 있던 사이즈.
- `sku`: 제조사 품번. 매장이 붙인 번호는 적지 않습니다.
- `list_price`, `price`, `currency`, `checked_on`: 상품 페이지에서 확인한 값. `other_urls`는 다른 판매처.
- `priority`: 1(지금) 2(할인 때) 3(나중). `watch: no`는 지켜볼 필요가 없는 옷.
- `max_price`, `used_ok`, `substitute_ok`: 사용자가 말한 적 있을 때만 적습니다. 모르는 값은 비웁니다.

### issue.json

`title`, `month`(2026-12), `issue`(표지의 호 이름), `headline`(줄 목록), `desc`, `cover`, `intro`, `notes`(목록), `cover_items`(`coat`·`knit`·`scarf`·`pants` 가운데 있는 것 → `cut` 이름), `sections`.

- 섹션: `id`, `title`, `verdict`, `lede`, `why`, `axis`(양 끝 두 말), `wall`(배경색), `on`(글자색), `cards`, `looks`, `pick`.
- 카드: `id`, `short`, `brand`, `name`, `feel`, `text`, `price`, `won`(원화 어림), `size`, `mat`, `shop`, `url`, `cut`(없으면 `main` 사진), `sub`, `crop`, `flag`, `buy`(위 상품 목록).
- 코디: `items`(가진 옷 id나 `cut` 이름. 순서는 머플러, 아우터, 상의, 하의), 머플러가 있으면 `scarf: 1`, `new`, `say`.
