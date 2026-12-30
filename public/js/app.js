/**
 * HL-AwardRankWeb Frontend Application (Zero external dependencies)
 */
(function () {
  "use strict";

  const state = {
    registry: null,
    awardId: null,
    categoryKey: null,
    latestData: null,
    timelineData: null,
    viewMode: "latest", // "latest" or year string e.g. "2025"
    baselineYear: null, // null or year string
    searchQuery: "",
    lastTriggerEl: null,
  };

  const els = {
    awardTablist: document.getElementById("award-tablist"),
    categoryTablist: document.getElementById("category-tablist"),
    statusBanner: document.getElementById("status-banner"),
    emptyBanner: document.getElementById("empty-banner"),
    viewModeSelect: document.getElementById("view-mode-select"),
    baselineSelect: document.getElementById("baseline-select"),
    searchInput: document.getElementById("search-input"),
    exportCsvBtn: document.getElementById("export-csv-btn"),
    adminSourceLink: document.getElementById("admin-source-link"),
    metaBar: document.getElementById("meta-bar"),
    comparisonCaption: document.getElementById("comparison-caption"),
    tableWrapper: document.getElementById("table-wrapper"),
    thead: document.getElementById("ranking-thead"),
    tbody: document.getElementById("ranking-tbody"),
    mobileCards: document.getElementById("mobile-cards"),
    detailBackdrop: document.getElementById("detail-backdrop"),
    detailTitle: document.getElementById("detail-title"),
    detailAliases: document.getElementById("detail-aliases"),
    detailHistoryTbody: document.getElementById("detail-history-tbody"),
    trendChart: document.getElementById("trend-chart"),
    detailCloseBtn: document.getElementById("detail-close-btn"),
    gateBackdrop: document.getElementById("callsign-gate-backdrop"),
    gateForm: document.getElementById("gate-form"),
    gateInput: document.getElementById("gate-callsign-input"),
    gateSubmitBtn: document.getElementById("gate-submit-btn"),
    visitorsFooter: document.getElementById("recent-visitors-footer"),
  };

  function formatKst(isoUtc) {
    if (!isoUtc) return "-";
    try {
      const d = new Date(isoUtc);
      return d.toLocaleString("ko-KR", { timeZone: "Asia/Seoul", hour12: false });
    } catch (_) {
      return isoUtc;
    }
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function setupTablistKeyboard(container, selector, onSelect) {
    container.addEventListener("keydown", (e) => {
      const tabs = Array.from(container.querySelectorAll(selector));
      const idx = tabs.indexOf(document.activeElement);
      if (idx === -1) return;

      let nextIdx = -1;
      if (e.key === "ArrowRight") nextIdx = (idx + 1) % tabs.length;
      else if (e.key === "ArrowLeft") nextIdx = (idx - 1 + tabs.length) % tabs.length;
      else if (e.key === "Home") nextIdx = 0;
      else if (e.key === "End") nextIdx = tabs.length - 1;

      if (nextIdx !== -1) {
        e.preventDefault();
        tabs[nextIdx].focus();
        onSelect(tabs[nextIdx].dataset.key);
      }
    });
  }

  async function fetchJson(url) {
    const resp = await fetch(url);
    if (!resp.ok) throw new Error(`HTTP ${resp.status} for ${url}`);
    return resp.json();
  }

  async function init() {
    try {
      state.registry = await fetchJson("/registry.json");
    } catch (err) {
      showBanner("error", `레지스트리를 불러오지 못했습니다: ${err.message}`);
      return;
    }

    const enabledAwards = (state.registry.awards || []).filter((a) => a.enabled);
    if (enabledAwards.length === 0) {
      renderAwardTabs([]);
      showBanner("empty", "활성화된 어워드가 없습니다.");
      return;
    }

    renderAwardTabs(enabledAwards);
    setupTablistKeyboard(els.awardTablist, ".tab-btn[role='tab']", (id) => selectAward(id));
    setupTablistKeyboard(els.categoryTablist, ".cat-tab-btn", (key) => selectCategory(key));

    els.viewModeSelect.addEventListener("change", () => {
      state.viewMode = els.viewModeSelect.value;
      renderCurrentView();
    });
    els.baselineSelect.addEventListener("change", () => {
      state.baselineYear = els.baselineSelect.value || null;
      renderCurrentView();
    });
    els.searchInput.addEventListener("input", () => {
      state.searchQuery = els.searchInput.value.trim().toUpperCase();
      renderCurrentView();
    });
    els.exportCsvBtn.addEventListener("click", downloadViewCsv);
    els.detailCloseBtn.addEventListener("click", closeDetailPanel);
    els.detailBackdrop.addEventListener("click", (e) => {
      if (e.target === els.detailBackdrop) closeDetailPanel();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !els.detailBackdrop.hidden) {
        closeDetailPanel();
      }
    });

    const urlParams = new URLSearchParams(window.location.search);
    const paramAward = urlParams.get("award");
    const paramCat = urlParams.get("category");
    const initialAward = enabledAwards.some((a) => a.award_id === paramAward)
      ? paramAward
      : enabledAwards[0].award_id;

    if (window.VisitorTracker) {
      window.VisitorTracker.initFooter(els.visitorsFooter);
    }

    const shouldShowGate =
      els.gateBackdrop &&
      sessionStorage.getItem("dxcckr_gate_passed") !== "1" &&
      !paramAward &&
      !paramCat;

    if (shouldShowGate) {
      setupCallsignGate(enabledAwards);
    }

    await selectAward(initialAward, paramCat);
  }

  function setupCallsignGate(enabledAwards) {
    els.gateBackdrop.hidden = false;
    els.gateInput.focus();

    els.gateInput.addEventListener("input", () => {
      const pos = els.gateInput.selectionStart;
      const upper = els.gateInput.value.toUpperCase();
      if (els.gateInput.value !== upper) {
        els.gateInput.value = upper;
        if (pos != null) els.gateInput.setSelectionRange(pos, pos);
      }
    });

    els.gateForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const call = els.gateInput.value.trim().toUpperCase();
      if (!call) return;

      els.gateSubmitBtn.disabled = true;
      els.gateSubmitBtn.textContent = "확인 중...";
      sessionStorage.setItem("dxcckr_gate_passed", "1");

      if (window.VisitorTracker) {
        const updated = await window.VisitorTracker.record(call);
        window.VisitorTracker.render(els.visitorsFooter, updated);
      }

      const exists = await checkCallsignExists(call, enabledAwards);
      if (exists) {
        window.location.href = `/callsign.html?q=${encodeURIComponent(call)}`;
        return;
      }

      els.gateBackdrop.hidden = true;
      els.gateSubmitBtn.disabled = false;
      els.gateSubmitBtn.textContent = "확인";
    });
  }

  async function checkCallsignExists(call, enabledAwards) {
    const matchInLatest = (latest) => {
      if (!latest) return false;
      return (latest.categories || []).some((cat) =>
        (cat.records || []).some(
          (r) => r.callsign === call || (r.aliases || []).includes(call)
        )
      );
    };

    if (matchInLatest(state.latestData)) return true;

    const latestHits = await Promise.all(
      enabledAwards.map(async (a) => {
        if (a.award_id === state.awardId && state.latestData) {
          return matchInLatest(state.latestData);
        }
        const cHash = a.content_hash ? a.content_hash.split(":").pop().slice(0, 8) : "0";
        try {
          const data = await fetchJson(`/data/${a.award_id}/latest.json?v=${cHash}`);
          return matchInLatest(data);
        } catch (_) {
          return false;
        }
      })
    );
    if (latestHits.some(Boolean)) return true;

    const matchInTimeline = (tl) => {
      if (!tl) return false;
      return Object.values(tl.categories || {}).some((catMap) =>
        Object.entries(catMap || {}).some(
          ([c, st]) => c === call || (st.aliases || []).includes(call)
        )
      );
    };

    const tlHits = await Promise.all(
      enabledAwards.map(async (a) => {
        if (a.award_id === state.awardId && state.timelineData) {
          return matchInTimeline(state.timelineData);
        }
        const tHash = a.timeline_hash ? a.timeline_hash.split(":").pop().slice(0, 8) : "0";
        try {
          const data = await fetchJson(`/data/${a.award_id}/timeline.json?v=${tHash}`);
          return matchInTimeline(data);
        } catch (_) {
          return false;
        }
      })
    );
    return tlHits.some(Boolean);
  }

  function renderAwardTabs(awards) {
    els.awardTablist.innerHTML = "";

    const callsignLink = document.createElement("a");
    callsignLink.className = "tab-btn";
    callsignLink.href = "/callsign.html";
    callsignLink.textContent = "호출부호별 조회";
    els.awardTablist.appendChild(callsignLink);

    awards.forEach((a) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "tab-btn";
      btn.role = "tab";
      btn.dataset.key = a.award_id;
      btn.setAttribute("aria-selected", String(a.award_id === state.awardId));
      btn.setAttribute("aria-controls", "ranking-panel");
      btn.textContent = a.label;
      btn.addEventListener("click", () => selectAward(a.award_id));
      els.awardTablist.appendChild(btn);
    });
  }

  function showBanner(type, message) {
    if (!type) {
      els.statusBanner.hidden = true;
      els.statusBanner.className = "banner";
      els.statusBanner.textContent = "";
      return;
    }
    els.statusBanner.hidden = false;
    els.statusBanner.className = `banner banner-${type}`;
    els.statusBanner.textContent = message;
  }

  async function selectAward(awardId, preferredCategory) {
    state.awardId = awardId;
    state.viewMode = "latest";
    state.searchQuery = "";
    els.searchInput.value = "";

    Array.from(els.awardTablist.querySelectorAll(".tab-btn[role='tab']")).forEach((btn) => {
      btn.setAttribute("aria-selected", String(btn.dataset.key === awardId));
    });

    const awardMeta = state.registry.awards.find((a) => a.award_id === awardId);
    if (!awardMeta) return;

    // Status banners
    if (awardMeta.status === "error") {
      showBanner("error", `최근 수집 중 오류가 발생하여 기존 데이터를 표시 중입니다: ${awardMeta.error_message || ""}`);
    } else if (awardMeta.status === "stale") {
      showBanner("stale", `데이터가 설정된 신선도 기준을 초과했습니다 (마지막 성공: ${formatKst(awardMeta.last_success_at)}).`);
    } else if (awardMeta.baseline_pending) {
      showBanner("pending", "당해 연도 기준선 판(Edition) 발행 대기 중입니다.");
    } else {
      showBanner(null, "");
    }

    // Admin source link
    const repoUrl = (state.registry.repo_url || "").replace(/\/+$/, "");
    if (awardMeta.type === "manual" && awardMeta.manual_source_path && repoUrl) {
      els.adminSourceLink.href = `${repoUrl}/blob/main/${awardMeta.manual_source_path}`;
      els.adminSourceLink.textContent = "관리자 원본 CSV";
      els.adminSourceLink.hidden = false;
    } else if (repoUrl) {
      els.adminSourceLink.href = `${repoUrl}/blob/main/manual_inputs/overrides/${awardId}.csv`;
      els.adminSourceLink.textContent = "오버라이드 보정 양식";
      els.adminSourceLink.hidden = false;
    } else {
      els.adminSourceLink.hidden = true;
    }

    // Fetch latest.json and timeline.json with cache-busting hash8
    const vLatest = awardMeta.content_hash ? awardMeta.content_hash.split(":").pop().slice(0, 8) : "0";
    const vTimeline = awardMeta.timeline_hash ? awardMeta.timeline_hash.split(":").pop().slice(0, 8) : "0";

    try {
      const [latest, timeline] = await Promise.all([
        fetchJson(`/data/${awardId}/latest.json?v=${vLatest}`),
        fetchJson(`/data/${awardId}/timeline.json?v=${vTimeline}`).catch(() => null),
      ]);
      state.latestData = latest;
      state.timelineData = timeline;
    } catch (err) {
      state.latestData = null;
      state.timelineData = null;
      els.tableWrapper.hidden = true;
      els.mobileCards.innerHTML = "";
      els.emptyBanner.hidden = false;
      els.emptyBanner.textContent = `데이터 파일을 불러오지 못했습니다 (${err.message}).`;
      return;
    }

    populateYearSelectors();
    const cats = state.latestData.categories || [];
    renderCategoryTabs(cats);
    if (cats.length > 0) {
      const targetCat = cats.some((c) => c.key === preferredCategory) ? preferredCategory : cats[0].key;
      selectCategory(targetCat);
    } else {
      els.tableWrapper.hidden = true;
      els.emptyBanner.hidden = false;
    }
  }

  function populateYearSelectors() {
    const years = (state.timelineData && state.timelineData.years) || [];
    const sortedDesc = [...years].sort((a, b) => b - a);

    els.viewModeSelect.innerHTML = '<option value="latest">조회 시점 (최신)</option>';
    sortedDesc.forEach((y) => {
      const opt = document.createElement("option");
      opt.value = String(y);
      opt.textContent = `${y}년 말 순위표`;
      els.viewModeSelect.appendChild(opt);
    });
    els.viewModeSelect.value = state.viewMode;

    els.baselineSelect.innerHTML = '<option value="">기준선 없음</option>';
    sortedDesc.forEach((y) => {
      const opt = document.createElement("option");
      opt.value = String(y);
      opt.textContent = `${y}년 12월 말`;
      els.baselineSelect.appendChild(opt);
    });

    const defYear = state.latestData.baseline && state.latestData.baseline.available
      ? String(state.latestData.baseline.year)
      : (sortedDesc.length > 0 ? String(sortedDesc[0]) : "");
    state.baselineYear = defYear || null;
    els.baselineSelect.value = defYear;
  }

  function renderCategoryTabs(categories) {
    els.categoryTablist.innerHTML = "";
    let bandBreakInserted = false;
    categories.forEach((cat, idx) => {
      const isBand = /^\d+(m|cm)$/i.test(cat.key);
      if (isBand && !bandBreakInserted && idx > 0) {
        const br = document.createElement("span");
        br.className = "cat-row-break";
        br.setAttribute("aria-hidden", "true");
        els.categoryTablist.appendChild(br);
        bandBreakInserted = true;
      }
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "cat-tab-btn";
      btn.role = "tab";
      btn.dataset.key = cat.key;
      btn.setAttribute("aria-selected", String(cat.key === state.categoryKey));
      btn.setAttribute("aria-controls", "ranking-panel");
      btn.textContent = cat.label;
      btn.addEventListener("click", () => selectCategory(cat.key));
      els.categoryTablist.appendChild(btn);
    });
  }

  function selectCategory(catKey) {
    state.categoryKey = catKey;
    Array.from(els.categoryTablist.querySelectorAll(".cat-tab-btn")).forEach((btn) => {
      btn.setAttribute("aria-selected", String(btn.dataset.key === catKey));
    });
    renderCurrentView();
  }

  function computeRecordYoyAgainstYear(rec, cat, baselineYearStr) {
    if (!baselineYearStr || !state.timelineData) {
      return { status: "no_baseline", current_delta: null, total_delta: null, kr_rank_delta: null };
    }
    // Use precomputed yoy if matching latest baseline
    if (
      state.viewMode === "latest" &&
      state.latestData.baseline &&
      String(state.latestData.baseline.year) === baselineYearStr &&
      rec.yoy
    ) {
      return rec.yoy;
    }

    const tlCat = (state.timelineData.categories || {})[cat.key] || {};
    const stData = tlCat[rec.callsign];
    const prev = stData ? stData[baselineYearStr] : null;
    if (!prev) {
      return { status: "new", current_delta: null, total_delta: null, kr_rank_delta: null };
    }

    const curMetric = cat.rank_metric === "current" ? rec.current_count : rec.total_count;
    const prevMetric = cat.rank_metric === "current" ? prev.cur : prev.tot;
    let status = "same";
    if (curMetric != null && prevMetric != null) {
      if (curMetric > prevMetric) status = "up";
      else if (curMetric < prevMetric) status = "down";
    }
    return {
      status,
      current_delta: rec.current_count != null && prev.cur != null ? rec.current_count - prev.cur : null,
      total_delta: rec.total_count != null && prev.tot != null ? rec.total_count - prev.tot : null,
      kr_rank_delta: prev.kr != null ? prev.kr - rec.kr_rank : null,
    };
  }

  function getActiveRows(cat) {
    if (state.viewMode === "latest") {
      const baseRows = (cat.records || []).map((r) => ({
        kr_rank: r.kr_rank,
        callsign: r.callsign,
        aliases: r.aliases || [],
        current_count: r.current_count,
        total_count: r.total_count,
        computed_global_rank: r.computed_global_rank,
        data_origin: r.data_origin,
        departed: false,
        yoy: computeRecordYoyAgainstYear(r, cat, state.baselineYear),
      }));

      // Include departed stations (latest: null) ONLY when searching
      if (state.searchQuery && state.timelineData) {
        const tlCat = (state.timelineData.categories || {})[cat.key] || {};
        Object.entries(tlCat).forEach(([call, data]) => {
          if (data.latest === null && call.includes(state.searchQuery)) {
            baseRows.push({
              kr_rank: "-",
              callsign: call,
              aliases: data.aliases || [],
              current_count: null,
              total_count: null,
              computed_global_rank: null,
              data_origin: "departed",
              departed: true,
              yoy: { status: "no_baseline", current_delta: null, total_delta: null, kr_rank_delta: null },
            });
          }
        });
      }

      if (!state.searchQuery) return baseRows;
      return baseRows.filter(
        (r) =>
          r.callsign.includes(state.searchQuery) ||
          r.aliases.some((a) => a.includes(state.searchQuery))
      );
    }

    // Annual baseline viewMode
    const tlCat = (state.timelineData && state.timelineData.categories[cat.key]) || {};
    const rows = [];
    Object.entries(tlCat).forEach(([call, data]) => {
      const yr = data[state.viewMode];
      if (!yr) return;
      rows.push({
        kr_rank: yr.kr,
        callsign: call,
        aliases: data.aliases || [],
        current_count: yr.cur,
        total_count: yr.tot,
        computed_global_rank: yr.g,
        data_origin: "annual",
        departed: false,
        yoy: { status: "no_baseline", current_delta: null, total_delta: null, kr_rank_delta: null },
      });
    });
    rows.sort((a, b) => a.kr_rank - b.kr_rank || a.callsign.localeCompare(b.callsign));
    if (!state.searchQuery) return rows;
    return rows.filter(
      (r) =>
        r.callsign.includes(state.searchQuery) ||
        r.aliases.some((a) => a.includes(state.searchQuery))
    );
  }

  function renderDeltaHtml(val, status, isRank) {
    if (status === "new") return '<span class="delta delta-new">NEW</span>';
    if (status === "no_baseline" || val === null || val === undefined) return '<span class="text-muted">-</span>';
    if (val > 0) return `<span class="delta delta-up">▲ ${val}</span>`;
    if (val < 0) return `<span class="delta delta-down">▼ ${Math.abs(val)}</span>`;
    return '<span class="delta delta-same">— 0</span>';
  }

  function computeLastChangedMonth(r, cat, latestMonth) {
    const tlCat = (state.timelineData && state.timelineData.categories && state.timelineData.categories[cat.key]) || null;
    if (!tlCat) {
      return state.viewMode === "latest" ? (r.departed ? "-" : latestMonth) : `${state.viewMode}-12`;
    }

    const stData = tlCat[r.callsign];
    const years = ((state.timelineData && state.timelineData.years) || []).slice().sort((a, b) => a - b);
    const maxYear = state.viewMode === "latest" ? Infinity : Number(state.viewMode);

    const pts = [];
    if (stData) {
      years.forEach((y) => {
        if (y > maxYear) return;
        const yd = stData[String(y)];
        if (yd) {
          pts.push({
            ym: `${y}-12`,
            cur: yd.cur != null ? yd.cur : null,
            tot: yd.tot != null ? yd.tot : null,
          });
        }
      });
    }

    if (state.viewMode === "latest" && !r.departed) {
      pts.push({
        ym: latestMonth,
        cur: r.current_count != null ? r.current_count : null,
        tot: r.total_count != null ? r.total_count : null,
      });
    }

    if (pts.length === 0) return "-";

    let lastYm = pts[0].ym;
    for (let i = 1; i < pts.length; i++) {
      const prev = pts[i - 1];
      const curr = pts[i];
      const curChanged = (cat.has_current || curr.cur != null || prev.cur != null) && curr.cur !== prev.cur;
      const totChanged = (cat.has_total || curr.tot != null || prev.tot != null) && curr.tot !== prev.tot;
      if (curChanged || totChanged) {
        lastYm = curr.ym;
      }
    }
    return lastYm;
  }

  function renderCurrentView() {
    if (!state.latestData) return;
    const cat = state.latestData.categories.find((c) => c.key === state.categoryKey);
    if (!cat) return;

    const awardMeta = state.registry.awards.find((a) => a.award_id === state.awardId);
    const basisMap = {
      official_single: "공식 단일 목록",
      platform_combined: "플랫폼 통합 목록",
      manual_curated: "관리자 수동 집계",
    };

    const catSrc = cat.source || {};
    const officialUrl =
      state.awardId === "dxcc"
        ? "http://www.arrl.org/dxcc-standings"
        : catSrc.url;
    const worldCount =
      state.viewMode === "latest"
        ? cat.total_world_stations
        : ((state.timelineData && state.timelineData.year_meta[state.viewMode] && state.timelineData.year_meta[state.viewMode].world[cat.key]) || "-");

    const autoNotice =
      awardMeta && awardMeta.type === "auto"
        ? ' <span class="text-muted">(매주 금요일 자동으로 갱신 됩니다)</span>'
        : "";

    els.metaBar.innerHTML = `
      <div class="meta-items">
        <span><strong>원본 기준일:</strong> ${escapeHtml(catSrc.source_published_at || "-")}</span>
        <span><strong>최근 수집:</strong> ${escapeHtml(formatKst(awardMeta && awardMeta.last_success_at))}</span>
        <span><strong>산정 기준:</strong> ${escapeHtml(basisMap[state.latestData.rank_basis] || state.latestData.rank_basis)}</span>
        <span><strong>세계 등재:</strong> ${escapeHtml(worldCount)}국${autoNotice}</span>
      </div>
      <div>
        ${officialUrl && officialUrl.startsWith("http") ? `<a class="btn" href="${escapeHtml(officialUrl)}" target="_blank" rel="noopener noreferrer">공식 출처 보기</a>` : ""}
      </div>
    `;

    // Comparison caption
    const hasBaseline = state.viewMode === "latest" && state.baselineYear;
    if (state.viewMode !== "latest") {
      const ym = state.timelineData && state.timelineData.year_meta[state.viewMode];
      els.comparisonCaption.textContent = `${state.viewMode}년 12월 말 확정 기준선 순위표 (원본 기준일 ${ym && ym.source_published_at ? ym.source_published_at : "-"})`;
    } else if (hasBaseline) {
      const ym = state.timelineData && state.timelineData.year_meta[state.baselineYear];
      els.comparisonCaption.textContent = `${state.baselineYear}년 12월 말 기준선 대비 (기준선 원본 기준일 ${ym && ym.source_published_at ? ym.source_published_at : "-"})`;
    } else {
      els.comparisonCaption.textContent = "비교 기준선 없음 (조회 시점 단독 표시)";
    }

    const rows = getActiveRows(cat);
    if (rows.length === 0) {
      els.tableWrapper.hidden = true;
      els.mobileCards.innerHTML = "";
      els.emptyBanner.hidden = false;
      els.emptyBanner.textContent = state.searchQuery ? `'${state.searchQuery}' 검색 결과가 없습니다.` : "표시할 데이터가 없습니다.";
      return;
    }

    els.emptyBanner.hidden = true;
    els.tableWrapper.hidden = false;

    const metricLabel = cat.rank_metric === "current" ? "Current 기준" : "Total 기준";
    let recentUpdatedMonth = "-";
    if (state.viewMode === "latest") {
      const rawDate =
        (cat.source && cat.source.source_published_at) ||
        (state.latestData.source && state.latestData.source.source_published_at) ||
        "";
      if (/^\d{4}-\d{2}/.test(rawDate)) recentUpdatedMonth = rawDate.slice(0, 7);
    } else {
      const ym = state.timelineData && state.timelineData.year_meta[state.viewMode];
      const rawDate = (ym && ym.source_published_at) || "";
      if (/^\d{4}-\d{2}/.test(rawDate)) recentUpdatedMonth = rawDate.slice(0, 7);
      else if (/^\d{4}$/.test(state.viewMode)) recentUpdatedMonth = `${state.viewMode}-12`;
    }

    // Build Table Head
    els.thead.innerHTML = `
      <tr>
        <th class="num">한국 순위</th>
        <th>호출부호</th>
        ${cat.has_current ? '<th class="num">Current</th>' : ""}
        ${cat.has_total ? '<th class="num">Total</th>' : ""}
        ${hasBaseline && cat.has_current ? '<th class="num">Cur 증감</th>' : ""}
        ${hasBaseline && cat.has_total ? '<th class="num">Tot 증감</th>' : ""}
        <th>최근갱신일</th>
        <th>순위 기준</th>
        ${hasBaseline ? '<th class="num">순위 증감</th>' : ""}
        <th class="num">글로벌 순위 (등재자 중)</th>
      </tr>
    `;

    // Build Table Body & Mobile Cards
    els.tbody.innerHTML = "";
    els.mobileCards.innerHTML = "";

    rows.forEach((r) => {
      const aliasBadge = r.aliases.length > 0 ? `<span class="alias-badge" title="이전 호출부호: ${escapeHtml(r.aliases.join(", "))}">구 ${escapeHtml(r.aliases.join(", "))}</span>` : "";
      const originBadge =
        r.data_origin === "manual_override" || r.data_origin === "manual_backfill"
          ? '<span class="origin-badge">수동 보정</span>'
          : r.departed
          ? '<span class="origin-badge">현행 이탈</span>'
          : "";

      const rowUpdatedMonth = computeLastChangedMonth(r, cat, recentUpdatedMonth);
      const callHref = `/callsign.html?q=${encodeURIComponent(r.callsign)}`;
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td class="num"><strong>${escapeHtml(r.kr_rank)}</strong></td>
        <td>
          <a class="callsign-link" href="${callHref}">${escapeHtml(r.callsign)}</a>
          ${aliasBadge}${originBadge}
          <button type="button" class="btn btn-xs trend-btn" data-call="${escapeHtml(r.callsign)}" aria-label="${escapeHtml(r.callsign)} 연도별 추이 보기">추이</button>
        </td>
        ${cat.has_current ? `<td class="num">${r.current_count != null ? r.current_count : "-"}</td>` : ""}
        ${cat.has_total ? `<td class="num">${r.total_count != null ? r.total_count : "-"}</td>` : ""}
        ${hasBaseline && cat.has_current ? `<td class="num">${renderDeltaHtml(r.yoy.current_delta, r.yoy.status)}</td>` : ""}
        ${hasBaseline && cat.has_total ? `<td class="num">${renderDeltaHtml(r.yoy.total_delta, r.yoy.status)}</td>` : ""}
        <td>${escapeHtml(rowUpdatedMonth)}</td>
        <td><span class="metric-badge">${metricLabel}</span></td>
        ${hasBaseline ? `<td class="num">${renderDeltaHtml(r.yoy.kr_rank_delta, r.yoy.status, true)}</td>` : ""}
        <td class="num">${r.computed_global_rank != null ? r.computed_global_rank : "-"}</td>
      `;
      tr.querySelector(".trend-btn").addEventListener("click", (e) => openDetailPanel(r.callsign, e.currentTarget));
      els.tbody.appendChild(tr);

      // Mobile card
      const card = document.createElement("article");
      card.className = "station-card";
      card.innerHTML = `
        <div class="card-top">
          <div>
            <span class="card-rank">#${escapeHtml(r.kr_rank)}</span>
            <a class="callsign-link" href="${callHref}">${escapeHtml(r.callsign)}</a>
            ${aliasBadge}${originBadge}
            <button type="button" class="btn btn-xs trend-btn" data-call="${escapeHtml(r.callsign)}" aria-label="${escapeHtml(r.callsign)} 연도별 추이 보기">추이</button>
          </div>
          <div>${hasBaseline ? renderDeltaHtml(r.yoy.kr_rank_delta, r.yoy.status, true) : `<span class="metric-badge">${metricLabel}</span>`}</div>
        </div>
        <div class="card-metrics">
          ${cat.has_current ? `<div><div class="card-metric-label">Current</div><div>${r.current_count != null ? r.current_count : "-"} ${hasBaseline ? renderDeltaHtml(r.yoy.current_delta, r.yoy.status) : ""}</div></div>` : ""}
          ${cat.has_total ? `<div><div class="card-metric-label">Total</div><div>${r.total_count != null ? r.total_count : "-"} ${hasBaseline ? renderDeltaHtml(r.yoy.total_delta, r.yoy.status) : ""}</div></div>` : ""}
          <div><div class="card-metric-label">최근갱신일</div><div>${escapeHtml(rowUpdatedMonth)}</div></div>
          <div><div class="card-metric-label">글로벌 순위(등재자)</div><div>${r.computed_global_rank != null ? r.computed_global_rank : "-"}</div></div>
        </div>
      `;
      card.querySelector(".trend-btn").addEventListener("click", (e) => openDetailPanel(r.callsign, e.currentTarget));
      els.mobileCards.appendChild(card);
    });
  }

  function openDetailPanel(callsign, triggerEl) {
    state.lastTriggerEl = triggerEl || document.activeElement;
    const cat = state.latestData.categories.find((c) => c.key === state.categoryKey);
    if (!cat) return;

    els.detailTitle.textContent = `${callsign} (${cat.label})`;
    const tlCat = (state.timelineData && state.timelineData.categories[cat.key]) || {};
    const stData = tlCat[callsign] || {};
    const aliases = stData.aliases || [];
    els.detailAliases.textContent = aliases.length > 0 ? `이전 호출부호: ${aliases.join(", ")}` : "";

    const years = (state.timelineData && state.timelineData.years) || [];
    const points = [];
    els.detailHistoryTbody.innerHTML = "";

    years.forEach((y) => {
      const yd = stData[String(y)];
      if (yd) {
        points.push({ label: String(y), cur: yd.cur, tot: yd.tot, kr: yd.kr, g: yd.g });
        appendHistoryRow(String(y), yd);
      }
    });

    if (stData.latest) {
      points.push({ label: "최신", cur: stData.latest.cur, tot: stData.latest.tot, kr: stData.latest.kr, g: stData.latest.g });
      appendHistoryRow("조회 시점", stData.latest);
    } else if (stData.latest === null) {
      appendHistoryRow("조회 시점", { kr: "-", cur: null, tot: null, g: null });
    }

    window.TrendChart.render(els.trendChart, points, {
      hasCurrent: cat.has_current,
      hasTotal: cat.has_total,
    });

    els.detailBackdrop.hidden = false;
    els.detailCloseBtn.focus();
  }

  function appendHistoryRow(label, d) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${escapeHtml(label)}</td>
      <td class="num">${d.kr != null ? d.kr : "-"}</td>
      <td class="num">${d.cur != null ? d.cur : "-"}</td>
      <td class="num">${d.tot != null ? d.tot : "-"}</td>
      <td class="num">${d.g != null ? d.g : "-"}</td>
    `;
    els.detailHistoryTbody.appendChild(tr);
  }

  function closeDetailPanel() {
    els.detailBackdrop.hidden = true;
    if (state.lastTriggerEl && typeof state.lastTriggerEl.focus === "function") {
      state.lastTriggerEl.focus();
    }
  }

  function downloadViewCsv() {
    if (!state.latestData) return;
    const cat = state.latestData.categories.find((c) => c.key === state.categoryKey);
    if (!cat) return;

    const rows = getActiveRows(cat);
    const years = (state.timelineData && state.timelineData.years) || [];
    const tlCat = (state.timelineData && state.timelineData.categories[cat.key]) || {};

    const headers = ["한국순위", "호출부호", "Current", "Total", "글로벌순위(등재자)"];
    years.forEach((y) => {
      headers.push(`${y}_Current`, `${y}_Total`);
    });

    const lines = [headers.join(",")];
    rows.forEach((r) => {
      const stData = tlCat[r.callsign] || {};
      const cols = [
        r.kr_rank,
        r.callsign,
        r.current_count != null ? r.current_count : "",
        r.total_count != null ? r.total_count : "",
        r.computed_global_rank != null ? r.computed_global_rank : "",
      ];
      years.forEach((y) => {
        const yd = stData[String(y)] || {};
        cols.push(yd.cur != null ? yd.cur : "", yd.tot != null ? yd.tot : "");
      });
      lines.push(cols.join(","));
    });

    const csvText = "\uFEFF" + lines.join("\r\n");
    const blob = new Blob([csvText], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);

    const nowKst = new Date(Date.now() + 9 * 3600 * 1000).toISOString().slice(0, 10).replace(/-/g, "");
    const a = document.createElement("a");
    a.href = url;
    a.download = `${state.awardId}_${cat.key}_${nowKst}_view.csv`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }

  document.addEventListener("DOMContentLoaded", init);
})();
