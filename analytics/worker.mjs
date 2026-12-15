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
export async function collect(db, secret, browserId, eventId, now = new Date(), kind = 'open') {
  if (!['open', 'install', 'standalone'].includes(kind)) throw new Error('invalid event type');
  // Separate metric namespaces reuse the existing atomic counters and retention.
  // Installation/standalone events must not affect opens or first-visit dates.
  const prefix = kind === 'open' ? '' : 'pwa_' + kind + ':';
  const visitor = await keyedHash(secret, prefix + 'browser:' + browserId);
  const event = await keyedHash(secret, prefix + 'event:' + browserId + ':' + eventId);
  const stamp = now.toISOString(), day = jstDay(now);
  const q = (sql, ...args) => db.prepare(sql).bind(...args);
  // A transactional batch prevents concurrent/retried requests from double-counting.
  const batch = [
    q('INSERT OR IGNORE INTO events(event_hash, received_at) VALUES (?, ?)', event, stamp),
    q(`INSERT INTO visitors(visitor_hash, first_day, last_seen)
       SELECT ?, ?, ? FROM events WHERE event_hash = ? AND processed = 0
       ON CONFLICT(visitor_hash) DO UPDATE SET last_seen = MAX(last_seen, excluded.last_seen)`, visitor, day, stamp, event)
  ];
  for (const [name, start, end] of periods(now)) {
    const period = prefix + name;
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
export async function report(db, startedAt, now = new Date(), pwaStartedAt = null) {
  const today = jstDay(now);
  const queries = [db.prepare('SELECT * FROM period_totals ORDER BY period')];
  for (const days of [7, 30]) {
    queries.push(db.prepare(`SELECT COUNT(DISTINCT visitor_hash) AS browsers,
      COUNT(DISTINCT CASE WHEN is_new = 1 THEN visitor_hash END) AS new_browsers
      FROM period_members WHERE period >= ? AND period <= ?`).bind('day:' + addDays(today, 1 - days), 'day:' + today));
  }
  for (const days of [7, 30]) {
    queries.push(db.prepare(`SELECT COUNT(DISTINCT visitor_hash) AS standalone_browsers
      FROM period_members WHERE period >= ? AND period <= ?`).bind(
      'pwa_standalone:day:' + addDays(today, 1 - days), 'pwa_standalone:day:' + today));
  }
  const results = await db.batch(queries);
  const totals = new Map(results[0].results.map(row => [row.period, row]));
  const names = [...new Set(results[0].results.map(row => row.period.replace(/^pwa_(install|standalone):/, '')))];
  const measured = end => Boolean(pwaStartedAt && end >= jstDay(new Date(pwaStartedAt)));
  const rows = names.sort().map(period => {
    const base = totals.get(period), install = totals.get('pwa_install:' + period), standalone = totals.get('pwa_standalone:' + period);
    const source = base || install || standalone;
    return { ...(base || { period, start_day: source.start_day, end_day: source.end_day,
      opens: 0, browsers: 0, new_browsers: 0, returning_browsers: 0, last_event_at: source.last_event_at }),
      installs: measured(source.end_day) ? (install?.opens || 0) : null,
      standalone_browsers: measured(source.end_day) ? (standalone?.browsers || 0) : null };
  });
  return { schema: 2, timezone: 'Asia/Tokyo', generated_at: now.toISOString(), measurement_started_at: startedAt,
    pwa_measurement_started_at: pwaStartedAt,
    population: 'JP browsers with cookies available; excludes opt-out, GPC, DNT and offline-only use',
    metric: 'browser_ids_not_people', periods: rows,
    rolling: [7, 30].map((days, i) => {
      const row = results[i + 1].results[0];
      const start = addDays(today, 1 - days);
      return { days, start_day: start, end_day: today, ...row,
        returning_browsers: row.browsers - row.new_browsers,
        opens: rows.filter(x => x.period.startsWith('day:') && x.start_day >= start && x.end_day <= today)
          .reduce((sum, x) => sum + x.opens, 0),
        installs: measured(today) ? rows.filter(x => x.period.startsWith('day:') && x.start_day >= start && x.end_day <= today)
          .reduce((sum, x) => sum + (x.installs || 0), 0) : null,
        standalone_browsers: measured(today) ? results[i + 3].results[0].standalone_browsers : null };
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
function pwaStart(env) {
  const start = Date.parse(env.PWA_MEASUREMENT_STARTED_AT);
  return Number.isFinite(start) && start >= Date.parse(env.MEASUREMENT_STARTED_AT) && start <= Date.now()
    ? new Date(start).toISOString() : null;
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
      try { return response(await report(env.DB, env.MEASUREMENT_STARTED_AT, new Date(), pwaStart(env))); }
      catch (_) { return response({ error: 'unavailable' }, 503); }
    }
    const origin = request.headers.get('Origin');
    if (!env.ALLOWED_ORIGIN || origin !== env.ALLOWED_ORIGIN) return response({ error: 'forbidden' }, 403);
    if (!['/config', '/collect'].includes(url.pathname)) return response({ error: 'not_found' }, 404, origin);
    if (request.method === 'OPTIONS') return response(null, 204, origin);
    if (url.pathname === '/config' && request.method === 'GET') return response({
      enabled: enabled(env) && permitted(request),
      pwa_enabled: enabled(env) && permitted(request) && Boolean(pwaStart(env)),
      pwa_measurement_started_at: pwaStart(env)
    }, 200, origin);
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
    try {
      if (data.event_type && data.event_type !== 'open' && !pwaStart(env)) return response({ error: 'pwa_not_started' }, 503, origin);
      const key = await keyedHash(env.HASH_SECRET, 'limit:' + data.browser_id);
      if (!env.RATE_LIMITER || !(await env.RATE_LIMITER.limit({ key })).success) return response({ error: 'rate_limited' }, 429, origin);
      await collect(env.DB, env.HASH_SECRET, data.browser_id, data.event_id, new Date(), data.event_type || 'open');
      return response(null, 204, origin);
    } catch (_) { return response({ error: 'unavailable' }, 503, origin); }
  },
  async scheduled(_controller, env) { await prune(env.DB); }
};
