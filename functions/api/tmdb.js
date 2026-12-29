/**
 * 무비막이 — TMDB 실시간 중계 함수 (Cloudflare Pages Functions)
 * 경로: /api/tmdb?path=movie/now_playing&page=1
 *
 * Cloudflare Pages 설정 > Environment variables 에
 * TMDB_API_KEY 값을 등록하면 API 키 노출 없이 포스터·줄거리·감독·출연진을 불러옵니다.
 */

const ALLOWED_PATH_RE = /^(movie\/(now_playing|upcoming|\d+)|search\/movie)$/;
const CACHE_TTL_SECONDS = 1800; // 30분 캐싱

function jsonResponse(body, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Access-Control-Allow-Origin': '*',
      ...extraHeaders
    }
  });
}

export async function onRequestGet(context) {
  const { request, env } = context;
  const apiKey = (env.TMDB_API_KEY || '').trim();

  if (!apiKey) {
    return jsonResponse(
      {
        ok: false,
        error: 'TMDB_API_KEY 환경변수가 설정되지 않았습니다.',
        hint: 'Cloudflare Pages > Settings > Environment variables에 TMDB_API_KEY를 추가한 뒤 재배포해 주세요.'
      },
      500
    );
  }

  const reqUrl = new URL(request.url);
  const path = (reqUrl.searchParams.get('path') || '').replace(/^\/+/, '');

  if (!ALLOWED_PATH_RE.test(path)) {
    return jsonResponse({ ok: false, error: '허용되지 않은 TMDB 요청 경로입니다.' }, 400);
  }

  // Cloudflare Edge Cache 확인
  const cache = caches.default;
  const cacheKey = new Request(reqUrl.toString(), { method: 'GET' });
  const cached = await cache.match(cacheKey);
  if (cached) {
    return cached;
  }

  // TMDB 공식 API URL 조립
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
        resp.status
      );
    }

    const data = await resp.json();
    const out = jsonResponse(data, 200, {
      'Cache-Control': `public, max-age=${CACHE_TTL_SECONDS}`
    });

    context.waitUntil(cache.put(cacheKey, out.clone()));
    return out;
  } catch (err) {
    return jsonResponse(
      { ok: false, error: 'TMDB 서버에 연결하지 못했습니다.', detail: String(err?.message || err) },
      502
    );
  }
}