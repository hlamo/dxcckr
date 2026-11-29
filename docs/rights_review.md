# 대한민국 아마추어무선 통합 어워드 랭킹 플랫폼 - 원본별 사용 권한 및 이용약관 검토 보고서 (Phase 1)

**문서 버전:** 1.0  
**검토 일자:** 2026-11-29  
**검토 대상:** ARRL DXCC (`arrl.org`), IOTA World (`iota-world.org`), CQ WAZ (`n4baa.com`), KDN (KARL/국내 수동)  
**기반 문서:** `docs/HL-AwardRankWeb_v2_4.md` (P0 원칙 8항 및 Phase 1 지침)

---

## 1. 개요 및 법적·기술적 거버넌스 원칙

본 플랫폼은 대한민국 아마추어무선국의 주요 글로벌/국내 어워드 공표 기록을 통합하여 통계 및 랭킹을 제공하는 비영리 공익 목적의 오픈소스 프로젝트이다. 

개발 착수 전 `HL-AwardRankWeb_v2_4.md`에 명시된 5대 검토 항목 및 판정 규칙에 따라 데이터 원천 기관별 사용 권한, 약관, `robots.txt`, 저작권 범위를 실사하였다.

### 1.1 5대 검토 항목
1. **자동 수집 가능 여부:** `robots.txt` 허용 여부, 크롤링 지연(Crawl-delay) 및 접근 제한 규칙.
2. **파생 데이터 공개 가능 여부:** 파싱된 사실적 데이터(한국 호출부호 기록, 엔티티/아일랜드 수, 세계 통계)의 공개 적법성.
3. **파싱된 세계 목록의 저장소 보관 가능 여부:** 파싱 결과물(JSON/CSV)을 GitHub 저장소 정본에 보관할 수 있는지, 또는 `actions/cache`를 통한 임시 보관에 그쳐야 하는지 여부.
4. **출처 표시 의무 및 필수 문구:** 원천 기관이 요구하는 저작권 및 출처 표기 준수 방식.
5. **서면 문의 필요 여부:** 사전 서면 허가 필요성 및 미회신 시의 운영 정책.

### 1.2 판정 규칙 (Governance Decision Rules)
* **Go (허용):** 이용약관 및 `robots.txt`에 명시적 금지가 없으며, 사실적 정보의 정당한 추출 및 출처 명시를 통해 운영 가능한 경우.
* **Conditional / Pending Inquiry (조건부 보류 / 서면 문의):** 약관상 포괄적 복제 금지 조항이 있거나 해석이 불명확하여 서면 질의를 진행하며, 회신 시까지 비공개 운영하는 경우.
* **No-Go (제외):** 명시적으로 크롤링 및 3자 재배포가 금지된 경우 즉시 수집 및 플랫폼 대상에서 제외.

---

## 2. 어워드별 상세 검토 결과

### 2.1 ARRL DXCC (`arrl.org`)

#### (1) `robots.txt` 검토
* **URL:** `https://www.arrl.org/robots.txt` (HTTP 200 응답 확인)
* **내용 실사:**
  ```text
  User-agent: *
  Disallow: /files/file/protected
  Disallow: /attachments/download
  Disallow: /admin
  ...
  Disallow: /results-database
  Crawl-delay: 5
  ```
* **분석:**
  * 공개 랭킹 PDF 경로인 `/system/dxcc/view/` 및 `/dxcc-standings`는 **Disallow 대상에 포함되지 않음** (허용).
  * `Crawl-delay: 5`가 명시되어 있으므로, 어댑터 요청 시 최소 5초 이상의 간격 준수가 기술적 필수 요건임.

#### (2) 저작권 및 이용약관 (`arrl.org/copyright`)
* **원문 핵심 조항:**
  > *"No part of ARRL published documents or materials may be reproduced, stored or introduced into a retrieval system... without the express written permission of the American Radio Relay League..."*
  > 
  > *"ARRL does not own rights to the ideas presented in published materials... The copyright ARRL owns applies to the way in which we publish an author's work."*
  > 
  > *"Can I reproduce the ARRL Repeater Directory listings for my state on my website? You can reproduce information from the Repeater Directory on your website, but you cannot do it in the same format as a Repeater Directory page. The same applies to factual information you may find in other ARRL publications."*
