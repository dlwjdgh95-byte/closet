# 처음부터 아침 알림까지

옷 사진을 받아 등록하고, 몸에 맞는지 체크하고, 매일 밤 내일 코디를 만들어 아침에 알리는 전체 과정입니다. 이 repo를 처음 보는 Claude는 여기부터 읽습니다. 데이터 칸의 뜻은 [data-model.md](data-model.md), 추천 규칙은 [recommendation.md](recommendation.md)에 있습니다.

모든 명령은 repo 루트에서 실행합니다. 스크립트가 만드는 파일을 시험할 때는 출력 경로를 `/tmp` 아래로 줍니다.

## 상태도

```
[1 사진 받음]  사용자: 전체 사진 + 라벨 사진
     |
[2 등록]  Claude: data/wardrobe.yaml에 항목 추가, 필요하면 data/brands.yaml에 브랜드 추가
     |         누끼: scripts/cutout.py -> web/assets/clothes/<옷 id>.webp
     |         넘기는 것: wardrobe.yaml (fits_now: unchecked)
[3 검증·빌드]  Claude: python3 scripts/sync.py
     |         넘기는 것: web/dist/closet.html, web/dist/check.html
[4 게시]  Claude: 두 페이지를 아티팩트로 다시 게시
     |
[5 착용 체크]  사용자: 체크 페이지에서 맞음/끼임/안 맞음, 셔츠는 넣입 전용 표시
     |         넘기는 것: 페이지 저장소의 checks 컬렉션 (옷마다 문서 하나)
[6 반영]  Claude: checks를 옷마다 JSON으로 내려받아 폴더에 모음
     |         python3 scripts/apply_checks.py <폴더>          (미리보기)
     |         python3 scripts/apply_checks.py <폴더> --write  (반영)
     |         넘기는 것: wardrobe.yaml의 fits_now, tuck  -> 3으로 돌아가 sync, 게시
[7 추천]  CLI·옷장 페이지·오늘의 착장이 같은 wardrobe.yaml과 weather.yaml을 읽음
     |
[8 매일 밤 21:48 KST]  예약 작업: 내일 날씨로 daily_card.py --date 내일
     |         넘기는 것: page/index.html, MMDD_요일_코디_알림.txt, .json, .png, history.json
[9 게시]  예약 작업: page/index.html을 '오늘의 착장' 아티팩트로 다시 게시
     |
[10 아침 05:52 KST]  예약 작업: 알림 txt의 한 줄과 페이지 링크를 휴대폰으로 보냄
```

## 1. 사진 받음 (사용자)

옷마다 사진을 보냅니다.

- 전체 사진 1장: 옷 전체가 보이게.
- 라벨 사진: 케어라벨(혼용률·세탁법)과 브랜드·사이즈 택.
- 사진으로 알 수 없는 것(핏, 넣입 전용인지)은 한마디 덧붙입니다.

안 지키면: 라벨 값을 채울 근거가 없어 `source.unverified`가 늘고 소재 정보가 비게 됩니다.

## 2. 새 옷 등록 (Claude)

체크리스트입니다. 하나라도 빠지면 `scripts/validate.py`가 오류로 잡습니다.

- [ ] **id**: 슬롯마다 다음 번호를 씁니다. 형식은 `<접두어>-<세 자리 숫자>`이고 접두어는 `outer`, `top`, `bottom`, `shoes`, 액세서리는 `acc`입니다(`acc-009`처럼. `accessory-`가 아닙니다). 샘플 옷도 번호를 차지하므로 전체에서 마지막 번호를 찾습니다.
  ```
  grep -o "id: top-[0-9]*" data/wardrobe.yaml | sort | tail -1
  ```
