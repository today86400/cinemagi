/**
 * 무비막이 — 실시간 공용 '같이 볼래요' 익명 인원수 집계 API (Cloudflare Pages Functions + Workers KV)
 * 바인딩 변수명: SHARE_KV
 * 특징:
 *  - 이름/닉네임 입력 없이 기기별 익명 시크릿의 단방향 해시(v_...)로 1인 1카운트 토글
 *  - 예매 URL(공식 극장 도메인) 및 포스터 URL(TMDB) 화이트리스트 검증
 *  - 모임 입장 토큰(X-Club-Token) 인증 및 동일 출처(Same-Origin) CORS 제한
 */

const KV_BOARD_KEY = 'cinemagi_together_v1';
const MAX_BOARD_ITEMS = 200;
const MAX_USERS_PER_ITEM = 100;
const DEFAULT_CLUB_TOKEN_HASH = '241b9d8896bd464447544b61c0794382bb2b21772e13e5dfd8bbe3932668fa2a';

const ALLOWED_BOOKING_DOMAINS = [
  'cgv.co.kr',
  'lottecinema.co.kr',
  'megabox.co.kr',
  'cineq.co.kr',
  'dtryx.com',
  'icinecube.com',
  'cinematheque.seoul.kr',
  'kobis.or.kr',
  'koreafilm.or.kr',
  'arirang.go.kr',
  'indiespace.kr',
  'kucinema.net',
  'laikacinema.com',
  'forest6.co.kr',
  'monoplex.com',
  'ohzemidong.co.kr',
  'jamsilmovie.com',
  'instagram.com'
];

function buildCorsHeaders(request) {
  const reqOrigin = request.headers.get('Origin') || '';
  const selfOrigin = new URL(request.url).origin;
  const headers = { Vary: 'Origin' };
  if (reqOrigin && reqOrigin === selfOrigin) {
    headers['Access-Control-Allow-Origin'] = selfOrigin;
    headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS';
    headers['Access-Control-Allow-Headers'] = 'Content-Type, X-Club-Token';
  }
  return headers;
}

function jsonResponse(request, body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'no-store, no-cache, must-revalidate',
      ...buildCorsHeaders(request)
    }
  });
}

async function sha256HexWeb(str) {
  const bytes = new TextEncoder().encode(String(str || '').trim().normalize('NFC'));
  const buf = await crypto.subtle.digest('SHA-256', bytes);
  return Array.from(new Uint8Array(buf))
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('');
}

async function makeVoterTag(secret) {
  const hex = await sha256HexWeb('cinemagi_voter::' + secret);
  return 'v_' + hex.slice(0, 14);
}

async function verifyClubAccess(request, env) {
  const reqOrigin = request.headers.get('Origin') || '';
  const selfOrigin = new URL(request.url).origin;
  if (reqOrigin && reqOrigin !== selfOrigin) {
    return false;
  }
  const provided = (request.headers.get('X-Club-Token') || '').trim().toLowerCase();
  if (!provided) return false;
  let expected = DEFAULT_CLUB_TOKEN_HASH;
  if (env && env.CLUB_ANSWER && String(env.CLUB_ANSWER).trim()) {
    expected = await sha256HexWeb(env.CLUB_ANSWER);
  }
  return provided === expected;
}

export async function onRequestOptions(context) {
  const { request } = context;
  const reqOrigin = request.headers.get('Origin') || '';
  const selfOrigin = new URL(request.url).origin;
  if (reqOrigin && reqOrigin !== selfOrigin) {
    return new Response(null, { status: 403 });
  }
  return new Response(null, { status: 204, headers: buildCorsHeaders(request) });
}

function getKstTodayYmd() {
  return new Date(Date.now() + 9 * 3600000).toISOString().slice(0, 10);
}

function cleanText(raw, maxLen = 120) {
  return String(raw || '')
    .replace(/[\r\n\t]/g, ' ')
    .trim()
    .slice(0, maxLen);
}

function isAllowedBookingHost(hostname) {
  const host = String(hostname || '').toLowerCase();
  return ALLOWED_BOOKING_DOMAINS.some((d) => host === d || host.endsWith('.' + d));
}

function sanitizeBookingUrl(raw) {
  const s = cleanText(raw, 240);
  if (!s) return '';
  try {
    const u = new URL(s);
    const host = u.hostname.toLowerCase();
    const isHttpJamsil = u.protocol === 'http:' && (host === 'jamsilmovie.com' || host === 'www.jamsilmovie.com');
    if (u.protocol !== 'https:' && !isHttpJamsil) return '';
    if (!isAllowedBookingHost(host)) return '';
    return u.toString().slice(0, 240);
  } catch {
    return '';
  }
}

function sanitizePosterUrl(raw) {
  const s = cleanText(raw, 240);
  if (!s) return '';
  try {
    const u = new URL(s);
    if (u.protocol !== 'https:') return '';
    if (u.hostname.toLowerCase() !== 'image.tmdb.org') return '';
    return u.toString().slice(0, 240);
  } catch {
    return '';
  }
}

async function anonymizeUsersList(users) {
  if (!Array.isArray(users)) return [];
  const out = [];
  for (const u of users) {
    const s = String(u || '').trim();
    if (!s) continue;
    if (/^v_[0-9a-f]{14,24}$/.test(s)) {
      out.push(s);
    } else {
      const legacyHex = await sha256HexWeb('legacy_voter::' + s);
      out.push('v_' + legacyHex.slice(0, 14));
    }
  }
  return Array.from(new Set(out));
}

