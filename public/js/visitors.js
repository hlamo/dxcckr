/**
 * Visitor Callsign Tracker & Recent 20 Visitors Footer Renderer
 * Uses /api/visitors (Cloudflare KV when bound) with seamless localStorage fallback.
 */
(function (global) {
  "use strict";

  const STORAGE_KEY = "dxcckr_recent_visitors_v1";
  const MAX_VISITORS = 20;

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

  function readLocalVisitors() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return [];
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed.slice(0, MAX_VISITORS) : [];
    } catch (_) {
      return [];
    }
  }

  function writeLocalVisitors(list) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(list.slice(0, MAX_VISITORS)));
    } catch (_) {
      // Ignore storage quota errors
    }
  }

  function mergeLocalVisitor(callsign) {
    const norm = normalizeCallsign(callsign);
    if (!norm) return readLocalVisitors();
    const current = readLocalVisitors().filter((item) => item && item.callsign !== norm);
    const updated = [{ callsign: norm, visited_at: new Date().toISOString() }, ...current].slice(
      0,
      MAX_VISITORS
    );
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
        return data.visitors.slice(0, MAX_VISITORS);
      }
    } catch (_) {
      // Fallback to localStorage
    }
    return local;
  }

  async function recordVisitor(callsign) {
    const norm = normalizeCallsign(callsign);
    if (!norm) return readLocalVisitors();
    const localUpdated = mergeLocalVisitor(norm);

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
          return data.visitors.slice(0, MAX_VISITORS);
        }
      }
    } catch (_) {
      // Fallback to localStorage
    }
    return localUpdated;
  }

  function renderFooterEl(container, visitors) {
    if (!container) return;
    const list = (visitors || []).slice(0, MAX_VISITORS);
    container.innerHTML = "";

    const title = document.createElement("div");
    title.className = "visitors-footer-title";
    title.textContent = `최근 방문자 Callsign (${list.length} / ${MAX_VISITORS})`;
    container.appendChild(title);

    const wrap = document.createElement("div");
    wrap.className = "visitors-list";

    if (list.length === 0) {
      const empty = document.createElement("span");
      empty.className = "text-muted";
      empty.textContent = "아직 기록된 방문자가 없습니다.";
      wrap.appendChild(empty);
    } else {
      list.forEach((item) => {
        const a = document.createElement("a");
        a.className = "visitor-chip";
        a.href = `/callsign.html?q=${encodeURIComponent(item.callsign)}`;
        a.textContent = item.callsign;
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

  global.VisitorTracker = {
    record: recordVisitor,
    fetch: fetchVisitors,
    render: renderFooterEl,
    initFooter: initFooter,
  };
})(window);