- [ ] **브랜드**: `data/brands.yaml`에 키가 먼저 있어야 합니다. 없으면 먼저 추가합니다. 브랜드 한 칸에 필요한 것은 `name`(표시 이름), `moods`(무드 1~3개, `data/moods.yaml`의 키), `formality`(기본 격식 범위 `[최소, 최대]`), `silhouette`(`slim`/`regular`/`relaxed`), `note`(관점 한 줄)입니다. 브랜드가 없는 옷은 대신 `mood_override`가 필요합니다.
- [ ] **필수 칸**: `id`, `name`, `slot`, `category`(`closet/labels.py`의 `KIND`에 있는 값), `color`, `formality`, `pattern`, `material`. 액세서리가 아니면 `fit`, `warmth`도. 사진이 있는 실제 옷은 `source`와 `fabric`도 필수입니다.
- [ ] **`photo`**: 누끼를 만든 뒤 `photo: clothes/<옷 id>.webp`를 적습니다(아래 누끼 단계).
- [ ] **`source`**: 사진과 라벨 값의 출처입니다.
  - `photo`: `own`(본인이 찍음) / `online`(온라인 상품 사진).
  - `label`: `label`(라벨 사진을 보고 옮김) / `online`(온라인 상품 정보) / `user`(사용자가 말로 알려 줌) / `sibling`(같은 모델 다른 옷의 라벨) / `none`(라벨 정보 없음).
  - `unverified`: 근거를 확인하지 못했거나 더 약한 근거로 채운 `label` 칸 이름 목록(`size`, `model`, `fit_name`, `code`, `season`, `composition`, `made_in`, `fabric_from`, `care` 중).
- [ ] **모르는 라벨 값은 비워 둡니다.** 추정해서 채우지 않고, 칸을 비운 채 `source.unverified`에 칸 이름을 적습니다.
- [ ] **섬유·생산국 표기**: 섬유명은 영어 소문자 표준명(`polyamide`→`nylon`, `elastane`·`spandex`→`polyurethane`, `viscose`→`rayon`), `made_in`과 `fabric_from`은 한글, 혼용 부위는 `shell`, `lining`, `sleeve_lining`, `pocket_lining`, `knee_lining`, `fill`, `rib`, `trim`, `cuffs`, `patch`, `contrasting_detail`, `button`, `attached_fabric` 중에서. 부위별 합은 100.
- [ ] **`fits_now: unchecked`**: 새 옷은 아직 착용 체크를 안 했으니 이 값을 넣습니다. 추천에서는 맞는 옷과 똑같이 다룹니다.
- [ ] **`setup_with`**: 셋업(위아래 한 벌)이면 두 옷 **양쪽에** 서로의 id를 적습니다. 한쪽만 적으면 검증 오류입니다.
- [ ] **추정한 값은 표시**: 사진만 보고 정한 `shape`·`fabric` 칸은 `guess`에 적습니다. 판단이 애매한 값은 notes에 이유를 남깁니다.
- [ ] **누끼**: `python3 scripts/cutout.py <사진> <옷 id> [<사진> <옷 id> ...]` 가 배경을 지운 `web/assets/clothes/<옷 id>.webp`를 만듭니다. `rembg`가 필요합니다(`requirements.txt`, 처음 한 번 모델 약 180MB를 내려받음).
- [ ] **반영**: `python3 scripts/sync.py` 를 돌리고 두 페이지를 다시 게시합니다(3·4단계).

안 지키면: 검증에 걸리거나, 걸리지 않더라도 페이지에 사진이 없고 옷이 샘플로 취급되어 추천에서 빠집니다(`photo`가 없는 옷은 샘플).

## 3. 검증과 빌드 (Claude)

```
python3 scripts/sync.py
```

`validate.py` → `build_presets.py`(날씨별 코디 프리셋) → `build_check.py` → `build_page.py --standalone` 을 차례로 돌리고, 하나라도 실패하면 거기서 멈춥니다. 끝에 다시 게시할 페이지를 알려 줍니다. 넘기는 것: `web/dist/closet.html`(옷장·추천 페이지)과 `web/dist/check.html`(착용 체크 페이지), 그리고 그 옆 `assets/`·`clothes/` 사진 폴더.

개별로 돌릴 수도 있습니다: `python3 scripts/validate.py`, `python3 scripts/build_check.py [출력 경로]`, `python3 scripts/build_page.py --standalone [출력 경로]`.

안 지키면: 페이지가 옛 옷장을 보여 줍니다. 옷장을 바꾸고 페이지를 안 만들면 화면과 데이터가 어긋납니다.

## 4. 게시 (Claude)

`web/dist/closet.html`과 `web/dist/check.html`을 각 아티팩트에 새 파일로 다시 올립니다(사진 폴더 포함). 아티팩트를 다시 올려도 체크 페이지의 저장소(`checks`)는 남습니다.

안 지키면: 사용자가 보는 페이지에 새 옷이 없습니다.

## 5. 착용 체크 (사용자)

