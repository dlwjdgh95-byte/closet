# 옷 데이터 구조

옷을 **슬롯(어디에 입는가) × 속성(어떤 옷인가)** 으로 분류하고, 브랜드의 관점은 별도 브랜드 프로필로 관리합니다.

## 파일 구성

| 파일 | 내용 |
|---|---|
| `data/wardrobe.yaml` | 옷 목록 (한 벌에 한 항목) |
| `data/brands.yaml` | 브랜드 프로필 (무드, 기본 격식, 실루엣 성향, 관점) |
| `data/moods.yaml` | 무드 태그 사전과 무드 간 궁합 |
| `data/colors.yaml` | 색 사전 (기본색 여부, 색 계열, 화면용 색상값) |
| `data/fabrics.yaml` | 직조 사전 (표면 느낌, 조직감 크기) |
| `data/tpo.yaml` | TPO별 허용 격식 범위와 목표 격식 |
| `data/scoring.yaml` | 날씨 필터 규칙, 밸런스 점수 가중치, 매일 카드(`daily`) 설정 ([추천 로직](recommendation.md)) |
| `data/degrees.yaml` | 옷 종류가 몸 부위마다 더하는 두께와, 두께를 쾌적한 기온으로 바꾸는 식. 오늘의 착장에서 저장된 조합을 그날 기온에 맞출 때 씀(바꿔도 프리셋은 그대로) |
| `data/weather.yaml` | 날씨 조회 장소와, 낮·밤 예보에서 기온과 비를 고르는 규칙 ([전체 과정](process.md)의 날씨 규칙) |
| `closet/data.py` | 파일 읽기, 형식 검증(`validate`), 실제 옷 거르기(`real_only`), 허용 값 상수 |
| `closet/degrees.py` | 옷차림이 버티는 기온과 더워지는 기온, 그날 기온에 맞는지와 그 한마디("오늘 딱 좋아요") |
| `closet/dress.py` | 저장된 조합을 그날 아침·저녁 기온에 맞춰 고쳐 입히기: 필요 없는 겹은 빼고, 모자라면 한 겹 더하고, 맞는 것만 남김 |
| `closet/labels.py` | 화면·알림에 나가는 낱말(옷 종류 한글 이름, 슬롯 이름, 넣입/빼입, ℃, 브랜드 이름)의 유일한 정의 |
| `closet/weather.py` | 낮·밤 예보에서 기온과 비를 정하는 규칙, 아침에 착장을 다시 만들 만큼 예보가 바뀌었는지 |
| `closet/choose.py` | 오늘의 착장에 올릴 것 고르기(상황별 코디, '이 옷으로 입기'의 조합, 오늘의 한 벌) |
| `closet/records.py` | 오늘의 착장이 남기는 기록(보여 준 코디, 입은 옷, 오늘의 한 벌, 날짜별 파일) 읽고 쓰기 |
| `closet/today.py` | '오늘의 착장' 페이지와 알림에 나가는 글·데이터·화면. 모양과 움직임은 `web/today.css`, `web/today.js` |
| `closet/web.py` | 페이지에 데이터와 사진을 넣는 일(세 페이지 공통) |
| `scripts/validate.py` | 위 파일들의 형식 검증 |
| `scripts/sync.py` | 검증 → 착용 체크 페이지 → 옷장 페이지를 차례로 만듦 |
| `scripts/build_page.py` | 옷장 페이지 만들기 |
| `scripts/build_check.py` | 착용 체크 페이지 만들기 |
| `scripts/apply_checks.py` | 착용 체크 결과를 `wardrobe.yaml`에 반영 |
| `scripts/daily_card.py` | 매일 코디 카드·'오늘의 착장' 페이지·알림 만들기 |
| `scripts/cutout.py` | 사진 배경을 지워 누끼 사진 만들기 |

사진(`photo`)이 있는 옷이 실제 옷이고, 사진이 없는 옷은 실제 옷을 등록하기 전에 넣어 둔 샘플입니다. 샘플은 테스트용으로 남아 있으며 추천·페이지·카드·CLI는 기본으로 거릅니다(`data.real_only`, CLI는 `--with-samples`로 포함). 실제 신발은 아직 없어 코디에 신발이 없습니다.

