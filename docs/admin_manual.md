# 대한민국 아마추어무선 통합 어워드 랭킹 플랫폼 - 관리자 운영 매뉴얼

**문서 버전:** 1.0 (v2.4 설계 기준)  
**기반 설계서:** [docs/HL-AwardRankWeb_v2_4.md](file:///c:/REA/AwardRankWeb/docs/HL-AwardRankWeb_v2_4.md)

---

## 1. 표준 CSV 편집 및 PR 업로드 절차

본 플랫폼은 별도 DB나 유료 백엔드 없이 **Git-as-a-DB** 구조로 운영되며, 모든 관리자 수정은 Pull Request(PR)를 통해 검증 게이트를 통과한 뒤 반영됩니다.

### 1.1 올바른 원본 내려받기
* **수동 전용 어워드 (예: KDN):** 웹사이트 상단의 **[관리자 원본 CSV]** 링크 또는 GitHub 저장소의 `manual_inputs/awards/{award_id}/records.csv` 정본 파일을 내려받습니다. (항상 전 카테고리를 담은 완전본으로 관리)
* **자동 어워드 보정 (DXCC·VUCC·IOTA):** `manual_inputs/overrides/{award_id}.csv` 파일을 내려받아 `upsert` 또는 `exclude` 행을 추가합니다.
  * 처음 작성 시 로컬에서 `python -m scrapers.admin_cli export --award dxcc --format overrides-template` 출력을 참고할 수 있습니다.
* **[주의] 웹사이트의 `[조회용 CSV 내려받기]` (`*_view.csv`) 파일은 확인·보관 전용이며 업로드할 수 없습니다.** (`B1` 차단)

### 1.2 Excel 편집 및 저장 규격
* 저장 시 반드시 **`CSV UTF-8(쉼표로 분리)(*.csv)`** 형식을 선택합니다.
* 한국어 Windows Excel 기본 형식인 CP949(`CSV (쉼표로 분리)`)로 저장하면 `B1` 오류로 차단됩니다.
* 날짜는 `YYYY-MM-DD`(예: `2026-11-29`), 호출부호는 대문자로 입력합니다.

### 1.3 PR 업로드 및 `force-accept` 라벨 기준
1. GitHub 웹에서 해당 폴더(`manual_inputs/...`)로 이동 → **Add file → Upload files** → 동일 파일명으로 교체 → **Create a new branch and start a pull request** 선택.
2. PR이 열리면 `manual_ingest.yml`의 **`validate-manual-inputs`** 체크가 자동 실행됩니다. 실패 시 PR 코멘트에 표시된 **파일명과 `Line N`**을 보고 수정합니다.
3. **`force-accept` 라벨 사용 기준:**
   * `B4`(건수 30% 이상 & 10건 이상 급감) 또는 `B5`(원본 기준일 역행)가 정당한 사유(예: 대규모 데이터 정정)로 발생한 경우에만 관리자가 PR에 **`force-accept`** 라벨을 부착하여 통과시킬 수 있습니다.
   * `B1`(스키마/인코딩), `B2`(중복/순환), `B3`(범위/순서), `B6`(기준선 불변성) 오류는 `force-accept`로 해제할 수 없습니다.

---

## 2. 연말 기준선 운영 일정 및 백필

| 시점 | 관리자 작업 |
|---|---|
| **12월 둘째 주** | 수동 어워드 연내 갱신 마감 공지 (12/31 이전 머지 필수). |
| **12월 넷째 주** | 대기 중인 오버라이드 PR 정리 및 `W1`(stale) 경고 해소. |
| **1월 1일 00:30 KST** | `freeze_annual.yml` 자동 실행 → `YYYY 연말 기준선 확정 보고` Issue 생성. |
| **1월 1일 ~ 31일 (유예 기간)** | 보고 Issue 검토. 오류 발견 시 `freeze_annual.yml` 수동 실행(`workflow_dispatch`, `reason` 입력)으로 재확정 PR 생성·승인. |
| **2월 1일 이후 (불변)** | 확정 기준선 직접 수정 불가(`B6`). 정정은 `manual_inputs/annual_backfill/{award}/{YYYY}.csv` + `{YYYY}.meta.json`(`reason` 필수) PR로만 가능 (`amendments`에 감사 이력 기록). |

### 2.1 과거 연도 백필 방법
1. `manual_inputs/annual_backfill/{award_id}/{YYYY}.csv` 작성 (`category_key,callsign,current_count,total_count,source_global_rank,source_published_at,evidence`).
2. 선택 메타 파일 `manual_inputs/annual_backfill/{award_id}/{YYYY}.meta.json` 작성 (`world` 세계 등재자 수 및 `reason` 기재).
3. PR 업로드 및 머지 → `annual/{YYYY}.json`, `timeline.json`, `latest.json`의 `yoy` 자동 갱신.

---

## 3. 호출부호 변경(Alias) 및 등재 제외(Opt-out)

* **호출부호 변경 (`manual_inputs/callsign_aliases.csv`):**
  * `old_callsign,new_callsign,effective_date,public_alias,note` 행을 추가하는 PR을 생성합니다.
  * 비공개 요청 시 `public_alias`를 `false`로 설정하면 내부 병합에만 사용되고 웹 화면 툴팁에는 노출되지 않습니다.
* **등재 제외 (`manual_inputs/optout.csv`):**
  * `callsign,scope,requested_at,note` 행을 추가합니다 (`scope`는 `all` 또는 특정 `award_id`).
  * `callsign_aliases.csv`로 연결된 과거·현재 호출부호가 양방향으로 함께 제외되며, 과거 기준선 정본의 `kr_rank`는 유지됩니다(결번 허용).

---

## 4. GitHub 브랜치 보호 및 Cloudflare Pages 배포 설정

### 4.1 GitHub 브랜치 보호 (Ruleset)
* `main` 브랜치에 **Require a pull request before merging** + **Require status checks to pass (`validate-manual-inputs`)** Ruleset을 적용합니다.
* **`manual_ingest.yml` 교착 방지:** `on.pull_request`에 `paths` 필터가 없으므로 `scrapers/`나 `public/`만 수정한 PR에서도 `validate-manual-inputs`가 즉시 Pass 처리됩니다.
* **자동화 커밋 권한:** `sync_awards.yml`, `manual_ingest.yml`, `freeze_annual.yml`이 `main`에 직접 커밋할 수 있도록 Repository Ruleset의 **Bypass list**에 `GitHub Actions` 앱(또는 배포 키/PAT)을 추가합니다.
  * *(대안)* 저장소 플랜상 Ruleset bypass가 불가능한 경우, 워크플로우가 생성 데이터를 `data` 브랜치에 푸시하고 Cloudflare Pages 프로덕션 브랜치를 `data`로 지정합니다.

### 4.2 Cloudflare Pages 설정
* **Framework preset:** `None`
* **Build command:** `exit 0`
* **Build output directory:** `public`
* **캐시 헤더 (`public/_headers`):**
  * `/`, `/index.html`, `/registry.json`, `/js/*`, `/styles/*` → `Cache-Control: no-cache`
  * `/data/*` → `Cache-Control: public, max-age=3600, stale-while-revalidate=86400` (`app.js`가 `?v={hash8}`로 즉시 무효화)
