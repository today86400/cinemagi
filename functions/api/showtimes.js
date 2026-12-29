/**
 * 무비막이 — 서울권 실시간 상영시간표 중계 함수 (Cloudflare Pages Functions)
 * 경로: /api/showtimes?date=YYYY-MM-DD
 *
 * 특징:
 * - Cloudflare Edge Cache 3분(180초) 캐싱으로 동시 접속 부하 및 차단 위험 최소화
 * - KOBIS 서울(wideareaCd=0105001) 극장 목록·상영시간표 실시간 중계
 * - Cloudflare 무료 플랜(서브요청 50회 제한)을 넘지 않도록 안전 배치 조회
 * - 선택 환경변수 SHOWTIMES_JSON_URL 지정 시 외부 정적 JSON 피드로도 즉시 전환 가능
 */

const CACHE_TTL_SECONDS = 180; // 3분 캐싱
const KOBIS_BASE = 'https://www.kobis.or.kr/kobis/business/mast/thea';
const SEOUL_WIDEAREA_CD = '0105001'; // KOBIS 서울특별시 코드
const MAX_THEATERS_PER_CALL = 35; // Cloudflare 무료 50 subrequest 안전선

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

function getKstTodayYmd() {
  const now = new Date(Date.now() + 9 * 3600000);
  return now.toISOString().slice(0, 10);
}

function detectFormatFromScreenName(screenName, theaterName) {
  const s = String(screenName || '').toUpperCase();
  const t = String(theaterName || '');
  if (s.includes('IMAX') || s.includes('아이맥스')) return { format: 'IMAX', isSpecial: true };
  if (s.includes('DOLBY CINEMA') || s.includes('돌비시네마') || s.includes('돌비 시네마')) return { format: '돌비 시네마', isSpecial: true };
  if (s.includes('ATMOS') || s.includes('애트모스') || s.includes('돌비')) return { format: '돌비 애트모스', isSpecial: true };
  if (s.includes('4DX') || s.includes('MX4D') || s.includes('SUPER 4D') || s.includes('수퍼4D')) return { format: '4DX·MX4D', isSpecial: true };
  if (s.includes('SCREENX') || s.includes('스크린X')) return { format: 'SCREENX', isSpecial: true };
  if (s.includes('SUPER PLEX') || s.includes('수퍼플렉스') || s.includes('SUPERPLEX')) return { format: '수퍼플렉스', isSpecial: true };
  if (s.includes('광음')) return { format: '광음시네마', isSpecial: true };
  if (s.includes('LED') || s.includes('오닉스')) return { format: 'LED', isSpecial: true };
  if (s.includes('샤롯데') || s.includes('부티크') || s.includes('씨네드쉐프') || s.includes('골드클래스') || s.includes('리저브') || s.includes('스위트') || s.includes('템퍼')) {
    return { format: '프리미엄관', isSpecial: true };
  }
  if (s.includes('아트하우스') || s.includes('아르떼') || s.includes('씨네필') || (!t.includes('CGV') && !t.includes('롯데') && !t.includes('메가박스') && !t.includes('씨네Q'))) {
    return { format: '아트하우스·독립영화관', isSpecial: true };
  }
  return { format: '2D', isSpecial: false };
}

function detectBrand(theaterName) {
  const n = String(theaterName || '');
  if (n.includes('CGV')) return 'CGV';
  if (n.includes('롯데')) return '롯데시네마';
  if (n.includes('메가박스')) return '메가박스';
  if (n.includes('씨네Q') || n.includes('씨네큐')) return '씨네Q';
  return '독립·기타';
}

function timeToMinutes(hhmm) {
  const [h, m] = String(hhmm || '00:00').split(':').map(Number);
  return (h || 0) * 60 + (m || 0);
}

async function fetchKobisSeoulTheaters() {
  const form = new URLSearchParams({
    sWideareaCd: SEOUL_WIDEAREA_CD,
    sBasareaCd: ''
  });
  const resp = await fetch(`${KOBIS_BASE}/findTheaterCodeList.do`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
      'User-Agent': 'Mozilla/5.0 (compatible; MovieMagi/1.0)',
      Referer: `${KOBIS_BASE}/findTheaterSchedule.do`
    },
    body: form.toString()
  });

  if (!resp.ok) {
    throw new Error(`KOBIS 극장 목록 조회 실패 (HTTP ${resp.status})`);
  }

  const text = await resp.text();
  try {
    const parsed = JSON.parse(text);
    const rows = Array.isArray(parsed) ? parsed : parsed.list || parsed.theaList || [];
    return rows
      .map((r) => ({
        theaCd: String(r.theaCd || r.cd || '').trim(),
        name: String(r.theaNm || r.cdNm || '').trim(),
        district: String(r.basareaNm || '').trim()
      }))
      .filter((r) => r.theaCd && r.name);
  } catch {
    throw new Error('KOBIS 극장 목록 응답 형식이 JSON이 아닙니다. (차단 또는 엔드포인트 변경 가능)');
  }
}