## 슬롯

한 코디는 슬롯마다 최대 한 벌입니다.

| 슬롯 | 예시 | 코디에서 |
|---|---|---|
| `outer` 아우터 | 코트, 패딩, 재킷, 가디건 | 날씨에 따라 |
| `top` 상의 | 셔츠, 니트, 티셔츠, 맨투맨 | 필수 |
| `bottom` 하의 | 슬랙스, 데님, 치노 | 필수 |
| `shoes` 신발 | 구두, 로퍼, 스니커즈, 부츠 | 필수 |
| `accessory` 액세서리 | 가방, 머플러, 모자, 시계 | 선택 |

겹쳐 입기는 슬롯을 늘리지 않고 코디 안의 역할로 다룹니다. 아우터 안에 받쳐 입는 가디건·베스트·블레이저·이너 다운은 `mid`(아우터 슬롯의 옷에 `mid` 칸), 니트·맨투맨 안의 셔츠는 `inner`(상의 슬롯의 셔츠)입니다. 규칙은 [추천 로직](recommendation.md)의 "겹쳐 입기"를 봅니다.

## 옷 속성 (`wardrobe.yaml`)

| 필드 | 값 | 쓰임 |
|---|---|---|
| `id` | `<접두어>-<세 자리 숫자>`, 고유. 접두어는 슬롯대로 `outer`·`top`·`bottom`·`shoes`, 액세서리는 `acc` (`acc-001`) | 옷을 가리키는 키: 셋업 짝(`setup_with`), 착용 체크 저장소(`checks/<옷 id>`), 사진 파일 이름(`clothes/<옷 id>.webp`), 코디 기록 |
| `name` | 자유 | 표시 |
| `slot` | 위 슬롯 중 하나 | 조합 뼈대 |
| `category` | `closet/labels.py` `KIND`의 키 중 하나 (새 category는 먼저 거기에 추가) | 표시, 이후 세부 규칙 |
| `brand` | `brands.yaml`의 키, 없으면 생략 | 무드·관점 상속 |
| `color.primary` | `colors.yaml`의 키 | 색 조합 |
| `color.secondary` | 선택, 패턴의 두 번째 색 | 색 조합 |
| `color.secondary_hidden` | 선택, `true`. 두 번째 색이 안감처럼 겉에서 보이지 않을 때 | 색 조합에서 그 색을 세지 않음 |
| `color.tone` | `light` / `medium` / `dark` | 명암 대비 |
| `formality` | 1~5 (아래 척도) | TPO 필터, 격식 일관성 |
| `fit` | `slim` / `regular` / `relaxed` / `oversized` (액세서리는 생략) | 실루엣 균형 |
| `fits_now` | 선택, `tight` 끼지만 입을 수 있음 / `too_small` 지금 안 맞음 / `unchecked` 아직 착용 체크를 안 한 새 옷. 맞는 옷은 칸을 비움 | 착용 체크 결과. `too_small`은 추천에서 제외, `tight`는 점수 감점, `unchecked`는 추천에서 맞는 옷과 같게 다룸 |
| `on_hold` | 선택, 쉬는 까닭(글). 예: `주머니 리벳 수선 전` | 있으면 추천에서만 뺌. 옷장 데이터와 착용 체크에는 그대로 있고, 칸을 지우면 다시 추천에 나옴 |
| `warmth` | 1~5 (아래 척도). 가방·모자처럼 계절을 타지 않는 액세서리는 생략 | 날씨·계절 |
| `pattern` | `solid` / `stripe` / `check` / `dot` / `graphic` / `other` | 패턴 충돌 방지 |
| `material` | `cotton`, `wool`, `denim` 등 | 계절감, 격식 보정 |
| `mood_override` | 선택, 무드 태그 1~3개 | 브랜드 전형과 다른 옷의 무드 |
| `photo` | 선택, `web/assets` 기준 누끼 사진 경로 (`clothes/outer-011.webp`). 있으면 실제 옷, 없으면 샘플 | 페이지에 사진으로 표시. 실제 옷 판별 기준 |
| `fabric` | 실제 옷은 필수. 소재 속성 (아래 "소재 속성") | 소재 점수(가중치 0.20) |
| `label` | 선택, 케어라벨 정보 (아래) | 세탁·보관, 이후 소재 기반 규칙 |
| `source` | 실제 옷(`photo` 있는 옷)은 필수. 정보 출처 (아래) | 라벨 값을 얼마나 믿을 수 있는지 구분 |
| `shape` | 선택, 모양 (아래 "넣입/빼입·겹쳐 입기용 모양") | 넣입/빼입, 겹쳐 입기 판단 |
| `tuck` | 선택, 상의만 `never` / `prefer` | 넣입/빼입 강제 (하프집 오버셔츠 등) |
| `mid` | 선택, 아우터만 `true` / `false` | 다른 아우터 안에 받쳐 입을 수 있는 옷인지. 기본값은 가디건·베스트·블레이저만 `true` (이너 다운은 옷에 적음) |
| `mid_only` | 선택, 아우터만 `true` | 받쳐 입을 때만 쓰고 겉옷으로 단독으로는 추천하지 않음 (이너 다운) |
| `setup_with` | 선택, 셋업 짝의 `id` (서로 가리킴) | 셋업은 넣입 |
| `notes` | 선택 | 메모 |

