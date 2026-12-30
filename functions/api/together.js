/**
 * 무비막이 — 실시간 공용 영화 전용 '같이 볼래요' 익명 인원수 집계 API (Cloudflare Pages Functions + Workers KV)
 * 바인딩 변수명: SHARE_KV
 * 특징:
 *  - 영화(movie::*) 단위로만 참여 집계 (시간표 회차 단위 집계 비활성화)
 *  - 이름/닉네임 입력 없이 기기별 익명 시크릿의 단방향 해시(v_...)로 1인 1카운트 토글
 *  - 개별 투표 원자 키(tg_v2::<movieHash>::<voterTag>) 구조로 동시 클릭 시 덮어쓰기 경합 원천 제거
 *  - 기존 단일 문서(cinemagi_together_v1) 데이터 자동 무손실 마이그레이션 지원
 *  - 포스터 URL(TMDB) 화이트리스트 검증, 모임 입장 토큰(X-Club-Token) 인증 및 Same-Origin CORS 제한
 */

const KV_LEGACY_BOARD_KEY = 'cinemagi_together_v1';
const KV_VOTE_PREFIX = 'tg_v2::';
const MAX_BOARD_ITEMS = 200;
const MAX_USERS_PER_ITEM = 100;
const TOGETHER_EDGE_TTL_SECONDS = 15;
const TOGETHER_EDGE_CACHE_URL = 'https://cinemagi-edge.internal/kv-board/together-v2';

function storeTogetherBoardEdgeCache(context, items) {
  try {
    const cache = caches?.default;
    if (!cache || !context || typeof context.waitUntil !== 'function') return;
    const cacheKey = new Request(TOGETHER_EDGE_CACHE_URL, { method: 'GET' });
    const resp = new Response(JSON.stringify({ ok: true, items }), {
      status: 200,
      headers: {
        'Content-Type': 'application/json; charset=utf-8',
        'Cache-Control': `public, max-age=${TOGETHER_EDGE_TTL_SECONDS}`
      }
    });
    context.waitUntil(cache.put(cacheKey, resp));
  } catch {}
}
const DEFAULT_CLUB_TOKEN_HASH = '241b9d8896bd464447544b61c0794382bb2b21772e13e5dfd8bbe3932668fa2a';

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

async function makeMovieKeyHash(movieKey) {
  const hex = await sha256HexWeb('cinemagi_movie_key::' + movieKey);
  return hex.slice(0, 16);
}

