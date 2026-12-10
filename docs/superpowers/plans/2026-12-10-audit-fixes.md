# 전수 검수 결함 수정 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Each task is TDD: write the failing test, see it fail, implement, see it pass, commit.

**Goal:** 12-10 전수 검수에서 나온 P0 2건·P1 19건(과 손쉬운 P2)을 고쳐, 옷 등록부터 아침 알림까지가 한 줄로 이어지고 세 화면이 같은 말을 쓰게 한다.

**Architecture:** 화면·스크립트마다 따로 있던 판단(실제 옷 거르기, 날씨 읽기, 낱말)을 `closet/` 패키지 한 곳으로 모으고, 손으로 잇던 단계(검증, 체크 반영, 페이지 재빌드)에 확인 장치를 둔다. 추천 점수 규칙은 건드리지 않는다.

**Tech Stack:** Python 3 표준 라이브러리 + PyYAML, unittest, 단일 HTML 페이지(바닐라 JS), Playwright(화면 확인).

**Spec:** https://claude.ai/artifact/N2L1ysRkDuXqyFmTfMVFLL (결함 번호 P0-1 … P2-12는 이 문서 기준)

## Global Constraints

- 추천 점수(색·격식·핏·소재·무드)와 날씨 필터의 결과를 바꾸지 않는다. 단, 샘플 옷 제외와 출퇴근 비 기준(낮·밤 중 큰 값)은 의도된 변경.
- 실제 옷 데이터(`data/wardrobe.yaml`, `web/assets/clothes/`)는 Task 1·2만 고친다. 다른 Task의 테스트는 메모리 안에서 옷을 만들어 쓰고 yaml 상태에 기대지 않는다.
- `/mnt/project-files/` 에는 아무것도 쓰지 않는다. 스크립트 실행은 `--out /tmp/...`.
- 근거 없는 라벨 값은 추정해 채우지 않는다. 모르면 칸을 비우고 `source.unverified`에 적는다.
- 사용자 표기: "넣입/빼입"(반넣입 없음), "이너 다운", 브랜드는 `brands.yaml`의 name(소문자) 그대로, 기온 단위 `℃`, 옷 꼬리표는 "종류: 브랜드".
- 카키와 올리브는 다른 색. 긴 셔츠는 넣입 전용.
- 커밋은 Task마다. 강제 푸시 금지. 테스트: `python3 -m unittest discover tests` (약 160초), 검증: `python3 scripts/validate.py`.

## Review Focus

1. 체크 폴더가 비었거나 일부만 내려받았을 때 → 받은 옷만 바뀌고 나머지는 그대로 (Task 3).
2. 라벨 혼용률에 글자·빈 값이 들어왔을 때 → 멈추지 않고 오류 목록 (Task 4).
3. 실제 신발이 0켤레일 때 → 신발 없는 코디가 나오고 빈 결과가 아님 (Task 5).
4. 밤 작업이 날씨를 못 받았을 때 → 페이지와 알림에 실패가 보임, 어제 코디가 오늘 것처럼 남지 않음 (Task 7).
5. 옷장 페이지에서 날씨 커넥터가 없을 때 → 수동 조절로 그대로 동작 (Task 8).

---

## 공유 인터페이스 (모든 Task가 따르는 이름)

`data/wardrobe.yaml` 옷 항목에 새 칸:

```yaml
source:                     # 실제 옷(photo 있는 옷)에 필수
  photo: own | online       # 누끼 사진이 본인 사진인지, 온라인 상품 사진인지
  label: label | online | user | sibling | none
                            # 라벨 값의 주된 출처: 라벨 사진 / 온라인 상품 정보 / 사용자가 말로 알려 줌 / 같은 모델 다른 옷의 라벨 / 라벨 정보 없음
  unverified: [made_in, composition]   # 선택. 근거를 확인하지 못한 label 칸 이름 (LABEL_KEYS 중에서)
fits_now: tight | too_small | unchecked   # unchecked = 아직 착용 체크를 안 한 새 옷. 추천에서는 맞는 옷과 같게 다룸
```

