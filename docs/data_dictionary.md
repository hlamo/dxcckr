# 대한민국 아마추어무선 통합 어워드 랭킹 플랫폼 - 데이터 사전 (Data Dictionary)

**문서 버전:** 1.0 (Schema v2.4 기준)  
**기반 설계서:** [docs/HL-AwardRankWeb_v2_4.md](file:///c:/REA/AwardRankWeb/docs/HL-AwardRankWeb_v2_4.md)

---

## 1. 핵심 개념 및 운영 정책 정의

### 1.1 `computed_global_rank`의 의미 ("등재자 중 순위")
* `computed_global_rank`는 전 세계 모든 아마추어무선사 중의 순위가 아니라, **해당 어워드 기관이 공표한 목록에 등재되어 파싱·병합(Opt-out·Alias·Override 적용)된 세계 참가자들 내에서의 순위**를 의미한다.
* 동점자 처리 규약(`tie_rule`)은 표준 경쟁 순위 방식인 **`standard_competition_1224`**(동점 1위, 1위, 다음 3위)를 따른다.
* 수동 국내 전용 어워드(`manual_curated`, 예: KDN)처럼 세계 목록이 없는 경우 `computed_global_rank`는 `null`로 둔다.
* `source_global_rank`는 원본 문서에 순위가 명시적으로 기재된 경우에만 기록하며, ARRL DXCC처럼 점수 블록만 제공하는 원본에서는 `null`이다.

### 1.2 연말 기준선(Annual Baseline)의 `as-held` 정의
* **`as_held_dec31` (기본 정책, DXCC·KDN 등):** 연도 `Y`의 기준선은 **`Y-12-31T23:59:59+09:00`(KST cutoff) 이전에 검증 게이트를 통과해 `data_store/{award}/history/`에 커밋된 마지막 정상 데이터**로 확정한다.
  * 비교 기준은 파일명이 아니라 스냅샷 JSON 내부의 `snapshot_at`(UTC)을 `Asia/Seoul` 타임존으로 변환한 시각이다.
  * 원본 발행일(`source_published_at`)과 확정 시점(`cutoff`)은 구분하여 표시한다(예: "2026년 말 기준선 (원본 기준일 2026-12-28)").
* **`source_edition_year` (연도 판 명시 정책, IOTA):** 원본이 연도별 판(`Honour Roll 2026` 등)을 명시하고 익년 초에 발행되는 경우, 해당 판이 표기하는 연도 `Y`를 연도 `Y`의 기준선으로 채택한다.

### 1.3 Opt-out(등재 제외) 및 결번 허용 정책
* **양방향 Alias 선차단:** `manual_inputs/optout.csv`에 등재 제외가 요청되면 `callsign_aliases.csv`로 연결된 과거·현재 호출부호 집합 전체를 함께 제외한다.
* **과거 기준선 불변성과 결번 허용:** 이미 확정된 연말 기준선 정본(`data_store/{award}/annual/{YYYY}.json`)은 불변 원칙에 따라 수정하지 않는다. `timeline.json` 빌드 시 `optout.csv` 대상자를 시계열에서 숨기되, **과거 기준선의 `kr_rank`는 정본 기록 그대로 유지(결번 허용: 예 1위, 3위)**한다.
* 웹 UI 하단에 "등재 제외 요청으로 과거 기준선 순위에 결번이 생길 수 있음"을 명시적으로 안내한다.

### 1.4 확정된 6대 운영 정책 (v2.4)
1. **어워드별 기준선 정책:** DXCC·수동 어워드는 `as_held_dec31`, IOTA는 `source_edition_year`.
2. **과거 연도 백필 범위:** 최근 1~2년(2025년 또는 2024~2025년), 공식 PDF·웹 아카이브 확보분만 인정.
3. **한국 판정 범위 (`kr_policy`):** `base_callsign` 확정 (해외 운용 한국국 `W1/HL1ABC` 포함, 국내 운용 외국국 `HL1/W1ABC` 제외).
4. **기준선 대비 이탈 스테이션:** 기본 랭킹 표에서는 숨기고, 호출부호 검색 및 `timeline.json` 시계열/상세 패널에서만 열람 가능.
5. **DXCC 통합 순위 제공 여부:** 원본 목록 그대로 분리 제공(플랫폼 통합 목록 미생성) + Honor Roll에서 Total 보조 정렬 유지.
6. **호출부호 변경(`aliases`) 공개 범위:** 기본 공개(`public_alias: true` 시 화면 툴팁 표시), 비공개 요청 시 `public_alias: false`로 숨김 처리(내부 병합에만 사용).

---

## 2. 크레딧 카운트 및 순위 지표

| 필드명 | 타입 | 설명 |
|---|---|---|
| `current_count` | `int \| null` | 현행(Current) 크레딧 수. DXCC Honor Roll은 현행 엔티티 수, Challenge는 10밴드 현행 엔티티 합산. 미제공 카테고리는 `null`. |
| `total_count` | `int \| null` | 소멸 엔티티를 포함한 총(Total) 크레딧 수. Honor Roll의 인라인 `/NNN` 값 또는 일반 Standings의 블록 머리 값. 미제공 카테고리는 `null`. |
| `rank_metric` | `"current" \| "total"` | 해당 카테고리의 순위 산정 및 YoY 판정에 사용하는 주 지표. |
| `has_current` / `has_total` | `bool` | 카테고리가 해당 지표를 공식 제공하는지 여부. `false`인 열은 UI에서 숨김. |
| `data_origin` | `enum` | 레코드 출처: `"auto"` (자동 파싱), `"manual_override"` (오버라이드 보정), `"manual_award"` (수동 어워드), `"manual_backfill"` (과거 연도 백필). |
| `raw_token` | `string` | 원본 PDF/입력에서 추출한 원문 토큰(예: `"340 HL0AAA/345"`, `"350 *HL0AAA*"`). |

---

## 3. 타임스탬프 및 해시 규격

### 3.1 4종 타임스탬프 (모두 ISO 8601, UTC 저장 · KST 표시)
* `checked_at`: 파이프라인이 수집·검증을 시도한 시각 (`registry.json`에만 기록하여 휘발성 격리).
* `last_success_at`: 검증 게이트를 통과해 정상 반영된 마지막 시각 (`registry.json` 기록).
* `data_changed_at` / `snapshot_at`: `content_hash`가 실제로 변경되어 데이터가 갱신된 시각 (`latest.json`, `history/*.json`, `registry.json`).
* `source_published_at`: 원본 PDF/웹페이지 또는 관리자 입력의 발행 기준일 (`YYYY-MM-DD`). 카테고리별 `categories[].source.source_published_at`에 정본을 기록하고, 어워드 최상위에는 전체 카테고리 중 최신(`max`) 날짜를 요약.

### 3.2 4종 해시 (`sha256:...`)
* `categories[].source.source_hash`: 개별 원본 파일 바이트의 SHA-256.
* `source_bundle_hash`: 어워드 내 `(category_key, source_hash)` 쌍을 키 오름차순 정렬하여 직렬화한 SHA-256 (GitHub Actions 캐시 키 용도).
* `content_hash`: **타임스탬프와 `yoy` 블록을 제외한** 순위 페이로드의 결정적 직렬화 SHA-256. 데이터가 바뀔 때만 갱신됨.
* `timeline_hash`: `timeline.json` 전체의 결정적 직렬화 SHA-256.

---

## 4. 파일별 스키마 구조 요약

1. **`config/awards.json`** (`schemas/awards_config.schema.json`): 어워드 마스터 설정(카테고리, 허용 범위 `current_range`/`total_range`, 최소 세계 건수 `min_world_count`, 신선도 기준 `stale_after_days`, 기준선 정책).
2. **`public/data/{award_id}/latest.json`** (`schemas/latest.schema.json`): 최신 조회 시점 순위표, 카테고리별 출처, 비교 기준선 대비 `yoy` 변동(`status`: `up`/`down`/`same`/`new`/`no_baseline`, `kr_rank_delta = prev_kr_rank - kr_rank`).
3. **`data_store/{award_id}/annual/{YYYY}.json`** (`schemas/annual.schema.json`): 연말 기준선 정본(한국 기록 + 카테고리별 세계 총 등재자 수 `total_world_stations` + 정정 이력 `amendments`).
4. **`public/data/{award_id}/timeline.json`** (`schemas/timeline.schema.json`): 연도별 누적 시계열(`years`, `year_meta`, `categories[cat][callsign][year]`). 이탈 스테이션은 `"latest": null`.
5. **`public/registry.json`** (`schemas/registry.schema.json`): 전체 어워드 목록, 실행 상태(`ok`/`stale`/`error`/`pending`), 해시, 수동 어워드 정본 CSV 경로(`manual_source_path`).
