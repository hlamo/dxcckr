/**
 * Cloudflare Worker entrypoint for dxcc-kr (Workers with Static Assets)
 * - Serves /api/visitors (GET/POST) backed by VISITOR_KV (indefinite visitor storage)
 * - Delegates all other requests to static assets in ./public
 */

const KV_KEY = "recent_visitors_v1";

function normalizeCallsign(raw) {
  const cleaned = String(raw || "")
    .trim()
    .toUpperCase()
    .replace(/[^A-Z0-9/]/g, "");
  if (cleaned.length < 3 || cleaned.length > 16) return "";
  return cleaned;
}

async function handleVisitorsGet(env) {
  const kv = env && env.VISITOR_KV;
  if (!kv) {
    return Response.json({ mode: "local", visitors: [], total: 0 });
  }
  try {
    const raw = await kv.get(KV_KEY, { type: "json" });
    const visitors = Array.isArray(raw) ? raw : [];
    return Response.json({ mode: "kv", visitors, total: visitors.length });
  } catch (_) {
    return Response.json({ mode: "local", visitors: [], total: 0 });
  }
}

async function handleVisitorsPost(request, env) {
  let body = {};
  try {
    body = await request.json();
  } catch (_) {
    return Response.json({ error: "Invalid JSON" }, { status: 400 });
  }

  const callsign = normalizeCallsign(body.callsign);
  if (!callsign) {
    return Response.json({ error: "Invalid callsign" }, { status: 400 });
  }

  const kv = env && env.VISITOR_KV;
  if (!kv) {
    return Response.json({ mode: "local", visitors: [], total: 0 });
  }

  try {
    const existing = await kv.get(KV_KEY, { type: "json" });
    const list = Array.isArray(existing) ? existing : [];
    const prev = list.find((item) => item && item.callsign === callsign);
    const filtered = list.filter((item) => item && item.callsign !== callsign);
    const nowIso = new Date().toISOString();
    const entry = {
      callsign,
      visited_at: nowIso,
      first_visited_at: (prev && prev.first_visited_at) || (prev && prev.visited_at) || nowIso,
      visit_count: ((prev && prev.visit_count) || 1) + (prev ? 1 : 0),
    };
    const updated = [entry, ...filtered];
    await kv.put(KV_KEY, JSON.stringify(updated));
    return Response.json({ mode: "kv", visitors: updated, total: updated.length });
  } catch (_) {
    return Response.json({ mode: "local", visitors: [], total: 0 });
  }
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/api/visitors") {
      if (request.method === "GET") {
        return handleVisitorsGet(env);
      }
      if (request.method === "POST") {
        return handleVisitorsPost(request, env);
      }
      return new Response("Method Not Allowed", { status: 405 });
    }
    return env.ASSETS.fetch(request);
  },
};