`closet/data.py`:

```python
FITS_NOW = ("tight", "too_small", "unchecked")
SOURCE_PHOTO = ("own", "online")
SOURCE_LABEL = ("label", "online", "user", "sibling", "none")
FIBER_ALIASES = {"polyamide": "nylon", "spandex": "polyurethane", "elastane": "polyurethane", "viscose": "rayon"}
COMPOSITION_PARTS = ("shell", "lining", "sleeve_lining", "pocket_lining", "knee_lining", "fill", "rib",
                     "trim", "cuffs", "patch", "contrasting_detail", "button", "attached_fabric")
ITEM_KEYS = ("id", "name", "slot", "category", "brand", "color", "formality", "warmth", "fit", "fits_now",
             "pattern", "material", "fabric", "shape", "tuck", "mid", "mid_only", "setup_with",
             "mood_override", "photo", "label", "source", "notes")
ID_PREFIX = {"outer": "outer", "top": "top", "bottom": "bottom", "shoes": "shoes", "accessory": "acc"}
def real_only(closet: Closet) -> Closet   # 사진 없는 샘플 옷을 전부 뺀 새 Closet (원본은 그대로)
```

`closet/labels.py` (새 파일, 화면에 나가는 낱말의 유일한 정의):

```python
KIND: dict[str, str]            # category → 한글. web/template.html의 KIND 42개를 옮김
SLOT_LABELS = {"outer": "아우터", "mid": "아우터 안에", "top": "상의", "inner": "니트 안 셔츠",
               "bottom": "하의", "shoes": "신발", "accessory": "액세서리"}
TUCK_LABELS = {"tucked": "넣입", "untucked": "빼입"}
TUCK_ONLY = "넣입 전용"
DEGREE = "℃"
def kind(item) -> str                     # KIND[category], 없으면 category
def tag(item, brands) -> str              # "자켓: aspesi"
```

`closet/weather.py`:

```python
def conditions(rules: dict, tpo: str, date: datetime.date, w: dict, rain_probability: float = 50) -> tuple[float, bool]
# w = {"day_feel", "night_feel", "day_rain", "night_rain"}; rules = data/weather.yaml 의 rules
def rain_chance(w: dict) -> float         # 알림·화면에 보이는 비 확률 = max(day_rain, night_rain)
```

`data/weather.yaml`:

```yaml
rules:
  commute: {temp: avg, rain: any}      # 출근은 낮, 퇴근은 밤
  evening: {temp: night, rain: night}  # 평일 친목·데이트(퇴근 뒤)
  weekend: {temp: avg, rain: any}      # 주말 친목·데이트
```

`data/scoring.yaml`:

```yaml
daily:
  history_days: 7      # 최근 며칠 추천한 옷을 미룸
  skip_days: 1         # 어제 카드 옷은 아예 뺌
  layered_share: 0.5   # 겹쳐 입는 코디는 카드의 절반까지(최소 1개)
  accessory_max: 2
  keep_days: 30
```

---

## 실행 순서

- 1차(동시, 서로 다른 파일): Task 1, Task 2, Task 3+4
- 2차(차례로): Task 5 → Task 6+7 → Task 8+9 → Task 10

### Task 1: 옷 데이터 바로잡기 (P0-1, P1-11, P1-12, P1-13, P2-1, P2-2)

**Files:** Modify `data/wardrobe.yaml`, `docs/data-model.md`(칸 설명만). Test 없음(데이터). 검증은 Task 4의 validate가 맡음.

