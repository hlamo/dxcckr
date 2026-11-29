# 대한민국 아마추어무선 통합 어워드 랭킹 플랫폼 구축 계획서 (v2.4)

> **Antigravity 실행 가이드:** 이 문서는 AI 코딩 에이전트(Antigravity)가 프로덕션 수준의 무인 자동화 어워드 랭킹 플랫폼을 구현하기 위한 마스터 설계서이다. 실제 원본 문서 PoC 및 권한 검토(Phase 1)를 선행한 뒤, **스키마 확정 → Global-First 순위·연말 기준선 엔진과 수동 CSV/오버라이드 어댑터 → 검증 게이트·기준선 확정 파이프라인 → 반응형 UI → 자동화 및 배포**의 순서(Phase 1~6)로 개발을 진행한다. 각 Phase는 4절에 정의된 **완료 조건(Exit Criteria)을 모두 통과해야** 다음 Phase로 넘어간다.

> **일정 주의 (2026-11-29 기준):** 첫 자동 연말 기준선 확정일은 **2026-12-31(KST)**이다. 이 날짜까지 최소 경로(Phase 2~4 핵심 + `freeze_annual.yml`)가 가동되지 않으면 2026년 기준선은 2027년 1월에 관리자 백필(3.7.3절)로 확보해야 한다.

---

## 0. v2.3 → v2.4 변경 요약

| 구분 | v2.3 | v2.4 |
|---|---|---|
| **3.10절 문서 충돌 해소** | 7번 아래 구버전 잔여물(`total_count: null`)과 5번 규칙이 충돌 | 잔여물 완전 제거 및 `challenge` 포함 Phase 1 최종 확정 절차 명시 |
| **출처·기준일 계층화** | `latest.json` 최상위에 단일 `source`만 존재 | **카테고리별 `categories[].source`** 신설 + 최상위 `source_bundle_hash` 및 최신 기준일(`max`) 집계 |
| **Actions 필수 체크 교착 방지** | `on.pull_request`에 `paths` 필터와 필수 체크가 충돌, `force-accept` 라벨이 `main` 푸시 시 유실 | `paths` 제거 후 job 내부 diff 분기, `labeled`/`unlabeled` 추가, 머지 PR 라벨 조회로 `--force` 전달 |
| **호출부호 정규식 & 인라인 분리** | 공통 단계에서 `/\d{3,4}` 분리, 일반국 1자리 숫자·영문 4자 고정 | 인라인 숫자 분리는 **Honor Roll 어댑터 전용**으로 이동, 한국 특별국(`HL0KOREA`, `HL80...` 등) 지원 확장 |
| **Opt-out · Alias 적용 순서** | Opt-out 후 순위 산출, 이후 Alias 적용 → 구/신 동시 등재 시 B2 무한 차단 및 구 호출부호 노출 | **Alias 기반 양방향 Opt-out 선차단** + 동일 판 내 구/신 호출부호 동시 등재 시 최고값 병합(W3 경고) |
| **신선도(`stale`) 기준** | 전 어워드 일괄 14일 → 수동 어워드 상시 stale 오탐 | `config/awards.json`에 어워드별 `stale_after_days` 분리 설정 |
| **History 정리 & Cutoff 판정** | 400일 일괄 삭제(장기 미변경 어워드 기준선 소실 위험), 파일명 날짜 기준 모호 | 어워드별 최신 1개 및 미확정 연도 최종본 **삭제 예외** + 내부 UTC 타임스탬프의 KST 변환 비교 |
| **Cloudflare 캐시 헤더** | `/data/*` `immutable` 적용, HTML/JS/CSS 헤더 누락 | `/`, `/index.html`, `/registry.json`, `/js/*`, `/styles/*`는 `no-cache`, `/data/*`는 `max-age=3600, stale-while-revalidate=86400` |
| **백필 PR 메타데이터** | `--world`·정정 사유가 CLI 전용이라 웹 PR 업로드와 단절 | 선택 파일 `annual_backfill/{award}/{YYYY}.meta.json` 지원 |
| **관리자 원본 CSV 링크** | 웹 UI가 `latest.json`을 역변환(opt-out/alias 유실 위험) | GitHub 정본 `manual_inputs/awards/{id}/records.csv` 직접 링크 |
| **Cache 키 및 Opt-out 결번** | 캐시 키 출처 및 과거 기준선 결번 정책 미정의 | `latest.json`의 `source_bundle_hash` 기반 캐시 키 조회, 과거 기준선 정본 순위 유지(결번 허용) 명시 |
| **8절 운영 정책 확정** | 6개 미결정 항목 | 6개 항목 권장 기본안 확정(`public_alias` 옵션 포함, IOTA 기준선 정책만 Phase 1 확인) |

---

## 1. P0 사전 설계 원칙 및 아키텍처 거버넌스

개발 착수 전 아래 8가지 핵심 원칙을 설계의 절대 기준으로 삼는다.

1. **실제 문서 구조 기반 어댑터 분리:** IOTA는 `<iframe>` 내장 PDF, ARRL DXCC는 다단 PDF, WAZ는 링크 허브 HTML, KDN 등은 수동 CSV 등 원본 구조가 상이하므로 공통 HTML 파서를 금지하고 `Discover → Fetch → Parse → Merge(Opt-out·Alias·Override) → Rank → Validate → Commit`의 7단계 파이프라인으로 분리한다.
2. **자동 수집 + 수동 관리 하이브리드 DB (Git-as-a-DB):**
   * **수동 전용 어워드 (예: KDN, 국내 클럽 어워드):** 웹/PDF가 없는 어워드는 관리자가 Excel에서 편집한 `manual_inputs/awards/{award_id}/records.csv`를 원본으로 사용한다. 이 파일은 **항상 전 카테고리를 담은 완전본**으로 관리한다.
   * **자동 수집 어워드 보정 (Override):** 파싱 누락·오탐은 `manual_inputs/overrides/{award_id}.csv`에 `upsert`/`exclude` 규칙으로 등록한다. 규칙은 **적용 대상 카테고리의 원본 판(`applies_to_source_date`) 또는 만료일(`expires_at`)을 가지며**, 새 판에서 원본이 이미 바르게 파싱되면 stale 경고를 낸다. 수동 보정이 다음 수집에서 사라지지 않되, 새 공식 데이터를 무기한 덮어쓰지도 않도록 한다.
3. **Global-First 순위 산출 (오버라이드 포함):** 자동 수집 원본에서 **전체 세계 스테이션 목록을 먼저 완전 파싱**하고, Alias 기반 양방향 등재 제외(Opt-out), 동일 판 내 구/신 호출부호 병합, 오버라이드를 **세계 목록에 먼저 반영한 뒤** 글로벌 순위를 산출한다. 그다음 대한민국 호출부호(`HL`, `DS`, `DT`, `6K~6N`, `D7~D9`)를 판정·필터링하여 한국 순위를 계산한다. 따라서 `upsert`된 호출부호도 정상적인 글로벌 순위를 가지며, `exclude`가 순위에 구멍을 남기지 않는다.
4. **공식 순위와 플랫폼 순위의 엄격한 분리:** 원본에 기재된 순위(`source_global_rank`)와 플랫폼이 계산한 순위(`computed_global_rank`), 단일 공식 목록(`official_single`)·플랫폼 합산 목록(`platform_combined`)·관리자 수동 목록(`manual_curated`)을 스키마와 UI에서 구분한다. 특히 `computed_global_rank`는 실제 세계 순위가 아니라 **공표 목록에 등재된 참가자 중의 순위**이며, UI에 이 의미를 명시한다.
5. **연말 기준선 누적과 전년 대비 변동:** 모든 어워드는 매년 **12월 31일 23:59:59(KST) 시점에 플랫폼이 보유한 정상 데이터**를 그 해의 연말 기준선(Annual Baseline)으로 확정하여 누적 보관한다. 랭킹 화면의 변동(상승/하락, NEW)은 **가장 최근 확정된 전년도 기준선 대비**로 표시하며, 어워드·카테고리·호출부호별로 연도별 Current/Total과 조회 시점(latest) 값을 함께 제공한다. 확정된 기준선은 불변이며, 정정은 감사 기록이 남는 백필 절차로만 가능하다.
6. **검증 게이트와 원자적 반영:** 자동 수집, 관리자 업로드, 기준선 확정 모두 동일한 검증 게이트(5절: 차단 6종 + 경고 4종)를 통과해야 한다. 파일 단위 교체는 임시 파일 → `os.replace()`로 수행하되, **실질적 원자성 단위는 하나의 git 커밋**이다. 한 실행에서 생성된 모든 파일을 단일 커밋으로 반영하고, 실패 시 아무것도 푸시하지 않는다.
7. **휘발성 필드 격리:** `checked_at`, `status`, `error_message` 등 매 실행마다 바뀌는 값은 `registry.json`에만 둔다. `latest.json`·`timeline.json`·연말 기준선 파일은 **데이터가 실제로 바뀔 때만** 변경되며, `content_hash`는 타임스탬프와 전년 대비 변동(`yoy`) 필드를 제외한 순위 페이로드로 계산한다.
8. **저작권·약관 준수 및 원문 미보관:** 원문 PDF는 `tmp/`에서만 처리 후 폐기하며 커밋·재배포하지 않는다. 테스트 픽스처도 가상 호출부호 기반 합성 데이터로 만든다. 파싱된 세계 목록과 연말 기준선(한국 기록 + 세계 통계)의 저장·공개 가능 여부를 포함해 각 기관의 이용약관, `robots.txt`, 출처 표시 의무를 `docs/rights_review.md`에 **Go/No-Go 판정과 함께** 기록한다. `robots.txt` 준수와 요청 간격 제한은 문서 검토에 그치지 않고 어댑터 코드에 구현한다.

### 1.1 전체 데이터 처리 파이프라인

```text
[경로 A: 주간 자동 수집]          [경로 B: 관리자 업로드(PR)]            [경로 C: 연말 기준선 확정]
  GitHub Actions (cron)            1. GitHub 정본 CSV 내려받기             GitHub Actions (cron)
   ├─ Discover/Fetch (tmp/)        2. Excel 편집 (UTF-8 BOM)              매년 1/1 00:30 KST
   └─ Parse → 세계 목록             3. Branch + Pull Request               + workflow_dispatch(재확정/백필)
      │ (Actions cache 저장)          │ (PR: 경로 분기 검증, 머지 차단)         │
      ▼                               ▼                                        ▼
 ┌────────────────────────────────────────────────────────────────┐ ┌──────────────────────────────────┐
 │ Merge: Opt-out(Alias 양방향) → Alias 동시등재 병합 → Override   │ │ data_store/{award}/history 중  │
 │ Rank : 글로벌 순위 → 한국 판정 → 한국 순위                       │ │ KST cutoff 이전 마지막 스냅샷  │
 │ YoY  : 최근 확정 전년도 기준선 대비 Current/Total/순위           │ │ → annual/{YYYY}.json 확정(불변)│
 └───────────────────────────────┬────────────────────────────────┘ └────────────────┬─────────────────┘
                                 ▼                                                   ▼
                  [검증 게이트: 차단 6종 + 경고 4종] ──실패──▶ 기존 데이터 100% 보존 + Issue/PR 코멘트
                                 │ 통과
                                 ▼
                  data_store/{award}/history/{YYYY-MM-DD}_{hash8}.json (해시 변경 시)
                  public/data/{award}/latest.json · timeline.json → public/registry.json 갱신
                                 ▼
                  단일 커밋 → Cloudflare Pages 자동 배포 (수십 초~수 분)
```