* **법적 분석:**
  * **원문 PDF 자체의 무단 복제·재배포·저장소 커밋은 금지됨.** (P0 원칙: `tmp/`에서 파싱 후 즉시 파기 원칙과 일치)
  * 그러나 ARRL 공식 FAQ에서 명시하듯 **"호출부호와 크레딧 수치 등 순수 사실적 정보(Factual Information)"**는 미국 저작권법(Feist Publications v. Rural Telephone Service Co.) 및 ARRL의 자체 가이드라인에 따라 **ARRL PDF의 편집 형태(format/layout)를 그대로 흉내 내지 않는 한 재가공·인용·공표가 허용**됨.

#### (3) 파생 데이터 및 세계 목록 보관
* **파생 데이터(한국 기록, 세계 통계):** 웹 UI 및 공개 JSON 배포 완전 허용.
* **파싱된 세계 목록:** 원문 PDF 재배포를 피하기 위해 git 영구 커밋 대신 **GitHub Actions 캐시(`actions/cache`, 키 `parsed-dxcc-{hash}`)에 중간 산출물로 보관**하고, 캐시 만료 시 원본 재수집으로 폴백하는 설계를 채택함.

#### (4) 출처 표기 의무
* 화면 하단 및 데이터 메타데이터에 ARRL 출처 및 기준일을 명시:
  > *"Data source: ARRL DXCC Standings (https://www.arrl.org/dxcc-standings). ARRL is a registered trademark of the American Radio Relay League, Inc. This platform is an independent enthusiast project and is not affiliated with or endorsed by ARRL."*

#### (5) 최종 판정: **Go (허용)**
* 준수 조건: 원문 PDF 비커밋(tmp 폐기), Crawl-delay 5초 준수, 출처 고지문 명시.

---

### 2.2 IOTA World (`iota-world.org`)

#### (1) `robots.txt` 검토
* **URL:** `https://www.iota-world.org/robots.txt` (HTTP 200 응답 확인)
* **내용 실사:**
  * `User-agent: Unknown robot (identified by '*bot')` 등 봇 탐지 시 `Disallow: /` 전체 차단.
  * 일반 User-Agent 대상으로는 `/administrator/`, `/assets/`, `/fpdf/` 등이 차단되어 있으나, 실제 랭킹 PDF 경로인 `/info/listings/`는 명시적 차단 목록에 없음.

#### (2) 저작권 및 이용약관 (`iota-world.org/copyright-notice.html`)
* **원문 핵심 조항:**
  > *"© Radio Society of Great Britain - All rights reserved. © Islands On The Air (IOTA) Ltd - All rights reserved. No part of this website may be reproduced, stored in a retrieval system, or transmitted, in any form or by any means... except for your own personal non-commercial home use, without the prior written permission of both the Radio Society of Great Britain (RSGB) and its partner, Islands On The Air (IOTA) Ltd."*
* **분석 및 리스크:**
  * IOTA/RSGB는 웹사이트 및 디렉토리 데이터에 대해 개인적 비상업적 가정용 이용(personal non-commercial home use) 외의 3자 복제 및 공표를 서면 승인 없이 엄격히 제한하고 있음.
  * 또한 PoC 과정에서 IOTA 공식 웹서버가 잦은 `502 Bad Gateway` 및 DNS 타임아웃을 보여 주간 자동 수집 시 가용성 리스크가 존재함.

#### (3) 최종 판정: **Conditional / Pending Inquiry (조건부 보류 / 서면 질의 대상)**
* **대응 조치:**
  * IOTA 파서 및 어댑터 코드(`scrapers/adapters/iota.py`)는 설계에 따라 완벽히 구현하되,
  * `config/awards.json`에서 `enabled: false`로 설정하여 공개 배포 기본값에서 제외함.
  * RSGB / IOTA Ltd 운영진에 공식 서면 질의(대한민국 아마추어무선 활성화를 위한 순수 비영리 한국 기록 발췌 및 출처 표기 승인 요청)를 발송하고, 회신이 완료되기 전까지는 로컬/비공개 검증 상태를 유지함.

