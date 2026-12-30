/**
 * 무비막이 — TMDB 실시간 중계 함수 (Cloudflare Pages Functions)
 * 경로: /api/tmdb?path=movie/now_playing&page=1
 * 보안 패치: 모임 입장 토큰(X-Club-Token) 인증 및 동일 출처(Same-Origin) CORS 제한
 */

const ALLOWED_PATH_RE = /^(movie\/(now_playing|upcoming|\d+)|search\/movie)$/;
const CACHE_TTL_SECONDS = 1800;
const DEFAULT_CLUB_TOKEN_HASH = '241b9d8896bd464447544b61c0794382bb2b21772e13e5dfd8bbe3932668fa2a';

function buildCorsHeaders(request) {
  const reqOrigin = request?.headers?.get('Origin') || '';
  const selfOrigin = request ? new URL(request.url).origin : '';
  const headers = { Vary: 'Origin, X-Club-Token' };
  if (reqOrigin && reqOrigin === selfOrigin) {
    headers['Access-Control-Allow-Origin'] = selfOrigin;
    headers['Access-Control-Allow-Methods'] = 'GET, OPTIONS';
    headers['Access-Control-Allow-Headers'] = 'Content-Type, X-Club-Token';
  }
  return headers;
}

function jsonResponse(body, status = 200, extraHeaders = {}, request = null) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      ...(request ? buildCorsHeaders(request) : {}),
      ...extraHeaders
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
  if (reqOrigin && reqOrigin !== selfOrigin) return false;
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

export async function onRequestGet(context) {
  const { request, env } = context;
  if (!(await verifyClubAccess(request, env))) {
    return jsonResponse({ ok: false, code: 'CLUB_AUTH_REQUIRED', error: '모임 입장 확인이 필요합니다.' }, 403, {}, request);
  }

  const apiKey = (env.TMDB_API_KEY || '').trim();

  if (!apiKey) {
    return jsonResponse(
      {
        ok: false,
        error: 'TMDB_API_KEY 환경변수가 설정되지 않았습니다.'
      },
      500,
      {},
      request
    );
  }

  const reqUrl = new URL(request.url);
  const path = (reqUrl.searchParams.get('path') || '').replace(/^\/+/, '');

  if (!ALLOWED_PATH_RE.test(path)) {
    return jsonResponse({ ok: false, error: '허용되지 않은 TMDB 요청 경로입니다.' }, 400, {}, request);
  }

  const cache = caches.default;
  const cacheKey = new Request(reqUrl.toString(), { method: 'GET' });
  const cached = await cache.match(cacheKey);
  if (cached) {
    return new Response(cached.body, {
      status: cached.status,
      headers: {
        'Content-Type': 'application/json; charset=utf-8',
        'Cache-Control': 'private, no-store, max-age=0',
        ...buildCorsHeaders(request)
      }
    });
  }

  const upstream = new URL(`https://api.themoviedb.org/3/${path}`);
  upstream.searchParams.set('api_key', apiKey);
  upstream.searchParams.set('language', 'ko-KR');

  if (path === 'movie/now_playing' || path === 'movie/upcoming') {
    upstream.searchParams.set('region', 'KR');
  }

  const page = reqUrl.searchParams.get('page');
  if (page && /^\d+$/.test(page)) {
    upstream.searchParams.set('page', page);
  }

  const query = reqUrl.searchParams.get('query');
  if (query && path === 'search/movie') {
    upstream.searchParams.set('query', query.slice(0, 100));
  }

  const append = reqUrl.searchParams.get('append_to_response');
  if (append === 'credits' && /^movie\/\d+$/.test(path)) {
    upstream.searchParams.set('append_to_response', 'credits');
  }

  try {
    const resp = await fetch(upstream.toString(), {
      headers: { Accept: 'application/json' }
    });

    if (!resp.ok) {
      return jsonResponse(
        { ok: false, error: `TMDB 응답 오류 (HTTP ${resp.status})` },
        resp.status,
        {},
        request
      );
    }

    const data = await resp.json();
    const edgeOut = jsonResponse(data, 200, {
      'Cache-Control': `public, max-age=${CACHE_TTL_SECONDS}`
    });
    context.waitUntil(cache.put(cacheKey, edgeOut));

    return jsonResponse(
      data,
      200,
      {
        'Cache-Control': 'private, no-store, max-age=0'
      },
      request
    );
  } catch (err) {
    return jsonResponse(
      { ok: false, error: 'TMDB 서버에 연결하지 못했습니다.', detail: String(err?.message || err) },
      502,
      {},
      request
    );
  }
}