### 1.2 연말 기준선(Annual Baseline) 설계

1. **기준선의 정의:** 연도 `Y`의 기준선은 `Y-12-31T23:59:59+09:00`(cutoff) 이전에 검증을 통과해 커밋된 **마지막 정상 데이터(as-held)**이다. 비교 기준은 파일명이 아니라 각 history JSON 내부의 **`snapshot_at`(UTC)을 `Asia/Seoul` 타임존으로 변환한 시각**이다. 원본이 10월에 발행된 판이라면 기준선의 `source_published_at`은 10월 날짜로 기록되며, UI는 "2026년 말 기준선 (원본 기준일 2026-10-15)"처럼 둘을 함께 표시한다.
2. **확정 방식:** `freeze_annual.yml`이 매년 1월 1일 00:30(KST)에 실행되어 `data_store/{award}/history/`에서 cutoff 이전 마지막 스냅샷을 찾아 `data_store/{award}/annual/{Y}.json`으로 복제·확정한다. history에서 선택하므로 크론 지연이나 1월 초 수집과 겹쳐도 결과가 같다(멱등).
3. **기준선 정책 (`baseline_policy`, 어워드별 설정):**
   * `as_held_dec31` (기본): DXCC와 수동 어워드(KDN 등)에 적용하며 위 1의 규칙을 따른다.
   * `source_edition_year` (IOTA 검토 대상): 원본이 연도별 판을 명시하고 그 판이 이듬해 초에 발행되는 경우, 연도 `Y`로 표기된 판을 `Y` 기준선으로 채택한다. 해당 판이 아직 없으면 기준선 상태를 `pending`으로 두고, 이후 주간 수집에서 그 판이 감지되면 확정 PR을 자동 생성한다. IOTA 적용 여부는 Phase 1 PoC 결과로 최종 확정한다.
4. **유예 기간과 불변성:** 확정 후 1월 31일까지는 `workflow_dispatch`로 재확정할 수 있으며, 이 경우 직접 커밋이 아니라 **PR을 생성해 관리자 승인 후 반영**한다. 유예 기간이 지난 기준선 파일은 불변이며, 정정은 `manual_inputs/annual_backfill/`을 통한 백필 PR로만 가능하고 파일 내 `amendments` 배열에 사유·일시·승인자를 남긴다.
5. **과거 연도 백필:** 서비스 개시 이전 연도(권장: 최근 1~2년, 2025년 또는 2024~2025년)는 공식 PDF/웹 아카이브에서 확보한 자료로 `manual_inputs/annual_backfill/{award_id}/{YYYY}.csv`(및 선택 `meta.json`)를 작성해 PR로 반영한다. 기준선이 하나도 없는 카테고리는 UI에서 변동 대신 "기준선 없음"을 표시한다.
6. **비교 기준 연도의 선택:** 빌드 시점의 KST 연도를 `N`이라 할 때, `N`보다 작은 연도 중 **확정된 가장 최근 기준선**을 비교 기준으로 쓴다. 12월에는 전년도(`N-1`), 1월 1일 확정 직후에는 직전 연도(새 `N-1`)로 자동 전환된다. 사용자는 UI에서 다른 기준 연도를 선택할 수 있으며, 이 계산은 `timeline.json`으로 브라우저에서 수행한다.
7. **보관 범위 및 Opt-out 결번 정책:** 기준선에는 한국 호출부호 기록(Current/Total, 한국 순위, 글로벌 순위)과 카테고리별 세계 통계(`total_world_stations`)만 저장한다. 세계 전체 목록은 기준선에 저장하지 않는다. 이후 `optout.csv`에 등재 제외가 등록되면 정본 파일은 불변으로 두고 `timeline.json` 생성 시 제외하며, **과거 기준선의 `kr_rank`는 정본 그대로 유지(결번 허용: 예 1위, 3위)**하고 하단 고지에 이를 안내한다.

### 1.3 무료 한도 내 운영 및 리소스 관리 (P2)

* 본 플랫폼은 **Cloudflare Pages Free 및 GitHub Public 저장소의 무료 한도 내 운영**을 목표로 한다.
* Cloudflare Pages Free 한도(**월 빌드 500회, 배포당 파일 20,000개**) 대비 예상 사용량은 월 10회 내외(주간 수집 4~5회 + 관리자 반영 수 회)이며, 배포 파일은 어워드당 2개(`latest.json`, `timeline.json`)로 한정한다. 주간 이력과 연말 기준선 정본은 배포 폴더 밖 `data_store/`에 둔다.
* `data_store/{award}/history/`는 400일을 보관한 뒤 정리하되, **어워드별 가장 최신 1개 스냅샷과 아직 연말 기준선이 확정되지 않은 연도의 마지막 스냅샷은 400일이 지나도 절대 삭제하지 않는다.** (장기 미변경 어워드의 기준선 확보 보장)

---

## 2. 디렉토리 구조 (Zero-Build & 경로 일치 설계)

로컬 웹 서버(`python -m http.server -d public`)와 Cloudflare Pages 배포(`Build output directory: public`)의 상대 경로가 일치하도록 설계한다. 사람이 편집하는 파일(`config/`, `manual_inputs/`)과 파이프라인 정본(`data_store/`), 배포 산출물(`public/`)을 분리한다.

```text
ham-awards-kr/
├── .github/
│   └── workflows/
│       ├── sync_awards.yml           # 주간 자동 수집·검증·커밋, 실패 Issue, source_edition_year 확정 PR
│       ├── manual_ingest.yml         # PR 검증(필수 체크, 경로 내부 분기) / main 머지 시 재빌드
│       └── freeze_annual.yml         # 매년 1/1 00:30 KST 연말 기준선 확정 + 재확정·백필(dispatch)
├── config/
│   └── awards.json                   # 사람이 편집하는 어워드 마스터 설정 (카테고리·범위·순위지표·stale 기준·기준선 정책)
├── schemas/                          # JSON Schema (latest, timeline, annual, registry, awards_config)
├── docs/
│   ├── rights_review.md              # [Phase 1] 약관·robots.txt·출처 표시 검토 + 어워드별 Go/No-Go
│   ├── poc_report.md                 # [Phase 1] 원본별 카테고리 매핑, Current/Total 표기, 발행 주기, PDF 라이브러리 결정
│   ├── data_dictionary.md            # [Phase 2] 필드 정의, 순위·기준선·결번의 의미와 한계
│   ├── admin_manual.md               # [Phase 6] 관리자 CSV 왕복·PR 업로드·force-accept·연말 점검 매뉴얼
│   └── HL-AwardRankWeb_v2_4.md       # 본 설계 문서
├── manual_inputs/                    # [관리자 전용] 모든 변경은 PR로만 반영
│   ├── overrides/
│   │   ├── dxcc.csv                  # 세계 목록 대상 upsert/exclude 규칙 (유효기간 포함)
│   │   └── iota.csv
│   ├── awards/
│   │   └── kdn/
│   │       ├── meta.json             # 판(edition) 정보: 원본 기준일, 출처, 고지문
│   │       └── records.csv           # 전 카테고리 완전본 (UTF-8 BOM)
│   ├── annual_backfill/              # 과거 연말 기준선 입력·정정
│   │   └── dxcc/
│   │       ├── 2025.csv              # 연말 기준선 백필 기록
│   │       └── 2025.meta.json        # [선택] 카테고리별 세계 등재자 수(world) 및 정정 사유(reason)
│   ├── callsign_aliases.csv          # 호출부호 변경 연결 (DS5ABC → HL5ABC, public_alias 옵션 포함)
│   └── optout.csv                    # 등재 제외 요청 (전 어워드 또는 지정 어워드)
├── data_store/                       # 파이프라인 정본 (배포 제외, 사람이 직접 편집 금지)
│   └── {award_id}/
│       ├── history/                  # 해시 변경 시 {YYYY-MM-DD}_{hash8}.json (한국 기록 + 세계 통계 + snapshot_at)
│       └── annual/                   # 연말 기준선 정본 {YYYY}.json (확정 후 불변)
├── scripts/
│   └── poc_inspect.py                # [Phase 1] 원본별 실제 문서 파싱 PoC (tmp/ 사용, 결과만 출력)
├── scrapers/
│   ├── __init__.py
│   ├── core/
│   │   ├── config.py                 # [Phase 2] config/awards.json 로더 (어워드 목록 동적 구성)
│   │   ├── models.py                 # [Phase 2] 데이터 모델 및 결정적 직렬화·해시
│   │   ├── pdf_layout.py             # [Phase 3] 단어 좌표 기반 다단(Multi-Column) 정렬기
│   │   ├── callsign.py               # [Phase 3] 기본 호출부호 선택·한국 판정(특별국 포함)·alias 정규화
│   │   ├── override.py               # [Phase 3] Opt-out(Alias 양방향)·동시등재 병합·Override 적용 및 stale 탐지
│   │   ├── ranking.py                # [Phase 3] Global-First 글로벌/한국 순위 (1224, 결정적 정렬)
│   │   ├── baseline.py               # [Phase 3·4] 기준선 선택(UTC→KST)·확정·백필·불변성 관리
│   │   ├── yoy.py                    # [Phase 3] 전년 기준선 대비 Current/Total/순위 변동
│   │   ├── timeline.py               # [Phase 4] 호출부호별 연도별 시계열 빌드 (정본 순위 유지)
│   │   ├── validator.py              # [Phase 4] 검증 게이트 (차단 6 + 경고 4, CSV 행 번호 진단)
│   │   └── storage.py                # [Phase 4] 해시 비교, 임시 파일 교체, 안전한 history 정리, 단일 커밋 준비
│   ├── adapters/
│   │   ├── base.py                   # discover/fetch/parse_global 추상 클래스, UA·robots·지연·재시도
│   │   ├── dxcc.py                   # [Phase 3] ARRL DXCC 다중 문법 PDF 어댑터 (Honor Roll 인라인 분리 포함)
│   │   ├── iota.py                   # [Phase 3] IOTA iframe PDF 탐색·공식/통합 목록 어댑터
│   │   ├── manual_csv.py             # [Phase 3] 수동 CSV 어워드 범용 어댑터
│   │   └── waz.py                    # [추후 확장] n4baa.com 허브 탐색 어댑터
│   ├── admin_cli.py                  # [Phase 4] export / validate / freeze / backfill / timeline
│   └── run.py                        # [Phase 4] CLI 진입점 (--award <config의 award_id>|all)
├── public/                           # Cloudflare Pages 배포 루트
│   ├── index.html                    # [Phase 5] 시맨틱 HTML5 (외부 CDN 런타임 없음)
│   ├── _headers                      # [Phase 6] Cloudflare Pages 캐시 제어 헤더
│   ├── registry.json                 # [빌드 산출물] 어워드 목록·상태·해시 (사람이 편집하지 않음)
│   ├── styles/
│   │   ├── tokens.css
│   │   ├── layout.css
│   │   └── components.css
│   ├── js/
│   │   ├── app.js                    # 상태 관리, 탭, 검색·필터, 기준 연도 전환, 조회용 CSV & 정본 링크
│   │   └── trend.js                  # 호출부호 연도별 추이 inline SVG 렌더러
│   └── data/
│       ├── dxcc/
│       │   ├── latest.json           # 조회 시점 데이터 + 카테고리별 출처 + 기본 기준선 대비 yoy
│       │   └── timeline.json         # 카테고리 × 호출부호 × 연도 Current/Total 시계열
│       ├── iota/
│       │   ├── latest.json
│       │   └── timeline.json
│       └── kdn/
│           ├── latest.json
│           └── timeline.json
├── tests/
│   ├── fixtures/                     # [Phase 1] 가상 호출부호 기반 합성 픽스처 (실문서 발췌 금지)
│   ├── test_schema.py
│   ├── test_callsign.py
│   ├── test_override.py
│   ├── test_ranking.py
│   ├── test_baseline.py
│   ├── test_yoy_timeline.py
│   ├── test_dxcc_parser.py
│   ├── test_iota_parser.py
│   ├── test_manual_csv.py
│   ├── test_validator.py
│   └── test_roundtrip.py
├── .gitignore                        # tmp/, __pycache__/, .pytest_cache/
├── .python-version                   # 3.12
└── requirements.txt                  # 버전 고정: httpx, beautifulsoup4, PDF 라이브러리(Phase 1 확정), pytest
```