체크 페이지에서 옷마다 `맞음 / 끼임 / 안 맞음`을 고르고, 빼입으면 어색한 셔츠는 `넣입 전용`를 켭니다. 누르는 즉시 페이지 저장소의 `checks/<옷 id>` 문서에 저장됩니다: `{ fit: ok | tight | no, tuck: true | false }`.

참고: 이 변경 전에 체크 페이지가 저장한 문서 중 `fit` 칸이 없는 것은 "맞음"이라는 뜻이었습니다(옛 페이지는 옷을 맞음으로 되돌리면 문서를 지웠습니다). 그래서 이 변경 뒤 처음 체크를 반영할 때는, wardrobe.yaml에서 tight/too_small로 표시된 옷 중 문서가 없는 옷이 있는지 저장된 문서와 직접 견줘 보세요.

참고: CLI의 Open-Meteo 대체 경로는 하루 중 가장 높은/낮은 체감기온을 각각 낮/밤 체감으로 쓰므로, 저녁 기온이 매일 밤 카드(AccuWeather)보다 춥게 나옵니다.

안 지키면: `fits_now: unchecked`인 옷이 계속 맞는 옷으로 추천됩니다. 안 맞는 옷이 코디에 나옵니다.

## 6. 체크 결과 반영 (Claude)

사용자가 "착용 체크 반영해줘"라고 하면 합니다.

1. 체크 페이지의 저장소 `checks` 컬렉션을 **옷마다 JSON 파일 하나**(`<옷 id>.json`)로 내려받아 빈 폴더에 모읍니다. 문서가 없는 옷은 파일도 없습니다.
2. 미리보기: `python3 scripts/apply_checks.py <폴더>` — 바뀔 내용만 출력하고 파일은 건드리지 않습니다.
3. 반영: `python3 scripts/apply_checks.py <폴더> --write` — `data/wardrobe.yaml.bak`을 남기고 씁니다(`.bak`은 git이 무시).
4. 3단계로 돌아가 `sync.py`를 돌리고 게시합니다.

값의 옮겨짐: `fit: ok` → `fits_now` 칸 삭제(`unchecked` 포함), `tight` → `fits_now: tight`, `no` → `fits_now: too_small`, `tuck: true` → `tuck: prefer`, `tuck: false` → `tuck: prefer` 삭제. 폴더에 파일이 있는 옷만 바뀌고, 나머지는 한 글자도 안 바뀝니다. 폴더에 JSON이 하나도 없으면 종료 코드 1로 멈춥니다. 옷장에 없는 id와 체크 대상이 아닌 옷(신발·액세서리)은 경고만 내고 건너뜁니다. 넣입/빼입을 고를 수 있는 셔츠가 아닌 옷의 `tuck`은 무시합니다.

몸이 바뀌면 다시 체크해 같은 순서로 돌리면 됩니다.

안 지키면: 체크 결과가 옷장에 안 들어가 추천이 몸에 안 맞습니다. `--write` 없이 끝내면 아무것도 안 바뀝니다.

## 7. 추천 (CLI·옷장 페이지·오늘의 착장)

세 곳이 같은 데이터를 읽고 같은 규칙으로 고릅니다. 사진이 있는 실제 옷만 쓰고, 샘플 옷은 기본으로 걸러집니다(CLI는 `--with-samples`로 포함).

### 날씨 규칙

낮·밤 체감기온과 낮·밤 강수확률에서 그날의 기온과 비 여부를 고르는 규칙은 `data/weather.yaml`의 `rules`에 한 번만 있습니다. 옷장 페이지(빌드 때 페이지에 실림), 매일 밤 카드(`daily_card.py`), CLI의 Open-Meteo 경로(`closet/weather.py`)가 모두 이 표를 씁니다. 비는 낮 또는 밤 강수확률이 `data/scoring.yaml`의 `rain_probability`(50%) 이상이면 비입니다.

| 규칙 | 쓰는 때 | 기온 | 비 |
|---|---|---|---|
| `commute` | 출퇴근(요일 무관) | 낮·밤 체감 평균 | 낮이나 밤 중 하나라도 기준 이상 |
| `evening` | 평일 친목모임·데이트(퇴근 뒤) | 밤 체감 | 밤 강수확률만 |
| `weekend` | 주말 친목모임·데이트 | 낮·밤 체감 평균 | 낮이나 밤 중 하나라도 기준 이상 |

