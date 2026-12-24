// Guarda as inscrições de notificação. O envio é feito pelo notify.py, no GitHub Actions.
const PUSH_HOSTS = /^(fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com|web\.push\.apple\.com|[a-z0-9-]+\.push\.apple\.com|[a-z0-9.-]+\.notify\.windows\.com)$/;
const KEY = /^[A-Za-z0-9_-]{16,120}=*$/;
const DAY = /^\d{4}-\d{2}-\d{2}$/;
const MAX_IDS = 300, MAX_BODY = 20000;

const validEndpoint = e => {
  try { const u = new URL(e); return e.length < 1000 && u.protocol === 'https:' && !u.port && PUSH_HOSTS.test(u.hostname); }
  catch { return false; }
};

async function sameToken(given, expected) {
  if (!expected) return false;
  const hash = async s => new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(s)));
  const [a, b] = await Promise.all([hash(given), hash('Bearer ' + expected)]);
  return a.reduce((diff, v, i) => diff | (v ^ b[i]), 0) === 0;
}

export default {
  async fetch(req, env) {
    const cors = {'Access-Control-Allow-Origin': env.SITE_ORIGIN, 'Access-Control-Allow-Methods': 'POST, DELETE',
      'Access-Control-Allow-Headers': 'Content-Type', 'Access-Control-Max-Age': '86400', 'Vary': 'Origin'};
    const reply = (status, body = {}) => Response.json(body, {status, headers: cors});
    if (req.method === 'OPTIONS') return new Response(null, {status: 204, headers: cors});
    const url = new URL(req.url), route = req.method + ' ' + url.pathname;

    if (route === 'GET /pending' || route === 'POST /done') {
      if (!await sameToken(req.headers.get('Authorization') || '', env.ADMIN_TOKEN)) return reply(401);
      if (route === 'GET /pending') {
        const day = url.searchParams.get('day') || '';
        if (!DAY.test(day)) return reply(400);
        const {results} = await env.DB.prepare('SELECT endpoint, p256dh, auth, ids FROM subs WHERE notified < ? ORDER BY endpoint LIMIT 500').bind(day).all();
        return reply(200, results.map(r => ({...r, ids: JSON.parse(r.ids)})));
      }
      const {day, done, gone} = await req.json();
      if (!DAY.test(day)) return reply(400);
      const jobs = [...done.map(e => env.DB.prepare('UPDATE subs SET notified = ? WHERE endpoint = ?').bind(day, e)),
        ...gone.map(e => env.DB.prepare('DELETE FROM subs WHERE endpoint = ?').bind(e))];
      if (jobs.length) await env.DB.batch(jobs);
      return reply(200);
    }

    if (url.pathname !== '/subscriptions') return reply(404);
    if (req.headers.get('Origin') !== env.SITE_ORIGIN) return reply(403);
    if (env.LIMIT && !(await env.LIMIT.limit({key: req.headers.get('CF-Connecting-IP') || ''})).success) return reply(429);
    const text = await req.text();
    if (text.length > MAX_BODY) return reply(413);
    let b; try { b = JSON.parse(text); } catch { return reply(400); }

    if (req.method === 'DELETE') {
      if (typeof b?.endpoint !== 'string') return reply(400);
      await env.DB.prepare('DELETE FROM subs WHERE endpoint = ?').bind(b.endpoint).run();
      return reply(200);
    }
    if (req.method === 'POST') {
      const s = b?.subscription, ids = b?.ids;
      if (typeof s?.endpoint !== 'string' || !validEndpoint(s.endpoint) || !KEY.test(s.keys?.p256dh) || !KEY.test(s.keys?.auth)
        || !DAY.test(b.day) || !Array.isArray(ids) || ids.length > MAX_IDS || !ids.every(i => /^\d{1,12}$/.test(i))) return reply(400);
      // "day" é a última coleta que a pessoa já viu: ela só recebe avisos das próximas.
      await env.DB.prepare('INSERT INTO subs (endpoint, p256dh, auth, ids, notified) VALUES (?, ?, ?, ?, ?) '
        + 'ON CONFLICT (endpoint) DO UPDATE SET p256dh = excluded.p256dh, auth = excluded.auth, ids = excluded.ids')
        .bind(s.endpoint, s.keys.p256dh, s.keys.auth, JSON.stringify([...new Set(ids)]), b.day).run();
      return reply(200);
    }
    return reply(405);
  },
};
