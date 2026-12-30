# 대한민국 아마추어무선 통합 어워드 스탠딩 플랫폼 (`dxcc-kr`) 구현 결과 보고서 (V0.5)

**문서 버전:** **V0.5**  
**작성 일자:** 2026-12-09 (2026-12-30 자동화 스케줄 및 Workers KV 영구 저장 반영)  
**서비스 URL:** `https://dx.dxcc.kr/`  
**GitHub 저장소:** `https://github.com/hlamo/dxcckr`  
**기준 설계서:** [docs/HL-AwardRankWeb_v2_4.md](file:///c:/REA/AwardRankWeb/docs/HL-AwardRankWeb_v2_4.md) → [docs/HL-AwardRankWeb_v2_5.md](file:///c:/REA/AwardRankWeb/docs/HL-AwardRankWeb_v2_5.md)

---

## 1. 프로젝트 개요 및 최종 아키텍처

본 프로젝트는 ARRL DXCC(23개 부문), ARRL VUCC(50 MHz), IOTA(보류/질의), KDN(수동 CSV) 등 국내외 아마추어무선 어워드 공식 공표 기록에서 대한민국 호출부호(`HL`, `DS`, `DT`, `6K~6N`, `D7~D9`)를 자동 추출·집계하고, **Global-First 스탠딩 산출**, **연말 기준선(2010~2025년 16개년 연속) 대비 전년 증감(YoY) 및 추이 그래프**, **호출부호별 전 어워드 통합 조회**를 제공하는 무인 자동화 정적 웹 플랫폼이다.

### 1.1 핵심 설계 원칙
* **인프라 비용 0원(Zero-Cost) 구조:**
  * **수집·검증·빌드:** GitHub Actions (Public 저장소 무료 한도 내 주간 정기 수집 및 PR/푸시 자동 빌드)
  * **저장소(Git-as-a-DB):** `manual_inputs/`(관리자 입력), `data_store/`(이력·불변 연말 기준선 정본), `public/data/`(웹 배포용 JSON)
  * **정적 호스팅:** Cloudflare Pages (Zero-Build, `Build command: exit 0`, `Build output directory: public`)
* **저작권·프라이버시 준수:**
  * 원문 PDF는 `tmp/`에서만 파싱 후 즉시 폐기하며 Git에 커밋하지 않음.
  * `manual_inputs/optout.csv`를 통한 양방향 등재 제외(Opt-out) 및 `manual_inputs/callsign_aliases.csv`(`public_alias`)를 통한 구/신 호출부호 통합 지원.
* **외부 런타임 의존성 0건:**
  * 외부 CDN(Bootstrap, Chart.js 등) 없이 순수 HTML/CSS/Vanilla JS 및 inline SVG(`trend.js`)만으로 구현하여 빠른 로딩과 장기 유지보수성을 확보.

---

## 2. 계획 대비 단계별 구현 내역 (Phase 1 ~ Phase 6 + V0.5 고도화)

### 2.1 Phase 1~4: 백엔드 파이프라인 및 검증 엔진
| 단계 | 주요 커밋 | 구현 내용 및 주요 산출물 |
|---|---|---|
| **Phase 1: PoC 및 권리 검토** | `28c7e42` | • `arrl.org`, `iota-world.org`, `n4baa.com` 약관 및 `robots.txt` 검토 ([rights_review.md](file:///c:/REA/AwardRankWeb/docs/rights_review.md))<br>• PDF 파서 벤치마크(49p 기준): `PyMuPDF` **37.94 ms** vs `pdfplumber` 1,900.01 ms (50.1배 고속) → `PyMuPDF` 채택 ([poc_report.md](file:///c:/REA/AwardRankWeb/docs/poc_report.md))<br>• DXCC 3대 문법(`honor_roll`/`challenge`/`standings`) 실사 및 Honor Roll vs Standings Total 일치 검증<br>• 합성 픽스처 4종(`tests/fixtures/`), [config/awards.json](file:///c:/REA/AwardRankWeb/config/awards.json) 초안 작성 |
| **Phase 2: 스키마 및 모델** | `011b3b7` | • JSON Schema 5종(`schemas/`: `awards_config`, `latest`, `annual`, `timeline`, `registry`) 확정<br>• [scrapers/core/models.py](file:///c:/REA/AwardRankWeb/scrapers/core/models.py): 결정적 직렬화 및 `content_hash` / `source_bundle_hash` 구현<br>• `manual_inputs/` UTF-8 BOM CSV 템플릿 및 [docs/data_dictionary.md](file:///c:/REA/AwardRankWeb/docs/data_dictionary.md) 작성 |
| **Phase 3: 순위·어댑터·YoY** | `dc511d0` | • [pdf_layout.py](file:///c:/REA/AwardRankWeb/scrapers/core/pdf_layout.py): `x0` 좌표 클러스터링 동적 다단 정렬<br>• [callsign.py](file:///c:/REA/AwardRankWeb/scrapers/core/callsign.py): 기본 호출부호 추출, 한국 판정(`base_callsign` 정책으로 `HL1/N8HI` 등 외국국 제외), Alias 순환 탐지<br>• [override.py](file:///c:/REA/AwardRankWeb/scrapers/core/override.py), [ranking.py](file:///c:/REA/AwardRankWeb/scrapers/core/ranking.py): Opt-out → 구/신 병합(W3) → Override → Global-First `1224` 순위 산출<br>• [baseline.py](file:///c:/REA/AwardRankWeb/scrapers/core/baseline.py), [yoy.py](file:///c:/REA/AwardRankWeb/scrapers/core/yoy.py), 어댑터(`base.py`, `dxcc.py`, `iota.py`, `manual_csv.py`) |
| **Phase 4: 검증 게이트·CLI** | `c59b41c` | • [validator.py](file:///c:/REA/AwardRankWeb/scrapers/core/validator.py): 차단 6종(`B1`~`B6`) + 경고 4종(`W1`~`W4`), CSV `Line N` 진단<br>• [storage.py](file:///c:/REA/AwardRankWeb/scrapers/core/storage.py): `os.replace()` 원자적 교체, 400일 초과 history 정리(최신 1건·미확정 연도 보호)<br>• [timeline.py](file:///c:/REA/AwardRankWeb/scrapers/core/timeline.py): 시계열 빌드(Opt-out 결번 허용, 현행 이탈국 `latest: null`)<br>• [admin_cli.py](file:///c:/REA/AwardRankWeb/scrapers/admin_cli.py) (`export`/`validate`/`freeze`/`backfill`/`timeline`) 및 [run.py](file:///c:/REA/AwardRankWeb/scrapers/run.py) |

### 2.2 Phase 5~6 & V0.5 확장: 웹 UI, VUCC, v2.5 호출부호별 조회, 자동화
| 단계 | 주요 커밋 | 구현 내용 및 주요 산출물 |
|---|---|---|
| **Phase 5: 기본 웹 UI** | `403ec09` | • [public/index.html](file:///c:/REA/AwardRankWeb/public/index.html), Vanilla CSS([tokens.css](file:///c:/REA/AwardRankWeb/public/styles/tokens.css), [layout.css](file:///c:/REA/AwardRankWeb/public/styles/layout.css), [components.css](file:///c:/REA/AwardRankWeb/public/styles/components.css))<br>• [app.js](file:///c:/REA/AwardRankWeb/public/js/app.js), [trend.js](file:///c:/REA/AwardRankWeb/public/js/trend.js): 768px 데스크톱 표/모바일 카드 전환, ARIA 키보드 탭, inline SVG 추이 그래프, UTF-8 BOM 조회용 CSV 다운로드 |
| **DXCC 23부문 및 VUCC 확장** | `08a94aa`, `06f83a6`, `55035d6`, `edd7c3f` | • DXCC 전체 23개 부문 표시 및 2줄 탭 배치(1줄 Honor Roll~Satellite / 2줄 밴드별) + 밴드 라벨 축약(`160 M`, `70 CM`)<br>• **ARRL VUCC (`VUCC 50 MHz`)** 신설: [vucc.py](file:///c:/REA/AwardRankWeb/scrapers/adapters/vucc.py), `config/awards.json`, [test_vucc_parser.py](file:///c:/REA/AwardRankWeb/tests/test_vucc_parser.py) |
| **Phase 6: Actions & Cloudflare** | `8bc7adc`, `5fbd0c4`, `3d3021c` | • `.github/workflows/`: [sync_awards.yml](file:///c:/REA/AwardRankWeb/.github/workflows/sync_awards.yml), [manual_ingest.yml](file:///c:/REA/AwardRankWeb/.github/workflows/manual_ingest.yml), [freeze_annual.yml](file:///c:/REA/AwardRankWeb/.github/workflows/freeze_annual.yml)<br>• [public/_headers](file:///c:/REA/AwardRankWeb/public/_headers) 캐시 제어 헤더 및 [docs/admin_manual.md](file:///c:/REA/AwardRankWeb/docs/admin_manual.md)<br>• 실문서 1페이지 안내문(Preamble) 클러스터링 붕괴·Challenge 제목 오탐·`data_store/` 미존재 시 `git add` 128 오류 수정 |
| **2010~2025 16개년 백필** | `2afcb32`, `f3ad4a9`, `490fc88` | • [convert_old_records.py](file:///c:/REA/AwardRankWeb/scripts/convert_old_records.py): 2010~2023, 2025 Excel → 백필 CSV 16쌍 변환<br>• `2024_DXCC-HL.xlsx` (`2025-03-15` 기준) 추가 백필 → [2024.csv](file:///c:/REA/AwardRankWeb/manual_inputs/annual_backfill/dxcc/2024.csv) (18개 부문 1,194건) 생성 및 [2024.json](file:///c:/REA/AwardRankWeb/data_store/dxcc/annual/2024.json) 확정<br>• DXCC **2010~2025년 16개년 연속 기준선**, VUCC 2025년 기준선 확정 및 `timeline.json`/`latest.json` YoY 연동 |
| **UI 개선 (출처/CSV 버튼)** | `d65b76b` | • DXCC `[공식 출처 보기]` 버튼 클릭 시 `http://www.arrl.org/dxcc-standings` 새 창 연결<br>• `[조회용 CSV 내려받기]` 버튼을 컨트롤 바 배경색과 동화시켜 시각적 노출 최소화(hover 시 확인 가능) |
| **v2.5 호출부호별 조회 & 용어 통일** | `9948a32`, `b63ace3`, `e556ea9` | • [public/callsign.html](file:///c:/REA/AwardRankWeb/public/callsign.html), [public/js/callsign.js](file:///c:/REA/AwardRankWeb/public/js/callsign.js) 신설: 전 어워드 병렬 로드, Alias 해석, 현행 이탈국/추이 아코디언 `timeline.json` 지연 로드, 프로필 링크 복사, `_profile.csv` 다운로드 및 `B1` 업로드 차단 추가<br>• 상단 탭바 통일: `[호출부호별 조회]`를 `[ARRL DXCC]` 왼편에 배치하고, 두 페이지 모두에서 `ARRL DXCC`·`ARRL VUCC` 탭이 항상 노출되도록 구성<br>• 웹 UI 전반의 `"랭킹"` 표기를 `"스탠딩"`으로 일괄 통일 |
| **최근갱신일 · 최초 방문 게이트 · 무기한 방문자 KV** | `e692b9d`, `90e2b85`, `336defb`, `b0a8469`, `a70b45d`, `6a2bf6e`, `5c52355` | • `Tot 증감`과 `순위 기준` 사이에 **`최근갱신일`** 열 추가 (`computeLastChangedMonth()`): `timeline.json`과 `latest`를 비교해 `Current` 또는 `Total` 숫자가 실제로 변동된 가장 최근 연월(`YYYY-MM`, 예: `HL3IUA Challenge → 2022-12`) 표시<br>• 최초 접속 시 `"Enter your callsign"` 입력 모달(`#callsign-gate-backdrop`) 표시: 등재 호출부호면 `callsign.html?q=...`로 이동, 미등재 시 기본 페이지(`index.html`) 표시(`sessionStorage`로 동일 탭 내 재묻기 방지, `?award=` 파라미터 진입 시 생략)<br>• [public/js/visitors.js](file:///c:/REA/AwardRankWeb/public/js/visitors.js), [wrangler.jsonc](file:///c:/REA/AwardRankWeb/wrangler.jsonc), [src/worker.js](file:///c:/REA/AwardRankWeb/src/worker.js): **모든 방문을 KST 날짜·시간(`YYYY-MM-DD HH:MM`)과 함께 `VISITOR_KV`(`e436b8562d544ae789a9762f7e0793dd`)에 누적 영구 저장**하고, 하단에 최근 20건 기본 표시 + **`이전 방문 기록 전체 보기`** 토글 제공 |
| **수집·연간 확정 스케줄 개편** | `131b216` | • [sync_awards.yml](file:///c:/REA/AwardRankWeb/.github/workflows/sync_awards.yml): 주간 자동 수집을 **매주 금요일 08:30 KST** (`cron: '30 23 * * 4'`, 목요일 23:30 UTC)로 변경<br>• [freeze_annual.yml](file:///c:/REA/AwardRankWeb/.github/workflows/freeze_annual.yml): 연간 기준선 확정을 **매년 1월 1~3일 제외 첫 번째 토요일 09:00 KST** (`cron: '0 0 4-10 1 *'` + `TZ=Asia/Seoul date +%u` 토요일 게이트, 직전 연도 `YYYY - 1` 계산)로 변경 (2026년 기준선은 **2027-01-09(토) 09:00 KST** 자동 확정) |

---

## 3. Git 및 GitHub (`hlamo/dxcckr`) 구축·운영 결과

### 3.1 저장소 및 브랜치 운영
* **원격 저장소:** `https://github.com/hlamo/dxcckr.git` (기본 브랜치 `main`, 초기 `master`에서 `git branch -M main` 전환)
* **권한 설정:** GitHub `Settings → Actions → General → Workflow permissions`에서 **`Read and write permissions`** 활성화하여 Actions 봇이 `data_store/`·`public/`·`registry.json` 커밋을 직접 푸시할 수 있도록 구성.
* **1인 관리자 워크플로우:** 별도 Ruleset 강제 잠금으로 인한 Actions 봇 푸시 차단 교착을 방지하기 위해 단일 `main` 브랜치로 운영하며, PR 시 `manual_ingest.yml`의 `validate-manual-inputs` 체크를 통해 오류를 사전 차단.
* **로컬/원격 동기화 (`git rebase`):** GitHub Actions(`sync_awards.yml`, `manual_ingest.yml`)가 `origin/main`에 자동 데이터 커밋(예: `84af416`, `2c3a1a3`, `f3ad4a9`, `169c3e4`, `8aecb57`, `c24631c`)을 생성하므로, 로컬 작업 푸시 전 `fetch first` 충돌 시 `git fetch origin` + `git rebase origin/main`으로 이력을 깔끔하게 직렬화하여 운영.

### 3.2 GitHub Actions 워크플로우 3종
1. **[sync_awards.yml](file:///c:/REA/AwardRankWeb/.github/workflows/sync_awards.yml):**
   * 매주 금요일 KST 08:30 (`cron: '30 23 * * 4'`, UTC 목요일 23:30) 자동 실행 + 수동 실행(`workflow_dispatch`).
   * `award: all`, `dry_run: false`, `force: true` 초기 가동 시 **2분 44초** 만에 DXCC 23개 부문 및 VUCC 50 MHz 실제 데이터를 수집·커밋 완료.
   * 이후 정기 크론(`8aecb57`, `c24631c`)도 무인으로 정상 동작 중.
2. **[manual_ingest.yml](file:///c:/REA/AwardRankWeb/.github/workflows/manual_ingest.yml):**
   * `manual_inputs/**` 또는 `config/**` 변경 푸시/PR 시 자동 검증 및 `latest.json`·`timeline.json`·`registry.json` 재빌드.
   * 2010~2025년 백필 커밋(`2afcb32` → `f3ad4a9`, `490fc88` → `169c3e4`) 푸시 후 자동 실행되어 전체 시계열과 YoY를 정상 동기화함.
3. **[freeze_annual.yml](file:///c:/REA/AwardRankWeb/.github/workflows/freeze_annual.yml):**
   * 매년 **1월 1~3일을 제외한 첫 번째 토요일 09:00 KST** (1월 4~10일 중 토요일, `cron: '0 0 4-10 1 *'` + KST 토요일 게이트)에 실행되어 직전 연도 연말 기준선(`annual/{YYYY}.json`)을 불변 확정하고 보고 Issue를 생성하도록 구성.

---

## 4. Cloudflare Workers (Static Assets, `dx.dxcc.kr`) 배포·KV·캐시 결과

### 4.1 배포, Worker 진입점 및 `VISITOR_KV` 설정
* **연결 방식:** Cloudflare Dashboard → `Compute (Workers & Pages)` → `dxcckr` (Workers with Static Assets) → GitHub `hlamo/dxcckr` 연동.
* **빌드 및 Worker 설정 ([wrangler.jsonc](file:///c:/REA/AwardRankWeb/wrangler.jsonc), [src/worker.js](file:///c:/REA/AwardRankWeb/src/worker.js)):**
  * **Production branch:** `main`
  * **Build command:** `exit 0` / **Assets directory:** `./public`
  * **Worker Entry (`main: "src/worker.js"`):** 정적 자산만 있는 Worker에서는 대시보드의 `Bindings` 추가가 잠금(`"Bindings cannot be added to a Worker that only has static assets."`)되고 `functions/` 폴더도 무시되므로, `wrangler.jsonc` + `src/worker.js`를 도입해 `/api/visitors` 요청은 `env.VISITOR_KV`로 처리하고 나머지 요청은 `env.ASSETS.fetch(request)`로 정적 배포하도록 구성.
* **커스텀 도메인:** `dx.dxcc.kr` 연결 완료 (HTTPS 자동 적용).
* **Clean URLs 동작 확인:** `/callsign.html` 접근 시 `/callsign`으로도 정상(HTTP 200) 라우팅되며, `?q=...` 쿼리스트링도 정상 유지됨.
* **`VISITOR_KV` 영구 저장 활성화 확인:** Cloudflare `Storage & Databases → KV`에 `VISITOR_KV`(`id: e436b8562d544ae789a9762f7e0793dd`) 네임스페이스를 생성하고 [wrangler.jsonc](file:///c:/REA/AwardRankWeb/wrangler.jsonc)의 `kv_namespaces`에 직접 선언하여, 이후 `git push`나 `sync_awards.yml` 자동 배포 시에도 바인딩이 해제되지 않도록 영구 고정함. 로컬 환경(`localhost`)에서는 `localStorage` 폴백으로 에러 없이 동작함.

### 4.2 캐시 제어 전략 ([public/_headers](file:///c:/REA/AwardRankWeb/public/_headers))
```text
/
  Cache-Control: no-cache

/index.html
  Cache-Control: no-cache

/callsign.html
  Cache-Control: no-cache

/registry.json
  Cache-Control: no-cache

/js/*
  Cache-Control: no-cache

/styles/*
  Cache-Control: no-cache

/data/*
  Cache-Control: public, max-age=3600, stale-while-revalidate=86400
```
* HTML/CSS/JS/`registry.json`은 매 접속 시 재검증(`no-cache`)하여 UI/메타 변경이 즉시 반영되도록 설계.
* 용량이 큰 `/data/*` JSON은 1시간 캐시 + 24시간 SWR을 적용하되, 프론트엔드([app.js](file:///c:/REA/AwardRankWeb/public/js/app.js), [callsign.js](file:///c:/REA/AwardRankWeb/public/js/callsign.js))가 `registry.json`의 해시 앞 8자(`?v={hash8}`)를 붙여 요청하므로 데이터 갱신 즉시 캐시가 무효화됨.
* **운영 참고:** 무료 플랜 기준 `git push` 후 Cloudflare Pages 배포 파이프라인 완료까지 약 **2~5분** 소요됨을 실제 운영 중 확인.

---

## 5. 과거 기준선(2010~2025) 백필 및 주요 트러블슈팅 요약

### 5.1 16개년 연속 백필 (`2010~2025`)
* **Format A (2010~2022년, 13개 Excel):** `Mode별`, `Band별`, `챌린지` 시트. 연도별 `160m`/`6m` 위치 변동을 동적 셀 스캔으로 해결, `2010_DXCC_Result(HL).xlsx` 내 오타(`2010-Mar-5`)를 `2011-03-05`로 정규화, Honor Roll 상한 `current_range`를 `[330, 350]`으로 조정(2011년 341 엔티티 대응).
* **Format B (2023년, 2025년 Excel):** `2023_DXCC_Standing.xlsx`의 중앙 정렬 제목으로 인한 열 밀림을 `No == 1` 행 기반 서브블록 그룹핑으로 해결(누락 80행 복구 → 1,151건). `2025_DXCC.xlsx` 우측 `2025 VUCC`를 `vucc/2025.csv` (20건)로 분리 추출.
* **2024년 12월 기준 추가 (`2024_DXCC-HL.xlsx`):** `2025-03-15` 기준 `HR_CH`, `MODE`, `BAND` 시트에서 18개 부문 **1,194건** 추출(`HL1/N8HI` 제외)하여 2010~2025년 **16개년 공백 없는 연속 시계열** 완성.

### 5.2 주요 트러블슈팅 기록
1. **실문서 PDF 파싱 (`3d3021c`):** DXCC/VUCC PDF 1페이지 상단 안내문이 다단 클러스터링 및 제목 탐지를 방해하던 문제를 `y0 < 75.0` 제목 제한 및 `page1_body_y_ratio` 분리로 해결.
2. **초기 Actions `git add` 오류 (`3d3021c`):** `data_store/` 미존재 시 `exit code 128` 발생 → `[ -d data_store ]` 존재 확인 가드 추가.
3. **v2.5 `callsign.js` 원본 기준일 표기 누락 수정 (`9948a32`):** `latest.json`의 `source_published_at`이 최상위가 아닌 `latest.source.source_published_at`에 위치함을 확인하고 fallback 경로를 보완.

---

## 6. 최종 검증 결과

### 6.1 자동화 테스트 및 데이터 무결성
* **단위/통합 테스트 (`python -m pytest -q`):** **81개 전체 테스트 100% 통과** (`test_callsign`, `test_schema`, `test_override`, `test_ranking`, `test_yoy_timeline`, `test_dxcc_parser`, `test_iota_parser`, `test_vucc_parser`, `test_manual_csv`, `test_validator` `_view`/`_profile` B1 차단 포함, `test_baseline`, `test_roundtrip`).
* **백필 CSV 검증 (`validate_path`):** DXCC 16개년(`2010~2025`) + VUCC 2025년 총 **17개 파일 전수 통과**.

### 6.2 로컬 및 라이브 서비스(`https://dx.dxcc.kr/`) 검증
* **메인 페이지 (`index.html`):**
  * 상단 탭바 `[호출부호별 조회]` · `[ARRL DXCC]`(23개 부문, 2줄 배치) · `[ARRL VUCC]`(`VUCC 50 MHz`) 정상 표시.
  * 16개년 기준선(`[2010..2025]`) 전환 및 YoY 증감, `최근갱신일` 실제 점수 변동 연월(`Challenge` 기준 `HL3IUA` `2022-12`, `DS1JFY` `2026-12`, `DS5USH` `2025-12`, `DS3HWS` `2024-12`, `DS5JMG` `2011-12` 등), `[추이]` 상세 패널, `[공식 출처 보기]`(`http://www.arrl.org/dxcc-standings` 새 창), 배경색 동화 `[조회용 CSV 내려받기]` 정상 동작.
  * 최초 접속 `"Enter your callsign"` 모달(미등재 `HL0ZZZ` → 기본 페이지 표시, 등재 `HL3IUA` → `callsign.html?q=HL3IUA` 이동) 및 최하단 `최근 방문자 Callsign` 칩(기본 최근 20국 + 20국 초과 시 전체 보기 토글) 표시, `https://dx.dxcc.kr/api/visitors` `mode: "kv"` 응답 확인.
* **호출부호 통합 조회 (`callsign.html` / `/callsign`):**
  * 자동완성 `<datalist>`(340개 호출부호), 예시 칩(`HL3IUA`, `HL5NBM`, `HL2IFR`), 다중 어워드(`DS4EOI` 기준 DXCC 2부문 + VUCC 1부문) 통합 렌더링, 아코디언 SVG 추이 그래프, 미등재(`HL0ZZZ`) 안내 정상 확인.
  * 데스크톱(`1280px`) 테이블 및 모바일(`360px`) 카드 전환 시 가로 넘침 **0건**, 콘솔 에러 **0건**, 외부 도메인 요청 **0건**.

---

## 7. 향후 운영 안내 (V0.5 이후)
* **배포 반영:** 로컬 수정 후 커밋 시 `git pull --rebase origin main` 후 `git push origin main`을 실행하면 Cloudflare Pages에 2~5분 내 반영됨.
* **연말 기준선 첫 자동 확정:** **2026-12-31 23:59:59 KST** 기준 스냅샷을 **2027-01-09(토) 09:00 KST**(1월 1~3일 제외 첫 번째 토요일)에 `freeze_annual.yml`이 자동 확정하며, 생성된 보고 Issue를 1월 31일까지 검토하면 됨.

---

## 8. 후속 세션 인계 가이드: 신규 어워드(WAZ 등) 추가 방법

> 이 절은 다른 AI 세션이나 개발자가 기존 코드를 처음부터 다시 탐색하지 않고도 **CQ WAZ(`n4baa.com`), IOTA, 국내 수동 어워드(KDN 등)**를 즉시 추가·검증·배포할 수 있도록 실제 모듈 구조와 정확한 인터페이스 기준으로 정리한 핸드오프 가이드이다.

### 8.1 현재 코드베이스 핵심 파일 맵 (현재 상태 기준)
* **설정 및 스키마:**
  * [config/awards.json](file:///c:/REA/AwardRankWeb/config/awards.json): 마스터 어워드 설정 (`schema_version: "2.5"`). 현재 `dxcc`(enabled), `vucc`(enabled), `iota`(disabled), `kdn`(disabled) 정의됨.
  * `schemas/awards_config.schema.json`, `latest.schema.json`, `annual.schema.json`, `timeline.schema.json`, `registry.schema.json`
* **백엔드 파이프라인 (`scrapers/`):**
  * [scrapers/adapters/base.py](file:///c:/REA/AwardRankWeb/scrapers/adapters/base.py): `BaseAdapter`, `PoliteHttpClient`, `DiscoveredSource`, `FetchedSource`
  * [scrapers/adapters/dxcc.py](file:///c:/REA/AwardRankWeb/scrapers/adapters/dxcc.py), [vucc.py](file:///c:/REA/AwardRankWeb/scrapers/adapters/vucc.py), [iota.py](file:///c:/REA/AwardRankWeb/scrapers/adapters/iota.py), [manual_csv.py](file:///c:/REA/AwardRankWeb/scrapers/adapters/manual_csv.py)
  * [scrapers/run.py](file:///c:/REA/AwardRankWeb/scrapers/run.py): `get_adapter()`, `_hub_url_for_award()`, 7단계 파이프라인 실행기 (`python -m scrapers.run --award <id|all> [--dry-run] [--force]`)
  * [scrapers/admin_cli.py](file:///c:/REA/AwardRankWeb/scrapers/admin_cli.py): `validate`, `backfill`, `freeze`, `timeline`, `export`
  * [scrapers/core/validator.py](file:///c:/REA/AwardRankWeb/scrapers/core/validator.py): `B1`~`B6`, `W1`~`W4` 검증 게이트 (`_view.csv`·`_profile.csv` 차단 포함)
* **프론트엔드 (`public/`, Zero-Build):**
  * [public/index.html](file:///c:/REA/AwardRankWeb/public/index.html) & [public/js/app.js](file:///c:/REA/AwardRankWeb/public/js/app.js): `registry.json`의 `enabled: true` 어워드를 동적으로 읽어 상단 탭·부문 탭·스탠딩 표를 생성.
  * [public/callsign.html](file:///c:/REA/AwardRankWeb/public/callsign.html) & [public/js/callsign.js](file:///c:/REA/AwardRankWeb/public/js/callsign.js): `enabled: true` 모든 어워드의 `latest.json`을 병렬 로드해 호출부호별 전 어워드·부문 통합 프로필 표시.
  * [public/js/trend.js](file:///c:/REA/AwardRankWeb/public/js/trend.js): `window.TrendChart.render(...)` 공용 inline SVG 렌더러.
  * [public/js/visitors.js](file:///c:/REA/AwardRankWeb/public/js/visitors.js), [wrangler.jsonc](file:///c:/REA/AwardRankWeb/wrangler.jsonc), [src/worker.js](file:///c:/REA/AwardRankWeb/src/worker.js): 전체 방문자 무기한 기록·하단 푸터 렌더링(`VISITOR_KV` 영구 저장 / 로컬 `localStorage` 폴백).

### 8.2 신규 자동 수집 어워드(예: WAZ) 추가 6단계 절차

#### Step 1. 사전 권리 검토 및 실문서 PoC (필수)
1. 대상 사이트(예: CQ WAZ `https://n4baa.com` 또는 공식 허브)의 `robots.txt` 및 이용약관을 확인하고 [docs/rights_review.md](file:///c:/REA/AwardRankWeb/docs/rights_review.md)에 Go/No-Go 판정을 추가한다.
2. 원문 파일(HTML 표 / PDF / Excel 등)을 `tmp/`에만 받아 구조를 파악한다. (`tmp/`는 `.gitignore` 대상이며 절대 커밋 금지)
3. 확인 항목:
   * 부문(Category) 목록 (예: Mixed, CW, SSB, RTTY, 160M, 80M 등) 및 `source_kind`
   * 점수 지표 (`has_current` / `has_total` / `rank_metric`, WAZ의 경우 보통 Zone 수 `1~40` 범위)
   * 원본 기준일(`source_published_at`, `YYYY-MM-DD`) 추출 위치
   * 공식 글로벌 순위 표기 여부 (`source_global_rank`)

#### Step 2. `scrapers/adapters/waz.py` 구현
[scrapers/adapters/base.py](file:///c:/REA/AwardRankWeb/scrapers/adapters/base.py)의 `BaseAdapter`를 상속하여 구현한다 (`vucc.py` 또는 `iota.py` 참고):
```python
class WazAdapter(BaseAdapter):
    def discover(self) -> list[DiscoveredSource]:
        # self.http_client.get_bytes(WAZ_HUB_URL)로 허브 페이지 조회 (robots.txt + 2초 딜레이 자동 준수)
        # self.award_config.categories 각 항목에 대해 DiscoveredSource(category_key, url, source_published_at, title) 반환

    def parse_global(
        self,
        fetched: FetchedSource,
        category: CategoryConfig,
    ) -> tuple[list[RawStationEntry], list[str]]:
        # fetched.local_path 또는 fetched.raw_bytes 파싱
        # RawStationEntry(callsign, current_count, total_count, source_global_rank, raw_token, notes) 리스트와 warnings 반환
```
* **주의:** 한국 호출부호 필터링이나 Alias/Opt-out/순위 계산은 어댑터에서 하지 않는다. 어댑터는 **전체 세계 스테이션(`RawStationEntry`)만 정확히 파싱**하면 `scrapers/run.py`가 공통으로 Global-First 순위·한국 필터·YoY·스토리지 저장을 처리한다.

#### Step 3. `scrapers/run.py` 어댑터 등록
[scrapers/run.py](file:///c:/REA/AwardRankWeb/scrapers/run.py)의 두 함수에 새 어댑터를 연결한다:
1. `get_adapter(award_cfg, manual_inputs_dir)`: `if award_cfg.adapter == "waz": return WazAdapter(award_cfg)` 추가
2. `_hub_url_for_award(award_cfg)`: `if award_cfg.adapter == "waz": return WAZ_HUB_URL` 추가

#### Step 4. `config/awards.json` 및 `manual_inputs/overrides/waz.csv` 추가
1. [config/awards.json](file:///c:/REA/AwardRankWeb/config/awards.json)의 `"awards"` 배열에 새 항목을 추가한다 (`vucc` 항목 구조 참고):
   * `"award_id": "waz"`, `"label": "CQ WAZ"`, `"type": "auto"`, `"adapter": "waz"`, `"enabled": true`
   * `"rank_basis": "official_single"` (단일 공식 목록 기준), `"baseline_policy": "as_held_dec31"`, `"kr_policy": "base_callsign"`
   * 각 카테고리별 `key`, `label`, `group`(2줄 탭 그룹명), `source_kind`, `rank_metric`, `has_current`, `has_total`, `current_range`, `total_range`, `min_world_count` 지정.
2. `manual_inputs/overrides/waz.csv` 빈 템플릿(UTF-8 BOM 헤더: `category_key,callsign,action,current_count,total_count,notes,applies_to_source_date,expires_at`)을 생성한다.

#### Step 5. 프론트엔드(`public/`) 확인 (대부분 자동 연동, 예외만 체크)
* [app.js](file:///c:/REA/AwardRankWeb/public/js/app.js)와 [callsign.js](file:///c:/REA/AwardRankWeb/public/js/callsign.js)는 `registry.json`에서 `enabled: true`인 어워드를 자동으로 읽어 탭과 통합 조회 섹션을 생성하므로 **별도 하드코딩 수정 없이 자동 표시**된다.
* **선택적 UI 커스터마이징 확인 포인트:**
  1. `app.js`의 `officialUrl` 분기(417행 부근): 현재 `dxcc`만 `http://www.arrl.org/dxcc-standings`로 고정하고 그 외는 `catSrc.url`을 사용함. WAZ `[공식 출처 보기]` 버튼을 허브 URL로 보내고 싶다면 분기에 추가.
  2. `app.js`의 카테고리 2줄 탭 분기(`renderCategoryTabs`): 현재 `dxcc`의 밴드 그룹 분리를 어떻게 처리하는지 확인 후, WAZ 카테고리 수에 맞게 필요 시 조정.

#### Step 6. 단위 테스트, Dry-Run 및 라이브 수집
1. `tests/fixtures/`에 **가상 호출부호 기반** 합성 픽스처를 만들고 `tests/test_waz_parser.py` 작성 (`tests/test_vucc_parser.py` 참고).
2. 전체 테스트 실행: `python -m pytest -q` (기존 81개 + 신규 테스트 모두 통과 확인).
3. Dry-Run 실행으로 실제 사이트 파싱 및 검증 게이트 통과 확인:
   ```powershell
   python -m scrapers.run --award waz --dry-run
   ```
4. 정상 확인 후 실제 생성 및 로컬 웹 확인:
   ```powershell
   python -m scrapers.run --award waz
   python -m http.server 8080 -d public
   ```
5. `tmp/`가 비어 있는지 확인 후 커밋·푸시 (`git push origin main`) → GitHub Actions `sync_awards.yml` 자동 수집 대상(`--award all`)에 즉시 포함되고 Cloudflare Pages(`https://dx.dxcc.kr/`)에 반영됨.

### 8.3 참고: IOTA 활성화 및 수동 어워드(KDN 등) 추가 방법
* **IOTA (`award_id: "iota"`):** 이미 [scrapers/adapters/iota.py](file:///c:/REA/AwardRankWeb/scrapers/adapters/iota.py) 및 `config/awards.json` 항목이 구현되어 있으므로, 권리 질의 승인 후 `enabled: true`로 변경하고 `--dry-run` 검증만 수행하면 된다.
* **수동 전용 어워드 (예: `kdn` 또는 신규 국내 어워드):** 별도 파이썬 어댑터 작성 없이 `config/awards.json`에 `"type": "manual"`, `"adapter": "manual_csv"`, `"enabled": true`로 설정하고, `manual_inputs/awards/{award_id}/meta.json` 및 `records.csv` (UTF-8 BOM)를 작성한 뒤 `python -m scrapers.admin_cli validate --path manual_inputs/awards/{award_id}/records.csv` 및 `python -m scrapers.run --award {award_id}`를 실행하면 된다.
* **과거 연말 기준선 백필이 있는 경우:** `manual_inputs/annual_backfill/{award_id}/{YYYY}.csv` (+ 선택 `{YYYY}.meta.json`) 작성 후 `python -m scrapers.admin_cli backfill --award {award_id} --year {YYYY}` → `python -m scrapers.admin_cli timeline --award {award_id}` 순서로 반영한다.