`label` 칸: `size`, `model`(모델명), `fit_name`(핏 이름), `code`(품번), `season`(시즌), `composition`(부위별 섬유와 %, 부위마다 합 100), `made_in`(생산국, 한글), `fabric_from`(원단 생산국, 한글), `care`(세탁법 목록). `composition`의 부위는 `COMPOSITION_PARTS`의 13가지입니다: `shell` 겉감 / `lining` 안감 / `sleeve_lining` 소매 안감 / `pocket_lining` 주머니 안감 / `knee_lining` 무릎 안감 / `fill` 충전재 / `rib` 시보리 / `trim` 부속 / `cuffs` 커프스 / `patch` 패치 / `contrasting_detail` 배색 디테일 / `button` 단추 / `attached_fabric` 덧댄 원단. `material`은 옷의 성격을 정하는 겉감 섬유로 정합니다(울 혼방은 `wool`).

`source` 칸: `photo`(`own` 본인이 찍은 사진 / `online` 온라인 상품 사진), `label`(라벨 값의 주된 출처: `label` 라벨 사진 / `online` 온라인 상품 정보 / `user` 사용자가 말로 알려 줌 / `sibling` 같은 모델 다른 옷의 라벨 / `none` 라벨 정보 없음), `unverified`(선택, 근거를 확인하지 못했거나 더 약한 근거로 채운 `label` 칸 이름 목록). 모르는 라벨 값은 추정해 채우지 않고 칸을 비운 채 `unverified`에 적습니다. 섬유명은 영어 소문자 표준명으로 쓰고 별칭은 검증 오류입니다(`FIBER_ALIASES`: `polyamide`→`nylon`, `elastane`·`spandex`→`polyurethane`, `viscose`→`rayon`). 생산국(`made_in`)은 영문이 섞이면 검증 오류입니다.

### 소재 속성 (`fabric`)

`material`은 섬유(면, 울)만 말해서 옥스퍼드 셔츠와 몰스킨 자켓이 같은 "면"이 됩니다. 소재 조합을 따지려면 짜임과 두께가 필요해서 따로 둡니다.

| 칸 | 값 | 뜻 |
|---|---|---|
| `weave` | `fabrics.yaml`의 키 (`oxford`, `moleskin`, `corduroy` 등) | 직조. 표면 느낌과 조직감 크기의 기본값을 사전에서 물려받음 |
| `weight` | 1 가벼움 / 2 중간 / 3 묵직 | 원단의 무게감. 포플린 셔츠 1, 치노·수트지 2, 데님·코듀로이·멜튼 3 |
| `scale` | 선택, `fine` / `medium` / `bold` | 조직감 크기가 사전 기본값과 다를 때만 (굵은 골 코듀로이는 `bold`) |
| `guess` | 선택, 추정한 칸 목록 | 이름·라벨에 근거가 없어 사진만 보고 정한 칸 |