---

## 3. 데이터 스키마 (v2.4)

모든 JSON 산출물은 `schemas/`의 JSON Schema로 검증한다. 키 정렬·들여쓰기·숫자 표기를 고정한 결정적 직렬화를 사용하여 같은 입력이면 바이트 단위로 같은 파일이 나와야 한다.

### 3.1 핵심 용어와 메타데이터 규칙

* **크레딧 카운트:**
  * `current_count`: 현행(Current) 크레딧 수. DXCC Honor Roll은 현행 엔티티 확인 수, DXCC Challenge는 10개 밴드 현행 엔티티 합계(Phase 1 PoC에서 최종 확인).
  * `total_count`: 삭제된 엔티티 등을 포함한 총(Total) 크레딧 수. 어워드·카테고리에 Current/Total 구분이 없으면 `null`.
  * `rank_metric`: 순위 산정에 쓰는 지표(`"current"` | `"total"`). 카테고리별로 `config/awards.json`에 정의한다.
  * `has_current` / `has_total`: 카테고리가 해당 값을 제공하는지 여부. 제공하지 않는 값은 레코드에서 `null`이며, UI는 해당 열과 변동 열을 숨긴다.
* **4종 타임스탬프 (모두 ISO 8601, UTC 저장·KST 표시):**
  * `checked_at`: 파이프라인이 갱신을 시도한 시각 → **`registry.json`에만 기록**
  * `last_success_at`: 검증 통과 후 정상 반영된 마지막 시각 → `registry.json`
  * `data_changed_at` / `snapshot_at`: `content_hash` 변경으로 실제 데이터가 바뀐 시각 → `latest.json`, `history/*.json`, `registry.json`
  * `source_published_at`: 원본 PDF/웹페이지 또는 관리자 입력의 기준일 (`"YYYY-MM-DD"`). **카테고리별 `categories[].source.source_published_at`에 정본을 기록**하고, 어워드 최상위 `source_published_at`에는 전체 카테고리 중 가장 최신(`max`) 날짜를 요약 표기한다.
* **순위 산식과 출처 구분:**
  * `source_global_rank`: 원본에 순위가 명시된 경우에만 기록 (미명시 시 `null`)
  * `computed_global_rank`: 병합된 세계 목록에서 플랫폼이 산출한 **등재자 중 순위** (수동 국내 어워드는 `null`)
  * `rank_basis`: `"official_single"` | `"platform_combined"` | `"manual_curated"`
  * `data_origin` (레코드): `"auto"` | `"manual_override"` | `"manual_award"` | `"manual_backfill"`
  * `tie_rule`: `"standard_competition_1224"` (동점 1위, 1위, 다음 3위)
* **해시:**
  * `categories[].source.source_hash`: 개별 원본 파일 바이트의 SHA-256
  * `source_bundle_hash`: 어워드 내 `(category_key, source_hash)` 쌍을 키 오름차순으로 정렬해 계산한 SHA-256 (Actions Cache 키로 사용)
  * `content_hash`: 타임스탬프와 `yoy` 블록을 제외한 순위 페이로드의 SHA-256
  * `timeline_hash`: `timeline.json` 전체의 SHA-256

### 3.2 `config/awards.json` (사람이 편집하는 마스터 설정)

```json
{
  "schema_version": "2.4",
  "timezone": "Asia/Seoul",
  "repo_url": "https://github.com/<owner>/<repo>",
  "awards": [
    {
      "award_id": "dxcc",
      "label": "ARRL DXCC",
      "type": "auto",
      "adapter": "dxcc",
      "enabled": true,
      "rank_basis": "official_single",
      "baseline_policy": "as_held_dec31",
      "stale_after_days": 14,
      "kr_policy": "base_callsign",
      "categories": [
        {
          "key": "mixed_hr",
          "label": "Mixed Honor Roll",
          "source_kind": "honor_roll",
          "rank_metric": "current",
          "has_current": true,
          "has_total": true,
          "current_range": [300, 340],
          "total_range": [300, 420],
          "min_world_count": 50
        },
        {
          "key": "mixed",
          "label": "Mixed",
          "source_kind": "standings",
          "rank_metric": "total",
          "has_current": false,
          "has_total": true,
          "current_range": null,
          "total_range": [100, 420],
          "min_world_count": 50
        },
        {
          "key": "challenge",
          "label": "Challenge",
          "source_kind": "challenge",
          "rank_metric": "current",
          "has_current": true,
          "has_total": false,
          "current_range": [1000, 3400],
          "total_range": null,
          "min_world_count": 20
        }
      ]
    },
    {
      "award_id": "kdn",
      "label": "KDN",
      "type": "manual",
      "adapter": "manual_csv",
      "enabled": false,
      "rank_basis": "manual_curated",
      "baseline_policy": "as_held_dec31",
      "stale_after_days": 180,
      "kr_policy": "base_callsign",
      "categories": [
        {
          "key": "kdn_all",
          "label": "KDN 전체",
          "group": "General",
          "source_kind": "manual",
          "rank_metric": "current",
          "has_current": true,
          "has_total": false,
          "current_range": [1, 300],
          "total_range": null,
          "min_world_count": 0
        }
      ]
    }
  ]
}
```

* `source_kind`: `"honor_roll"` | `"standings"` | `"challenge"` | `"manual"`. DXCC 어댑터는 이 값으로 블록 머리의 의미를 정하며, 실제 전 카테고리 매핑과 범위는 Phase 1 `docs/poc_report.md` 결과로 확정한다.
* `stale_after_days`: 자동 주간 어워드는 `14`, 수동 어워드는 `180` 또는 `null`(stale 비활성)으로 설정한다.
* DXCC 현행 엔티티 상한(현재 340)처럼 바뀔 수 있는 값은 코드에 하드코딩하지 않고 이 파일에서만 관리한다.
* `run.py --award`의 선택지는 이 파일에서 동적으로 구성한다. 수동 어워드는 `enabled: false`로 등록하고, **첫 검증 통과 빌드가 성공하면 관리자가 PR로 `enabled: true`로 바꾼다.**

### 3.3 `public/data/{award_id}/latest.json` (조회 시점 데이터)

```json
{
  "schema_version": "2.4",
  "award_id": "dxcc",
  "rank_basis": "official_single",
  "tie_rule": "standard_competition_1224",
  "source": {
    "hub_url": "https://www.arrl.org/dxcc-standings",
    "source_published_at": "2026-11-15",
    "source_bundle_hash": "sha256:…"
  },
  "data_changed_at": "2026-11-23T02:18:40Z",
  "content_hash": "sha256:…",
  "baseline": {
    "year": 2025,
    "available": true,
    "source_published_at": "2025-12-10",
    "frozen_at": "2025-12-31T15:31:02Z",
    "origin": "manual_backfill"
  },
  "categories": [
    {
      "key": "mixed_hr",
      "label": "Mixed Honor Roll",
      "source_kind": "honor_roll",
      "rank_metric": "current",
      "has_current": true,
      "has_total": true,
      "source": {
        "url": "https://www.arrl.org/files/file/DXCC/...",
        "source_published_at": "2026-11-15",
        "source_hash": "sha256:…"
      },
      "total_world_stations": 1234,
      "kr_station_count": 42,
      "records": [
        {
          "kr_rank": 1,
          "source_global_rank": null,
          "computed_global_rank": 85,
          "callsign": "HL1XXX",
          "aliases": [],
          "current_count": 338,
          "total_count": 352,
          "raw_token": "338. HL1XXX/352",
          "data_origin": "auto",
          "notes": "Honor Roll",
          "yoy": {
            "baseline_year": 2025,
            "status": "up",
            "prev_current_count": 334,
            "prev_total_count": 348,
            "prev_kr_rank": 2,
            "prev_computed_global_rank": 91,
            "current_delta": 4,
            "total_delta": 4,
            "kr_rank_delta": 1,
            "global_rank_delta": 6
          }
        }
      ]
    }
  ]
}
```

* `yoy.status`: `"up"` | `"down"` | `"same"`(`rank_metric` 값 동일) | `"new"`(기준선에 없음) | `"no_baseline"`(카테고리에 확정 기준선 없음).
* **순위 변동 부호 규약:** `kr_rank_delta = prev_kr_rank - kr_rank` (양수 = 순위 상승). 카운트 변동은 `current_delta = current_count - prev_current_count`, `total_delta = total_count - prev_total_count`.
* `status`가 `new`/`no_baseline`이면 `prev_*`와 `*_delta`는 `null`이다.
* `yoy`는 `content_hash`에서 제외되므로, 1월 1일 기준 연도가 바뀌어 `yoy`만 갱신될 때는 history 스냅샷을 만들지 않는다.

### 3.4 `data_store/{award_id}/annual/{YYYY}.json` (연말 기준선 정본)