알림과 화면에 보이는 비 확률은 어느 규칙이든 낮·밤 중 큰 값입니다. 규칙을 바꾸려면 `weather.yaml`만 고치고 `sync.py`로 페이지를 다시 만듭니다.

### 프리셋: 날씨·기온별로 미리 짜 둔 코디

코디는 매일 새로 조합하지 않습니다. 추천은 기온을 구간(`scoring.yaml`의 `warmth_by_temp` 줄: 27℃ 이상, 22, 18, 14, 10, 7, 5, 3, -5℃ 이상, 그 아래)으로만 쓰므로, 구간 10개 × 상황 3개마다 코디를 미리 만들어 `data/presets.json`에 저장해 두고 매일은 그중에서 꺼냅니다.

```
python3 scripts/build_presets.py          # 프리셋(data/presets.json)과 축소 사진(web/assets/thumbs/) 만들기, 1~2분
python3 scripts/build_presets.py --check  # 지금 옷장·규칙으로 만든 프리셋인지 확인
```

- `daily`: 구간·상황마다 코디 12~24개(겹쳐 입는 코디와 한 벌씩 입는 코디를 반반). 매일 카드가 여기서 꺼냅니다.
- `items`: 옷 한 벌마다 그 옷이 든 코디를 구간별로 8개까지(상황 구분 없음, 점수가 `scoring.yaml`의 `daily.item_min_score` 0.9 이상인 것만). '이 옷으로 입기'가 여기서 꺼냅니다.
- 비 오는 날은 따로 만들지 않고, 비에 약한 소재(스웨이드)가 든 코디만 꺼낼 때 건너뜁니다.
- 옷장(`wardrobe.yaml`)이나 규칙(`data/*.yaml`), 추천 코드(`closet/recommend.py`, `closet/data.py`)를 바꾸면 프리셋이 낡습니다. `sync.py`가 프리셋도 다시 만들고, 테스트(`tests/test_presets.py`)가 낡은 프리셋을 잡습니다.

안 지키면: 프리셋이 낡은 채로 밤 작업이 돌면 경고를 내고 그날은 예전처럼 그 자리에서 조합합니다(코디는 나오지만 '이 옷으로 입기'는 빠집니다).

### 옷 한 벌을 지정해 코디 받기

