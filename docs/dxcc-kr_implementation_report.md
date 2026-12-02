# 대한민국 아마추어무선 통합 어워드 랭킹 플랫폼 (`dxcc-kr`) 구현 보고서 (웹 v0.5)

**릴리스 버전:** **웹 v0.5**  
**작성 일자:** 2026-11-30 (2024년 데이터 보완: 2026-12-02)  
**서비스 URL:** `https://dx.dxcc.kr/`  
**GitHub 저장소:** `https://github.com/hlamo/dxcckr`  
**기준 설계서:** [docs/HL-AwardRankWeb_v2_4.md](file:///c:/REA/AwardRankWeb/docs/HL-AwardRankWeb_v2_4.md)

---

## 1. 프로젝트 개요 및 아키텍처 요약

본 프로젝트는 ARRL DXCC(23개 부문), ARRL VUCC(50 MHz), IOTA(보류/질의), KDN(수동 CSV) 등 국내외 아마추어무선 어워드 공식 공표 기록에서 대한민국 호출부호(`HL`, `DS`, `DT`, `6K~6N`, `D7~D9`)를 추출·집계하고, **Global-First 순위**와 **연말 기준선(2010~2025년) 대비 전년 증감(YoY) 및 16개년 추이 그래프**를 제공하는 무인 자동화 정적 웹 플랫폼이다.

* **인프라 비용 0원 구조:** GitHub Actions(수집·검증·기준선 확정) + Git-as-a-DB(`manual_inputs/`, `data_store/`) + Cloudflare Pages(정적 호스팅, Zero-Build)
* **프라이버시·저작권 준수:** 원문 PDF는 `tmp/`에서만 처리 후 즉시 폐기하며 Git에 커밋하지 않고, `optout.csv` 및 `callsign_aliases.csv`(`public_alias`)를 통해 등재 제외 및 호출부호 변경을 지원한다.

---

## 2. 단계별 구현 내역 및 커밋 이력 (웹 v0.5 기준)

| 단계 | 커밋 해시 | 주요 구현 내용 및 산출물 |
|---|---|---|
| **Phase 1: 원본 PoC 및 사용 권한 검토** | `28c7e42` | • `arrl.org`, `iota-world.org`, `n4baa.com` 약관·`robots.txt` 검토 ([rights_review.md](file:///c:/REA/AwardRankWeb/docs/rights_review.md))<br>• `PyMuPDF` vs `pdfplumber` 벤치마크: 49p 기준 **37.94 ms vs 1,900.01 ms (50.1배 고속)** → `PyMuPDF`(AGPL-3.0) 선정 ([poc_report.md](file:///c:/REA/AwardRankWeb/docs/poc_report.md))<br>• DXCC 3대 문법(`honor_roll`/`challenge`/`standings`) 실사 및 Honor Roll vs Standings Total 100% 일치 검증<br>• 합성 픽스처 4종(`tests/fixtures/`), [config/awards.json](file:///c:/REA/AwardRankWeb/config/awards.json) 초안, [tests/test_callsign.py](file:///c:/REA/AwardRankWeb/tests/test_callsign.py) 작성 |
| **Phase 2: 스키마 확정 및 데이터 모델** | `011b3b7` | • JSON Schema 5종(`schemas/`: `awards_config`, `latest`, `annual`, `timeline`, `registry`)<br>• [scrapers/core/models.py](file:///c:/REA/AwardRankWeb/scrapers/core/models.py) (결정적 직렬화, `content_hash`, `source_bundle_hash`) 및 [config.py](file:///c:/REA/AwardRankWeb/scrapers/core/config.py)<br>• `manual_inputs/` UTF-8 BOM CSV 템플릿 및 [docs/data_dictionary.md](file:///c:/REA/AwardRankWeb/docs/data_dictionary.md) 작성 |
| **Phase 3: 순위 엔진 · 어댑터 · YoY** | `dc511d0` | • [pdf_layout.py](file:///c:/REA/AwardRankWeb/scrapers/core/pdf_layout.py): `x0` 좌표 클러스터링 동적 다단 정렬<br>• [callsign.py](file:///c:/REA/AwardRankWeb/scrapers/core/callsign.py): 기본 호출부호 추출, 한국 판정, Alias 체인/순환 탐지<br>• [override.py](file:///c:/REA/AwardRankWeb/scrapers/core/override.py), [ranking.py](file:///c:/REA/AwardRankWeb/scrapers/core/ranking.py): 양방향 Opt-out → 구/신 동시등재 병합(W3) → Override → Global-First `1224` 순위<br>• [baseline.py](file:///c:/REA/AwardRankWeb/scrapers/core/baseline.py), [yoy.py](file:///c:/REA/AwardRankWeb/scrapers/core/yoy.py), 어댑터(`base.py`, `dxcc.py`, `iota.py`, `manual_csv.py`) |
| **Phase 4: 검증 게이트 · 저장소 · CLI** | `c59b41c` | • [validator.py](file:///c:/REA/AwardRankWeb/scrapers/core/validator.py): 차단 6종(`B1`~`B6`) + 경고 4종(`W1`~`W4`), CSV `Line N` 진단<br>• [storage.py](file:///c:/REA/AwardRankWeb/scrapers/core/storage.py): `os.replace()` 원자적 교체, 400일 초과 history 정리(최신 1건 및 미확정 연도 보호)<br>• [timeline.py](file:///c:/REA/AwardRankWeb/scrapers/core/timeline.py): 시계열 빌드(Opt-out 결번 허용, 이탈국 `latest: null`)<br>• [admin_cli.py](file:///c:/REA/AwardRankWeb/scrapers/admin_cli.py) (`export`/`validate`/`freeze`/`backfill`/`timeline`) 및 [run.py](file:///c:/REA/AwardRankWeb/scrapers/run.py) |
| **Phase 5: 반응형 정적 웹 UI** | `403ec09` | • [public/index.html](file:///c:/REA/AwardRankWeb/public/index.html), Vanilla CSS([tokens.css](file:///c:/REA/AwardRankWeb/public/styles/tokens.css), [layout.css](file:///c:/REA/AwardRankWeb/public/styles/layout.css), [components.css](file:///c:/REA/AwardRankWeb/public/styles/components.css))<br>• [app.js](file:///c:/REA/AwardRankWeb/public/js/app.js), [trend.js](file:///c:/REA/AwardRankWeb/public/js/trend.js): 외부 CDN 요청 0건, 768px 테이블/카드 전환, ARIA 키보드 탭, inline SVG 추이 그래프, UTF-8 BOM 조회용 CSV 다운로드 |
| **UI 개선 및 VUCC 50 MHz 확장** | `08a94aa`, `06f83a6`, `55035d6`, `edd7c3f` | • DXCC 전체 23개 부문 표시 및 2줄 탭 배치(1줄 Honor Roll~Satellite / 2줄 밴드별)<br>• 밴드 라벨 축약(`160 Meters` → `160 M`, `70 Centimeters` → `70 CM`)<br>• **ARRL VUCC (`VUCC 50 MHz`)** 신설: [scrapers/adapters/vucc.py](file:///c:/REA/AwardRankWeb/scrapers/adapters/vucc.py), `config/awards.json`, `manual_inputs/overrides/vucc.csv`, [tests/test_vucc_parser.py](file:///c:/REA/AwardRankWeb/tests/test_vucc_parser.py) |
| **Phase 6: Actions · Cloudflare · 매뉴얼** | `8bc7adc`, `5fbd0c4` | • `.github/workflows/`: [sync_awards.yml](file:///c:/REA/AwardRankWeb/.github/workflows/sync_awards.yml), [manual_ingest.yml](file:///c:/REA/AwardRankWeb/.github/workflows/manual_ingest.yml), [freeze_annual.yml](file:///c:/REA/AwardRankWeb/.github/workflows/freeze_annual.yml)<br>• [public/_headers](file:///c:/REA/AwardRankWeb/public/_headers) 캐시 제어 헤더 및 [docs/admin_manual.md](file:///c:/REA/AwardRankWeb/docs/admin_manual.md)<br>• `repo_url`을 `https://github.com/hlamo/dxcckr`로 설정 및 기본 브랜치 `main` 전환 |
| **실문서 파싱 · 워크플로우 버그 수정** | `3d3021c` | • 1페이지 안내문(Preamble)으로 인한 다단 컬럼 클러스터링 붕괴 및 Challenge 제목 오탐 수정<br>• `data_store/` 미존재 시 `git add` 128 오류 방어 |
| **자동 수집 가동 및 2010~2025년 과거 기준선 백필** | `84af416`, `2c3a1a3`, `2afcb32`, `f3ad4a9` | • [scripts/convert_old_records.py](file:///c:/REA/AwardRankWeb/scripts/convert_old_records.py): `old-records/` 내 15개년 Excel(2010~2023, 2025) → 백필 CSV 16쌍 변환 및 전수 검증(16/16 통과)<br>• `2024_DXCC-HL.xlsx` (`2025-03-15` 기준) 추가 백필 → `dxcc/2024.csv` (18개 부문 1,194건) 생성 및 검증 통과<br>• `config/awards.json` Honor Roll `current_range` 상한 `[330, 350]` 조정 (2011년 341 엔티티 대응)<br>• `data_store/dxcc/annual/*.json` (16개년 연속, `2010~2025`) 및 `data_store/vucc/annual/2025.json` 확정<br>• `latest.json` YoY(2025년 기준선 대비) · `timeline.json` 16년 시계열 빌드 및 [trend.js](file:///c:/REA/AwardRankWeb/public/js/trend.js) X축 `'YY` 축약 표시 |

---

## 3. GitHub 및 Cloudflare Pages 구축 · 운영 설정 과정

### 3.1 GitHub 저장소 (`hlamo/dxcckr`) 설정
1. **원격 저장소 연결 및 푸시:**
   * 로컬 `master` 브랜치를 `main`으로 전환(`git branch -M main`) 후 `origin`(`https://github.com/hlamo/dxcckr.git`)에 푸시.
2. **Actions 쓰기 권한:**
   * `Settings → Actions → General → Workflow permissions`에서 **`Read and write permissions`** 활성화.
3. **브랜치 보호 정책 (1인 관리자 운영 최적화):**
   * 개인 저장소 Ruleset의 `Bypass list`에서 `GitHub Actions` 기본 앱 선택이 제한되어 있으므로, 별도 Ruleset 강제 잠금 없이 단일 `main` 브랜치로 운영.
   * 관리자 CSV 수정 시 PR을 올리면 `manual_ingest.yml`의 `validate-manual-inputs` 체크가 자동 실행되므로, 초록색 통과 확인 후 직접 머지하는 워크플로우 채택.
4. **초기 실제 데이터 수집 (`Sync Awards`) 및 자동 백필 반영 (`Manual Ingest`):**
   * `Actions → Sync Awards → Run workflow` (`award: all`, `dry_run: false`, `force: true`) 실행하여 **2분 44초** 만에 ARRL DXCC 23개 부문 및 ARRL VUCC 50 MHz 실제 데이터 수집·커밋 완료.
   * 2010~2025년 백필 커밋(`2afcb32`) 푸시 후 `manual_ingest.yml`이 자동 실행되어 `f3ad4a9`로 전체 기준선·시계열·YoY 동기화 완료.

### 3.2 Cloudflare Pages 배포 설정
1. **연결 경로:** Cloudflare Dashboard → `Compute (Workers & Pages)` → `Create` → **`Pages`** 탭 → `Import an existing Git repository` → `hlamo/dxcckr` 연결.
2. **빌드 설정:**
   * **Production branch:** `main`
   * **Framework preset:** `None`
   * **Build command:** `exit 0`
   * **Build output directory:** `public`
3. **커스텀 도메인 및 캐시 헤더:**
   * 커스텀 도메인 **`dx.dxcc.kr`** 연결 완료.
   * [public/_headers](file:///c:/REA/AwardRankWeb/public/_headers)를 통해 HTML/JS/CSS/`registry.json`은 `no-cache`, `/data/*`는 `public, max-age=3600, stale-while-revalidate=86400`(프론트엔드 `?v={hash8}` 쿼리로 즉시 무효화) 적용.
   * *(참고)* 무료 플랜 기준 `git push` 후 Cloudflare Pages 배포 반영까지 약 **2~5분** 소요됨.

---

## 4. 2010~2025년 과거 데이터 백필 및 트러블슈팅 기록

### 4.1 2010~2025년 과거 Excel 백필 (`scripts/convert_old_records.py`)
* **Format A (2010~2022년, 13개 파일):** `Mode별`, `Band별`, `챌린지` 시트 구조.
  * `160m`/`6m`이 연도별로 `10m` 우측 또는 `80m` 하단에 혼재되어 동적 셀 스캔으로 처리.
  * `2010_DXCC_Result(HL).xlsx` 내 `2010-Mar-5` 발표일 오타를 `Mode별` 기준 `2011-03-05`로 정규화.
  * `현존` 열에서 해당 연도 Honor Roll 기준(`현존 DXCC - 9`, 2011년은 341 기준 332, 그 외 331) 이상만 `*_hr`로 분리.
* **Format B (2023년, 2025년, 2개 파일):** `HR&CHALL`, `MODE`, `BAND` 시트 구조.
  * `2023_DXCC_Standing.xlsx`의 `MODE` 시트에서 `MIXID`/`PHONE` 제목이 중앙 정렬되어 첫 열(`No=1`)이 제목 왼쪽에 위치하는 현상을 `No == 1` 행 기반 서브블록 그룹핑으로 해결(누락 80행 복구 → 2023년 총 1,151건).
  * `2025_DXCC.xlsx`의 `BAND` 시트 우측 `2025 VUCC`를 `vucc/2025.csv` (`vucc_50m`, 20건)로 분리 추출.
* **2024년 12월 기준 추가 백필 (`2024_DXCC-HL.xlsx`):** `2025-03-15` 기준 `HR_CH`, `MODE`, `BAND` 시트에서 18개 부문 1,194건 추출([2024.csv](file:///c:/REA/AwardRankWeb/manual_inputs/annual_backfill/dxcc/2024.csv)), `HL1/N8HI` 제외 후 [2024.json](file:///c:/REA/AwardRankWeb/data_store/dxcc/annual/2024.json) 확정 (`sha256:fe9bed8b...`).
* **데이터 정제:** `*` 기호 제거, 동일 시트 중복 호출부호(`HL3EHK`, `DS3HWS`, `HL2CFY`, `HL9KB`) 최고값 병합, 국내 운용 외국국 `HL1/N8HI` 전 연도 제외(`base_callsign` 정책).

### 4.2 실서버 가동 트러블슈팅 (`3d3021c`)
1. **DXCC Challenge `B1` 제목 불일치 및 VUCC 1페이지 컬럼 정렬 오류 (`exit code 1`):**
   * 1페이지 안내문(`y0 = 113`)의 `"Honor Roll"` 문구 오탐 및 전체 폭 안내문으로 인한 `x0` 컬럼 뭉침 현상을 `y0 < 75.0` 제목 제한 및 `page1_body_y_ratio` 분리를 통해 해결.
2. **초기 실행 시 `git add public/ data_store/` 실패 (`exit code 128`):**
   * 3개 워크플로우 모두 `[ -d data_store ] && git add data_store/` 존재 확인 가드 추가.

---

## 5. 웹 v0.5 최종 검증 결과

* **자동화 단위 테스트 (`python -m pytest -v`):** **80개 전체 테스트 케이스 100% 통과** (`test_callsign`, `test_schema`, `test_override`, `test_ranking`, `test_yoy_timeline`, `test_dxcc_parser`, `test_iota_parser`, `test_vucc_parser`, `test_manual_csv`, `test_validator`, `test_baseline`, `test_roundtrip`).
* **백필 CSV 검증 (`validate_path`):** 17개 파일(DXCC 2010~2025, VUCC 2025) **17/17 통과**.
* **라이브 서비스 검증 (`https://dx.dxcc.kr/`):**
  * `ARRL DXCC` 23개 부문 + **16개년 연속 기준선(`[2010..2025]`, 기본 비교 2025년)** 반영 완료.
  * `ARRL VUCC` (`VUCC 50 MHz`) 2025년 기준선 + 한국국 21명 정상 렌더링 확인.
  * 데스크톱(`1280px`) 테이블 및 모바일(`321px`/`360px`) 카드 레이아웃 전환 정상, 콘솔 에러 **0건**, 외부 도메인 요청 **0건**.