```json
{
  "schema_version": "2.4",
  "award_id": "dxcc",
  "year": 2025,
  "baseline_policy": "as_held_dec31",
  "cutoff": "2025-12-31T23:59:59+09:00",
  "origin": "manual_backfill",
  "frozen_at": "2027-01-05T03:10:00Z",
  "frozen_by": "github:admin-id",
  "source_published_at": "2025-12-10",
  "source_snapshot": null,
  "content_hash": "sha256:…",
  "categories": [
    {
      "key": "mixed_hr",
      "source_published_at": "2025-12-10",
      "total_world_stations": 410,
      "records": [
        {
          "callsign": "HL1XXX",
          "current_count": 334,
          "total_count": 348,
          "kr_rank": 2,
          "computed_global_rank": 91,
          "data_origin": "manual_backfill"
        }
      ]
    }
  ],
  "amendments": []
}
```

* `origin`: `"auto_freeze"`(history에서 확정) | `"manual_backfill"`(관리자 백필). 자동 확정이면 `source_snapshot`에 선택된 history 파일명을 기록한다.
* `amendments`: 유예 기간 이후 정정 이력 `{ "at", "by", "reason", "pr", "changed_records" }`.
* 공개 사이트는 이 파일을 직접 배포하지 않고 `timeline.json`으로 재구성해 제공한다.

### 3.5 `public/data/{award_id}/timeline.json` (연도별 누적 시계열)

```json
{
  "schema_version": "2.4",
  "award_id": "dxcc",
  "years": [2024, 2025],
  "year_meta": {
    "2024": {
      "origin": "manual_backfill",
      "source_published_at": "2024-12-05",
      "world": { "mixed_hr": 398, "mixed": 1188 }
    },
    "2025": {
      "origin": "manual_backfill",
      "source_published_at": "2025-12-10",
      "world": { "mixed_hr": 410, "mixed": 1210 }
    },
    "latest": {
      "source_published_at": "2026-11-15",
      "world": { "mixed_hr": 421, "mixed": 1234 }
    }
  },
  "categories": {
    "mixed_hr": {
      "HL1XXX": {
        "aliases": [],
        "2024": { "cur": 332, "tot": 346, "kr": 2, "g": 97 },
        "2025": { "cur": 334, "tot": 348, "kr": 2, "g": 91 },
        "latest": { "cur": 338, "tot": 352, "kr": 1, "g": 85 }
      }
    },
    "mixed": {
      "HL5ABC": {
        "aliases": ["DS5ABC"],
        "2025": { "cur": null, "tot": 210, "kr": 14, "g": 640 },
        "latest": null
      }
    }
  }
}
```

* 키는 `callsign_aliases.csv`로 정규화한 **현재 호출부호**이며, 이전 호출부호는 `public_alias`가 `true`인 경우에만 `aliases`에 담아 공개한다(`false`이면 빈 배열로 두고 내부 병합에만 사용).
* `latest: null`은 기준선에는 있었으나 현재 목록에서 빠진 스테이션이다. 기본 랭킹 표에서는 숨기고, **호출부호 검색 및 시계열(연말 순위표/상세 패널)**에서만 열람할 수 있게 한다.
* UI의 "연말 순위표" 보기와 임의 기준 연도 비교는 이 파일만으로 계산한다.

### 3.6 `public/registry.json` (빌드 산출물)

```json
{
  "schema_version": "2.4",
  "generated_at": "2026-11-23T02:18:45Z",
  "repo_url": "https://github.com/<owner>/<repo>",
  "awards": [
    {
      "award_id": "dxcc",
      "label": "ARRL DXCC",
      "type": "auto",
      "enabled": true,
      "status": "ok",
      "error_message": null,
      "checked_at": "2026-11-23T02:15:12Z",
      "last_success_at": "2026-11-23T02:18:40Z",
      "data_changed_at": "2026-11-23T02:18:40Z",
      "source_published_at": "2026-11-15",
      "content_hash": "sha256:…",
      "timeline_hash": "sha256:…",
      "baseline_year": 2025,
      "annual_years": [2024, 2025],
      "baseline_pending": false,
      "manual_source_path": null,
      "categories": [
        { "key": "mixed_hr", "label": "Mixed Honor Roll" },
        { "key": "mixed", "label": "Mixed" }
      ]
    }
  ]
}
```

* `status`: `"ok"` | `"stale"`(`stale_after_days`가 설정되어 있고 `last_success_at`이 해당 일수를 초과) | `"error"`(마지막 시도 실패, 기존 데이터 유지 중).
* 수동 어워드는 `manual_source_path`에 `"manual_inputs/awards/{award_id}/records.csv"`를 기록해 웹 UI가 GitHub 정본 파일로 바로 연결할 수 있게 한다.

### 3.7 관리자 CSV 규격 (Excel 호환 `UTF-8 with BOM`)

공통 규칙: 첫 행은 헤더, 날짜는 `YYYY-MM-DD`, 호출부호는 대문자. 읽기는 `utf-8-sig`로 하고, **CP949로 판별되면 "CSV UTF-8(쉼표로 분리)로 다시 저장"을 안내하는 오류**를 행 번호와 함께 출력한다.

#### 3.7.1 수동 전용 어워드 `manual_inputs/awards/{award_id}/records.csv`

```csv
category_key,callsign,current_count,total_count,source_global_rank,notes
kdn_all,HL1XXX,226,,,완주
kdn_all,DS5YYY,210,,,
kdn_cw,HL2ZZZ,195,,,
```

* 카테고리 라벨·그룹은 `config/awards.json`에서 관리하고 CSV에서는 `category_key`만 쓴다.
* 이 파일은 **전 카테고리 완전본**이다. 관리자 원본 내려받기(6.1절)는 항상 이 정본 파일을 직접 제공한다.
* `meta.json`은 판 정보만 담는다:

```json
{
  "award_id": "kdn",
  "source_published_at": "2026-11-20",
  "source_url": "",
  "notice": "관리자가 공식 확인 자료를 바탕으로 수동 집계·등록한 기록입니다."
}
```

#### 3.7.2 자동 수집 보정 `manual_inputs/overrides/{award_id}.csv`

```csv
category_key,callsign,action,current_count,total_count,source_global_rank,applies_to_source_date,expires_at,notes,updated_by,updated_at
mixed_hr,HL1AAA,upsert,338,352,,2026-11-15,,PDF 스캔 누락 보완,admin,2026-11-20
mixed,HL3BBB,upsert,,215,,2026-11-15,,컬럼 경계 누락 보완,admin,2026-11-20
cw,HL9BAD,exclude,,,,,2027-06-30,비정상 토큰 오탐,admin,2026-11-20
```

* 규칙은 **세계 목록 전체**에 적용되므로 외국 호출부호의 누락 보정도 가능하다(글로벌 순위 정확도 향상).
* 유효성: `applies_to_source_date`가 있으면 **해당 카테고리(`category_key`)의 `source.source_published_at`**과 일치하는 판에만 적용하고, 없으면 `expires_at`까지 적용한다. 둘 다 비어 있으면 "무기한 규칙" 경고를 낸다.
* stale 탐지(W1 경고): `upsert` 대상이 원본에서 이미 같은 값 이상으로 파싱됨, `exclude` 대상이 원본에 없음, 만료된 규칙이 남아 있음.

#### 3.7.3 연말 기준선 백필 `manual_inputs/annual_backfill/{award_id}/{YYYY}.csv` (+ 선택 `meta.json`)

```csv
category_key,callsign,current_count,total_count,source_global_rank,source_published_at,evidence
mixed_hr,HL1XXX,334,348,,2025-12-10,ARRL DXCC Honor Roll 2025-12 판
mixed_hr,HL2YYY,330,341,,2025-12-10,ARRL DXCC Honor Roll 2025-12 판
mixed,HL5ABC,,210,,2025-12-10,ARRL DXCC Standings 2025-12 판
```

* 선택 메타 파일 `manual_inputs/annual_backfill/{award_id}/{YYYY}.meta.json` (GitHub 웹 PR 업로드와 로컬 CLI 모두 지원):

```json
{
  "world": {
    "mixed_hr": 410,
    "mixed": 1210
  },
  "reason": "서비스 개시 이전 2025년 연말 기준선 초기 백필"
}
```

* 카테고리의 `has_current`/`has_total`에 없는 값은 비워 둔다(예: `mixed`의 `current_count`). 값이 들어 있으면 B1 오류로 차단한다.
* 한국 순위는 입력된 행으로 엔진이 계산한다. 글로벌 순위는 `source_global_rank`가 있으면 그 값을 쓰고, 없으면 `null`로 둔다.
* 이미 확정된 연도에 대한 백필은 정정으로 취급하여 `amendments`에 기록하며, `meta.json`의 `reason`이 비어 있으면 B6으로 차단한다.

#### 3.7.4 호출부호 변경 연결 `manual_inputs/callsign_aliases.csv`

```csv
old_callsign,new_callsign,effective_date,public_alias,note
DS5ABC,HL5ABC,2024-03-01,true,자격 승급
```

* `public_alias`: `true`(기본, 화면 툴팁에 이전 호출부호 병기) | `false`(내부 시계열·중복 병합에만 사용하고 화면에는 노출하지 않음).
* 체인(`A→B→C`)은 최종 호출부호로 정규화하며, 순환 연결은 B2 차단 오류로 처리한다.

#### 3.7.5 등재 제외 `manual_inputs/optout.csv`

```csv
callsign,scope,requested_at,note
HL4OPT,all,2026-11-25,본인 요청
```

* `scope`: `all` 또는 `award_id`.
* **Alias 양방향 확장:** `callsign_aliases.csv`로 연결된 과거·현재 호출부호 집합 중 어느 하나라도 `optout.csv`에 등록되면, 연결된 **모든 호출부호를 함께 제외**한다.
* 과거 기준선 정본 파일은 불변으로 두되, `timeline.json` 생성 시 제외하고 정본 `kr_rank`는 그대로 유지한다(결번 허용).

### 3.8 호출부호 판정 규칙 (`scrapers/core/callsign.py`)

인라인 점수 숫자(`/354`) 분리는 호출부호 공통 유틸리티가 아니라 **DXCC Honor Roll 어댑터(`source_kind == "honor_roll"`)**에서만 수행한다(`HL1ABC/2026` 같은 연도 기념 포터블 오분리 방지). `callsign.py`는 순수 호출부호 문자열에 대해 아래 순서로 판정한다.

