/**
 * 무비막이 — 실시간 공용 '같이 볼래요' 체크·집계 API (Cloudflare Pages Functions + Workers KV)
 * 바인딩 변수명: SHARE_KV
 * 보안 패치 적용:
 *  1) 예매 URL(공식 극장 도메인) 및 포스터 URL(TMDB) 화이트리스트 검증
 *  2) 모임 입장 토큰(X-Club-Token) 인증 및 동일 출처(Same-Origin) CORS 제한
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

function cleanNickname(raw) {
  return String(raw || '')
    .replace(/[\r\n\t<>'"`]/g, '')
    .trim()
    .slice(0, 16);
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

function pruneAndSortItems(rawItems) {
  const todayYmd = getKstTodayYmd();
  const valid = (Array.isArray(rawItems) ? rawItems : [])
    .filter((it) => {
      if (!it || typeof it !== 'object' || !it.key) return false;
      if (!Array.isArray(it.users) || it.users.length === 0) return false;
      if (it.type === 'show' && it.date && it.date < todayYmd) return false;
      return true;
    })
    .map((it) => {
      const copy = { ...it };
      if ('url' in copy) copy.url = sanitizeBookingUrl(copy.url);
      if ('posterUrl' in copy) copy.posterUrl = sanitizePosterUrl(copy.posterUrl);
      return copy;
    });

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
      return pruneAndSortItems(data.items);
    }
  } catch {}
  return [];
}

async function writeBoard(kv, items) {
  const cleaned = pruneAndSortItems(items);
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

  const action = body?.action || 'toggle';
  const items = await readBoard(env.SHARE_KV);

  if (action === 'rename') {
    const oldNick = cleanNickname(body?.oldNickname);
    const newNick = cleanNickname(body?.newNickname);
    if (!oldNick || !newNick || oldNick === newNick) {
      return jsonResponse(request, { ok: true, items });
    }
    items.forEach((it) => {
      if (!Array.isArray(it.users)) return;
      if (it.users.includes(oldNick)) {
        it.users = Array.from(new Set(it.users.map((u) => (u === oldNick ? newNick : u))));
      }
    });
    const saved = await writeBoard(env.SHARE_KV, items);
    return jsonResponse(request, { ok: true, items: saved });
  }

  const nickname = cleanNickname(body?.nickname);
  if (!nickname) {
    return jsonResponse(request, { ok: false, error: '닉네임을 입력해 주세요.' }, 400);
  }

  const rawItem = body?.item;
  const key = cleanText(rawItem?.key, 180);
  const type = rawItem?.type === 'show' ? 'show' : 'movie';
  if (!key || (!key.startsWith('movie::') && !key.startsWith('show::'))) {
    return jsonResponse(request, { ok: false, error: '유효하지 않은 항목입니다.' }, 400);
  }

  let target = items.find((x) => x.key === key);
  let joined = false;

  if (target) {
    const idx = target.users.indexOf(nickname);
    if (idx >= 0) {
      target.users.splice(idx, 1);
      joined = false;
    } else {
      if (target.users.length < MAX_USERS_PER_ITEM) {
        target.users.push(nickname);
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
            users: [nickname],
            updatedAt: Date.now()
          }
        : {
            key,
            type: 'movie',
            movieId: cleanText(rawItem?.movieId, 60),
            movieTitle: cleanText(rawItem?.movieTitle, 100),
            posterUrl: sanitizePosterUrl(rawItem?.posterUrl),
            releaseDate: cleanText(rawItem?.releaseDate, 12),
            users: [nickname],
            updatedAt: Date.now()
          };
    items.push(target);
  }

  const saved = await writeBoard(env.SHARE_KV, items);
  return jsonResponse(request, { ok: true, joined, items: saved });
}