직조 사전(`fabrics.yaml`)은 직조마다 `surface`(표면: `smooth` 매끈 / `textured` 조직감 / `napped` 기모·털 / `sheen` 광택)와 `scale`(조직감 크기)을 정합니다. 코드에서는 `data.fabric(옷, closet.fabrics)`가 둘을 합쳐 돌려줍니다.

예: `fabric: { weave: corduroy, weight: 3, scale: bold }`

실제 옷의 값은 이름·라벨·사진으로 채운 초안입니다. `weight`는 모두 추정이고, `guess: [weave]`가 붙은 옷은 직조도 사진으로만 정했습니다. `weave`·`scale`·`surface`는 소재 점수(가중치 0.20)에 쓰입니다([추천 로직](recommendation.md)의 점수 표). 탈락이 아니라 가점·감점으로만 반영합니다. `weight`는 아직 점수에 쓰지 않습니다.

### 넣입/빼입·겹쳐 입기용 모양 (`shape`)

치수 대신 모양 몇 가지로 판단합니다. 값이 없으면 카테고리 기본값을 씁니다.

| 슬롯 | 칸 | 값 | 기본값 |
|---|---|---|---|
| 상의 | `length` 기장 | `short` / `regular` / `long` | `regular` |
| 상의 | `hem` 밑단 | `straight` 일자 / `curved` 라운드 / `rib` 립(시보리) | 셔츠 `curved`, 티·폴로 `straight`, 니트·맨투맨·후디 `rib` |
| 상의 | `neck` 목선 | `crew` / `v` / `turtle` / `half_zip` / `collar` / `hood` | 셔츠·폴로 `collar`, 후디 `hood`, 나머지 `crew`. 니트 안에 셔츠를 받칠 수 있는지 봄(터틀넥은 안 됨) |
| 하의 | `rise` 밑위 | `low` / `mid` / `high` | `mid` |
| 하의 | `waist` 허리 | `belted` 벨트고리 / `elastic` 밴딩·드로스트링 | 알바·실비안·이지팬츠·스웨트팬츠 `elastic`, 나머지 `belted` |
| 아우터 | `length` 기장 | `cropped` / `regular` / `long` | 코트·피코트 `long`, 봄버·블루종 `cropped` |

사진으로 정했지만 애매한 칸은 `guess`에 적습니다. 예: `shape: { rise: high, waist: belted, guess: [rise] }`. 실제로 입어 보고 맞으면 `guess`에서 지웁니다.

계절 태그는 따로 두지 않고 `warmth`로 대신합니다. 기온과 바로 대응되어 날씨 반영이 쉽습니다.

### 격식 척도

| 값 | 의미 | 예시 |
|---|---|---|
| 1 | 홈웨어·추리닝 | 트레이닝복, 슬리퍼 |
| 2 | 편한 캐주얼 | 맨투맨, 데님, 패딩, 밀리터리·워크웨어, 스니커즈 |
| 3 | 단정한 캐주얼 | 니트, 치노, 로퍼 |
| 4 | 비즈니스 캐주얼 | 옥스퍼드 셔츠, 슬랙스, 울 코트 |
| 5 | 정장 | 수트, 넥타이, 드레스 슈즈 |

### 보온도 척도 (기온 구간은 `scoring.yaml`에서 조정)

| 값 | 대략의 기온 | 예시 |
|---|---|---|
| 1 | 25℃ 이상 | 반팔, 린넨 |
| 2 | 18~25℃ | 얇은 셔츠, 면바지 |
| 3 | 10~18℃ | 맨투맨, 가벼운 재킷 |
| 4 | 3~10℃ | 니트, 트렌치 |
| 5 | 3℃ 미만 | 패딩, 울 코트, 머플러 |

## TPO (`tpo.yaml`)

TPO는 옷에 태그하지 않고 허용 격식 범위로 표현합니다. 코디의 모든 옷이 범위 안에 들어야 후보가 됩니다.

| TPO | 격식 범위 | 목표 평균 | 근거 |
|---|---|---|---|
| 출퇴근 | 2~4 | 3 | 복장 자유, 추리닝만 제외 |
| 친목모임 | 2~3 | 2.5 | 편하고 단정하게 |
| 데이트 | 3~4 | 3.5 | 한 단계 갖춰서 |

