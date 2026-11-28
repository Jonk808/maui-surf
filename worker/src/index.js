// One-tap surf reports. Free tier: Workers + D1. POST /report (public), GET /export (bearer).
const json = (b, s = 200, h = {}) => new Response(JSON.stringify(b), { status: s, headers: { 'Content-Type': 'application/json', ...h } });

async function sha(s) {
  const d = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(s));
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, '0')).join('').slice(0, 24);
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    const cors = { 'Access-Control-Allow-Origin': env.ALLOWED_ORIGIN, 'Access-Control-Allow-Methods': 'POST, OPTIONS', 'Access-Control-Allow-Headers': 'Content-Type' };
    if (req.method === 'OPTIONS') return new Response(null, { headers: cors });
    if (url.pathname === '/report' && req.method === 'POST') {
      let b;
      try { b = await req.json(); } catch { return json({ error: 'body must be JSON' }, 400, cors); }
      const spots = env.SPOTS.split(',');
      const ft = Number(b.face_ft);
      if (!spots.includes(b.spot) || !Number.isFinite(ft) || ft < 0 || ft > 80) return json({ error: 'unknown spot or height out of range' }, 400, cors);
      const now = new Date();
      const t = new Date(b.time || now);
      if (!(Math.abs(now - t) < 12 * 3600e3)) return json({ error: 'reports must be about the last 12 hours' }, 400, cors);
      const ip = await sha((req.headers.get('CF-Connecting-IP') || '') + now.toISOString().slice(0, 10));
      const recent = await env.DB.prepare('SELECT COUNT(*) n FROM report WHERE ip_hash=? AND received>?')
        .bind(ip, new Date(now - 3600e3).toISOString()).first();
      if (recent.n >= 6) return json({ error: 'too many reports from this connection this hour' }, 429, cors);
      const id = crypto.randomUUID();
      await env.DB.prepare('INSERT INTO report VALUES (?,?,?,?,?,?,?,?,?)')
        .bind(id, b.spot, t.toISOString(), ft, String(b.label || '').slice(0, 12), null, String(b.note || '').slice(0, 280), now.toISOString(), ip).run();
      return json({ ok: true, id }, 201, cors);
    }
    if (url.pathname === '/submit' && req.method === 'POST') {
      // A photographer offers their own public Instagram/Facebook post for the daily feature.
      let b;
      try { b = await req.json(); } catch { return json({ error: 'body must be JSON' }, 400, cors); }
      const u = String(b.url || '').split('?')[0];
      const ok = /^https:\/\/(www\.)?instagram\.com\/(p|reel)\/[A-Za-z0-9_-]+\/?$/.test(u) || /^https:\/\/(www\.)?facebook\.com\//.test(u);
      if (!ok) return json({ error: 'paste the link to one public Instagram or Facebook post' }, 400, cors);
      if (b.own !== true) return json({ error: 'only submit posts you took or are in' }, 400, cors);
      const ip = await sha((req.headers.get('CF-Connecting-IP') || '') + new Date().toISOString().slice(0, 10));
      const n = await env.DB.prepare('SELECT COUNT(*) n FROM submission WHERE ip_hash=? AND received>?').bind(ip, new Date(Date.now() - 86400e3).toISOString()).first();
      if (n.n >= 3) return json({ error: 'three submissions a day per connection' }, 429, cors);
      const spot = env.SPOTS.split(',').includes(b.spot) ? b.spot : null;
      await env.DB.prepare('INSERT OR IGNORE INTO submission VALUES (?,?,?,?)').bind(u, spot, new Date().toISOString(), ip).run();
      return json({ ok: true }, 201, cors);
    }
    if (url.pathname === '/submissions' && req.method === 'GET') {
      if (req.headers.get('Authorization') !== `Bearer ${env.EXPORT_TOKEN}`) return json({ error: 'unauthorized' }, 401);
      const { results } = await env.DB.prepare('SELECT url, spot, received FROM submission ORDER BY received LIMIT 500').all();
      return json({ submissions: results });
    }
    if (url.pathname === '/export' && req.method === 'GET') {
      if (req.headers.get('Authorization') !== `Bearer ${env.EXPORT_TOKEN}`) return json({ error: 'unauthorized' }, 401);
      const { results } = await env.DB.prepare('SELECT id, spot, time, face_ft, quality, note, received FROM report ORDER BY received DESC LIMIT 5000').all();
      return json({ reports: results });
    }
    return json({ error: 'not found' }, 404);
  },
};