1. **정규화:** 대문자화, 앞뒤 구두점(`.`, `,`, `*` 등) 제거.
2. **기본 호출부호 선택:** `/`로 분할한 세그먼트 중 영문과 숫자를 모두 포함하는 가장 긴 세그먼트를 기본 호출부호로 쓴다. 예: `W1/HL1ABC` → `HL1ABC`, `HL1ABC/P` → `HL1ABC`, `HL1ABC/2026` → `HL1ABC`, `HL1/W1ABC` → `W1ABC`.
3. **한국 판정:** 기본 호출부호가 일반국 및 특별·기념국(`HL0KOREA`, `HL80...`, `6K2026...` 등)을 포괄하는 패턴 `^(?:HL|DS|DT|6[K-N]|D[7-9])[0-9]{1,4}[A-Z][A-Z0-9]{0,7}$`에 맞으면 한국으로 판정한다(접미부 0자 토큰 `HL1`, `DS5` 차단). `kr_policy: "base_callsign"` 기준으로 해외 운용 한국 호출부호는 포함하고, 국내 운용 외국 호출부호는 제외한다.
4. **alias 정규화:** `callsign_aliases.csv`로 현재 호출부호로 바꾸고, `public_alias: true`인 이전 호출부호만 `aliases`에 남긴다.
5. **Phase 1 검증:** `D7~D9` 계열과 `6K~6N`, 특별국 실제 할당 사례 및 오탐 후보(예: `HL2026`처럼 영문 접미가 없는 숫자 토큰)를 확인해 `tests/test_callsign.py`에 반영한다.

### 3.9 순위·변동 산출 순서 (`override.py`, `ranking.py`, `yoy.py`)

1. `parse_global()` → `RawStationEntry` 목록 (`raw_token`, 정규화 호출부호, `current_count`, `total_count`, `source_global_rank`)
2. **Opt-out 적용:** `optout.csv`를 `callsign_aliases.csv` 연결 집합으로 양방향 확장하여 세계 목록에서 먼저 제거.
3. **Alias 정규화 및 동일 판 내 동시 등재 병합:** 같은 판에 구 호출부호(`DS5ABC`)와 신 호출부호(`HL5ABC`)가 동시에 실려 있으면 `rank_metric`(동점 시 보조 지표) 기준 **더 높은 레코드 1건으로 병합**하고 W3 경고를 기록한다(동일 운용자의 중복으로 인한 B2 무한 차단 및 글로벌 순위 왜곡 방지).
4. **유효한 오버라이드 규칙 적용:** 카테고리별 `source_published_at` 또는 `expires_at` 기준 유효한 `upsert`/`exclude`를 세계 목록에 적용(`data_origin = "manual_override"`).
5. **글로벌 순위 산출:** 카테고리별 `rank_metric` 내림차순으로 `computed_global_rank`(1224) 및 `total_world_stations` 산출.
6. **한국 필터링 및 한국 순위 산출:** 한국 판정 통과 레코드만 추려 `kr_rank`(1224) 산출.
7. **표시 순서 고정:** `rank_metric` 내림차순 → 보조 지표(Honor Roll처럼 Current 기준이고 Total도 있는 경우 Total) 내림차순 → 호출부호 오름차순. 이 순서로 직렬화해야 `content_hash`가 결정적이다. 보조 지표는 순위 번호(`kr_rank`, `computed_global_rank`)에는 영향을 주지 않는다.
8. 1.2절 6항 규칙으로 비교 기준 연도를 정하고 `yoy` 블록 계산.
9. `content_hash` 계산 (`yoy`·타임스탬프 제외).
10. 기준선들과 latest로 `timeline.json` 재생성.

### 3.10 DXCC Current/Total 추출 규칙 (`scrapers/adapters/dxcc.py`)

ARRL DXCC PDF는 **파일 유형(`source_kind`)에 따라 블록 머리 숫자의 의미가 다르다.** 아래 표는 기준 규칙이며, 특히 일반 목록과 Challenge의 실제 표기 방식은 Phase 1 PoC에서 전 카테고리 PDF를 대조해 `docs/poc_report.md`와 `config/awards.json`에 최종 확정한다.

| 파일 유형 (`source_kind`) | 블록 머리 (예: `340.`) | 항목의 인라인 `/NNN` | `rank_metric` | 예시 |
|---|---|---|---|---|
| Honor Roll (`honor_roll`) | **Current** | **Total** (없으면 `Total = Current`) | `current` | `340.` 블록의 `JA1BK/354` → Current 340, Total 354 / `HL1XXX` → Current 340, Total 340 |
| Challenge (`challenge`) | **Current 합계** (10밴드 현행 엔티티 합산, Phase 1 최종 확인) | 정의 없음 (W3 경고) | `current` | `2850.` 블록의 `HL1XXX` → Current 2850, Total `null` |
| 그 외 목록 (`standings`) | **Total** (Phase 1 최종 확인) | 정의 없음 (W3 경고) | `total` | `215.` 블록의 `HL3BBB` → Current `null`, Total 215 |

1. **파일 유형 판정:** 카테고리와 PDF의 대응은 `discover()`가 수집한 PDF 제목·URL로 정하고, 결과를 `config`의 `source_kind`와 대조한다. 첫 페이지 제목에 "Honor Roll"이 있는데 설정이 `standings`이거나 그 반대이면 B1 차단으로 처리한다.
2. **Honor Roll 인라인 Total 분리:** `source_kind == "honor_roll"`일 때만 항목 끝의 `/(?P<num>\d{3,4})$`를 분리해 `total_count`로 기록한다. 인라인 Total이 생략된 Honor Roll 항목은 Total이 Current와 같아 생략된 것이므로 `total_count = current_count`로 채운다(`HL1XXX/340`과 동일 결과).
3. **블록 머리 상속:** 블록 머리의 숫자를 다음 블록 머리가 나올 때까지 이어지는 모든 항목에 적용한다. 다단 PDF에서는 블록이 **컬럼 경계와 페이지 경계를 넘어** 계속되므로, `pdf_layout.py`가 컬럼을 읽기 순서(왼쪽 컬럼 위→아래, 다음 컬럼, 다음 페이지)로 정렬한 뒤 상속을 적용한다. 페이지 머리말·꼬리말의 숫자(쪽 번호, 날짜)를 블록 머리로 오인하지 않도록 좌표 영역으로 제외한다.
4. **블록 머리 순서 검사 (전 유형 공통):** 한 파일 안에서 블록 머리는 엄격히 내림차순이어야 한다. 순서가 어긋나면 컬럼 정렬 오류이므로 B3 차단으로 처리한다.
5. **Current vs Total 정합성 검사 (Honor Roll):** `total_count < current_count`이면 상속이 어긋난 신호이므로 B3 차단으로 처리하고, 해당 항목의 페이지·컬럼·좌표를 오류 메시지에 포함한다.
6. **파일 간 교차 확인:** 같은 판에서 Honor Roll과 일반 목록에 함께 실린 호출부호는 두 파일의 Total이 같아야 한다. 다르면 W3 경고로 보고한다(판 불일치 또는 파싱 오류).
7. **원문 토큰 보존:** `raw_token`에는 블록 머리와 항목을 함께 기록한다(예: `"340. JA1BK/354"`, `"340. HL1XXX"`, `"215. HL3BBB"`). Total을 Current에서 채운 경우에도 `raw_token`은 원문 그대로 두어 명시값과 보완값을 구분할 수 있게 한다.

---

## 4. Antigravity 6단계 구현 로드맵 (Phase 1 ~ 6)

Antigravity 에이전트는 반드시 **Phase 1 → Phase 6** 순서를 따르며, 각 Phase의 **완료 조건을 모두 만족하고 그 증빙(테스트 출력, 생성 파일 목록)을 커밋 메시지 또는 PR 설명에 남긴 후** 다음 Phase로 넘어간다. 완료 조건을 만족하지 못하면 다음 Phase의 코드를 작성하지 않는다.

### Phase 1: 원본별 실제 문서 PoC 및 사용 권한 검토 (필수 선행 게이트)

* **실행 작업:**
  1. Python 3.12 환경, `.gitignore`(`tmp/` 포함), 버전 고정 `requirements.txt` 초기화.
  2. **PDF 라이브러리 결정:** 후보는 `pdfplumber`(MIT)와 `PyMuPDF`(AGPL-3.0)이다. 두 라이브러리로 같은 DXCC 페이지의 단어 좌표 추출 결과를 비교하고, PyMuPDF를 택하면 저장소 라이선스를 AGPL 호환으로 정한다. 결정과 근거를 `docs/poc_report.md`에 기록한다.
  3. **사용 권한·약관 검토 (`docs/rights_review.md`):** `arrl.org`, `iota-world.org`, `n4baa.com`의 `robots.txt`, 이용약관, 저작권 고지를 확인한다. 검토 항목은 ① 자동 수집 가능 여부, ② 파생 데이터(한국 기록·세계 통계) 공개 가능 여부, ③ 파싱된 세계 목록의 저장소 보관 가능 여부, ④ 출처 표시 문구, ⑤ 서면 문의 필요 여부이다. 판정 규칙은 **명시적 금지 → 해당 어워드 제외(No-Go), 불명확 → 서면 문의 후 회신 시까지 비공개 운영, 허용 → Go**로 한다.
  4. **원본별 PoC (`scripts/poc_inspect.py`, 원문은 `tmp/`에서만 처리):**
     * **ARRL DXCC:** `dxcc-standings`의 전 카테고리 PDF 목록을 수집하고, Honor Roll·Challenge·일반 Standings 각 1종 이상을 파싱한다. 전 카테고리 PDF를 `honor_roll` / `challenge` / `standings`로 분류하여 매핑표를 만들고, 일반 목록에 인라인 숫자가 나타나는지·블록 머리 없이 쓰이는 카테고리가 있는지 확인한다. 페이지 크기·컬럼 수·좌표 분포, 발행 주기, 과거 판 열람 가능 여부(백필 자료원)를 확인한다.
     * **IOTA World:** Annual Listing·Honour Roll 페이지에서 `Published:` 날짜와 `<iframe>` 내 실제 PDF URL을 동적으로 추출하는 경로를 검증한다(페이지명의 연도 하드코딩 금지). 두 목록 간 중복 등재 여부, Total 개념 유무, 판의 연도 표기 방식(→ IOTA의 `baseline_policy`를 `as_held_dec31`로 둘지 `source_edition_year`로 둘지 결정)을 확인한다.
     * **WAZ:** `https://n4baa.com/CURRENT_WAZ_STANDINGS.html` 링크 허브에서 하위 랭킹 URL 목록 추출을 점검한다.
  5. **한국 호출부호 형식 확인:** `D7~D9`, `6K~6N`, 한국 특별국(`HL0KOREA`, `HL80...`, `6K2026...` 등) 실제 사례를 확인하여 `tests/test_callsign.py`의 기대값 목록을 작성한다.
  6. **합성 픽스처 생성 (`tests/fixtures/`):** PoC에서 확인한 레이아웃·토큰 패턴을 **가상 호출부호**로 재현한 텍스트/좌표 샘플과 기대값 JSON을 만든다. 실제 문서 발췌는 커밋하지 않는다.
