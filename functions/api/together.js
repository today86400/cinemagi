/**
 * 무비막이 — 실시간 공용 '같이 볼래요' 체크·집계 API (Cloudflare Pages Functions + Workers KV)
 * 바인딩 변수명: SHARE_KV
 * 경로:
 *  - GET  /api/together
 *  - POST /api/together  ({ action: 'toggle', nickname, item } | { action: 'rename', oldNickname, newNickname })
 */

const KV_BOARD_KEY = 'cinemagi_together_v1';
const MAX_BOARD_ITEMS = 200;
const MAX_USERS_PER_ITEM = 100;

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'no-store, no-cache, must-revalidate',
      'Access-Control-Allow-Origin': '*'
    }
  });
}

function getKstTodayYmd() {
  return new Date(Date.now() + 9 * 3600000).toISOString().slice(0, 10);
}

function cleanNickname(raw) {
  return String(raw || '')
    .replace(/[\r\n\t<>]/g, '')
    .trim()
    .slice(0, 16);
}

function cleanText(raw, maxLen = 120) {
  return String(raw || '')
    .replace(/[\r\n\t]/g, ' ')
    .trim()
    .slice(0, maxLen);
}

function pruneAndSortItems(rawItems) {
  const todayYmd = getKstTodayYmd();
  const valid = (Array.isArray(rawItems) ? rawItems : []).filter((it) => {
    if (!it || typeof it !== 'object' || !it.key) return false;
    if (!Array.isArray(it.users) || it.users.length === 0) return false;
    if (it.type === 'show' && it.date && it.date < todayYmd) return false;
    return true;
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
  const { env } = context;
  if (!env.SHARE_KV) {
    return jsonResponse({ ok: false, code: 'KV_NOT_BOUND', items: [] });
  }
  const items = await readBoard(env.SHARE_KV);
  return jsonResponse({ ok: true, items });
}

export async function onRequestPost(context) {
  const { request, env } = context;
  if (!env.SHARE_KV) {
    return jsonResponse({ ok: false, code: 'KV_NOT_BOUND', error: 'SHARE_KV 바인딩이 필요합니다.', items: [] });
  }

  let body = null;
  try {
    body = await request.json();
  } catch {
    return jsonResponse({ ok: false, error: '잘못된 요청 형식입니다.' }, 400);
  }

  const action = body?.action || 'toggle';
  const items = await readBoard(env.SHARE_KV);

  if (action === 'rename') {
    const oldNick = cleanNickname(body?.oldNickname);
    const newNick = cleanNickname(body?.newNickname);
    if (!oldNick || !newNick || oldNick === newNick) {
      return jsonResponse({ ok: true, items });
    }
    items.forEach((it) => {
      if (!Array.isArray(it.users)) return;
      if (it.users.includes(oldNick)) {
        it.users = Array.from(new Set(it.users.map((u) => (u === oldNick ? newNick : u))));
      }
    });
    const saved = await writeBoard(env.SHARE_KV, items);
    return jsonResponse({ ok: true, items: saved });
  }

  const nickname = cleanNickname(body?.nickname);
  if (!nickname) {
    return jsonResponse({ ok: false, error: '닉네임을 입력해 주세요.' }, 400);
  }

  const rawItem = body?.item;
  const key = cleanText(rawItem?.key, 180);
  const type = rawItem?.type === 'show' ? 'show' : 'movie';
  if (!key || (!key.startsWith('movie::') && !key.startsWith('show::'))) {
    return jsonResponse({ ok: false, error: '유효하지 않은 항목입니다.' }, 400);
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
    if (!target.posterUrl && rawItem?.posterUrl) {
      target.posterUrl = cleanText(rawItem.posterUrl, 240);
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
            url: cleanText(rawItem?.url, 240),
            movieId: cleanText(rawItem?.movieId, 60),
            movieTitle: cleanText(rawItem?.movieTitle, 100),
            posterUrl: cleanText(rawItem?.posterUrl, 240),
            users: [nickname],
            updatedAt: Date.now()
          }
        : {
            key,
            type: 'movie',
            movieId: cleanText(rawItem?.movieId, 60),
            movieTitle: cleanText(rawItem?.movieTitle, 100),
            posterUrl: cleanText(rawItem?.posterUrl, 240),
            releaseDate: cleanText(rawItem?.releaseDate, 12),
            users: [nickname],
            updatedAt: Date.now()
          };
    items.push(target);
  }

  const saved = await writeBoard(env.SHARE_KV, items);
  return jsonResponse({ ok: true, joined, items: saved });
}
