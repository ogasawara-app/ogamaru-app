import { authorizeReport } from './report-auth.mjs';
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const DAY = 86400000;
const encoder = new TextEncoder();
export function jstDay(date) { return new Date(date.getTime() + 9 * 3600000).toISOString().slice(0, 10); }
function addDays(day, n) { return new Date(Date.parse(day + 'T00:00:00Z') + n * DAY).toISOString().slice(0, 10); }
export function periods(date) {
  const day = jstDay(date), d = new Date(day + 'T00:00:00Z');
  const monday = addDays(day, -((d.getUTCDay() + 6) % 7));
  const month = day.slice(0, 7) + '-01';
  const endMonth = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0)).toISOString().slice(0, 10);
  return [ ['day:' + day, day, day], ['week:' + monday, monday, addDays(monday, 6)],
    ['month:' + day.slice(0, 7), month, endMonth] ];
}
export async function keyedHash(secret, value) {
  const key = await crypto.subtle.importKey('raw', encoder.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  const result = await crypto.subtle.sign('HMAC', key, encoder.encode(value));
  return Array.from(new Uint8Array(result), x => x.toString(16).padStart(2, '0')).join('');
}
export async function collect(db, secret, browserId, eventId, now = new Date()) {
  const visitor = await keyedHash(secret, 'browser:' + browserId);
  const event = await keyedHash(secret, 'event:' + browserId + ':' + eventId);
  const stamp = now.toISOString(), day = jstDay(now);
  const q = (sql, ...args) => db.prepare(sql).bind(...args);
  // A transactional batch prevents concurrent/retried requests from double-counting.
  const batch = [
    q('INSERT OR IGNORE INTO events(event_hash, received_at) VALUES (?, ?)', event, stamp),
    q(`INSERT INTO visitors(visitor_hash, first_day, last_seen)
       SELECT ?, ?, ? FROM events WHERE event_hash = ? AND processed = 0
       ON CONFLICT(visitor_hash) DO UPDATE SET last_seen = MAX(last_seen, excluded.last_seen)`, visitor, day, stamp, event)
  ];
  for (const [period, start, end] of periods(now)) {
    batch.push(q(`INSERT INTO period_totals(period, start_day, end_day, opens, last_event_at)
      SELECT ?, ?, ?, 1, ? FROM events WHERE event_hash = ? AND processed = 0
      ON CONFLICT(period) DO UPDATE SET opens = opens + 1, last_event_at = MAX(last_event_at, excluded.last_event_at)`,
      period, start, end, stamp, event));
    batch.push(q(`INSERT OR IGNORE INTO period_members(period, visitor_hash, is_new, expires_day)
      SELECT ?, ?, CASE WHEN first_day >= ? THEN 1 ELSE 0 END, ? FROM visitors
      WHERE visitor_hash = ? AND EXISTS (SELECT 1 FROM events WHERE event_hash = ? AND processed = 0)`,
      period, visitor, start, addDays(end, 90), visitor, event));
  }
  batch.push(q('UPDATE events SET processed = 1 WHERE event_hash = ?', event));
  await db.batch(batch);
}
export async function prune(db, now = new Date()) {
  await db.batch([
    db.prepare('DELETE FROM events WHERE received_at < ?').bind(new Date(now.getTime() - DAY).toISOString()),
    db.prepare('DELETE FROM period_members WHERE expires_day < ?').bind(jstDay(now)),
    db.prepare('DELETE FROM visitors WHERE last_seen < ?').bind(new Date(now.getTime() - 180 * DAY).toISOString())
  ]);
}
export async function report(db, startedAt, now = new Date()) {
  const today = jstDay(now);
  const queries = [db.prepare(`SELECT period, start_day, end_day, opens, browsers, new_browsers, last_event_at
    FROM period_totals
    WHERE period GLOB 'day:????-??-??' OR period GLOB 'week:????-??-??' OR period GLOB 'month:????-??'
    ORDER BY period`)];
  for (const days of [7, 30]) {
    queries.push(db.prepare(`SELECT COUNT(DISTINCT visitor_hash) AS browsers,
      COUNT(DISTINCT CASE WHEN is_new = 1 THEN visitor_hash END) AS new_browsers
      FROM period_members WHERE period >= ? AND period <= ?`).bind('day:' + addDays(today, 1 - days), 'day:' + today));
  }
  const results = await db.batch(queries);
  return { schema: 3, timezone: 'Asia/Tokyo', generated_at: now.toISOString(), measurement_started_at: startedAt,
    population: 'JP browsers with cookies available; excludes opt-out, GPC, DNT and offline-only use',
    metric: 'browser_ids_not_people', periods: results[0].results,
    rolling: [7, 30].map((days, i) => {
      const row = results[i + 1].results[0];
      const start = addDays(today, 1 - days);
      return { days, start_day: start, end_day: today, ...row,
        opens: results[0].results.filter(x => x.period.startsWith('day:') && x.start_day >= start && x.end_day <= today)
          .reduce((sum, x) => sum + x.opens, 0) };
    }) };
}
function response(body, status = 200, origin = '') {
  return new Response(body === null ? null : JSON.stringify(body), { status, headers: {
    'Content-Type': 'application/json', 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
    'Vary': 'Origin', ...(origin ? { 'Access-Control-Allow-Origin': origin,
      'Access-Control-Allow-Methods': 'GET, POST, OPTIONS', 'Access-Control-Allow-Headers': 'Content-Type' } : {})
  } });
}
function enabled(env) {
  const start = Date.parse(env.MEASUREMENT_STARTED_AT);
  return env.COLLECTION_ENABLED === 'true' && env.HASH_SECRET?.length >= 32 &&
    Boolean(env.DB && env.RATE_LIMITER) &&
    Number.isFinite(start) && start <= Date.now();
}
function permitted(request) {
  return request.cf?.country === 'JP' && request.headers.get('Sec-GPC') !== '1' && request.headers.get('DNT') !== '1';
}
async function readSmallJson(request) {
  if (!request.body) throw new Error('invalid');
  const reader = request.body.getReader();
  let length = 0, text = '';
  const decoder = new TextDecoder();
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    length += value.byteLength;
    if (length > 256) { await reader.cancel(); throw new Error('invalid'); }
    text += decoder.decode(value, { stream: true });
  }
  return JSON.parse(text + decoder.decode());
}
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.search) return response({ error: 'query_not_allowed' }, 400);
    if (url.pathname === '/report' && request.method === 'GET') {
      // Report credentials are never present in the app or query strings.
      if (!(await authorizeReport(request))) return response({ error: 'unauthorized' }, 401);
      if (!enabled(env)) return response({ error: 'not_started' }, 503);
      try { return response(await report(env.DB, env.MEASUREMENT_STARTED_AT)); }
      catch (_) { return response({ error: 'unavailable' }, 503); }
    }
    const origin = request.headers.get('Origin');
    if (!env.ALLOWED_ORIGIN || origin !== env.ALLOWED_ORIGIN) return response({ error: 'forbidden' }, 403);
    if (!['/config', '/collect'].includes(url.pathname)) return response({ error: 'not_found' }, 404, origin);
    if (request.method === 'OPTIONS') return response(null, 204, origin);
    if (url.pathname === '/config' && request.method === 'GET') return response({ enabled: enabled(env) && permitted(request), pwa_enabled: false }, 200, origin);
    if (url.pathname !== '/collect' || request.method !== 'POST') return response({ error: 'method' }, 405, origin);
    if (!enabled(env) || !permitted(request)) return response(null, 204, origin);
    if (request.headers.get('Content-Type')?.split(';')[0] !== 'application/json') return response({ error: 'content_type' }, 415, origin);
    let data;
    try {
      data = await readSmallJson(request);
      if (!data || !['browser_id,event_id', 'browser_id,event_id,event_type'].includes(Object.keys(data).sort().join(',')) ||
          ('event_type' in data && !['open', 'install', 'standalone'].includes(data.event_type)) ||
          !UUID.test(data.browser_id) || !UUID.test(data.event_id)) throw new Error('invalid');
    } catch (_) { return response({ error: 'invalid' }, 400, origin); }
    // Discard in-flight notifications from cached v86 clients before any DB/rate-limit work.
    if (data.event_type === 'install' || data.event_type === 'standalone') return response(null, 204, origin);
    try {
      const key = await keyedHash(env.HASH_SECRET, 'limit:' + data.browser_id);
      if (!env.RATE_LIMITER || !(await env.RATE_LIMITER.limit({ key })).success) return response({ error: 'rate_limited' }, 429, origin);
      await collect(env.DB, env.HASH_SECRET, data.browser_id, data.event_id);
      return response(null, 204, origin);
    } catch (_) { return response({ error: 'unavailable' }, 503, origin); }
  },
  async scheduled(_controller, env) { await prune(env.DB); }
};