async function pruneAndSortItems(rawItems) {
  const todayYmd = getKstTodayYmd();
  const filtered = (Array.isArray(rawItems) ? rawItems : []).filter((it) => {
    if (!it || typeof it !== 'object' || !it.key) return false;
    if (!Array.isArray(it.users) || it.users.length === 0) return false;
    if (it.type === 'show' && it.date && it.date < todayYmd) return false;
    return true;
  });

  const valid = [];
  for (const it of filtered) {
    const anonUsers = await anonymizeUsersList(it.users);
    if (anonUsers.length === 0) continue;
    const copy = { ...it, users: anonUsers, count: anonUsers.length };
    if ('url' in copy) copy.url = sanitizeBookingUrl(copy.url);
    if ('posterUrl' in copy) copy.posterUrl = sanitizePosterUrl(copy.posterUrl);
    valid.push(copy);
  }

  valid.sort((a, b) => {
    if (b.users.length !== a.users.length) return b.users.length - a.users.length;
    if (a.type === 'show' && b.type === 'show') {
      const da = `${a.date || ''} ${a.time || ''}`;
      const db = `${b.date || ''} ${b.time || ''}`;
      if (da !== db) return da.localeCompare(db);
    }
    return (b.updatedAt || 0) - (a.updatedAt || 0);
  });

  return valid.slice(0, MAX_BOARD_ITEMS);
}

async function readBoard(kv) {
  try {
    const data = await kv.get(KV_BOARD_KEY, 'json');
    if (data && Array.isArray(data.items)) {
      return await pruneAndSortItems(data.items);
    }
  } catch {}
  return [];
}

async function writeBoard(kv, items) {
  const cleaned = await pruneAndSortItems(items);
  await kv.put(
    KV_BOARD_KEY,
    JSON.stringify({
      updatedAt: new Date().toISOString(),
      items: cleaned
    })
  );
  return cleaned;
}

export async function onRequestGet(context) {
  const { request, env } = context;
  if (!(await verifyClubAccess(request, env))) {
    return jsonResponse(request, { ok: false, code: 'CLUB_AUTH_REQUIRED', error: '모임 입장 확인이 필요합니다.', items: [] }, 403);
  }
  if (!env.SHARE_KV) {
    return jsonResponse(request, { ok: false, code: 'KV_NOT_BOUND', items: [] });
  }
  const items = await readBoard(env.SHARE_KV);
  return jsonResponse(request, { ok: true, items });
}

export async function onRequestPost(context) {
  const { request, env } = context;
  if (!(await verifyClubAccess(request, env))) {
    return jsonResponse(request, { ok: false, code: 'CLUB_AUTH_REQUIRED', error: '모임 입장 확인이 필요합니다.', items: [] }, 403);
  }
  if (!env.SHARE_KV) {
    return jsonResponse(request, { ok: false, code: 'KV_NOT_BOUND', error: 'SHARE_KV 바인딩이 필요합니다.', items: [] });
  }

  let body = null;
  try {
    body = await request.json();
  } catch {
    return jsonResponse(request, { ok: false, error: '잘못된 요청 형식입니다.' }, 400);
  }

  const rawSecret = String(body?.voterSecret || '').trim();
  if (!/^[a-zA-Z0-9_-]{12,80}$/.test(rawSecret)) {
    return jsonResponse(request, { ok: false, error: '유효하지 않은 참여 식별값입니다.' }, 400);
  }
  const voterTag = await makeVoterTag(rawSecret);

  const items = await readBoard(env.SHARE_KV);
  const rawItem = body?.item;
  const key = cleanText(rawItem?.key, 180);
  const type = rawItem?.type === 'show' ? 'show' : 'movie';
  if (!key || (!key.startsWith('movie::') && !key.startsWith('show::'))) {
    return jsonResponse(request, { ok: false, error: '유효하지 않은 항목입니다.' }, 400);
  }

  let target = items.find((x) => x.key === key);
  let joined = false;

  if (target) {
    const idx = target.users.indexOf(voterTag);
    if (idx >= 0) {
      target.users.splice(idx, 1);
      joined = false;
    } else {
      if (target.users.length < MAX_USERS_PER_ITEM) {
        target.users.push(voterTag);
      }
      joined = true;
    }
    target.updatedAt = Date.now();
    const safePoster = sanitizePosterUrl(rawItem?.posterUrl);
    if (!target.posterUrl && safePoster) {
      target.posterUrl = safePoster;
    }
  } else {
    joined = true;
    target =
      type === 'show'
        ? {
            key,
            type: 'show',
            showId: cleanText(rawItem?.showId, 140),
            date: cleanText(rawItem?.date, 12),
            time: cleanText(rawItem?.time, 8),
            endTime: cleanText(rawItem?.endTime, 8),
            theaterId: cleanText(rawItem?.theaterId, 24),
            theaterName: cleanText(rawItem?.theaterName, 60),
            brand: cleanText(rawItem?.brand, 24),
            district: cleanText(rawItem?.district, 24),
            hall: cleanText(rawItem?.hall, 50),
            format: cleanText(rawItem?.format, 30),
            url: sanitizeBookingUrl(rawItem?.url),
            movieId: cleanText(rawItem?.movieId, 60),
            movieTitle: cleanText(rawItem?.movieTitle, 100),
            posterUrl: sanitizePosterUrl(rawItem?.posterUrl),
            users: [voterTag],
            updatedAt: Date.now()
          }
        : {
            key,
            type: 'movie',
            movieId: cleanText(rawItem?.movieId, 60),
            movieTitle: cleanText(rawItem?.movieTitle, 100),
            posterUrl: sanitizePosterUrl(rawItem?.posterUrl),
            releaseDate: cleanText(rawItem?.releaseDate, 12),
            users: [voterTag],
            updatedAt: Date.now()
          };
    items.push(target);
  }

  const saved = await writeBoard(env.SHARE_KV, items);
  return jsonResponse(request, { ok: true, joined, items: saved });
}