function makeVoteKvKey(movieHash, voterTag) {
  return `${KV_VOTE_PREFIX}${movieHash}::${voterTag}`;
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

function cleanText(raw, maxLen = 120) {
  return String(raw || '')
    .replace(/[\r\n\t]/g, ' ')
    .trim()
    .slice(0, maxLen);
}

function sanitizePosterUrl(raw) {
  const s = cleanText(raw, 200);
  if (!s) return '';
  try {
    const u = new URL(s);
    if (u.protocol !== 'https:') return '';
    if (u.hostname.toLowerCase() !== 'image.tmdb.org') return '';
    return u.toString().slice(0, 200);
  } catch {
    return '';
  }
}

async function anonymizeVoterString(rawUser) {
  const s = String(rawUser || '').trim();
  if (!s) return '';
  if (/^v_[0-9a-f]{14,24}$/.test(s)) return s;
  const legacyHex = await sha256HexWeb('legacy_voter::' + s);
  return 'v_' + legacyHex.slice(0, 14);
}

async function migrateLegacyBoardIfPresent(kv) {
  try {
    const legacy = await kv.get(KV_LEGACY_BOARD_KEY, 'json');
    if (!legacy || !Array.isArray(legacy.items)) return [];
    const migratedRecords = [];
    for (const it of legacy.items) {
      if (!it || typeof it !== 'object' || it.type === 'show') continue;
      const key = cleanText(it.key, 140);
      if (!key.startsWith('movie::') || !Array.isArray(it.users) || it.users.length === 0) continue;
      const movieHash = await makeMovieKeyHash(key);
      const baseMeta = {
        key,
        movieId: cleanText(it.movieId, 48),
        movieTitle: cleanText(it.movieTitle, 80),
        posterUrl: sanitizePosterUrl(it.posterUrl),
        releaseDate: cleanText(it.releaseDate, 12),
        updatedAt: Number(it.updatedAt) || Date.now()
      };
      const seenVoters = new Set();
      for (const rawU of it.users) {
        const voterTag = await anonymizeVoterString(rawU);
        if (!voterTag || seenVoters.has(voterTag) || seenVoters.size >= MAX_USERS_PER_ITEM) continue;
        seenVoters.add(voterTag);
        const voteKvKey = makeVoteKvKey(movieHash, voterTag);
        const metadata = { ...baseMeta, voterTag };
        await kv.put(voteKvKey, '1', { metadata });
        migratedRecords.push({ name: voteKvKey, metadata });
      }
    }
    await kv.delete(KV_LEGACY_BOARD_KEY);
    return migratedRecords;
  } catch {
    return [];
  }
}

async function readAggregatedBoard(kv, immediateMutation = null) {
  const migrated = await migrateLegacyBoardIfPresent(kv);
  const keyMap = new Map();

  migrated.forEach((entry) => {
    if (entry && entry.name && entry.metadata) {
      keyMap.set(entry.name, entry.metadata);
    }
  });

  try {
    let cursor = undefined;
    let pages = 0;
    do {
      const listed = await kv.list({
        prefix: KV_VOTE_PREFIX,
        limit: 1000,
        ...(cursor ? { cursor } : {})
      });
      for (const k of listed?.keys || []) {
        if (k && k.name && k.metadata) {
          keyMap.set(k.name, k.metadata);
        }
      }
      cursor = listed && !listed.list_complete ? listed.cursor : undefined;
      pages++;
    } while (cursor && pages < 5);
  } catch {}

  // 방금 수행한 단일 투표 쓰기/삭제를 즉시 반영하여 KV 최종 일관성 지연을 원천 해소
  if (immediateMutation && immediateMutation.voteKvKey) {
    if (immediateMutation.action === 'del') {
      keyMap.delete(immediateMutation.voteKvKey);
    } else if (immediateMutation.action === 'add' && immediateMutation.metadata) {
      keyMap.set(immediateMutation.voteKvKey, immediateMutation.metadata);
    }
  }

  const byMovie = new Map();
  for (const [kvName, meta] of keyMap.entries()) {
    if (!meta || typeof meta !== 'object') continue;
    const key = cleanText(meta.key, 140);
    if (!key.startsWith('movie::')) continue;
    const parts = String(kvName).split('::');
    const voterTag = cleanText(meta.voterTag || parts[2] || '', 28);
    if (!/^v_[0-9a-f]{14,24}$/.test(voterTag)) continue;

    let group = byMovie.get(key);
    if (!group) {
      group = {
        key,
        type: 'movie',
        movieId: cleanText(meta.movieId, 48),
        movieTitle: cleanText(meta.movieTitle, 80),
        posterUrl: sanitizePosterUrl(meta.posterUrl),
        releaseDate: cleanText(meta.releaseDate, 12),
        usersSet: new Set(),
        updatedAt: Number(meta.updatedAt) || 0
      };
      byMovie.set(key, group);
    }
    if (group.usersSet.size < MAX_USERS_PER_ITEM) {
      group.usersSet.add(voterTag);
    }
    const ts = Number(meta.updatedAt) || 0;
    if (ts >= group.updatedAt) {
      group.updatedAt = ts;
      if (meta.movieId) group.movieId = cleanText(meta.movieId, 48);
      if (meta.movieTitle) group.movieTitle = cleanText(meta.movieTitle, 80);
      if (meta.releaseDate) group.releaseDate = cleanText(meta.releaseDate, 12);
    }
    const safePoster = sanitizePosterUrl(meta.posterUrl);
    if (!group.posterUrl && safePoster) {
      group.posterUrl = safePoster;
    }
  }

  const items = [];
  for (const g of byMovie.values()) {
    if (g.usersSet.size === 0) continue;
    const users = Array.from(g.usersSet);
    items.push({
      key: g.key,
      type: 'movie',
      movieId: g.movieId,
      movieTitle: g.movieTitle,
      posterUrl: g.posterUrl,
      releaseDate: g.releaseDate,
      users,
      count: users.length,
      updatedAt: g.updatedAt
    });
  }

  items.sort((a, b) => {
    if (b.users.length !== a.users.length) return b.users.length - a.users.length;
    return (b.updatedAt || 0) - (a.updatedAt || 0);
  });

  return items.slice(0, MAX_BOARD_ITEMS);
}

export async function onRequestGet(context) {
  const { request, env } = context;
  if (!(await verifyClubAccess(request, env))) {
    return jsonResponse(request, { ok: false, code: 'CLUB_AUTH_REQUIRED', error: '모임 입장 확인이 필요합니다.', items: [] }, 403);
  }
  if (!env.SHARE_KV) {
    return jsonResponse(request, { ok: false, code: 'KV_NOT_BOUND', items: [] });
  }
  try {
    const cache = caches?.default;
    if (cache) {
      const cached = await cache.match(new Request(TOGETHER_EDGE_CACHE_URL, { method: 'GET' }));
      if (cached) {
        const cachedData = await cached.json().catch(() => null);
        if (cachedData && Array.isArray(cachedData.items)) {
          return jsonResponse(request, { ok: true, items: cachedData.items });
        }
      }
    }
  } catch {}
  const items = await readAggregatedBoard(env.SHARE_KV);
  storeTogetherBoardEdgeCache(context, items);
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

  const rawItem = body?.item;
  const key = cleanText(rawItem?.key, 140);
  if (!key || !key.startsWith('movie::') || rawItem?.type === 'show') {
    return jsonResponse(request, { ok: false, error: '영화 항목만 참여할 수 있습니다.' }, 400);
  }

  await migrateLegacyBoardIfPresent(env.SHARE_KV);

  const movieHash = await makeMovieKeyHash(key);
  const voteKvKey = makeVoteKvKey(movieHash, voterTag);
  const existing = await env.SHARE_KV.get(voteKvKey);

  let joined = false;
  let mutation = null;

  if (existing !== null) {
    await env.SHARE_KV.delete(voteKvKey);
    joined = false;
    mutation = { action: 'del', voteKvKey };
  } else {
    const metadata = {
      key,
      movieId: cleanText(rawItem?.movieId, 48),
      movieTitle: cleanText(rawItem?.movieTitle, 80),
      posterUrl: sanitizePosterUrl(rawItem?.posterUrl),
      releaseDate: cleanText(rawItem?.releaseDate, 12),
      voterTag,
      updatedAt: Date.now()
    };
    await env.SHARE_KV.put(voteKvKey, '1', { metadata });
    joined = true;
    mutation = { action: 'add', voteKvKey, metadata };
  }

  const items = await readAggregatedBoard(env.SHARE_KV, mutation);
  storeTogetherBoardEdgeCache(context, items);
  return jsonResponse(request, { ok: true, joined, items });
}