* **완료 조건:**
  * `docs/rights_review.md`에 어워드별 Go/No-Go 판정과 근거가 있다.
  * `docs/poc_report.md`에 PDF 라이브러리 결정 근거, DXCC·IOTA의 **전 카테고리 매핑표**(`category_key`, 원본 표기, `source_kind`, `rank_metric`, `has_current`, `has_total`, 범위), IOTA `baseline_policy` 결정, 발행 주기, 과거 판 확보 가능성이 있다.
  * `python scripts/poc_inspect.py`가 Go 판정 원본에서 호출부호·Current·(해당 시)Total을 추출해 출력한다.
  * `config/awards.json` 초안과 합성 픽스처가 커밋되어 있다.

### Phase 2: 스키마 확정 및 데이터 모델 구현

* **실행 작업:**
  1. `schemas/`에 `awards_config`, `latest`, `timeline`, `annual`, `registry`의 JSON Schema 작성(카테고리별 `source`, `source_bundle_hash`, `stale_after_days` 포함).
  2. `scrapers/core/config.py`: `config/awards.json` 로더와 스키마 검증.
  3. `scrapers/core/models.py`: `AwardConfig`, `CategoryConfig`, `CategorySource`, `RegistryData`, `AwardLatestData`, `CategoryData`, `StationRecord`, `YoyDelta`, `RawStationEntry`, `OverrideRule`, `AnnualBaseline`, `TimelineData` 데이터클래스 정의. 결정적 직렬화와 `content_hash`(yoy·타임스탬프 제외)·`source_bundle_hash` 메서드 구현.
  4. `manual_inputs/` 하위 빈 헤더 템플릿(`overrides/`, `annual_backfill/`, `callsign_aliases.csv`, `optout.csv`)과 `awards/kdn/` 샘플 생성.
  5. `docs/data_dictionary.md`: 모든 필드의 의미, `computed_global_rank`의 "등재자 중 순위" 의미, 기준선의 as-held 정의, Opt-out 결번 허용 정책 및 한계를 기술.
* **완료 조건:**
  * `pytest tests/test_schema.py` 통과.
  * 같은 입력을 두 번 직렬화하면 바이트 단위로 같다.
  * `yoy`나 타임스탬프만 다른 두 객체의 `content_hash`가 같고, `current_count` 하나만 달라도 해시가 다르다.

### Phase 3: Global-First 순위 엔진, 기준선 비교, 어댑터 및 수동 CSV/오버라이드 구현

* **실행 작업:**
  1. **다단 PDF 레이아웃 추출기 (`pdf_layout.py`):** Phase 1에서 정한 라이브러리의 단어 좌표로 컬럼을 동적 분리·정렬한다. 페이지 크기(A4/Letter)에 의존하지 않는다.
  2. **호출부호 처리 (`callsign.py`):** 3.8절 규칙 구현(특별국 포함, 인라인 숫자 분리 미포함).
  3. **병합기 (`override.py`):** Opt-out(Alias 양방향 확장) → 동일 판 내 구/신 호출부호 병합(W3 경고) → 카테고리별 `source_published_at`/만료일 기준 유효 오버라이드 적용 → stale 규칙 목록 반환.
  4. **순위 엔진 (`ranking.py`):** 3.9절 5~7단계 구현.
  5. **기준선 비교 (`baseline.py` 선택 기능, `yoy.py`):** 비교 기준 연도 선택(1.2절 6항)과 `yoy` 블록 계산.
  6. **어댑터 (`scrapers/adapters/`):**
     * `base.py`: `discover()` → `fetch()` → `parse_global()`. 식별 가능한 User-Agent, `robots.txt` 확인, 요청 간 최소 2초 지연, `timeout=30s`, 지수 백오프 3회 재시도.
     * `dxcc.py`: 전 카테고리 PDF 탐색, 다중 문법 파서, 3.10절 Current/Total 추출 규칙(Honor Roll 인라인 분리 및 블록 머리 상속 포함), 카테고리별 `source_hash`/`source_published_at` 기록.
     * `iota.py`: `<iframe>` PDF 동적 탐색, 공식 단일 목록과 플랫폼 통합 목록 분리 생성. 통합 목록의 중복 등재는 **같은 판 안에서는 높은 값, 판이 다르면 최신 판 값**을 채택하고 규칙을 `notes`에 남긴다(Phase 1 결과에 따라 조정).
     * `manual_csv.py`: `meta.json` + `records.csv` → 표준 스키마.
  7. 테스트 작성: `test_callsign.py`, `test_override.py`, `test_ranking.py`, `test_yoy_timeline.py`(yoy 부분), `test_dxcc_parser.py`, `test_iota_parser.py`, `test_manual_csv.py`.
* **완료 조건:**
  * 합성 픽스처에서 카테고리별 한국 레코드 추출 결과가 기대값 JSON과 일치한다.
  * `test_callsign.py`가 최소 30개 사례(`/P`·`/4`·`/2026` 포터블, `W1/HL1ABC`, `HL1/W1ABC`, 특별국 `HL0KOREA`·`HL80...`·`6K2026...`, 접미부 0자 차단, alias 체인, D7~D9·6K~6N 사례)를 통과한다.
  * `optout.csv`에 현재 호출부호만 등록해도 원본의 과거 호출부호가 함께 차단되고, 동일 판에 구/신 호출부호가 동시에 실려도 B2 오류 없이 최고값 1건으로 병합되는 것을 테스트로 확인한다.
  * `upsert`로 추가한 호출부호 때문에 그 아래 외국 스테이션의 `computed_global_rank`가 1씩 밀리는 것을 테스트로 확인한다.
  * Honor Roll 픽스처에서 `340.` 블록의 `JA1BK/354`가 Current 340·Total 354로, 같은 블록의 `HL1XXX`가 Current 340·Total 340으로, 일반 목록 픽스처에서 `215.` 블록의 `HL3BBB`가 Current `null`·Total 215로 추출된다.
  * 블록 머리가 **컬럼 경계와 페이지 경계를 넘어** 다음 항목들에 올바르게 상속되고, 순서를 일부러 뒤섞은 픽스처는 내림차순 검사로 차단된다.
  * `source_kind`와 PDF 제목이 어긋난 픽스처가 B1으로 차단된다.
  * 동점 1-1-3 규칙과 표시 순서 고정(보조 지표·호출부호)이 테스트로 확인된다.
  * `yoy.status` 5종(`up`/`down`/`same`/`new`/`no_baseline`)과 `kr_rank_delta` 부호가 테스트로 확인된다.

### Phase 4: 검증 게이트, 저장소·기준선 확정, 시계열 빌드 및 관리자 CLI 구현

* **실행 작업:**
  1. **검증 게이트 (`validator.py`):** 5절의 차단 6종·경고 4종 구현(카테고리별 `source_published_at` 기준 B5 검사 포함). CSV 오류는 **파일명, 행 번호(Line N), 열 이름, 원인, 수정 예시**를 출력한다.
  2. **저장소 (`storage.py`):** 산출물을 `*.tmp`로 쓴 뒤 `os.replace()`. `content_hash`가 바뀐 경우에만 `data_store/{award}/history/{YYYY-MM-DD}_{hash8}.json`(내부 `snapshot_at` UTC 포함) 생성. 실패 시 기존 파일을 건드리지 않고 `registry.json`에 `status: "error"`와 `error_message` 기록. 400일 초과 history 정리 시 **최신 1개 및 미확정 연도의 마지막 스냅샷 보호**.
  3. **기준선 확정 (`baseline.py`):**
     * `freeze(award, year)`: history 내부 `snapshot_at`을 KST로 변환해 cutoff(`Y-12-31T23:59:59+09:00`) 이전 마지막 스냅샷 선택 → `annual/{year}.json` 생성. 이미 같은 내용이면 무변경(멱등).
     * 유예 기간(익년 1월 31일) 판정, 유예 후 직접 변경 차단, 백필·정정 시 `{YYYY}.meta.json` 로드 및 `amendments` 기록.
     * `source_edition_year` 정책의 `pending` 상태 관리.
  4. **시계열 빌드 (`timeline.py`):** 모든 `annual/*.json` + latest → alias 정규화(`public_alias` 반영) → opt-out 제외(정본 `kr_rank` 유지) → `timeline.json`.
  5. **관리자 CLI (`admin_cli.py`):**
     * `export --award kdn --format records` → `records.csv`와 같은 스키마의 **전 카테고리 완전본**
     * `export --award dxcc --format overrides-template` → 현재 한국 기록을 오버라이드 열 구조로(`action` 빈칸) 내보내기
     * `export --award dxcc --format view` → 조회용 CSV (연도별 Current/Total 열 포함, 업로드 불가 표시)
     * `validate --award <id>` / `validate --path manual_inputs/...` → 업로드 전 로컬 사전 검증
     * `freeze --award <id|all> --year 2026 [--dry-run]`
     * `backfill --award dxcc --year 2025 [--world mixed_hr=410] [--reason "..."] [--dry-run]` (인자 미지정 시 `{YYYY}.meta.json` 자동 로드)
     * `timeline --award <id|all>` → 시계열 재생성
  6. **메인 CLI (`run.py`):** `python -m scrapers.run --award <config의 award_id>|all [--dry-run] [--force]`. `all` 실행 시 어워드별로 격리하여 하나가 실패해도 나머지는 반영하고, 마지막에 생성 파일 목록을 출력해 워크플로우가 단일 커밋을 만들 수 있게 한다.
* **완료 조건:**
  * `pytest tests/` 전체 통과 (`test_validator.py`, `test_baseline.py`, `test_yoy_timeline.py`, `test_roundtrip.py` 포함).
  * **왕복 테스트:** `export --format records` → 수정 없이 `validate` → 재빌드 시 `content_hash`가 동일하다.
  * **기준선 테스트:** KST 12/31 23:50(UTC 12/31 14:50)과 KST 1/1 00:10(UTC 12/31 15:10) 스냅샷이 섞인 history에서 올바른 스냅샷을 고르고, 두 번 실행해도 결과가 같으며, 유예 후 직접 변경이 차단되고, 400일이 지난 유일한 스냅샷이 정리에서 보호된다.
  * 의도적으로 깨뜨린 CSV 5종(CP949, 필수 열 누락, 중복, 범위 초과, `current > total`)이 각각 정확한 행 번호와 함께 차단된다.

### Phase 5: 반응형 정적 웹 UI (연도별 비교 포함)