async function fetchKobisTheaterSchedule(thea, dateYmd) {
  const showDt = dateYmd.replace(/-/g, '');
  const form = new URLSearchParams({
    theaCd: thea.theaCd,
    showDt
  });

  const resp = await fetch(`${KOBIS_BASE}/findShowInfoList.do`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
      'User-Agent': 'Mozilla/5.0 (compatible; MovieMagi/1.0)',
      Referer: `${KOBIS_BASE}/findTheaterSchedule.do`
    },
    body: form.toString()
  });

  if (!resp.ok) return [];
  const text = await resp.text();

  try {
    const data = JSON.parse(text);
    const rows = Array.isArray(data) ? data : data.schedule || data.list || [];
    const results = [];

    rows.forEach((row, idx) => {
      const title = String(row.movieNm || row.mvNm || '').trim();
      const screenNm = String(row.scrnNm || row.hallNm || '일반관').trim();
      const rawTimes = String(row.showTm || row.showTime || row.times || '');
      const times = rawTimes.match(/\d{1,2}:\d{2}/g) || [];
      const { format, isSpecial } = detectFormatFromScreenName(screenNm, thea.name);

      times.forEach((tStr, tIdx) => {
        const [hh, mm] = tStr.split(':');
        const normTime = `${String(hh).padStart(2, '0')}:${mm}`;
        const mins = timeToMinutes(normTime);
        const isEarly = mins < 10 * 60 + 30;
        const isLate = mins >= 22 * 60;

        results.push({
          id: `${dateYmd}_${thea.theaCd}_${idx}_${tIdx}`,
          date: dateYmd,
          theaterId: `kobis_${thea.theaCd}`,
          theaterName: thea.name,
          movieId: `kobis_mv_${title}`,
          movieTitle: title,
          time: normTime,
          hall: screenNm,
          format,
          isSpecial,
          tags: isEarly ? ['조조'] : isLate ? ['심야'] : [],
          cheap: isEarly || isLate,
          seatsLeft: null,
          seatsTotal: null,
          checkedAt: null
        });
      });
    });

    return results;
  } catch {
    return [];
  }
}

export async function onRequestGet(context) {
  const { request, env } = context;
  const reqUrl = new URL(request.url);
  const dateParam = reqUrl.searchParams.get('date') || getKstTodayYmd();

  if (!/^20\d{2}-\d{2}-\d{2}$/.test(dateParam)) {
    return jsonResponse({ ok: false, error: '날짜 형식은 YYYY-MM-DD 이어야 합니다.' }, 400);
  }

  // 1) Cloudflare Edge Cache 확인 (3분 캐싱)
  const cache = caches.default;
  const cacheKey = new Request(reqUrl.toString(), { method: 'GET' });
  const cached = await cache.match(cacheKey);
  if (cached) {
    return cached;
  }

  // 2) 선택 환경변수 SHOWTIMES_JSON_URL이 설정된 경우 외부 JSON 피드 중계
  if (env.SHOWTIMES_JSON_URL && /^https:\/\//i.test(env.SHOWTIMES_JSON_URL)) {
    try {
      const feedResp = await fetch(env.SHOWTIMES_JSON_URL, { cache: 'no-cache' });
      if (feedResp.ok) {
        const feedData = await feedResp.json();
        const out = jsonResponse(feedData, 200, {
          'Cache-Control': `public, max-age=${CACHE_TTL_SECONDS}`
        });
        context.waitUntil(cache.put(cacheKey, out.clone()));
        return out;
      }
    } catch {
      // 외부 피드 실패 시 KOBIS 실시간 조회로 폴백
    }
  }

  // 3) KOBIS 서울 극장 실시간 조회 (무료 50 subrequest 한도 준수)
  const batch = Math.max(0, Number(reqUrl.searchParams.get('batch') || 0));
  const size = Math.min(MAX_THEATERS_PER_CALL, Math.max(1, Number(reqUrl.searchParams.get('size') || MAX_THEATERS_PER_CALL)));

  try {
    const allSeoulTheaters = await fetchKobisSeoulTheaters();
    const slice = allSeoulTheaters.slice(batch * size, (batch + 1) * size);

    const scheduleArrays = await Promise.all(
      slice.map((th) => fetchKobisTheaterSchedule(th, dateParam))
    );
    const showtimes = scheduleArrays.flat();

    const theaters = slice.map((th) => ({
      id: `kobis_${th.theaCd}`,
      name: th.name,
      brand: detectBrand(th.name),
      region: '서울',
      district: th.district || '서울',
      zone: '도심·용산권',
      address: `서울 ${th.district || ''}`.trim(),
      lat: 37.5665,
      lng: 126.978,
      specials: [],
      url: 'https://www.kobis.or.kr/kobis/business/mast/thea/findTheaterSchedule.do'
    }));

    const movieMap = new Map();
    showtimes.forEach((s) => {
      if (s.movieTitle && !movieMap.has(s.movieId)) {
        movieMap.set(s.movieId, {
          id: s.movieId,
          title: s.movieTitle,
          status: 'now',
          releaseDate: dateParam,
          genres: ['상영작'],
          director: 'KOBIS 실시간 연동',
          cast: '',
          runtime: 115,
          ageRating: '12세',
          bookingRate: 0,
          score: 0,
          formats: ['2D'],
          tagline: `${s.movieTitle} 서울 극장 실시간 상영작`
        });
      }
    });

    const payload = {
      ok: true,
      date: dateParam,
      generatedAt: new Date().toISOString(),
      source: 'KOBIS',
      batch,
      size,
      totalTheaters: allSeoulTheaters.length,
      hasMore: (batch + 1) * size < allSeoulTheaters.length,
      theaters,
      movies: Array.from(movieMap.values()),
      showtimes
    };

    const out = jsonResponse(payload, 200, {
      'Cache-Control': `public, max-age=${CACHE_TTL_SECONDS}`
    });
    context.waitUntil(cache.put(cacheKey, out.clone()));
    return out;
  } catch (err) {
    return jsonResponse(
      {
        ok: false,
        date: dateParam,
        source: 'KOBIS',
        error: String(err?.message || 'KOBIS 실시간 시간표 조회에 실패했습니다.'),
        hint: 'KOBIS 서버가 클라우드 IP를 차단하거나 엔드포인트가 변경된 경우, SHOWTIMES_JSON_URL 환경변수를 연결하거나 엔드포인트를 업데이트해 주세요.',
        showtimes: []
      },
      502
    );
  }
}