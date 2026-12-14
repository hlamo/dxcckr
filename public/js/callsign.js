/**
 * HL-AwardRankWeb Unified Callsign Profile Lookup (v2.5)
 * Zero external dependencies.
 */
(function () {
  "use strict";

  const state = {
    registry: null,
    enabledAwards: [],
    latestByAward: {}, // award_id -> latest.json
    timelineByAward: {}, // award_id -> timeline.json (lazy-fetched)
    allCallsigns: new Set(),
    aliasToCurrent: {}, // alias -> current callsign
    currentQuery: "",
    resolvedCallsign: "",
    matchedFromAlias: null,
    profileRows: [], // flattened rows for CSV export
  };

  const els = {
    topTablist: document.getElementById("callsign-award-tablist"),
    form: document.getElementById("callsign-search-form"),
    input: document.getElementById("callsign-input"),
    datalist: document.getElementById("callsign-datalist"),
    statusBanner: document.getElementById("callsign-status-banner"),
    aliasBanner: document.getElementById("alias-notice-banner"),
    guideCard: document.getElementById("callsign-guide"),
    exampleChipsWrap: document.getElementById("example-chips-wrap"),
    exampleChips: document.getElementById("example-chips"),
    notFoundBanner: document.getElementById("callsign-not-found"),
    profileSection: document.getElementById("callsign-profile"),
    profileCallsign: document.getElementById("profile-callsign"),
    profileAliasesBadge: document.getElementById("profile-aliases-badge"),
    profileSummaryBadges: document.getElementById("profile-summary-badges"),
    copyLinkBtn: document.getElementById("copy-link-btn"),
    exportCsvBtn: document.getElementById("export-profile-csv-btn"),
    awardSections: document.getElementById("award-sections"),
    visitorsFooter: document.getElementById("recent-visitors-footer"),
    toast: document.getElementById("toast-notification"),
  };

  const BASIS_MAP = {
    official_single: "공식 단일 목록",
    platform_combined: "플랫폼 통합 목록",
    manual_curated: "관리자 수동 집계",
  };

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function fetchJson(url) {
    const resp = await fetch(url);
    if (!resp.ok) throw new Error(`HTTP ${resp.status} for ${url}`);
    return resp.json();
  }

  function showStatus(type, msg) {
    if (!msg) {
      els.statusBanner.hidden = true;
      return;
    }
    els.statusBanner.className = `banner banner-${type}`;
    els.statusBanner.textContent = msg;
    els.statusBanner.hidden = false;
  }

  let toastTimer = null;
  function showToast(msg) {
    els.toast.textContent = msg;
    els.toast.hidden = false;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      els.toast.hidden = true;
    }, 2400);
  }

  function normalizeQuery(raw) {
    return String(raw || "").trim().toUpperCase();
  }

  function syncUrl(query) {
    const url = new URL(window.location.href);
    if (query) {
      url.searchParams.set("q", query);
    } else {
      url.searchParams.delete("q");
    }
    window.history.replaceState(null, "", url.toString());
  }

  async function ensureTimeline(awardId) {
    if (state.timelineByAward[awardId]) return state.timelineByAward[awardId];
    const meta = state.enabledAwards.find((a) => a.award_id === awardId);
    if (!meta) return null;
    const tHash = meta.timeline_hash ? meta.timeline_hash.split(":").pop().slice(0, 8) : "0";
    try {
      const data = await fetchJson(`/data/${awardId}/timeline.json?v=${tHash}`);
      state.timelineByAward[awardId] = data;
      return data;
    } catch (_) {
      return null;
    }
  }

  async function init() {
    try {
      state.registry = await fetchJson("/registry.json");
    } catch (err) {
      showStatus("error", `레지스트리를 불러오지 못했습니다: ${err.message}`);
      return;
    }

    state.enabledAwards = (state.registry.awards || []).filter((a) => a.enabled);
    renderTopTablist(state.enabledAwards);
    if (window.VisitorTracker) {
      window.VisitorTracker.initFooter(els.visitorsFooter);
    }
    sessionStorage.setItem("dxcckr_gate_passed", "1");
    if (state.enabledAwards.length === 0) {
      showStatus("empty", "활성화된 어워드가 없습니다.");
      return;
    }

    // Parallel load latest.json for all enabled awards
    const results = await Promise.all(
      state.enabledAwards.map(async (award) => {
        const cHash = award.content_hash ? award.content_hash.split(":").pop().slice(0, 8) : "0";
        try {
          const latest = await fetchJson(`/data/${award.award_id}/latest.json?v=${cHash}`);
          return { awardId: award.award_id, latest };
        } catch (err) {
          return { awardId: award.award_id, error: err };
        }
      })
    );

    const failedAwards = [];
    results.forEach((res) => {
      if (res.latest) {
        state.latestByAward[res.awardId] = res.latest;
        indexCallsigns(res.latest);
      } else {
        failedAwards.push(res.awardId);
      }
    });

    if (failedAwards.length > 0 && Object.keys(state.latestByAward).length === 0) {
      showStatus("error", "어워드 데이터를 불러오지 못했습니다.");
      return;
    }

    populateDatalist();
    populateExampleChips();

    els.input.addEventListener("input", () => {
      const pos = els.input.selectionStart;
      const upper = els.input.value.toUpperCase();
      if (els.input.value !== upper) {
        els.input.value = upper;
        if (pos != null) els.input.setSelectionRange(pos, pos);
      }
    });

    els.form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const q = normalizeQuery(els.input.value);
      els.input.value = q;
      syncUrl(q);
      if (q && window.VisitorTracker) {
        const updated = await window.VisitorTracker.record(q);
        window.VisitorTracker.render(els.visitorsFooter, updated);
      }
      await runLookup(q);
    });

    els.copyLinkBtn.addEventListener("click", copyProfileLink);
    els.exportCsvBtn.addEventListener("click", downloadProfileCsv);

    // Check ?q= query string on initial load
    const params = new URLSearchParams(window.location.search);
    const initialQ = normalizeQuery(params.get("q"));
    if (initialQ) {
      els.input.value = initialQ;
      await runLookup(initialQ);
    } else {
      showGuideState();
    }
  }

  function renderTopTablist(awards) {
    if (!els.topTablist) return;
    els.topTablist.innerHTML = "";

    const selfLink = document.createElement("a");
    selfLink.className = "tab-btn";
    selfLink.href = "/callsign.html";
    selfLink.setAttribute("aria-current", "page");
    selfLink.textContent = "호출부호별 조회";
    els.topTablist.appendChild(selfLink);

    awards.forEach((a) => {
      const link = document.createElement("a");
      link.className = "tab-btn";
      link.href = `/index.html?award=${encodeURIComponent(a.award_id)}`;
      link.textContent = a.label;
      els.topTablist.appendChild(link);
    });
  }

  function indexCallsigns(latestData) {
    (latestData.categories || []).forEach((cat) => {
      (cat.records || []).forEach((r) => {
        state.allCallsigns.add(r.callsign);
        (r.aliases || []).forEach((al) => {
          state.allCallsigns.add(al);
          if (!state.aliasToCurrent[al]) {
            state.aliasToCurrent[al] = r.callsign;
          }
        });
      });
    });
  }

  function populateDatalist() {
    els.datalist.innerHTML = "";
    const sorted = Array.from(state.allCallsigns).sort();
    const frag = document.createDocumentFragment();
    sorted.forEach((call) => {
      const opt = document.createElement("option");
      opt.value = call;
      frag.appendChild(opt);
    });
    els.datalist.appendChild(frag);
  }

  function populateExampleChips() {
    const firstAward = state.enabledAwards[0];
    if (!firstAward) return;
    const latest = state.latestByAward[firstAward.award_id];
    if (!latest || !latest.categories || latest.categories.length === 0) return;

    const topRecords = (latest.categories[0].records || []).slice(0, 3);
    if (topRecords.length === 0) return;

    els.exampleChips.innerHTML = "";
    topRecords.forEach((r) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "example-chip";
      btn.textContent = r.callsign;
      btn.addEventListener("click", async () => {
        els.input.value = r.callsign;
        syncUrl(r.callsign);
        await runLookup(r.callsign);
      });
      els.exampleChips.appendChild(btn);
    });
    els.exampleChipsWrap.hidden = false;
  }

  function showGuideState() {
    els.aliasBanner.hidden = true;
    els.notFoundBanner.hidden = true;
    els.profileSection.hidden = true;
    els.guideCard.hidden = false;
  }

  function resolveCallsignInLatest(query) {
    // 1. Direct match on any current callsign in latest.json
    let directFound = false;
    for (const award of state.enabledAwards) {
      const latest = state.latestByAward[award.award_id];
      if (!latest) continue;
      for (const cat of latest.categories || []) {
        if ((cat.records || []).some((r) => r.callsign === query)) {
          directFound = true;
          break;
        }
      }
      if (directFound) break;
    }
    if (directFound) {
      return { resolved: query, fromAlias: null };
    }

    // 2. Alias match in latest.json
    if (state.aliasToCurrent[query]) {
      return { resolved: state.aliasToCurrent[query], fromAlias: query };
    }

    return { resolved: query, fromAlias: null };
  }

  function collectLatestSections(targetCallsign) {
    const sections = [];
    const aliasesSet = new Set();

    state.enabledAwards.forEach((awardMeta) => {
      const latest = state.latestByAward[awardMeta.award_id];
      if (!latest) return;

      const items = [];
      (latest.categories || []).forEach((cat) => {
        const rec = (cat.records || []).find(
          (r) => r.callsign === targetCallsign || (r.aliases || []).includes(targetCallsign)
        );
        if (rec) {
          (rec.aliases || []).forEach((a) => aliasesSet.add(a));
          items.push({
            awardId: awardMeta.award_id,
            awardLabel: awardMeta.label,
            catKey: cat.key,
            catLabel: cat.label,
            hasCurrent: cat.has_current,
            hasTotal: cat.has_total,
            rankMetric: cat.rank_metric,
            krStationCount: cat.kr_station_count,
            totalWorldStations: cat.total_world_stations,
            sourcePublishedAt:
              (cat.source && cat.source.source_published_at) ||
              (latest.source && latest.source.source_published_at) ||
              "-",
            record: rec,
            departed: false,
          });
        }
      });

      if (items.length > 0) {
        const awardPublishedAt =
          (latest.source && latest.source.source_published_at) ||
          items[0].sourcePublishedAt ||
          "-";
        sections.push({
          awardMeta,
          latest,
          rankBasis: latest.rank_basis,
          sourcePublishedAt: awardPublishedAt,
          departedOnly: false,
          items,
        });
      }
    });

    return { sections, aliases: Array.from(aliasesSet).sort() };
  }

  async function collectDepartedSections(query) {
    // Lazy-fetch timeline.json for all enabled awards when 0 hits in latest.json
    await Promise.all(state.enabledAwards.map((a) => ensureTimeline(a.award_id)));

    let resolved = query;
    let fromAlias = null;

    // Check if query is an alias in any timeline
    for (const awardMeta of state.enabledAwards) {
      const tl = state.timelineByAward[awardMeta.award_id];
      if (!tl) continue;
      for (const catKey of Object.keys(tl.categories || {})) {
        const catMap = tl.categories[catKey] || {};
        if (catMap[query]) {
          resolved = query;
          fromAlias = null;
          break;
        }
        for (const [call, st] of Object.entries(catMap)) {
          if ((st.aliases || []).includes(query)) {
            resolved = call;
            fromAlias = query;
            break;
          }
        }
      }
    }

    const sections = [];
    const aliasesSet = new Set();

    state.enabledAwards.forEach((awardMeta) => {
      const tl = state.timelineByAward[awardMeta.award_id];
      const latest = state.latestByAward[awardMeta.award_id];
      if (!tl || !latest) return;

      const items = [];
      const years = tl.years || [];
      (latest.categories || []).forEach((cat) => {
        const catMap = (tl.categories && tl.categories[cat.key]) || {};
        const st = catMap[resolved];
        if (!st) return;

        // Pick most recent annual baseline entry
        let lastYear = null;
        let lastYrData = null;
        for (let i = years.length - 1; i >= 0; i--) {
          const y = String(years[i]);
          if (st[y]) {
            lastYear = y;
            lastYrData = st[y];
            break;
          }
        }
        if (!lastYrData) return;

        (st.aliases || []).forEach((a) => aliasesSet.add(a));
        const ym = (tl.year_meta && tl.year_meta[lastYear]) || {};
        const worldCount = (ym.world && ym.world[cat.key]) || null;

        items.push({
          awardId: awardMeta.award_id,
          awardLabel: awardMeta.label,
          catKey: cat.key,
          catLabel: cat.label,
          hasCurrent: cat.has_current,
          hasTotal: cat.has_total,
          rankMetric: cat.rank_metric,
          krStationCount: null,
          totalWorldStations: worldCount,
          sourcePublishedAt: `${lastYear}년 말 기준선 (${ym.source_published_at || "-"})`,
          departed: true,
          record: {
            callsign: resolved,
            aliases: st.aliases || [],
            kr_rank: lastYrData.kr,
            current_count: lastYrData.cur,
            total_count: lastYrData.tot,
            computed_global_rank: lastYrData.g,
            source_global_rank: null,
            data_origin: "annual",
            yoy: { status: "no_baseline", current_delta: null, total_delta: null, kr_rank_delta: null },
          },
        });
      });

      if (items.length > 0) {
        const awardPublishedAt =
          (latest.source && latest.source.source_published_at) ||
          items[0].sourcePublishedAt ||
          "-";
        sections.push({
          awardMeta,
          latest,
          rankBasis: latest.rank_basis,
          sourcePublishedAt: awardPublishedAt,
          departedOnly: true,
          items,
        });
      }
    });

    return { resolved, fromAlias, sections, aliases: Array.from(aliasesSet).sort() };
  }

  async function runLookup(query) {
    state.currentQuery = query;
    if (!query) {
      showGuideState();
      return;
    }

    els.guideCard.hidden = true;
    els.notFoundBanner.hidden = true;
    els.aliasBanner.hidden = true;

    let { resolved, fromAlias } = resolveCallsignInLatest(query);
    let { sections, aliases } = collectLatestSections(resolved);

    if (sections.length === 0) {
      const departed = await collectDepartedSections(query);
      resolved = departed.resolved;
      fromAlias = departed.fromAlias;
      sections = departed.sections;
      aliases = departed.aliases;
    }

    state.resolvedCallsign = resolved;
    state.matchedFromAlias = fromAlias;

    if (sections.length === 0) {
      els.profileSection.hidden = true;
      els.notFoundBanner.textContent = `입력하신 호출부호(${query})의 공식 등재 기록을 찾을 수 없습니다. (공표 목록 미등재 또는 등재 제외 요청된 호출부호)`;
      els.notFoundBanner.hidden = false;
      return;
    }

    if (fromAlias && fromAlias !== resolved) {
      els.aliasBanner.textContent = `이전 호출부호 ${fromAlias} → 현재 ${resolved} 기록으로 통합 조회됨`;
      els.aliasBanner.hidden = false;
    }

    renderProfile(resolved, aliases, sections);
  }

  function renderDeltaHtml(val, status) {
    if (status === "new") return '<span class="delta delta-new">NEW</span>';
    if (status === "no_baseline" || val === null || val === undefined) return '<span class="text-muted">-</span>';
    if (val > 0) return `<span class="delta delta-up">▲ ${val}</span>`;
    if (val < 0) return `<span class="delta delta-down">▼ ${Math.abs(val)}</span>`;
    return '<span class="delta delta-same">— 0</span>';
  }

  function renderCategoryDeltas(item) {
    const r = item.record;
    const yoy = r.yoy || {};
    if (yoy.status === "no_baseline") {
      return '<span class="text-muted">기준선 없음</span>';
    }
    if (yoy.status === "new") {
      return '<span class="delta delta-new">NEW</span>';
    }
    const parts = [];
    if (item.hasCurrent && yoy.current_delta != null) {
      parts.push(`<span class="delta-pair"><small>Cur</small> ${renderDeltaHtml(yoy.current_delta, yoy.status)}</span>`);
    }
    if (item.hasTotal && yoy.total_delta != null) {
      parts.push(`<span class="delta-pair"><small>Tot</small> ${renderDeltaHtml(yoy.total_delta, yoy.status)}</span>`);
    }
    if (yoy.kr_rank_delta != null) {
      parts.push(`<span class="delta-pair"><small>순위</small> ${renderDeltaHtml(yoy.kr_rank_delta, yoy.status)}</span>`);
    }
    return parts.length > 0 ? `<div class="delta-stack">${parts.join("")}</div>` : '<span class="text-muted">-</span>';
  }

  function renderProfile(callsign, aliases, sections) {
    els.profileSection.hidden = false;
    els.profileCallsign.textContent = callsign;

    if (aliases.length > 0) {
      els.profileAliasesBadge.textContent = `구 ${aliases.join(", ")}`;
      els.profileAliasesBadge.hidden = false;
    } else {
      els.profileAliasesBadge.hidden = true;
    }

    // Compute summary metrics & flatten rows for CSV
    let totalCategories = 0;
    let bestKr = null;
    let bestGlobal = null;
    const flatRows = [];

    sections.forEach((sec) => {
      sec.items.forEach((item) => {
        totalCategories += 1;
        flatRows.push(item);
        const r = item.record;
        if (r.kr_rank != null) {
          if (!bestKr || r.kr_rank < bestKr.rank) {
            bestKr = { rank: r.kr_rank, label: `${item.awardLabel} ${item.catLabel}` };
          }
        }
        if (r.computed_global_rank != null) {
          if (!bestGlobal || r.computed_global_rank < bestGlobal.rank) {
            bestGlobal = { rank: r.computed_global_rank, label: `${item.awardLabel} ${item.catLabel}` };
          }
        }
      });
    });

    state.profileRows = flatRows;

    const badgesHtml = [
      `<span class="summary-badge"><strong>등재 어워드</strong> ${sections.length}개</span>`,
      `<span class="summary-badge"><strong>등재 부문</strong> ${totalCategories}개</span>`,
    ];
    if (bestKr) {
      badgesHtml.push(
        `<span class="summary-badge summary-badge-accent"><strong>최고 국내 순위</strong> ${escapeHtml(bestKr.label)} ${bestKr.rank}위</span>`
      );
    }
    if (bestGlobal) {
      badgesHtml.push(
        `<span class="summary-badge"><strong>최고 글로벌 순위</strong> ${escapeHtml(bestGlobal.label)} ${bestGlobal.rank}위</span>`
      );
    }
    els.profileSummaryBadges.innerHTML = badgesHtml.join("");

    // Render award sections
    els.awardSections.innerHTML = "";
    sections.forEach((sec) => {
      const card = document.createElement("section");
      card.className = "award-profile-section";

      const basisText = BASIS_MAP[sec.rankBasis] || sec.rankBasis;
      const departedBadge = sec.departedOnly ? '<span class="origin-badge">과거 기준선만 보유</span>' : "";

      card.innerHTML = `
        <header class="award-section-header">
          <div class="award-section-title-wrap">
            <h3 class="award-section-title">${escapeHtml(sec.awardMeta.label)}</h3>
            <span class="metric-badge">${escapeHtml(basisText)}</span>
            ${departedBadge}
          </div>
          <div class="award-section-meta">
            <span><strong>원본 기준일:</strong> ${escapeHtml(sec.sourcePublishedAt)}</span>
            <span><strong>등재 부문:</strong> ${sec.items.length}개</span>
          </div>
        </header>
        <div class="table-wrapper">
          <table class="ranking-table">
            <thead>
              <tr>
                <th>부문</th>
                <th class="num">Current</th>
                <th class="num">Total</th>
                <th>전년 12월 대비</th>
                <th class="num">국내 스탠딩</th>
                <th class="num">글로벌 스탠딩 (등재자 중)</th>
                <th>비고 · 추이</th>
              </tr>
            </thead>
            <tbody></tbody>
          </table>
        </div>
        <div class="mobile-cards"></div>
      `;

      const tbody = card.querySelector("tbody");
      const mobileCards = card.querySelector(".mobile-cards");

      sec.items.forEach((item) => {
        const r = item.record;
        const catHref = `/index.html?award=${encodeURIComponent(item.awardId)}&category=${encodeURIComponent(item.catKey)}`;
        const curText = item.hasCurrent ? (r.current_count != null ? r.current_count : "-") : "—";
        const totText = item.hasTotal ? (r.total_count != null ? r.total_count : "-") : "—";
        const krRankText =
          r.kr_rank != null
            ? item.krStationCount != null
              ? `<strong>${r.kr_rank}위</strong> <span class="text-muted">/ ${item.krStationCount}국</span>`
              : `<strong>${r.kr_rank}위</strong>`
            : "—";

        let globalRankText = "—";
        if (r.computed_global_rank != null) {
          globalRankText =
            item.totalWorldStations != null
              ? `${r.computed_global_rank}위 <span class="text-muted">/ ${item.totalWorldStations}국</span>`
              : `${r.computed_global_rank}위`;
          if (r.source_global_rank != null) {
            globalRankText += ` <small class="text-muted">(공식 ${r.source_global_rank}위)</small>`;
          }
        }

        const originBadge =
          r.data_origin === "manual_override" || r.data_origin === "manual_backfill"
            ? '<span class="origin-badge">수동 보정</span>'
            : item.departed
            ? '<span class="origin-badge">현행 이탈</span>'
            : "";

        // Desktop table row
        const tr = document.createElement("tr");
        tr.innerHTML = `
          <td>
            <a class="cat-jump-link" href="${catHref}">${escapeHtml(item.catLabel)}</a>
          </td>
          <td class="num">${curText}</td>
          <td class="num">${totText}</td>
          <td>${renderCategoryDeltas(item)}</td>
          <td class="num">${krRankText}</td>
          <td class="num">${globalRankText}</td>
          <td>
            <div class="row-actions-cell">
              ${originBadge}
              <button type="button" class="btn btn-sm trend-toggle-btn" aria-expanded="false">추이 보기</button>
            </div>
          </td>
        `;

        const accordionTr = document.createElement("tr");
        accordionTr.className = "trend-accordion-row";
        accordionTr.hidden = true;
        accordionTr.innerHTML = `<td colspan="7"><div class="trend-accordion-body"></div></td>`;

        const toggleBtn = tr.querySelector(".trend-toggle-btn");
        toggleBtn.addEventListener("click", () =>
          toggleTrendAccordion(toggleBtn, accordionTr, accordionTr.querySelector(".trend-accordion-body"), item, callsign)
        );

        tbody.appendChild(tr);
        tbody.appendChild(accordionTr);

        // Mobile card
        const mCard = document.createElement("article");
        mCard.className = "station-card";
        mCard.innerHTML = `
          <div class="card-top">
            <div>
              <a class="cat-jump-link" href="${catHref}">${escapeHtml(item.catLabel)}</a>
              ${originBadge}
            </div>
            <div>
              <button type="button" class="btn btn-sm trend-toggle-btn" aria-expanded="false">추이 보기</button>
            </div>
          </div>
          <div class="card-metrics">
            <div><div class="card-metric-label">Current</div><div>${curText}</div></div>
            <div><div class="card-metric-label">Total</div><div>${totText}</div></div>
            <div><div class="card-metric-label">국내 스탠딩</div><div>${krRankText}</div></div>
            <div><div class="card-metric-label">글로벌 스탠딩</div><div>${globalRankText}</div></div>
          </div>
          <div class="card-delta-row">${renderCategoryDeltas(item)}</div>
          <div class="trend-accordion-body mobile-trend-body" hidden></div>
        `;

        const mToggleBtn = mCard.querySelector(".trend-toggle-btn");
        const mBody = mCard.querySelector(".mobile-trend-body");
        mToggleBtn.addEventListener("click", () =>
          toggleTrendAccordion(mToggleBtn, mBody, mBody, item, callsign)
        );

        mobileCards.appendChild(mCard);
      });

      els.awardSections.appendChild(card);
    });
  }

  async function toggleTrendAccordion(btn, wrapperEl, bodyEl, item, callsign) {
    const isExpanded = btn.getAttribute("aria-expanded") === "true";
    if (isExpanded) {
      btn.setAttribute("aria-expanded", "false");
      btn.textContent = "추이 보기";
      wrapperEl.hidden = true;
      return;
    }

    btn.setAttribute("aria-expanded", "true");
    btn.textContent = "추이 닫기";
    wrapperEl.hidden = false;

    if (bodyEl.dataset.loaded === "true") return;

    bodyEl.innerHTML = '<p class="text-muted">연도별 추이 데이터를 불러오는 중...</p>';
    const tl = await ensureTimeline(item.awardId);
    if (!tl) {
      bodyEl.innerHTML = '<p class="text-muted">추이 데이터를 불러올 수 없습니다.</p>';
      return;
    }

    const tlCat = (tl.categories && tl.categories[item.catKey]) || {};
    const stData = tlCat[callsign] || {};
    const years = tl.years || [];
    const points = [];
    const rowsHtml = [];

    years.forEach((y) => {
      const yd = stData[String(y)];
      if (yd) {
        points.push({ label: String(y), cur: yd.cur, tot: yd.tot, kr: yd.kr, g: yd.g });
        rowsHtml.push(formatTrendRow(String(y), yd));
      }
    });

    if (stData.latest) {
      points.push({ label: "최신", cur: stData.latest.cur, tot: stData.latest.tot, kr: stData.latest.kr, g: stData.latest.g });
      rowsHtml.push(formatTrendRow("조회 시점", stData.latest));
    } else if (stData.latest === null) {
      rowsHtml.push(formatTrendRow("조회 시점", { kr: "-", cur: null, tot: null, g: null }));
    }

    bodyEl.innerHTML = `
      <div class="trend-accordion-grid">
        <div class="trend-chart-container"></div>
        <div class="trend-table-scroll">
          <table class="ranking-table trend-mini-table">
            <thead>
              <tr>
                <th>기준 시점</th>
                <th class="num">한국 순위</th>
                <th class="num">Current</th>
                <th class="num">Total</th>
                <th class="num">글로벌 순위</th>
              </tr>
            </thead>
            <tbody>${rowsHtml.join("") || '<tr><td colspan="5" class="text-muted">연도별 기록이 없습니다.</td></tr>'}</tbody>
          </table>
        </div>
      </div>
    `;

    const chartHost = bodyEl.querySelector(".trend-chart-container");
    if (window.TrendChart) {
      window.TrendChart.render(chartHost, points, {
        hasCurrent: item.hasCurrent,
        hasTotal: item.hasTotal,
      });
    }
    bodyEl.dataset.loaded = "true";
  }

  function formatTrendRow(label, d) {
    return `
      <tr>
        <td>${escapeHtml(label)}</td>
        <td class="num">${d.kr != null ? d.kr : "-"}</td>
        <td class="num">${d.cur != null ? d.cur : "-"}</td>
        <td class="num">${d.tot != null ? d.tot : "-"}</td>
        <td class="num">${d.g != null ? d.g : "-"}</td>
      </tr>
    `;
  }

  async function copyProfileLink() {
    const url = window.location.href;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(url);
      } else {
        const tmp = document.createElement("input");
        tmp.value = url;
        document.body.appendChild(tmp);
        tmp.select();
        document.execCommand("copy");
        document.body.removeChild(tmp);
      }
      showToast("프로필 링크가 복사되었습니다.");
    } catch (_) {
      showToast("링크 복사에 실패했습니다. 주소창 URL을 복사해 주세요.");
    }
  }

  function csvEscape(v) {
    const s = v == null ? "" : String(v);
    if (/[",\r\n]/.test(s)) return `"${s.replace(/"/g, '""')}"`;
    return s;
  }

  function downloadProfileCsv() {
    if (!state.resolvedCallsign || state.profileRows.length === 0) return;

    const header = [
      "호출부호",
      "어워드",
      "부문",
      "원본 기준일",
      "Current",
      "Total",
      "Cur 증감",
      "Tot 증감",
      "순위 기준",
      "국내 순위",
      "국내 등재수",
      "순위 증감",
      "글로벌 순위(등재자)",
      "세계 등재수",
      "공식 순위",
      "비고",
    ];
    const lines = [header.map(csvEscape).join(",")];

    state.profileRows.forEach((item) => {
      const r = item.record;
      const yoy = r.yoy || {};
      const metricLabel = item.rankMetric === "current" ? "Current" : "Total";
      const note =
        r.data_origin === "manual_override" || r.data_origin === "manual_backfill"
          ? "수동 보정"
          : item.departed
          ? "현행 이탈"
          : "";

      const vals = [
        state.resolvedCallsign,
        item.awardLabel,
        item.catLabel,
        item.sourcePublishedAt,
        item.hasCurrent ? r.current_count : "",
        item.hasTotal ? r.total_count : "",
        yoy.current_delta != null ? yoy.current_delta : "",
        yoy.total_delta != null ? yoy.total_delta : "",
        metricLabel,
        r.kr_rank != null ? r.kr_rank : "",
        item.krStationCount != null ? item.krStationCount : "",
        yoy.kr_rank_delta != null ? yoy.kr_rank_delta : "",
        r.computed_global_rank != null ? r.computed_global_rank : "",
        item.totalWorldStations != null ? item.totalWorldStations : "",
        r.source_global_rank != null ? r.source_global_rank : "",
        note,
      ];
      lines.push(vals.map(csvEscape).join(","));
    });

    const csvText = "\uFEFF" + lines.join("\r\n");
    const blob = new Blob([csvText], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    const nowKst = new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" }).replace(/-/g, "");
    a.href = url;
    a.download = `${state.resolvedCallsign}_${nowKst}_profile.csv`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }

  document.addEventListener("DOMContentLoaded", init);
})();