- **오늘의 한 벌**: 오늘의 착장 페이지 맨 위(날씨 바로 아래)에 옷 하나만 콕 집어 "이 옷은 어떠세요?"로 제안합니다(`daily_card.py`의 `spotlight`). 자켓이 필요한 날(목표 보온도 3 이상)은 아우터, 더 따뜻한 날은 상의에서 고르고, 보온도가 오늘 목표에 가깝고 조합 점수가 높은 옷이 먼저입니다. 최근 7일 안에 나온 옷은 뒤로 밀려 매일 다른 옷이 나옵니다(기록: `daily-outfits/spotlight.json`). 단추를 누르면 그 옷의 조합이 열립니다. 코디를 정하면 이 제안은 접히고, "다시 고르기"를 누르면 다시 보입니다.
- **오늘의 착장 페이지**: '이 옷으로 입기'에서 종류(코트·패딩, 자켓, 니트, 셔츠, 슬랙스 등. `closet/labels.py`의 `GROUPS`)를 펴서 옷을 누르면 그 옷이 든 오늘 날씨의 코디가 점수와 함께 뜹니다(8개까지, 점수 기준 이상만). 출퇴근·친목·데이트는 나누지 않고, 기온은 낮·밤 체감 평균입니다. 오늘 날씨에 입을 수 없는 옷은 목록에 없습니다.
- **설명 글을 두지 않습니다**(사용자 12-23: "설명은 다 빼줘"). 쓰는 법, 계산법, 기준을 페이지에 적지 않고 숫자 앞에 "쾌적" 한 단어만 붙입니다. 테스트(`test_pages_carry_no_explanations`)가 지킵니다.
- **쾌적한 기온(조합)**: 조합 제목 옆의 "쾌적 영하 3℃~1℃"는 그 차림으로 걸을 때 춥지도 덥지도 않은 기온입니다(`closet/degrees.py`). 옷마다 온도를 정해 더하지 않고 몸을 부위로 나눠 셉니다(사용자 12-23: "단순 합산은 아닐거같아, 겹쳐입을수록 훨 더워지거든"). 추위의 끝은 온몸에서 새는 열로, 더위의 시작은 겹이 몰리는 몸통으로 정해서, 상체를 한 겹 더 입으면 추위는 조금 더 버티고 더워지는 기온은 훨씬 빨리 내려옵니다. 겹이 몸통에만 몰려 쾌적한 폭이 없으면 "영하 4℃까지"라고만 적습니다. 두께 표와 식, 근거는 `data/degrees.yaml`에 있고, 새 옷은 종류와 보온도만 등록하면 붙습니다. 체감과 어긋나면 옷마다 고치지 말고 `cold`와 `hot`의 `start`를 옮깁니다. 보여 주기만 하고 코디를 고르는 데는 쓰지 않아, 고쳐도 프리셋을 다시 만들지 않습니다.
- **쾌적한 기온(옷 한 벌)**: 옷 고르기와 오늘의 한 벌 사진에는 누르지 않아도 "쾌적 6℃"가 보입니다(사용자 12-23: "디폴트로 몇도가 쾌적한지 보여줬으면"). 셔츠 한 장과 바지에 그 옷을 입었을 때 추워지는 기온과 더워지는 기온의 가운데입니다(`degrees.comfort`).
- **조합 안의 +℃**: 그 옷만 벗으면 덜 버티는 만큼입니다. 겹칠수록 한 벌의 몫은 작아집니다.
- **안 맞을 때 한 줄**: 나설 때(아침)와 돌아올 때(저녁) 기온에 2℃ 이상 어긋나는 조합에는 "아침 영하 4℃에는 3℃ 모자라요. 내복 바지를 더하면 영하 5℃~2℃예요."나 "저녁 4℃에는 더워요. 이너 다운을 빼면 0℃~10℃예요."처럼 무엇을 더하거나 뺄지 붙습니다. 겹쳐 입는 규칙에 맞고 지금 맞는 옷만 권하고, 벗을 것이 없는 옷차림에는 덥다고 적지 않습니다. 아침 기온은 전날 파일(`MMDD_요일_코디.json`의 `low`)의 최저, 저녁은 그날 최고와 최저의 가운데입니다. 예보의 최저는 그날 밤 값이라 그날 아침과는 다릅니다(12-12~22 실측: 아침 8시는 전날 최저와 1.4℃, 그날 최저와 2.8℃ 차이).
- **넘어가기**: 조합 안의 다른 옷 사진(오른쪽 아래 › 표시)을 누르면 그 옷이 든 조합으로 넘어가고, 위의 "‹ 옷 이름"으로 돌아옵니다. '오늘 입을 코디'의 옷도 같습니다.
- **결정**: 마음에 드는 조합의 "이 조합으로 결정"을 누르면 페이지 맨 위 '오늘 입을 코디'에 뜹니다. 페이지의 db(`picks/날짜` 문서: date, items, span_text, plus, note, at)와 브라우저에 저장되어 다시 열어도 남고, "다시 고르기"로 지웁니다.
- **입은 옷 이어 받기**: 밤 작업이 페이지 db의 `picks/오늘` 문서(그날 "이 조합으로 결정"한 코디)를 읽어 `daily_card.py --worn 옷id,옷id,...`로 넘깁니다. 스크립트는 `daily-outfits/worn.json`에 쌓고(30일), 최근 7일 안에 입은 옷은 '오늘의 한 벌'에서 뒤로 미루며, 어제 입은 옷에는 페이지에서 "어제 입음"을 붙이고 그 옷이 (고른 옷 말고) 든 조합은 목록 뒤로 보냅니다. 결정하지 않은 날은 `--worn` 없이 돌고 아무것도 미루지 않습니다.
- **파일 정리**: 날짜별 파일(`MMDD_요일_코디.json`, `_알림.txt`, 카드 png)은 14일이 지나면 밤 작업 때 지웁니다(`scoring.yaml`의 `daily.prune_days`, 0이면 안 지움). 기록(`history.json`·`spotlight.json`·`worn.json`)과 `page/`는 그대로 둡니다.
- 페이지 위쪽의 상황별 추천 2안은 보여 주지 않습니다(사용자 결정 12-14, `scoring.yaml`의 `daily.recommend_on_page: false`). 이때는 2안을 만들지도 않고 '추천한 옷' 기록(`history.json`)도 남기지 않습니다. 프리셋이 없어 옷 고르기를 못 만든 날에는 추천 2안을 대신 보여 줍니다.
- **CLI**: `python3 -m closet --tpo commute --temp 5 --with outer-028`. 이쪽은 그 자리에서 조합합니다.