* **실행 작업:**
  1. **모듈형 Vanilla CSS:** 외부 CDN 없이 데스크톱 시맨틱 테이블(`>= 768px`) / 모바일 카드(`< 768px`) 전환, `:focus-visible` 포커스 링.
  2. **데이터 로드:** `/registry.json`을 먼저 읽고, `latest.json?v={content_hash 앞 8자리}`, `timeline.json?v={timeline_hash 앞 8자리}`로 로드한다.
  3. **접근성 탭:** 어워드 스위처와 부문 탭에 `role="tablist"`/`"tab"`/`"tabpanel"`, `aria-selected`, `aria-controls`, 좌/우·Home/End 키 탐색.
  4. **랭킹 표 (조회 시점 기본 화면):**
     * 열: 한국 순위, 호출부호(`public_alias: true`인 이전 호출부호 툴팁), **Current**(`has_current`인 카테고리만), **Total**(`has_total`인 카테고리만), **전년 12월 대비 Current/Total 증감**(값이 있는 지표만), 순위 지표 표시("Current 기준"/"Total 기준"), **순위 증감**(`▲ 2`, `▼ 1`, `— 0`, `NEW`), 글로벌 순위(등재자 기준).
     * 표 머리에 "2025년 12월 말 기준선 대비 (기준선 원본 기준일 2025-12-10)"처럼 비교 대상을 명시한다. 기준선이 없으면 변동 열 대신 "기준선 없음" 안내를 표시한다.
     * 색상에 의존하지 않는 기호·텍스트 병기.
  5. **기준 연도 전환:** `timeline.json`의 `years`로 "비교 기준" 드롭다운을 만든다. 기본값은 `latest.json.baseline.year`이며, 다른 연도를 고르면 브라우저에서 변동을 다시 계산한다.
  6. **연말 순위표 보기:** "조회 시점 / 2025년 말 / 2024년 말 …" 선택으로 해당 연도 기준선 기준의 순위표를 보여준다.
  7. **호출부호 상세 패널 & 이탈 스테이션 검색:** 호출부호를 선택하면 연도별 Current/Total/한국 순위 표와 `trend.js`의 inline SVG 추이 그래프(외부 라이브러리 없음)를 보여준다. 기준선 대비 이탈 스테이션(`latest: null`)은 기본 표에서는 숨기되 호출부호 검색 시 결과에 표시해 과거 이력을 열람할 수 있게 한다.
  8. **메타 바:** 선택 카테고리의 원본 기준일(`categories[].source.source_published_at`), 마지막 성공 수집 시각(KST), 순위 산정 기준(공식/플랫폼 통합/관리자 수동 집계), 비교 기준선, 출처 링크 및 표시 문구. `data_origin`이 `manual_override`/`manual_backfill`인 값에는 `수동 보정` 배지.
  9. **CSV 내려받기 & 관리자 원본 링크:**
     * **조회용 CSV** (`{award_id}_{category}_{YYYYMMDD}_view.csv`): 현재 화면 + 연도별 Current/Total 열(UTF-8 BOM Blob). 파일명에 `_view`를 붙이고, 이 형식이 `manual_inputs/`에 업로드되면 검증기가 "조회용 CSV는 업로드할 수 없습니다"로 차단한다.
     * **관리자 원본 CSV 링크 (수동 어워드만):** `latest.json` 역변환이 아니라 `registry.json`의 `repo_url` + `manual_source_path`를 조합한 **GitHub 정본 `records.csv` 다운로드/편집 링크**를 제공한다(opt-out/alias 유실 및 노출 방지). 자동 어워드는 오버라이드 양식 안내 링크를 둔다.
  10. **상태 배너:** Empty / Stale(`stale_after_days` 초과) / Error(기존 데이터 표시 중) / Baseline pending.
  11. 하단에 "순위는 공표 목록 등재자 기준", "등재 제외 요청으로 과거 기준선 순위에 결번이 생길 수 있음" 고지와 등재 제외·호출부호 변경 요청 방법 안내.
* **완료 조건:**
  * 360px·1280px 폭에서 표/카드 전환과 상세 패널이 정상 표시된다.
  * 마우스 없이 키보드만으로 어워드·부문 전환, 기준 연도 변경, 상세 패널 열기·닫기가 가능하다.
  * 기준선 없음 / Stale / Error / pending 픽스처 각각에서 해당 배너가 나온다.
  * 브라우저 네트워크 패널에서 외부 도메인 요청이 0건이다.
  * 조회용 CSV가 Excel(한국어 Windows)에서 한글 깨짐 없이 열리고, 수동 어워드의 관리자 원본 링크가 올바른 GitHub 정본 경로를 가리킨다.

### Phase 6: GitHub Actions 자동화(수집 · 업로드 반영 · 기준선 확정) 및 Cloudflare 배포

