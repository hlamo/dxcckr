/**
 * Cloudflare Pages Function: /api/visitors
 * Stores and retrieves the latest 20 visitor callsigns in Cloudflare KV (VISITOR_KV).
 * If VISITOR_KV is not bound yet, returns { mode: "local", visitors: [] } with HTTP 200
 * so the frontend gracefully falls back to browser localStorage without console errors.
 */

const KV_KEY = "recent_visitors_v1";
const MAX_VISITORS = 20;

function normalizeCallsign(raw) {
  const cleaned = String(raw || "").trim().toUpperCase().replace(/[^A-Z0-9/]/g, "");
  if (cleaned.length < 3 || cleaned.length > 16) return "";
  return cleaned;
}

export async function onRequestGet(context) {
  const kv = context.env && context.env.VISITOR_KV;
  if (!kv) {
    return Response.json({ mode: "local", visitors: [] });
  }
  try {
    const raw = await kv.get(KV_KEY, { type: "json" });
    const visitors = Array.isArray(raw) ? raw.slice(0, MAX_VISITORS) : [];
    return Response.json({ mode: "kv", visitors });
  } catch (_) {
    return Response.json({ mode: "local", visitors: [] });
  }
}

export async function onRequestPost(context) {
  let body = {};
  try {
    body = await context.request.json();
  } catch (_) {
    return Response.json({ error: "Invalid JSON" }, { status: 400 });
  }

  const callsign = normalizeCallsign(body.callsign);
  if (!callsign) {
    return Response.json({ error: "Invalid callsign" }, { status: 400 });
  }

  const kv = context.env && context.env.VISITOR_KV;
  if (!kv) {
    return Response.json({ mode: "local", visitors: [] });
  }

  try {
    const existing = await kv.get(KV_KEY, { type: "json" });
    const list = Array.isArray(existing) ? existing : [];
    const filtered = list.filter((item) => item && item.callsign !== callsign);
    const updated = [{ callsign, visited_at: new Date().toISOString() }, ...filtered].slice(
      0,
      MAX_VISITORS
    );
    await kv.put(KV_KEY, JSON.stringify(updated));
    return Response.json({ mode: "kv", visitors: updated });
  } catch (_) {
    return Response.json({ mode: "local", visitors: [] });
  }
}
