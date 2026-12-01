# 핫딜 감시 (pricewatch)

해외 몰에서 **내 사이즈 재고가 있고 정가 대비 30% 이상 할인**인 상품이 나오면 텔레그램으로 알려 줍니다.
GitHub Actions가 매시간 돌립니다(`.github/workflows/pricewatch.yml`).

```
pip install pyyaml
python3 -m pricewatch --dry-run   # 지금 조건에 맞는 딜 출력(알림·기록 없음)
python3 -m pricewatch             # 새 딜만 텔레그램으로 보내고 data/watch_state.json 갱신
```

## 설정: `data/watch.yaml`
- `rules.min_discount`: 알림 기준 할인율(기본 30%). watch마다 `min_discount`, `max_price`(이 값 이하면 할인율 무관)로 덮어쓸 수 있음.
- `sizes`: 분류별 내 사이즈. 몰마다 표기가 다르면 `shops.<몰>.sizes`에 추가.
  신발은 발 255mm·발볼 넓음 → 260~265(UK 7~7.5, US 8~8.5, EU 41~42).
- `types`: 몰의 상품 종류 → 사이즈 분류. 없는 종류는 감시하지 않음.
- `shops`: Shopify 몰(공개 `/products.json`). `max_pages`는 250개 단위 페이지 수.
- `watches`: 몰 + `vendors`/`types`/`keywords` 조건.

## 알림 규칙
- 한 번 알린 상품은 **더 싸질 때만** 다시 알림. 세일이 끝나거나 내 사이즈가 품절되면 기록을 지워, 다음 세일 때 다시 알림.
- 몰을 못 읽으면 그 사실도 텔레그램으로 알림.

## 대상 몰과 접속 확인 (2026-12-01, 클라우드에서 직접 접속)
| 사이트 | 결과 | 방법 |
|---|---|---|
| YMC 공식몰 (youmustcreate.com) | 가격·사이즈별 재고 읽힘 | **감시 중** |
| Union Los Angeles (Kapital 등) | 읽힘 | **감시 중** (Kapital) |
| Goodhood, Cultizm(orSlow) | 읽힘, 상품이 2,500개 이상이라 매시간 전체 읽기는 과함 | 필요하면 추가 |
| Engineered Garments 공식 | 온라인 판매 없음(브랜드 사이트) | 취급 편집숍으로 |
| SSENSE, Grailed | Cloudflare 봇 확인으로 차단 | 사이트 자체 알림(위시리스트 세일 메일, Grailed 찜 가격 인하 알림) |
| Mr Porter | 403 차단 | 사이트 자체 알림 |
| eBay | 공식 Browse API(개발자 키 필요) | 다음 단계 |

차단된 곳은 브라우저 위장 등으로 **우회하지 않습니다**(약관 위반). 요청은 정직한 User-Agent, robots.txt 확인, 1초 간격으로 보냅니다.

## 처음 설정할 것
레포 Settings → Secrets and variables → Actions에 `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`를 추가해야 Actions에서 알림이 갑니다.
예약 실행은 레포에 60일간 활동이 없으면 GitHub가 멈출 수 있습니다(알림 기록 커밋이 생기면 유지됨).