- [ ] top-041·042·043에 `photo: clothes/top-04X.webp` 연결, notes의 "사진이 전달되지 않아 누끼 없음" 문구 삭제. `fits_now: unchecked`.
- [ ] 착용 체크가 마지막으로 반영된 커밋(`git log -S"fits_now" -- data/wardrobe.yaml`) 뒤에 추가된 실제 옷에도 `fits_now: unchecked`.
- [ ] 실제 옷 전부에 `source` 칸. notes 문장을 읽어 분류하고, 문장으로 판단이 안 서면 `label: none` 이 아니라 해당 칸을 `unverified`에. notes 원문은 지우지 않음.
- [ ] `made_in`을 한글 국가명으로(China→중국, Italy→이탈리아, Vietnam→베트남, Japan→일본, Romania→루마니아, Scotland→스코틀랜드). 섬유명은 `FIBER_ALIASES`대로, 혼용 부위명은 `COMPOSITION_PARTS`로(`lining_sleeve`→`sleeve_lining`, `lining_body`→`lining`; 같은 옷에 `lining`이 이미 있으면 그대로 두고 보고).
- [ ] 사진을 직접 보고 고침: bottom-034 색(navy→indigo 여부), top-024(바탕색/줄무늬색), bottom-045(이름 "그레이시 카키" vs charcoal). 확신이 없으면 고치지 않고 보고.
- [ ] `docs/data-model.md`: `source`, `fits_now: unchecked` 설명. "대표 소재 material" 규칙을 "옷의 성격을 정하는 겉감 섬유(울 혼방은 wool)"로.
- [ ] 바뀐 줄 수와 판단이 애매했던 옷 목록을 보고. Commit.

### Task 2: 누끼에 남은 옷걸이 지우기 (P1-19)

**Files:** Modify `web/assets/clothes/*.webp` 만.

- [ ] 121장을 회색 배경 연락지(contact sheet)로 만들어 옷걸이·배경 잔여가 있는 사진을 눈으로 고름.
- [ ] 고른 사진만: 알파 채널에서 옷 위쪽의 가는 고리·막대를 지움(위쪽 영역 한정, 최대 연결요소 유지). 옷깃이 깎이면 그 사진은 되돌림.
- [ ] 전후 연락지를 `/tmp/cutout-review/`에 저장하고 한 장씩 확인. 크기·파일명 그대로. Commit.

### Task 3: 체크 반영 도구를 안전하게 (P0-2)

**Files:** Modify `scripts/apply_checks.py`, `.gitignore`. Test `tests/test_apply_checks.py`(새 파일; 기존 test_recommend.py의 apply 테스트를 옮김).

**Interfaces:** `apply(checks: dict, text: str) -> tuple[str, list[str], list[str]]` — (새 본문, 바뀐 내용 줄 목록, 경고 목록). `main(argv) -> int`.

- [ ] 테스트: 폴더에 없는 옷은 한 글자도 안 바뀜 / `{"fit": "ok"}` → `fits_now` 칸 삭제(unchecked 포함) / `tight`·`no` → tight·too_small / `tuck: true`·`false` / 옷장에 없는 id → 경고 / 빈 dict → 변경 없음.
- [ ] CLI: `apply_checks.py <폴더> [--write]`. 기본은 미리보기(바뀔 내용만 출력, 파일 안 건드림). 폴더에 JSON이 0개면 종료코드 1. `--write`면 `data/wardrobe.yaml.bak`을 남기고 씀. 테스트는 임시 폴더의 가짜 옷장으로.
- [ ] `.gitignore`에 `*.bak`. Commit.

### Task 4: 검증 강화, 낱말 모듈, 반영 명령 (P1-10, P1-14, P1-18, P2-3, P2-9, P2-10)

**Files:** Modify `closet/data.py`, `closet/recommend.py`(unchecked 한 줄), `closet/__main__.py`(-n), `scripts/validate.py`, `tests/test_recommend.py`. Create `closet/labels.py`, `scripts/sync.py`, `requirements.txt`, `tests/test_validate.py`.