## 8. 매일 밤: 내일 코디 만들기 (예약 작업, 21:48 KST)

내일 예보(AccuWeather 명동 3430003)의 낮·밤 체감기온과 강수확률을 받아 실행합니다. 날짜는 **내일 날짜**를 `--date`로 줍니다(필수).

```
python3 scripts/daily_card.py --date 2026-12-11 --day-feel 7 --night-feel 3 \
    --day-rain 20 --night-rain 80 --high 9 --low 2
```

하루 2안입니다. 평일은 출퇴근 1 + 저녁 약속 1(친목모임·데이트를 하루씩 번갈아), 주말은 친목모임 1 + 데이트 1입니다. `--split commute=1,social=1`처럼 배분을 바꿀 수 있고, `--out DIR`로 출력 폴더를, `--no-png`로 PNG를 건너뜁니다(기본 출력은 `/mnt/project-files/daily-outfits`). 나설 때 기온을 알면 `--morning`으로 넣고, 없으면 전날 파일의 최저를 씁니다.

쓰는 순서는 JSON → `history.json` → `page/index.html` → 알림 txt → PNG이고, 같은 폴더에 `MMDD_요일_코디.json`, `MMDD_요일_코디_알림.txt`, `MMDD_요일_코디.png`가 생깁니다. 넘기는 것: `page/index.html`(게시용)과 알림 txt.

- **날씨를 못 받았을 때**: `python3 scripts/daily_card.py --date 2026-12-11 --failed "날씨를 받지 못했습니다"`. 날씨 인자 없이 "코디를 만들지 못했습니다"와 사유를 담은 페이지와 알림만 쓰고, `history.json`과 JSON은 건드리지 않습니다. 어제 코디가 오늘 것처럼 남지 않습니다.
- **PNG만 실패했을 때**(브라우저 없음 등): 경고를 내고 종료 코드 3으로 끝납니다. JSON·기록·페이지·알림은 이미 저장돼 있으니 페이지 게시와 알림은 그대로 진행합니다. 종료 코드: 0 정상, 2 인자 오류, 3 PNG만 실패.
- 어제 카드에 나온 옷은 빼고 고르고, 최근 7일 옷은 뒤로 미룹니다. 이 값들은 `data/scoring.yaml`의 `daily`에 있습니다.
- 코디는 프리셋에서 꺼냅니다(위 "프리셋"). 그 기온 구간의 프리셋 가운데 어제 옷이 없고 최근에 덜 나온 코디를 고릅니다. `--live`를 주면 프리셋 없이 그 자리에서 조합합니다.

안 지키면: `--date`를 빼면 실행되지 않습니다. 날씨를 못 받은 날 `--failed` 없이 넘어가면 어제 페이지가 그대로 게시되어 오늘 코디처럼 보입니다.

## 9. 게시 (예약 작업)

`page/index.html`을 '오늘의 착장' 아티팩트에 같은 주소로 다시 게시합니다. 페이지 `<title>`과 최상위 요소의 `data-date`에 날짜가 들어 있어, 어느 날 것인지 확인할 수 있습니다.

## 10. 아침 알림 (예약 작업, 05:52 KST)

알림 txt의 한 줄(예: `12/11 금요일 · 최고 9℃ 최저 2℃ 비 80% 우산 · 오늘 착장 확인`)과 페이지 링크를 휴대폰으로 보냅니다. 실패한 날은 `12/11 금요일 · 코디를 만들지 못했습니다 · 사유`가 갑니다.

## 아직 없는 것

- **착용 기록**: 실제로 입은 날을 적는 곳이 없습니다. 지금은 "어제 추천한 옷"(`history.json`)이 "어제 입은 옷"을 대신합니다. 추천받고 안 입은 날도 입은 것으로 셉니다.
- **추천 거절**: 마음에 안 드는 코디를 거절하고 다른 안을 받는 기능이 없습니다(옷장 페이지의 "다음 코디"로 넘겨 볼 수만 있습니다).
- **신발**: 실제 신발이 아직 등록되지 않아 코디에 신발이 없습니다. 신발을 등록하면(`shoes-` 접두어, 사진 포함) 자동으로 추천에 들어갑니다.
