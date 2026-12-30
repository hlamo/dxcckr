/**
 * Visitor Callsign Tracker & Recent Visitors Footer Renderer
 * Persists ALL visitor entries with date & time indefinitely in /api/visitors (Cloudflare KV)
 * with localStorage fallback, displaying the latest 20 by default and allowing expansion
 * to view all older entries.
 */
(function (global) {
  "use strict";

  const STORAGE_KEY = "dxcckr_recent_visitors_v1";
  const DEFAULT_DISPLAY_LIMIT = 20;
  let showAllVisitors = false;

  function isLocalhost() {
    const h = window.location.hostname;
    return h === "localhost" || h === "127.0.0.1" || h === "";
  }

  function normalizeCallsign(raw) {
    return String(raw || "")
      .trim()
      .toUpperCase()
      .replace(/[^A-Z0-9/]/g, "");
  }

  function formatKstDateTime(isoUtc) {
    if (!isoUtc) return "";
    try {
      const d = new Date(isoUtc);
      const parts = new Intl.DateTimeFormat("sv-SE", {
        timeZone: "Asia/Seoul",
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      }).formatToParts(d);
      const map = {};
      parts.forEach((p) => {
        map[p.type] = p.value;
      });
      return `${map.year}-${map.month}-${map.day} ${map.hour}:${map.minute}`;
    } catch (_) {
      return String(isoUtc).slice(0, 16).replace("T", " ");
    }
  }

  function readLocalVisitors() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return [];
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed : [];
    } catch (_) {
      return [];
    }
  }

  function writeLocalVisitors(list) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(list));
    } catch (_) {
      // Ignore storage quota errors
    }
  }

  function appendLocalVisitor(callsign) {
    const norm = normalizeCallsign(callsign);
    if (!norm) return readLocalVisitors();
    const list = readLocalVisitors();
    const entry = {
      callsign: norm,
      visited_at: new Date().toISOString(),
    };
    const updated = [entry, ...list];
    writeLocalVisitors(updated);
    return updated;
  }

  async function fetchVisitors() {
    const local = readLocalVisitors();
    if (isLocalhost()) return local;

    try {
      const resp = await fetch("/api/visitors", { cache: "no-store" });
      if (!resp.ok) return local;
      const data = await resp.json();
      if (data && data.mode === "kv" && Array.isArray(data.visitors)) {
        writeLocalVisitors(data.visitors);
        return data.visitors;
      }
    } catch (_) {
      // Fallback to localStorage
    }
    return local;
  }

  async function recordVisitor(callsign) {
    const norm = normalizeCallsign(callsign);
    if (!norm) return readLocalVisitors();
    const localUpdated = appendLocalVisitor(norm);

    if (isLocalhost()) return localUpdated;

    try {
      const resp = await fetch("/api/visitors", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ callsign: norm }),
      });
      if (resp.ok) {
        const data = await resp.json();
        if (data && data.mode === "kv" && Array.isArray(data.visitors)) {
          writeLocalVisitors(data.visitors);
          return data.visitors;
        }
      }
    } catch (_) {
      // Fallback to localStorage
    }
    return localUpdated;
  }

  function renderFooterEl(container, visitors) {
    if (!container) return;
    const allList = Array.isArray(visitors) ? visitors : [];
    const totalCount = allList.length;
    const displayList = showAllVisitors ? allList : allList.slice(0, DEFAULT_DISPLAY_LIMIT);

    container.innerHTML = "";

    const headerRow = document.createElement("div");
    headerRow.className = "visitors-footer-header";

    const title = document.createElement("div");
    title.className = "visitors-footer-title";
    title.textContent =
      totalCount > DEFAULT_DISPLAY_LIMIT
        ? showAllVisitors
          ? `방문자 Callsign 기록 (전체 ${totalCount}건)`
          : `최근 방문자 Callsign (전체 ${totalCount}건 중 최근 ${DEFAULT_DISPLAY_LIMIT}건)`
        : `최근 방문자 Callsign (${totalCount}건)`;
    headerRow.appendChild(title);

    if (totalCount > DEFAULT_DISPLAY_LIMIT) {
      const toggleBtn = document.createElement("button");
      toggleBtn.type = "button";
      toggleBtn.className = "btn btn-xs visitors-toggle-btn";
      toggleBtn.textContent = showAllVisitors
        ? `최근 ${DEFAULT_DISPLAY_LIMIT}건만 보기`
        : `이전 방문 기록 전체 보기 (+${totalCount - DEFAULT_DISPLAY_LIMIT}건)`;
      toggleBtn.addEventListener("click", () => {
        showAllVisitors = !showAllVisitors;
        renderFooterEl(container, allList);
      });
      headerRow.appendChild(toggleBtn);
    }

    container.appendChild(headerRow);

    const wrap = document.createElement("div");
    wrap.className = "visitors-list";

    if (displayList.length === 0) {
      const empty = document.createElement("span");
      empty.className = "text-muted";
      empty.textContent = "아직 기록된 방문자가 없습니다.";
      wrap.appendChild(empty);
    } else {
      displayList.forEach((item) => {
        const a = document.createElement("a");
        a.className = "visitor-chip";
        a.href = `/callsign.html?q=${encodeURIComponent(item.callsign)}`;

        const callSpan = document.createElement("span");
        callSpan.className = "visitor-chip-call";
        callSpan.textContent = item.callsign;
        a.appendChild(callSpan);

        const timeStr = formatKstDateTime(item.visited_at);
        if (timeStr) {
          const timeSpan = document.createElement("span");
          timeSpan.className = "visitor-chip-time";
          timeSpan.textContent = timeStr;
          a.appendChild(timeSpan);
        }
        wrap.appendChild(a);
      });
    }
    container.appendChild(wrap);
  }

  async function initFooter(container) {
    if (!container) return;
    renderFooterEl(container, readLocalVisitors());
    const visitors = await fetchVisitors();
    renderFooterEl(container, visitors);
  }

  function initContactToggle() {
    const btn = document.getElementById("hl3amo-btn");
    const box = document.getElementById("hl3amo-contact");
    if (!btn || !box) return;
    btn.addEventListener("click", () => {
      const nextHidden = !box.hidden;
      box.hidden = nextHidden;
      btn.setAttribute("aria-expanded", String(!nextHidden));
    });
  }

  document.addEventListener("DOMContentLoaded", initContactToggle);

  global.VisitorTracker = {
    record: recordVisitor,
    fetch: fetchVisitors,
    render: renderFooterEl,
    initFooter: initFooter,
  };
})(window);
