# 🧾 수령액노트 — 2027 프리랜서 원천징수 3.3% → 2.2% 계산기 (`withholding-2027`)

- **라이브 URL**: https://koreansumilim.github.io/withholding-2027/
- **저장소**: `koreansumilim/withholding-2027` (GitHub Pages · `main` / root)
- **원본 초안**: 1팀 영업팀(`@limsumi58`) 인계 `tool-2-withholding-2027-calc.html` (2026-12-26 02:28 수신) → 4팀 배포용으로 정리
- **기준 확인일**: 2026-12-26 · **단일 파일 HTML** (외부 CSS/JS/폰트 0 · GoatCounter만 예외)

## 무엇을 계산하나

2027년 1월 1일 지급분부터 프리랜서 인적용역 사업소득 원천징수가 **3.3% → 2.2%** 로 내려가는 개정(소득세법 §129①3, 지방세법 §103조의13 · 2026-12-22 공포 · 법률 제22151호)을 기준으로 한 3탭 계산기입니다.

| 탭 | 내용 |
|---|---|
| 1. 이번 지급분 | 지급액(세전) → 소득세 2%(2026년 3.3%) + 지방소득세 10% → 실수령액. 2026년 지급분과 실수령 차이 비교, 지급액별 빠른 표(100만·200만·300만·500만·1,000만) |
| 2. 실수령액 역산 | “통장에 300만 원이 딱 들어오게 하려면 계약서에 얼마?” — 최소 세전 금액을 이진 탐색, 10원 단위 절사로 더 들어오는 금액 안내 |
| 3. 연간 환급 추정 | 단순경비율(8개 업종) + 종합소득세 6~45% 8단계 누진 + 지방소득세 10% + 표준세액공제 7만 원 + 기본공제 150만 원/인 → 5월 환급/추가납부 간이 추정. 7,500만 원 이상·단순경비율 미해당 시 “세무 상담 필요” 안내 |

- **localStorage 키**: `kj_withholding_2027_v1` (초안 그대로 — 탭·입력값 자동 저장, 서버 전송 없음)
- **기준값**: 2026년 지급분 3.3%(소득세 3% + 지방세 0.3%) / 2027.1.1 이후 2.2%(2% + 0.2%) · 세목별 10원 미만 절사
- **단순경비율**: 2025년 귀속 국세청 고시(고시 제2026-14호, 2026-03-30) **잠정 적용** — 2027년 3월 2027년 귀속 경비율 고시 시 `BIZ` 상수 8개 업종 교체 필요
- **주요 회귀 숫자**: 300만 원·2027 → 실수령 **2,934,000원** (2026 → 2,901,000원 · 차이 +33,000원) / 역산 300만 원·2027 → 세전 **3,067,470원** / 2027 귀속 3,000만 원·940909 → 환급 **125,180원** (2026 귀속 → 455,180원)

## 배포 시 4팀이 반영한 것 (초안 대비)

| # | 항목 | 반영 |
|---|---|---|
| 1 | `canonical`·`og:url` | `https://koreansumilim.github.io/withholding-2027/` · `og:site_name`·`twitter:card/title/description` 추가 |
| 2 | `google-site-verification` | GSC 실제 값 `mgAqCzNkf-Hafx-MFRhesnmiX5JUXHTx2pTtI01GIb0` |
| 3 | GoatCounter | `</body>` 직전 표준 태그 1회: `<script data-goatcounter="https://koreansumilim.goatcounter.com/count" async src="//gc.zgo.at/count.js"></script>` |
| 4 | AdSense placeholder 2곳 | 승인 광고 단위가 없어 **깨진 광고 박스 없이 제거** (`data-ad-slot`·“광고 자리” 0건). 승인 후 다시 삽입 |
| 5 | 쿠팡 파트너스 슬롯 | `data-aff-slot="coupang-1"` 섹션을 **`hidden`(비활성)** 으로 두고 상품 placeholder·TODO 제거. **대가성 문구는 그대로 유지** — 1팀 `?subid=webtool` 단축 링크 발급 후 `hidden` 해제·상품 카드 추가 |
| 6 | 정적 파일 | `robots.txt` · `sitemap.xml`(lastmod 2026-12-26) · `.nojekyll` · `README.md` |
| 7 | favicon | 데이터 URI “₩” 아이콘 (외부 요청 0) |

> 미확정 유료 상품 링크·가격은 하드코딩하지 않았습니다. 고지문(“참고용 간이 추정이며 세무·법률 자문이 아닙니다”)·출처 표는 초안 그대로 유지했습니다.

## 파일 구조

```
projects/withholding-2027/
├── index.html            # 단일 파일 앱 (초안 → 배포용 정리)
├── robots.txt            # Allow / + Sitemap
├── sitemap.xml           # URL 1개 · lastmod 2026-12-26
├── .nojekyll
├── README.md
└── tests/
    ├── verify_app.py     # 정적 24 + 계산/Playwright 44 = 68 체크
    ├── report.json       # 최종 실행 결과 (68/68)
    ├── preview_desktop.png · preview_mobile.png
```

## 검증

```bash
cd projects/withholding-2027
python3 tests/verify_app.py
```

- **로컬 68/68 통과** (2026-12-26): 정적 검사(메타·GoatCounter 1회·placeholder 0·외부 리소스 0·출처·고지문) + 파이썬 독립 레퍼런스와 계산 대조(원천징수·역산·환급 추정·경계값) + Playwright(모바일 390/320·데스크톱 1280 가로 스크롤 0, 콘솔 오류 0, 실패 요청 0, 외부 요청 GoatCounter 외 0, localStorage 저장/복원, 복사 버튼, 탭, FAQ).
- 라이브 검증은 `handoffs/🧮-수령액노트-withholding-2027-배포/live_verify_report.json` 참고.

## 갱신 메모

- **2027년 3월**: 국세청이 2027년 귀속 의제경비율을 고시하면 `index.html` 스크립트 상단 `BIZ` 8개 업종의 `basic`/`excess`와 화면 안내 문구(“2025년 귀속 국세청 고시값을 잠정 적용”)를 교체.
- **쿠팡 파트너스**: 1팀 단축 링크(`?subid=webtool`) 수령 후 `<section class="aff" data-aff-slot="coupang-1" hidden>` 의 `hidden` 제거 + 상품 카드(리뷰 100개 이상) 추가. 대가성 문구·`rel="sponsored noopener"`·`target="_blank"` 유지.
- **AdSense**: 승인 광고 단위 코드 수령 후 결과 카드 위·FAQ 아래에 삽입.
- **세법 변경 시**: 소득세법 §129①3 원천징수율·지방세법 §103조의13·종합소득세 누진표(`BRACKETS`)·기본공제·표준세액공제를 확인해 갱신.
