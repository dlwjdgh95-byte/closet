# closet

그날의 TPO(출퇴근, 친목모임, 데이트)와 날씨에 맞춰, 옷장에 있는 옷을 밸런스 있게 조합해 추천하는 개인용 시스템입니다. 처음 보는 사람은 [docs/process.md](docs/process.md)부터 읽습니다. 옷 등록부터 아침 알림까지의 전체 과정과 새 옷 등록 체크리스트가 있습니다.

```
pip install -r requirements.txt
python3 -m closet --tpo commute --temp 8
```

## 현재 상태

- 옷장은 **사진으로 등록한 실제 옷**입니다. 개수는 아래 명령으로 셉니다(2026-12-24 기준 125벌: 아우터 33, 상의 47, 하의 42, 액세서리 3).
  ```
  python3 -c "from closet import data; c = data.real_only(data.load()); print(len(c.items))"
  ```
- `data/wardrobe.yaml`에는 사진이 없는 샘플 옷이 남아 있지만 테스트용입니다. 추천·페이지·카드·CLI는 기본으로 샘플을 걸러 냅니다(CLI에서만 `--with-samples`로 포함).
- 실제 신발이 아직 등록되지 않아 코디에 신발이 없습니다.
- 입은 옷은 오늘의 착장에서 "이 조합으로 결정"을 누른 날만 남습니다. 아직 없는 것은 [docs/process.md](docs/process.md) 끝에 있습니다.

## 화면 세 개

| 화면 | 만드는 명령 | 용도 |
|---|---|---|
| 옷장 페이지 | `scripts/build_page.py` | TPO·기온·비를 고르면(날씨 커넥터가 있으면 자동) 옷장이 열리고 순위대로 코디를 보여 줍니다. |
| 착용 체크 | `scripts/build_check.py` | 옷마다 지금 몸에 맞는지(맞음/끼임/안 맞음)와 넣입 전용 셔츠를 누릅니다. 결과는 `apply_checks.py`로 옷장에 반영합니다. |
| 오늘의 착장 | `scripts/daily_card.py` | 전날 밤 예약 작업이 내일 날씨에 맞춘 휴대폰용 페이지(오늘의 한 벌, 옷을 찾아 고르면 나오는 조합)와 아침 알림을 만듭니다. |

## 명령

모두 repo 루트에서 실행합니다. 출력 경로를 받는 명령은 시험할 때 `/tmp` 아래로 줍니다.

| 명령 | 하는 일 |
|---|---|
| `python3 scripts/validate.py` | 옷장 데이터 전체의 형식을 검증합니다(옷 id, 브랜드, 출처, 혼용률, 사진 파일 등). |
| `python3 -m unittest discover tests` | 테스트를 돌립니다(약 3분). |
| `python3 scripts/sync.py` | 검증 → 코디 프리셋 → 착용 체크 페이지 → 옷장 페이지를 차례로 만들고, 다시 게시할 페이지를 알려 줍니다. 옷장을 바꾼 뒤 이것을 돌립니다. |
| `python3 scripts/build_presets.py` | 날씨·기온 구간별 코디 프리셋(`data/presets.json`)을 만듭니다. 매일 카드와 '이 옷으로 입기'가 여기서 꺼냅니다. |
| `python3 scripts/build_page.py --standalone [출력 경로]` | 옷장 페이지(`web/dist/closet.html`)를 만듭니다. |
| `python3 scripts/build_check.py [출력 경로]` | 착용 체크 페이지(`web/dist/check.html`)를 만듭니다. |
| `python3 scripts/apply_checks.py <폴더> [--write]` | 내려받은 체크 결과(옷마다 JSON)를 옷장에 반영합니다. `--write`가 없으면 미리보기만 합니다. |
| `python3 scripts/daily_card.py --date YYYY-MM-DD --day-feel .. --night-feel .. --day-rain .. --night-rain ..` | 그날의 코디 카드·페이지·알림을 만듭니다. `--date`는 필수, 날씨를 못 받았으면 날씨 인자 대신 `--failed "사유"`. |
| `python3 scripts/cutout.py <사진> <옷 id> ...` | 사진 배경을 지워 `web/assets/clothes/<옷 id>.webp`를 만듭니다(`rembg` 필요). |
| `python3 scripts/curate.py [--try 새옷.yaml]` | 옷장의 빈틈을 세고, 살까 하는 옷을 가상으로 넣어 봅니다. |
| `python3 scripts/find_products.py --words .. --color ..` | 매장들의 공개 상품 목록에서 재고가 있는 후보를 찾습니다. |
| `python3 scripts/build_magazine.py <호 폴더> <출력 폴더>` | 큐레이션 잡지 한 호를 페이지로 만듭니다. |
| `python3 -m closet --tpo commute --temp 8` | 터미널에서 코디를 추천합니다. `--tpo`는 `commute`/`social`/`date`, `--rain`, `--json`, `--prompt`, `-n`(1~50), `--with-samples`. |

## 문서

- [docs/process.md](docs/process.md): 전체 과정, 새 옷 등록 체크리스트, 체크 반영, 날씨 규칙, 매일 밤 흐름
- [docs/routines.md](docs/routines.md): 밤·아침·매달 예약 작업이 그대로 따르는 할 일
- [docs/curation.md](docs/curation.md): 새 옷 제안(매달 한 호, "이거 살까?"에 답하는 기준)
- [docs/data-model.md](docs/data-model.md): 옷·브랜드 데이터 구조
- [docs/recommendation.md](docs/recommendation.md): 추천 로직과 실행 방법
- 옷장 사진·영상: `web/assets/` (바꿀 때 규칙은 [docs/recommendation.md](docs/recommendation.md)의 "옷장 페이지")