---

### 2.3 CQ WAZ (`n4baa.com`)

#### (1) 웹사이트 및 권한 실사
* **URL:** `https://n4baa.com/CURRENT_WAZ_STANDINGS.html`
* **현황:**
  * CQ WAZ Award Manager(Jose Castillo, N4BAA)가 관리하는 공개 허브 페이지.
  * `robots.txt` 없음 (HTTP 404).
  * 랭킹 PDF(`1_All_200_Zones_Listing.pdf`, `2_5_Band_Listing.pdf` 등) 및 월별 갱신 PDF가 일반 웹 브라우저 사용자에게 공개 배포되고 있음.
* **최종 판정: Go (Phase 7 추후 확장 대상)**
  * 현재 Phase 1~6에서는 DXCC, IOTA, KDN을 핵심 대상으로 추진하며, WAZ는 어댑터 인터페이스 검증 완료 후 Phase 7 자동 수집 확장 카테고리로 관리함.

---

### 2.4 KDN (Korea District Number / 한국 수동 어워드)

#### (1) 권한 실사
* KDN은 한국아마추어무선연맹(KARL) 및 국내 지부에서 발급하는 시·군·구 어워드로, 공식 웹 크롤링 대상이 아닌 관리자가 공식 공표 자료를 바탕으로 직접 편집하는 `manual_inputs/awards/kdn/records.csv` 정본 데이터를 사용함.
* 외부 크롤링 권한 이슈가 없으며, 국내 동호인의 자발적 참여 및 관리자 큐레이션으로 운영됨.
* **최종 판정: Go (수동 관리 대상)**

---

## 3. 요약 판정 매트릭스

| 어워드 ID | 기관 / 사이트 | 자동 수집 | 파생 데이터 공개 | 파싱 세계 목록 저장 | 출처 표기 의무 | 서면 문의 | Phase 1 최종 판정 |
|---|---|:---:|:---:|:---:|---|:---:|:---:|
| **dxcc** | ARRL (`arrl.org`) | **허용** (Crawl-delay 5s) | **허용** (사실 정보) | Actions 캐시 권장 (원문 비커밋) | 필수 (ARRL 출처 링크) | 불요 | **Go (기본 활성화)** |
| **iota** | IOTA / RSGB (`iota-world.org`) | **주의** (502 잦음, bot 차단) | 조건부 | Actions 캐시 | 필수 (RSGB/IOTA 고지) | **필요 (서면 질의)** | **Pending Inquiry (비활성화)** |
| **waz** | CQ / N4BAA (`n4baa.com`) | **허용** (링크 허브) | **허용** | Actions 캐시 | 필수 (CQ Magazine) | 추후 질의 권장 | **Go (Phase 7 추후 확장)** |
| **kdn** | KARL / 관리자 큐레이션 | N/A (수동 CSV) | **허용** | Git 정본 보관 | 관리자 검증 고지 | 불요 | **Go (수동 어워드)** |

---

## 4. 파이프라인 구현 거버넌스 가이드라인 (Phase 2~6 반영 사항)

1. **원문 파일 무보관 (No Raw Docs in Git):**
   * 수집된 모든 PDF는 `.gitignore`에 등록된 `tmp/` 디렉토리에서만 메모리/임시 파일로 처리되며, 처리 완료 후 즉시 삭제한다. Git 저장소에는 어떠한 원본 PDF도 커밋하지 않는다.
2. **요청 지연 및 User-Agent 준수:**
   * ARRL 요청 시 최소 5초, IOTA/기타 사이트 요청 시 최소 2초의 딜레이를 어댑터 코드(`base.py`)에 강제한다.
   * `User-Agent`는 `*bot` 형태를 피하고 프로젝트명과 저장소 URL을 포함한 명확한 식별 헤더를 사용한다.
3. **Opt-Out (등재 제외) 거버넌스:**
   * 개인정보 보호 및 본인 요청을 존중하여, `manual_inputs/optout.csv`에 등록된 호출부호는 파이프라인 최우선 단계에서 즉시 제외한다.