- [ ] `tests/test_validate.py`: 임시 data 폴더에 최소 옷장을 만들어 아래가 각각 오류로 잡히는지. 실제 옷인데 `source`/`fabric` 없음, `source` 값 오류, id 형식·접두어 불일치, 모르는 최상위 칸, 모르는 category, `FIBER_ALIASES`의 별칭 사용, 모르는 혼용 부위, `made_in`에 영문, 혼용률 값이 글자(멈추지 않고 오류), `mid_only`가 bool 아님, `web/assets/clothes`에 어느 옷도 가리키지 않는 사진, `fits_now: unchecked` 허용.
- [ ] `closet/data.py`에 위 검증과 `real_only`, 상수. `validate(data_dir, assets_dir=ASSETS_DIR)`로 사진 폴더를 주입 가능하게.
- [ ] `closet/labels.py`. `recommend.TUCK_LABELS`는 labels에서 가져옴.
- [ ] `fits_now: unchecked`는 추천에서 제외도 감점도 없음(테스트).
- [ ] `tests/test_recommend.py`: yaml의 현재 fits_now·tuck 상태에 기대는 테스트 3개(too_small 존재, tight 존재, top-024 tuck)를 메모리에서 값을 넣는 방식으로.
- [ ] CLI `-n`은 1~50만(argparse 오류).
- [ ] `scripts/sync.py`: validate → build_check → build_page --standalone 을 차례로, 하나라도 실패하면 멈춤. 끝에 "다시 게시할 페이지" 안내 출력.
- [ ] `requirements.txt`: pyyaml, pillow, rembg(누끼용, 선택 표시는 주석).
- [ ] Task 1이 합쳐지기 전에는 실제 옷장 검증이 실패할 수 있음(정상). Commit.

### Task 5: 실제 옷 거르기와 날씨를 한 곳으로 (P1-1, P1-2, P1-4, P1-5, P1-9, P2-7)

**Files:** Modify `closet/recommend.py`, `closet/weather.py`, `closet/__main__.py`, `scripts/build_page.py`, `scripts/daily_card.py`, `data/weather.yaml`, `data/scoring.yaml`, `web/template.html`(날씨 계산 JS만), tests.

- [ ] 테스트: 신발이 하나도 없는 옷장에서 `recommend`가 신발 없는 코디를 n개 돌려줌(빈 목록 아님).
- [ ] `build_page.py`·`daily_card.py`의 복사본 `real_only` 삭제, `data.real_only` 사용. CLI는 기본이 실제 옷만, `--with-samples`로 예전 동작.
- [ ] 테스트: `weather.conditions` — 평일 출퇴근 낮 30%·밤 80% → 비 / 평일 저녁 약속은 밤 체감·밤 비 / 주말은 평균·둘 중 하나 / `rain_chance` = 큰 값.
- [ ] `daily_card.plan`은 `conditions`를 부름. CLI의 Open-Meteo 경로도 체감 최고=낮, 최저=밤으로 바꿔 `conditions`를 거침.
- [ ] `build_page` payload의 `weather.rules`에 yaml 규칙을 싣고, `template.html`의 날씨 JS가 그 표를 해석(낮·밤 값 둘 다 사용, 고른 TPO와 요일에 따라). 커넥터가 없으면 지금처럼 수동.
- [ ] `daily_card.py` 상수(HISTORY_DAYS, SKIP_DAYS, MAX_LAYERED, ACC_MAX, KEEP_DAYS)를 `scoring.yaml`의 `daily`에서 읽음. 레이어드 상한 = `max(1, int(n * layered_share))`. 테스트의 "2개까지"를 이 규칙으로.
- [ ] `recommend.py` 안의 예비 기본값을 `scoring.yaml` 값과 같게.
- [ ] 격자 회귀: TPO 3 × 비 2 × 기온 17단계에서 실제 옷만으로 규칙 위반 0건, 샘플 옷 0개. Commit.

### Task 6+7: 매일 코디를 견고하게 (P1-6, P1-7, P1-8, P2-5, P2-6)

**Files:** Modify `scripts/daily_card.py`, `tests/test_daily_card.py`.