## 브랜드 프로필 (`brands.yaml`)

옷에는 브랜드 키만 적고, 브랜드가 추구하는 관점은 프로필에 한 번만 정의합니다. 그 브랜드의 옷은 모두 프로필을 물려받습니다.

| 필드 | 내용 |
|---|---|
| `moods` | 무드 태그 1~3개 |
| `formality` | 기본 격식 범위 (사진 입력 시 격식 초안의 기준) |
| `silhouette` | 실루엣 성향 `slim` / `regular` / `relaxed` |
| `note` | 브랜드 관점 한 줄 |

**무드 결정 순서:** 옷의 `mood_override` → 브랜드 `moods`. 브랜드가 없는 옷은 `mood_override`가 필수입니다.

## 무드 (`moods.yaml`)

무드 일관성은 색·격식·핏에 이은 네 번째 밸런스 축입니다. 같은 무드끼리와 `good` 쌍은 가점, `clash` 쌍은 감점, 나머지는 중립입니다. 태그 목록은 실제로 입는 브랜드가 정해지면 다듬습니다.

## 밸런스 축 요약 (추천 로직의 입력)

| 축 | 사용 필드 |
|---|---|
| 색 조합 | `color.primary`, `color.secondary`, `color.tone`, `colors.neutral`, `colors.family`, `pattern` |
| 격식 | `formality` (TPO 범위 + 옷 간 편차) |
| 핏 | `fit` (위아래 실루엣 균형) |
| 무드 | `mood_override` 또는 브랜드 `moods` |
| 날씨(점수가 아닌 필터) | `warmth`, `material` |

## 사진 입력 흐름

전체 체크리스트(번호 규칙, 새 브랜드, 출처, 셋업 짝)는 [process.md](process.md)에 있습니다.

1. 옷마다 **사진 3장**을 보냅니다: 전체 1장, 케어라벨(혼용률·세탁법) 1장, 브랜드·사이즈 택 1장. 라벨 내용은 `label`에 그대로 옮깁니다. 핏처럼 사진으로 알기 어려운 점은 한마디 덧붙이면 좋습니다.
2. 여러 벌을 모아 한 번에 보내면 한 PR로 묶어 등록합니다.
3. Claude가 슬롯, 색, 톤, 패턴, 핏, 격식, 보온도 초안을 채우고 `wardrobe.yaml`에 추가합니다. 사진만으로 정한 값은 추정값입니다.
4. 누끼: `python3 scripts/cutout.py <사진> <옷 id> ...` 가 배경을 지운 `web/assets/clothes/<옷 id>.webp`를 만들고, 옷에 `photo: clothes/<옷 id>.webp`를 적으면 옷이 실제 옷으로 취급되어 페이지에 사진으로 걸립니다.
5. `python3 scripts/sync.py`가 검증(사진 파일이 없으면 오류)과 두 페이지 만들기를 한 번에 합니다.

## 착용 체크 페이지

지금 몸에 맞는지, 빼입으면 어색한 셔츠인지는 입는 사람만 아는 정보라서 누르는 페이지로 받습니다.

- `python3 scripts/build_check.py`가 실제 옷을 `web/check.html`에 넣어 `web/dist/check.html`과 그 옆 `clothes/` 사진 폴더를 만듭니다.
- 페이지는 옷마다 `맞음 / 끼임 / 안 맞음`을 고르고, 셔츠는 `넣입 전용`를 켤 수 있습니다. 항상 빼입는 옷(`tuck: never`)은 묻지 않습니다.
- 누른 값은 페이지 저장소의 `checks/<옷 id>` 문서에 쌓입니다: `{ fit: tight | no, tuck: true }`. 기본값(맞음, 넣입 전용 아님)인 옷은 문서가 없습니다.
- 저장소를 옷마다 JSON 파일로 내려받아 `python3 scripts/apply_checks.py <checks 폴더>`를 돌리면 `wardrobe.yaml`에 옮겨집니다: `fit: tight` → `fits_now: tight`, `fit: no` → `fits_now: too_small`, `tuck: true` → `tuck: prefer`. 체크에서 풀린 값은 지워지므로, 몸이 바뀌면 다시 체크하고 다시 돌리면 됩니다.