* **실행 작업:**
  1. **공통:** 세 워크플로우 모두 `concurrency: { group: awards-data-writer, cancel-in-progress: false }`로 쓰기를 직렬화하고, 커밋 직전 `git pull --rebase`를 수행한다. 한 실행의 산출물은 단일 커밋으로 반영한다.
  2. **정기 수집 (`sync_awards.yml`):**
     * `permissions: { contents: write, issues: write, pull-requests: write }`.
     * 매주 월요일 UTC 02:15 (KST 11:15, `cron: '15 2 * * 1'`) + `workflow_dispatch`(`award`, `dry_run`, `force`).
     * 파싱된 세계 목록은 권리 검토 결과에 따라 **허용 시 `data_store/{award}/parsed_global/` 최신 1판(git), 불허 시 `actions/cache`**(키 `parsed-{award}-{source_bundle_hash}`)에 보관한다. 캐시는 7일간 미사용 시 삭제될 수 있으므로 미스 시 원본 재수집으로 폴백한다.
     * 변경 없는 주에도 `registry.json`의 `checked_at` 갱신을 커밋해 60일 비활성 크론 중지를 방지한다.
     * `source_edition_year` 어워드에서 대상 판이 감지되면 기준선 확정 PR을 생성한다.
     * 실패 시 `crawler-alert` Issue 생성 또는 기존 Issue에 코멘트.
  3. **관리자 업로드 반영 (`manual_ingest.yml`):**
     * **PR 단계 (교착 방지 구조):** `on.pull_request`에 `paths` 필터를 두지 않고 `types: [opened, synchronize, reopened, labeled, unlabeled]`로 설정한다. `validate-manual-inputs` job을 **필수 상태 체크**로 지정하되, job 시작 시 `git diff`로 `manual_inputs/**`·`config/**`·`data_store/**/annual/**` 변경이 없으면 즉시 성공(Pass) 종료한다.
       * `data_store/**/annual/*.json`을 사람이 직접 수정한 PR은 B6으로 실패 처리한다.
       * `force-accept` 라벨이 붙어 있으면 `validate --force`로 실행해 B4/B5만 해제한다. 오류는 행 번호와 함께 PR 코멘트로 남긴다.
     * **`main` 머지 단계 (`push` on `paths: ['manual_inputs/**', 'config/**']`):**
       * 머지 커밋에 연결된 PR의 라벨을 `gh pr list --state merged --search "$GITHUB_SHA" --json labels`로 확인해 `force-accept`가 있었으면 `--force` 플래그를 전달한다.
       * 변경 경로로 대상 어워드를 정한다(`overrides/{id}.csv`·`awards/{id}/`·`annual_backfill/{id}/` → 해당 `id`, `callsign_aliases.csv`·`optout.csv`·`config/` → 전체).
       * 오버라이드 변경 시 `public/data/{id}/latest.json`에서 `source.source_bundle_hash`를 먼저 읽어 `parsed-{id}-{source_bundle_hash}` 캐시를 복원하고, 캐시 미스 시 원본 재수집으로 폴백한다.
       * 백필 변경 시 `admin_cli backfill`({YYYY}.meta.json 자동 로드) 실행 후 `timeline.json`과 `latest.json`의 `yoy`를 재생성한다.
     * `GITHUB_TOKEN`으로 푸시한 커밋은 다른 워크플로우를 트리거하지 않으므로 루프가 생기지 않는다.
  4. **연말 기준선 확정 (`freeze_annual.yml`):**
     * `cron: '30 15 31 12 *'` (UTC 12/31 15:30 = KST 1/1 00:30). 전체 어워드에 `admin_cli freeze --year <전년>` 실행 후, 기준선 파일·`timeline.json`·`latest.json`의 `yoy` 갱신을 단일 커밋으로 반영한다.
     * 실행 후 "YYYY 연말 기준선 확정 보고" Issue를 생성한다(카테고리별 한국 건수, 전년 대비 증감, 원본 기준일). 관리자는 1월 31일까지 이 보고를 검토한다.
     * `workflow_dispatch`(`year`, `award`, `reason`, `dry_run`): 유예 기간 내 재확정과 서비스 개시 전 연도 확정에 쓰며, **직접 커밋하지 않고 PR을 생성**한다.
  5. **브랜치 보호:** `main`에 PR 필수 + 필수 상태 체크(`validate-manual-inputs`) 규칙(Ruleset)을 적용하고, 자동화 워크플로우의 커밋은 Ruleset bypass 대상으로 지정한다. 저장소 설정상 bypass가 불가능하면 대안으로 생성 데이터를 `data` 브랜치에 커밋하고 Cloudflare Pages 프로덕션 브랜치를 `data`로 지정한다. 어느 방식을 택했는지 `docs/admin_manual.md`에 기록한다.
  6. **Cloudflare Pages (`public/_headers`):** 경로별 캐시 규칙을 명시적으로 분리한다.

     ```text
     /
       Cache-Control: no-cache

     /index.html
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

     `app.js`는 `/data/` 파일을 항상 `?v={hash8}` 해시 쿼리로 요청한다. 빌드 설정은 Framework preset `None`, Build command `exit 0`, Build output directory `public`이다. 루트 도메인(`dxcc.kr` 등)은 Cloudflare Zone 네임서버 위임, 서브도메인(`awards.mycallsign.org`)은 외부 DNS CNAME으로 연결한다.
  7. **관리자 매뉴얼 (`docs/admin_manual.md`):** 6절 절차, Excel 저장 형식, PR 업로드, `force-accept` 라벨 사용 기준, 연말 점검 일정.
* **완료 조건:**
  * `sync_awards.yml`을 `dry_run: true`로 수동 실행해 성공한다.
  * `scrapers/`만 수정한 PR에서도 `validate-manual-inputs` 체크가 자동 통과(교착 없음)하고, 의도적으로 오류를 넣은 CSV PR에서는 실패해 머지 버튼이 비활성화된다.
  * `force-accept` 라벨을 붙였을 때 PR 체크가 재실행되어 통과하고, 머지 후 `main` 빌드에서도 `--force`가 전달되어 정상 완료된다.
  * `freeze_annual.yml`을 `dry_run`으로 수동 실행해 기준선 후보와 보고 내용이 출력된다.
  * 두 워크플로우를 동시에 실행했을 때 순차 처리되고 푸시 충돌이 없다.
  * `curl -I`로 `/index.html`, `/registry.json`, `/data/dxcc/latest.json?v=…`의 캐시 헤더가 의도대로 나온다.

---

## 5. 검증 게이트 (차단 6종 + 경고 4종)

자동 수집, 관리자 업로드, 기준선 확정·백필이 모두 같은 검증기를 거친다. **차단** 항목이 하나라도 실패하면 해당 어워드의 기존 데이터를 그대로 두고 오류를 보고한다. **경고**는 반영을 막지 않고 Issue/PR 코멘트에만 남긴다.

| 구분 | ID | 검증 항목 | 기준 | 해제 방법 |
|---|---|---|---|---|
| 차단 | B1 | 스키마·인코딩 | 필수 열·타입·날짜 형식, CP949 감지, 조회용 CSV(`_view`) 업로드 감지, `has_current`/`has_total`에 없는 값 입력, DXCC `source_kind`와 PDF 제목 불일치 | 없음 (수정 후 재업로드) |
| 차단 | B2 | 중복 | 같은 카테고리 내 호출부호 중복(동일 판 구/신 호출부호 자동 병합 제외), alias 순환 | 없음 |
| 차단 | B3 | 값 범위·순서 | 카테고리별 `current_range`·`total_range`, `current_count <= total_count`(둘 다 있을 때), DXCC 블록 머리 엄격 내림차순 | 없음 (`config` 범위가 틀렸으면 config PR) |
| 차단 | B4 | 건수 급감 | 카테고리별 세계 건수 또는 한국 건수가 직전 정상 데이터 대비 **30% 이상 그리고 10건 이상** 감소, 또는 카테고리 소멸 | `force` 입력(수집) / `force-accept` 라벨(PR) |
| 차단 | B5 | 원본 기준일 역행 | 카테고리별 새 `source_published_at`이 보유 데이터보다 과거 | `force` / `force-accept` |
| 차단 | B6 | 기준선 불변성 | 유예 기간 후 `annual/*.json` 변경, 사람이 직접 수정한 annual 파일, 정정 백필 시 `reason` 누락 | 백필 PR(`meta.json`에 `reason` 명시)로만 정정 |
| 경고 | W1 | stale 오버라이드 | 무기한 규칙, 적용 대상 없음, 원본이 이미 동일 이상, 만료 규칙 잔존 | — |
| 경고 | W2 | 전년 대비 감소 | 호출부호의 `current_count`가 기준선보다 감소 (엔티티 삭제 외에는 드묾) | — |
| 경고 | W3 | 파싱·병합 품질 | 한국 0건, 점수 헤더 대비 추출 비율 95% 미만, 일반 목록의 인라인 숫자, 같은 판 Honor Roll·일반 목록 Total 불일치, 동일 판 내 구/신 호출부호 자동 병합 발생 | — |
| 경고 | W4 | 데이터 신선도 | `stale_after_days` 초과 (`status: "stale"`) | — |

CSV 오류 출력 예시:

```text
[B3] manual_inputs/awards/kdn/records.csv Line 14, 열 current_count: 값 412가 범위 [1, 300]을 벗어났습니다.
  수정 예시: kdn_all,HL1XXX,226,,,
```

---

## 6. 관리자 운영 방안

유료 백엔드나 별도 DB 로그인 없이 **유지비 0원 + Git 기반 전체 변경 이력 추적(누가 언제 무엇을 수정했는지, 롤백 가능)**을 달성하는 절차이다. 모든 수정은 PR로 반영한다.

### 6.1 표준 절차: 원본 CSV 내려받기 → 편집 → PR 업로드

1. **올바른 원본 내려받기:**
   * **수동 어워드(KDN 등):** 웹사이트의 **[관리자 원본 CSV]** 링크 또는 GitHub의 `manual_inputs/awards/{id}/records.csv` 정본 파일(전 카테고리 완전본).
   * **자동 어워드 보정(DXCC·IOTA):** GitHub의 `manual_inputs/overrides/{id}.csv`를 받아 **행을 추가**한다. 처음이면 `admin_cli export --format overrides-template` 출력을 참고한다.
   * **[조회용 CSV]는 확인·보관용이며 업로드에 쓰지 않는다.**
2. **Excel 편집:** 저장 시 반드시 **CSV UTF-8(쉼표로 분리)(*.csv)**를 선택한다. 날짜는 `2026-11-20` 형식을 유지하고, 행 전체를 지우는 대신 필요한 행만 고친다.
3. **PR 업로드:** GitHub 웹에서 해당 폴더로 이동 → **Add file → Upload files** → 같은 이름의 파일로 교체 → **Create a new branch and start a pull request** 선택.
   * PR에서 `validate-manual-inputs` 체크가 자동 실행된다. 실패하면 PR 코멘트의 행 번호를 보고 고쳐 다시 올린다.
   * 통과 후 머지하면 1~3분 내 `latest.json`·`timeline.json`이 재생성되고 Cloudflare Pages가 배포한다.

### 6.2 연말 기준선 운영 일정

| 시점 | 작업 |
|---|---|
| 12월 둘째 주 | 수동 어워드의 연내 갱신 마감 공지. 기준선에 들어갈 자료는 12월 31일 이전에 머지해야 한다. |
| 12월 넷째 주 | 대기 중인 오버라이드·수동 어워드 PR 정리. W1(stale) 경고 해소. |
| 1월 1일 00:30 KST | `freeze_annual.yml` 자동 실행, 확정 보고 Issue 생성. |
| 1월 1일 ~ 31일 | 확정 보고 검토. 오류가 있으면 `freeze_annual.yml` dispatch(`reason` 필수)로 재확정 PR 생성·승인. |
| 2월 1일 이후 | 기준선 불변. 정정은 `annual_backfill` PR(`meta.json`에 `reason` 기재) + `amendments` 기록. |

### 6.3 과거 연도 백필 (서비스 개시 시 1회)

1. Phase 1에서 확인한 과거 판 자료(공식 사이트 아카이브, 관리자 보관 공식 PDF)에서 해당 연도 12월 말에 가장 가까운 판을 고른다(권장: 최근 1~2년).
2. 한국 호출부호의 Current/Total을 `manual_inputs/annual_backfill/{award}/{YYYY}.csv`에 입력하고, `evidence` 열에 자료명과 판 날짜를 적는다. 세계 등재자 수나 정정 사유가 필요하면 같은 폴더에 `{YYYY}.meta.json`을 함께 올린다.
3. PR로 업로드한다. 머지되면 `annual/{YYYY}.json`(`origin: "manual_backfill"`)이 생성되고 `timeline.json`에 연도가 추가된다.
4. 2026년 기준선은 2026-12-31 자동 확정이 기본이며, 그때까지 파이프라인이 가동되지 않으면 2027년 1월에 같은 방식으로 백필한다.

### 6.4 호출부호 변경·등재 제외 요청 처리

* **호출부호 변경:** 본인 요청 또는 공개 자료로 확인되면 `callsign_aliases.csv`에 한 행을 추가하는 PR을 올린다(비공개 요청 시 `public_alias: false`). 반영 후 과거 연도 이력이 새 호출부호 아래로 합쳐진다.
* **등재 제외:** 요청을 받으면 `optout.csv`에 추가하는 PR을 올린다. Alias로 연결된 과거·현재 호출부호가 함께 제외되며, 다음 빌드부터 모든 화면과 시계열에서 숨겨진다(과거 기준선 정본 순위는 유지).

### 6.5 (선택 확장 Phase 7) 전용 웹 관리자 페이지 `/admin`

* **인증:** Cloudflare Zero Trust Access(무료 플랜, 최대 50명)를 `/admin/*`와 `/api/admin/*`에 적용한다. Pages Function은 경로 정책만 믿지 않고 `Cf-Access-Jwt-Assertion` 헤더의 JWT 서명과 audience를 직접 검증한다.
* **업로드 처리:** Pages Function(`/api/admin/upload`)이 CSV를 받아 파일 크기(1 MB 이하)와 대상 경로(`manual_inputs/` 하위 화이트리스트)를 확인한 뒤, Fine-grained PAT(`manual_inputs/` 쓰기 권한만)로 **브랜치를 만들고 PR을 생성**한다. 기존 `manual_ingest.yml` 검증 체크를 그대로 재사용하며, 머지는 GitHub에서 관리자가 수행한다.

---

## 7. 추후 어워드 확장 가이드

1. **자동 수집 어워드 (예: WAZ `https://n4baa.com/CURRENT_WAZ_STANDINGS.html`):** Phase 1과 같은 PoC·권리 검토 → `scrapers/adapters/waz.py` 작성(허브 링크 탐색 → 하위 페이지 파싱) → `config/awards.json`에 카테고리·범위·`stale_after_days`·기준선 정책과 함께 등록 → PR.
2. **수동 관리 어워드 (예: KDN, HL-Award, 동호회 자체 랭킹):** **파이썬 코드 작성이 필요 없다.** ① `config/awards.json`에 어워드와 카테고리를 `enabled: false`로 추가, ② `manual_inputs/awards/{새_id}/meta.json`과 `records.csv` 추가를 **한 PR**로 올린다. 검증을 통과해 머지되면 데이터가 생성되고, 확인 후 `enabled: true`로 바꾸는 두 번째 PR을 머지하면 웹사이트에 새 어워드 탭이 나타난다. 과거 연도 기록이 있으면 6.3절 백필로 연도별 이력을 함께 등록한다.

---

## 8. 확정된 운영 정책 (v2.4 기준)

아래 6개 운영 정책을 기본안으로 확정하며, `config/awards.json`과 `docs/data_dictionary.md`에 반영한다.

| 번호 | 정책 항목 | 확정안 | 비고 |
|---|---|---|---|
| 1 | 어워드별 기준선 정책 | DXCC·수동 어워드는 `as_held_dec31` 확정. IOTA는 Phase 1 PoC에서 판 연도 표기 방식을 확인한 뒤 `source_edition_year` 또는 `as_held_dec31` 최종 선택 | Phase 1 `poc_report.md`에 기록 |
| 2 | 과거 연도 백필 범위 | 최근 1~2년(2025년 또는 2024~2025년), 공식 PDF·웹 아카이브 확보분만 인정 | 2025년 기준선 확보 시 개시 즉시 YoY 작동 |
| 3 | 한국 판정 범위 (`kr_policy`) | `base_callsign` 확정 (해외 운용 한국국 `W1/HL1ABC` 포함, 국내 운용 외국국 `HL1/W1ABC` 제외) | 원문 표기는 `raw_token`·`notes`로 추적 |
| 4 | 기준선 대비 이탈 스테이션 | 기본 랭킹 표에서는 제외하고, **호출부호 검색 및 `timeline.json` 시계열/상세 패널**에서만 열람 가능 | 기본 표 가독성과 이력 추적 균형 |
| 5 | DXCC 통합 순위 제공 여부 | **원본 목록 그대로 분리 제공** (플랫폼 통합 목록 미생성) + Honor Roll에서 Total 보조 정렬 유지 | ARRL 공식 체계와 1:1 대응 |
| 6 | 호출부호 변경(`aliases`) 공개 범위 | 기본 공개(화면 툴팁 표시), 단 비공개 요청 시 `callsign_aliases.csv`의 `public_alias: false`로 숨김 처리 | 커뮤니티 편의성과 개인정보 요청 모두 충족 |