- [ ] `--date` 필수.
- [ ] `--failed "사유"`: 날씨 인자 없이 `--date`와 함께. 페이지에 "오늘 코디를 만들지 못했습니다"와 사유, 알림 txt에 "M/D 요일 · 코디를 만들지 못했습니다 · 사유". 기록(history)은 안 건드림.
- [ ] 쓰는 순서: json → history → page → 알림 → png. png 실패는 경고와 종료코드 3, 앞의 넷은 남음(테스트: `to_png`를 실패하게 바꿔치기).
- [ ] 페이지 `<title>`에 날짜("오늘의 착장 · 12/10 목요일"), 최상위 요소에 `data-date="2026-12-10"`.
- [ ] 카드 머리줄 = 알림·페이지와 같은 "최고 7℃ 최저 3℃ 비 91%" 다음에 체감. 단위는 전부 `labels.DEGREE`.
- [ ] 페이지 아래 문구 "전날 밤 예보 기준". 카드·페이지 옷 이름은 `word-break: keep-all`.
- [ ] docstring을 지금 동작(하루 2안)으로. Commit.

### Task 8: 화면 낱말 통일과 휴대폰 사용성 (P1-3, P1-15, P1-16)

**Files:** Modify `web/template.html`, `web/check.html`, `scripts/build_page.py`, `scripts/build_check.py`, `scripts/daily_card.py`(render만).

- [ ] 세 화면의 종류·슬롯·넣입 낱말을 `closet/labels.py`에서 주입. template.html·build_check.py의 KIND 사본 삭제. 오늘의 착장: 브랜드는 brands.yaml name 그대로, "넣입/빼입", 액세서리 칸은 종류(머플러), 옷 이름 줄은 유지.
- [ ] 옷장 페이지: 꼬리표는 "종류: 브랜드"만(넣입 표시 없음, 게시본과 같게). 조건을 바꿔도 열린 채로 코디만 바뀜. 닫힌 화면에 "옷장을 눌러 여세요", 열린 화면에 "다음 코디" 버튼. 글자 12px 이상, 주요 조작 44px 이상, 소리·비 줄 정렬.
- [ ] 게시본(FHmbByTPWCvCxvPd2EXYyS)과 template의 차이(애니메이션 시간, 영상 배속)를 게시본 값으로 맞춤.
- [ ] 착용 체크: 버튼 44px 이상, 저장 표시는 화면 아래 고정 토스트, "맞음"을 눌러도 `{fit: "ok"}`로 저장(문서를 지우지 않음), `unchecked` 옷은 "새 옷" 배지와 함께 구역 맨 위, 맨 위에 "다 고르면 Claude에게 '착용 체크 반영해줘'라고 말하면 옷장에 반영됩니다" 안내.
- [ ] Playwright 390×844로 세 화면: 가로 넘침 0, 글자 ≥12px, 주요 버튼 ≥44px, 콘솔 오류 0. 스크린샷 `/tmp/ui-after/`. Commit.

### Task 9: 문서 (P1-17)

**Files:** Modify `README.md`, `docs/data-model.md`, `docs/recommendation.md`. Create `docs/process.md`.

- [ ] `docs/process.md`: 등록 → 검증 → 착용 체크 → 반영 → 추천 → 매일 밤 → 아침 알림 상태도, 새 옷 등록 체크리스트(번호 규칙, 새 브랜드, 셋업 짝, 출처, sync), 날씨 규칙 표, 체크 결과 내려받는 법.
- [ ] README: 실제 옷 기준 현황, 전체 명령 목록. 낡은 문장(샘플 데이터, Open-Meteo 막힘, 레이어링 없음, 소재 점수 미사용, 5안) 수정. Commit.

### Task 10: 전체 확인

- [ ] `python3 scripts/validate.py`, 전체 테스트, `python3 scripts/sync.py`, daily_card 드라이런 3종(/tmp).
