/**
 * 무비막이 — 서울권 실시간 상영시간표·롯데시네마 잔여 좌석 중계 함수 (Cloudflare Pages Functions)
 * 경로: /api/showtimes?date=YYYY-MM-DD
 */

const CACHE_TTL_SECONDS = 180;
const BROWSER_UA =
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';

const LOTTE_API_URL = 'https://www.lottecinema.co.kr/LCWS/Ticketing/TicketingData.aspx';
const MEGABOX_API_URL = 'https://www.megabox.co.kr/on/oh/ohc/Brch/schedulePage.do';

// 서울 롯데시네마 22개 전 지점 매핑 (도곡 1023, 신대방 1024, 중랑 9083 포함)
const LOTTE_CINEMA_MAP = {
  '1001': { id: 's08', name: '롯데시네마 에비뉴엘(명동)', district: '중구', zone: '도심·용산권' },
  '1014': { id: 's13', name: '롯데시네마 용산', district: '용산구', zone: '도심·용산권' },
  '1023': { id: 's18', name: '롯데시네마 도곡', district: '강남구', zone: '강남·동남권' },
  '1016': { id: 's22', name: '롯데시네마 월드타워', district: '송파구', zone: '강남·동남권' },
  '9010': { id: 's26', name: '롯데시네마 강동', district: '강동구', zone: '강남·동남권' },
  '1005': { id: 's30', name: '롯데시네마 홍대입구', district: '마포구', zone: '홍대·서북권' },
  '1021': { id: 's41', name: '롯데시네마 은평(롯데몰)', district: '은평구', zone: '홍대·서북권' },
  '1002': { id: 's44', name: '롯데시네마 영등포', district: '영등포구', zone: '영등포·서남권' },
  '1015': { id: 's47', name: '롯데시네마 신도림', district: '구로구', zone: '영등포·서남권' },
  '1013': { id: 's49', name: '롯데시네마 가산디지털', district: '금천구', zone: '영등포·서남권' },
  '1017': { id: 's50', name: '롯데시네마 독산', district: '금천구', zone: '영등포·서남권' },
  '1009': { id: 's51', name: '롯데시네마 김포공항', district: '강서구', zone: '영등포·서남권' },
  '1018': { id: 's52', name: '롯데시네마 가양', district: '강서구', zone: '영등포·서남권' },
  '1024': { id: 's60', name: '롯데시네마 신대방(구로디지털역)', district: '동작구', zone: '영등포·서남권' },
  '1012': { id: 's61', name: '롯데시네마 서울대입구', district: '관악구', zone: '영등포·서남권' },
  '1007': { id: 's62', name: '롯데시네마 신림', district: '관악구', zone: '영등포·서남권' },
  '1004': { id: 's66', name: '롯데시네마 건대입구', district: '광진구', zone: '왕십리·동북권' },
  '1008': { id: 's70', name: '롯데시네마 청량리', district: '동대문구', zone: '왕십리·동북권' },
  '9083': { id: 's72', name: '롯데시네마 중랑', district: '중랑구', zone: '왕십리·동북권' },
  '1022': { id: 's78', name: '롯데시네마 수유', district: '강북구', zone: '왕십리·동북권' },
  '1003': { id: 's81', name: '롯데시네마 노원', district: '노원구', zone: '왕십리·동북권' },
  '1019': { id: 's82', name: '롯데시네마 수락산', district: '노원구', zone: '왕십리·동북권' }
};

function normBranchKey(raw) {
  return String(raw || '')
    .replace(/^(롯데시네마|메가박스|CGV)\s*/i, '')
    .replace(/\([^)]*\)/g, '')
    .replace(/\s+/g, '')
    .trim();
}

const LOTTE_NAME_FALLBACK = Object.values(LOTTE_CINEMA_MAP).reduce((acc, item) => {
  acc[normBranchKey(item.name)] = item;
  return acc;
}, {});

// 서울 메가박스 지점 목록 (구의이스트폴 0090 포함 + 동적 지점 탐색 연동)
const MEGABOX_SEOUL_BRANCHES = [
  { brchNo: '1351', id: 's17', name: '메가박스 코엑스', district: '강남구', zone: '강남·동남권' },
  { brchNo: '1372', id: 's20', name: '메가박스 강남', district: '서초구', zone: '강남·동남권' },
  { brchNo: '1371', id: 's21', name: '메가박스 센트럴', district: '서초구', zone: '강남·동남권' },
  { brchNo: '1381', id: 's23', name: '메가박스 송파파크하비오', district: '송파구', zone: '강남·동남권' },
  { brchNo: '1341', id: 's27', name: '메가박스 강동', district: '강동구', zone: '강남·동남권' },
  { brchNo: '1003', id: 's09', name: '메가박스 동대문', district: '중구', zone: '도심·용산권' },
  { brchNo: '1212', id: 's31', name: '메가박스 홍대', district: '마포구', zone: '홍대·서북권' },
  { brchNo: '1211', id: 's32', name: '메가박스 상암월드컵경기장', district: '마포구', zone: '홍대·서북권' },
  { brchNo: '1202', id: 's36', name: '메가박스 신촌', district: '서대문구', zone: '홍대·서북권' },
  { brchNo: '1572', id: 's54', name: '메가박스 마곡', district: '강서구', zone: '영등포·서남권' },
  { brchNo: '1571', id: 's55', name: '메가박스 화곡', district: '강서구', zone: '영등포·서남권' },
  { brchNo: '1581', id: 's56', name: '메가박스 목동', district: '양천구', zone: '영등포·서남권' },
  { brchNo: '1561', id: 's58', name: '메가박스 이수', district: '동작구', zone: '영등포·서남권' },
  { brchNo: '0090', id: 's67', name: '메가박스 구의이스트폴', district: '광진구', zone: '왕십리·동북권' },
  { brchNo: '1431', id: 's68', name: '메가박스 군자', district: '광진구', zone: '왕십리·동북권' },
  { brchNo: '1311', id: 's73', name: '메가박스 상봉', district: '중랑구', zone: '왕십리·동북권' }
];

const MEGABOX_NAME_META = {
  코엑스: { id: 's17', name: '메가박스 코엑스', district: '강남구', zone: '강남·동남권' },
  강남: { id: 's20', name: '메가박스 강남', district: '서초구', zone: '강남·동남권' },
  센트럴: { id: 's21', name: '메가박스 센트럴', district: '서초구', zone: '강남·동남권' },
  송파파크하비오: { id: 's23', name: '메가박스 송파파크하비오', district: '송파구', zone: '강남·동남권' },
  강동: { id: 's27', name: '메가박스 강동', district: '강동구', zone: '강남·동남권' },
  동대문: { id: 's09', name: '메가박스 동대문', district: '중구', zone: '도심·용산권' },
  홍대: { id: 's31', name: '메가박스 홍대', district: '마포구', zone: '홍대·서북권' },
  상암월드컵경기장: { id: 's32', name: '메가박스 상암월드컵경기장', district: '마포구', zone: '홍대·서북권' },
  신촌: { id: 's36', name: '메가박스 신촌', district: '서대문구', zone: '홍대·서북권' },
  마곡: { id: 's54', name: '메가박스 마곡', district: '강서구', zone: '영등포·서남권' },
  화곡: { id: 's55', name: '메가박스 화곡', district: '강서구', zone: '영등포·서남권' },
  목동: { id: 's56', name: '메가박스 목동', district: '양천구', zone: '영등포·서남권' },
  더부티크목동현대백화점: { id: 's57', name: '메가박스 더 부티크 목동현대백화점', district: '양천구', zone: '영등포·서남권' },
  목동현대백화점: { id: 's57', name: '메가박스 더 부티크 목동현대백화점', district: '양천구', zone: '영등포·서남권' },
  이수: { id: 's58', name: '메가박스 이수', district: '동작구', zone: '영등포·서남권' },
  아트나인: { id: 's59', name: '아트나인', district: '동작구', zone: '영등포·서남권' },
  구의이스트폴: { id: 's67', name: '메가박스 구의이스트폴', district: '광진구', zone: '왕십리·동북권' },
  군자: { id: 's68', name: '메가박스 군자', district: '광진구', zone: '왕십리·동북권' },
  상봉: { id: 's73', name: '메가박스 상봉', district: '중랑구', zone: '왕십리·동북권' }
};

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

function getKstNow() {
  return new Date(Date.now() + 9 * 3600000);
}

function getKstTodayYmd() {
  return getKstNow().toISOString().slice(0, 10);
}

function getKstHhmm() {
  const k = getKstNow();
  return `${String(k.getUTCHours()).padStart(2, '0')}:${String(k.getUTCMinutes()).padStart(2, '0')}`;
}

// 00:00~05:59 시작 회차는 자정 넘긴 심야(익일 새벽, +1440분)로 계산해 조조 오분류 차단
function effectiveMinutes(hhmm) {
  const [h, m] = String(hhmm || '00:00').split(':').map(Number);
  const raw = (h || 0) * 60 + (m || 0);
  return (h || 0) < 6 ? raw + 1440 : raw;
}

function normalizeTime(raw) {
  const s = String(raw || '').trim();
  const m = s.match(/(\d{1,2}):(\d{2})/);
  if (m) return `${String(m[1]).padStart(2, '0')}:${m[2]}`;
  if (/^\d{4}$/.test(s)) return `${s.slice(0, 2)}:${s.slice(2, 4)}`;
  return '';
}

function normalizeAgeRating(raw) {
  const s = String(raw || '').trim().toUpperCase();
  if (!s) return '';
  if (s.includes('전체') || s === 'ALL') return '전체';
  if (s.includes('청소년') || s.includes('청불') || s.includes('18') || s.includes('19')) return '청불';
  if (s.includes('15')) return '15세';
  if (s.includes('12')) return '12세';
  return '';
}

function normTitleKey(t) {
  let s = String(t || '').trim();
  if (s.includes(';')) {
    const parts = s.split(';');
    s = parts[parts.length - 1].trim();
  }
  s = s
    .replace(/\[[^\]]*\]/g, '')
    .replace(/<[^>]*>/g, '')
    .replace(/\([^)]*\)/g, '')
    .replace(/(?:^|[\s._·-])(4dx|imax|screenx|dolby|atmos|mx4d|laser|2d|3d|4k)(?=$|[\s._·-])/gi, ' ')
    .replace(/(4dx|imax|screenx|dolby|atmos|mx4d|2d|3d|4k)$/gi, '')
    .replace(/(더빙판|자막판|더빙|자막|감독판|확장판|리마스터링|디지털)$/g, '')
    .replace(/[^가-힣a-zA-Z0-9]/g, '')
    .toLowerCase();
  return s;
}

function extractEventTagsFromRawTitle(raw) {
  const s = String(raw || '');
  const out = [];
  if (/무대인사/i.test(s)) out.push('무대인사');
  if (/\bGV\b|관객과의\s*대화|시네마\s*토크/i.test(s)) out.push('GV');
  if (/라이브\s*뷰잉|LIVE\s*VIEWING/i.test(s)) out.push('라이브뷰잉');
  if (/시사회/i.test(s)) out.push('시사회');
  return out;
}

function cleanMovieTitle(raw) {
  let t = String(raw || '').trim();
  if (t.includes(';')) {
    const parts = t.split(';');
    t = parts[parts.length - 1].trim();
  }
  t = t
    .replace(/^\[(무대인사|GV|자막|더빙|단독|특가|재개봉|기획전|스페셜|시사회|라이브뷰잉)[^\]]*\]\s*/gi, '')
    .replace(/\s*\[(무대인사|GV|자막|더빙|단독|특가|재개봉|기획전|스페셜|시사회)\]\s*$/gi, '')
    .trim();
  return t;
}

function detectFormat(screenName, extraText = '') {
  const s = `${screenName || ''} ${extraText || ''}`.toUpperCase();
  if (s.includes('IMAX') || s.includes('아이맥스')) return { format: 'IMAX', isSpecial: true };
  if (s.includes('DOLBY CINEMA') || s.includes('돌비시네마') || s.includes('돌비 시네마')) return { format: '돌비 시네마', isSpecial: true };
  if (s.includes('ATMOS') || s.includes('애트모스') || s.includes('돌비')) return { format: '돌비 애트모스', isSpecial: true };
  if (s.includes('4DX') || s.includes('MX4D') || s.includes('SUPER 4D') || s.includes('수퍼4D')) return { format: '4DX·MX4D', isSpecial: true };
  if (s.includes('SCREENX') || s.includes('스크린X')) return { format: 'SCREENX', isSpecial: true };
  if (s.includes('SUPER PLEX') || s.includes('수퍼플렉스') || s.includes('SUPERPLEX')) return { format: '수퍼플렉스', isSpecial: true };
  if (s.includes('광음')) return { format: '광음시네마', isSpecial: true };
  if (s.includes('LED') || s.includes('수퍼 S') || s.includes('오닉스')) return { format: 'LED', isSpecial: true };
  if (s.includes('샤롯데') || s.includes('부티크') || s.includes('씨네컴포트') || s.includes('리클라이너') || s.includes('스위트')) {
    return { format: '프리미엄관', isSpecial: true };
  }
  if (s.includes('아르떼') || s.includes('아트하우스') || s.includes('필름소사이어티') || s.includes('아트나인')) {
    return { format: '아트하우스·독립영화관', isSpecial: true };
  }
  return { format: '2D', isSpecial: false };
}

function inferZoneFromDistrict(district) {
  if (['강남구', '서초구', '송파구', '강동구'].includes(district)) return '강남·동남권';
  if (['종로구', '중구', '용산구'].includes(district)) return '도심·용산권';
  if (['마포구', '서대문구', '은평구'].includes(district)) return '홍대·서북권';
  if (['영등포구', '구로구', '금천구', '강서구', '양천구', '동작구', '관악구'].includes(district)) return '영등포·서남권';
  return '왕십리·동북권';
}

function inferDistrictFromAddress(addr) {
  const m = String(addr || '').match(/([가-힣]+구)/);
  return m ? m[1] : '서울';
}

async function postLotte(paramObj) {
  const fd = new FormData();
  fd.append('paramList', JSON.stringify(paramObj));
  const resp = await fetch(LOTTE_API_URL, {
    method: 'POST',
    headers: {
      'User-Agent': BROWSER_UA,
      Referer: 'https://www.lottecinema.co.kr/NLCHS/Ticketing',
      Origin: 'https://www.lottecinema.co.kr'
    },
    body: fd
  });
  if (!resp.ok) {
    throw new Error(`롯데시네마 HTTP ${resp.status}`);
  }
  return resp.json();
}

async function fetchLotteSeoulShowtimes(dateYmd, checkedAt) {
  const pageData = await postLotte({
    MethodName: 'GetTicketingPageTOBE',
    channelType: 'HO',
    osType: 'W',
    osVersion: BROWSER_UA,
    memberOnNo: '0'
  });

  // 실제 관람 등급·상영 시간(분)·개봉일 메타데이터 추출
  const movieMetaByNorm = new Map();
  const rawMovies = pageData?.Movies?.Movies?.Items || [];
  rawMovies.forEach((mv) => {
    const title = cleanMovieTitle(mv.MovieNameKR);
    const nk = normTitleKey(title);
    if (!nk) return;
    const ageRating = normalizeAgeRating(mv.ViewGradeNameKR || mv.ViewGradeCode);
    const runtime = Number(mv.PlayTime);
    const rawRel = String(mv.ReleaseDate || '').trim();
    const releaseDate = /^\d{8}$/.test(rawRel)
      ? `${rawRel.slice(0, 4)}-${rawRel.slice(4, 6)}-${rawRel.slice(6, 8)}`
      : /^\d{4}-\d{2}-\d{2}/.test(rawRel)
      ? rawRel.slice(0, 10)
      : '';
    movieMetaByNorm.set(nk, {
      ageRating: ageRating || '',
      runtime: Number.isFinite(runtime) && runtime > 20 ? runtime : null,
      releaseDate
    });
  });

  const allCinemas = pageData?.Cinemas?.Cinemas?.Items || [];
  const seoulCinemas = allCinemas
    .filter((c) => String(c.DetailDivisionCode) === '0001' && String(c.DivisionCode) === '1')
    .slice(0, 25);

  const theaters = [];
  const showtimes = [];

  const results = await Promise.all(
    seoulCinemas.map(async (c) => {
      const cid = String(c.CinemaID);
      const rawKrName = String(c.CinemaNameKR || '').trim();
      const mapped = LOTTE_CINEMA_MAP[cid] || LOTTE_NAME_FALLBACK[normBranchKey(rawKrName)];
      const district = mapped?.district || inferDistrictFromAddress(c.CinemaAddrSummary);
      const zone = mapped?.zone || inferZoneFromDistrict(district);
      const theaterId = mapped?.id || `lotte_${cid}`;
      const theaterName = mapped?.name || `롯데시네마 ${rawKrName}`;

      const thEntry = {
        id: theaterId,
        name: theaterName,
        brand: '롯데시네마',
        region: '서울',
        district,
        zone,
        address: String(c.CinemaAddrSummary || `서울 ${district}`),
        url: `https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=${cid}`
      };
      if (Number(c.Latitude) > 30) thEntry.lat = Number(c.Latitude);
      if (Number(c.Longitude) > 120) thEntry.lng = Number(c.Longitude);
      theaters.push(thEntry);

      try {
        const compositeId = `${c.DivisionCode}|${c.DetailDivisionCode}|${cid}`;
        const seqData = await postLotte({
          MethodName: 'GetPlaySequence',
          channelType: 'HO',
          osType: 'W',
          osVersion: BROWSER_UA,
          playDate: dateYmd,
          cinemaID: compositeId,
          representationMovieCode: ''
        });

        const items = seqData?.PlaySeqs?.Items || [];
        return items
          .map((it, idx) => {
            const title = cleanMovieTitle(it.MovieNameKR);
            const startTime = normalizeTime(it.StartTime);
            if (!title || !startTime) return null;
            const endTime = normalizeTime(it.EndTime);
            const ageRating =
              normalizeAgeRating(it.ViewGradeNameKR || it.ViewGradeCode) ||
              movieMetaByNorm.get(normTitleKey(title))?.ageRating ||
              '';

            const screenNm = String(it.ScreenNameKR || '일반관').trim();
            const { format, isSpecial } = detectFormat(
              screenNm,
              `${it.ScreenDivisionNameKR || ''} ${it.AccompanyTypeNameKR || ''} ${it.FilmNameKR || ''}`
            );
            const mins = effectiveMinutes(startTime);
            const groupNm = String(it.SequenceNoGroupNameKR || '');
            const isLate = groupNm.includes('심야') || mins >= 22 * 60;
            const isEarly = !isLate && (groupNm.includes('조조') || (mins >= 360 && mins < 10 * 60 + 30));
            const tags = [];
            if (isEarly) tags.push('조조');
            if (isLate) tags.push('심야');
            extractEventTagsFromRawTitle(it.MovieNameKR).forEach((tg) => {
              if (!tags.includes(tg)) tags.push(tg);
            });

            const seatsTotal = Number(it.TotalSeatCount);
            const seatsLeft = Number(it.BookingSeatCount);

            return {
              id: `${dateYmd}_${theaterId}_${it.ScreenID || idx}_${it.PlaySequence || idx}_${startTime}`,
              date: dateYmd,
              theaterId,
              theaterName,
              movieId: `live_mv_${title}`,
              movieTitle: title,
              time: startTime,
              endTime: endTime || null,
              ageRating: ageRating || null,
              hall: screenNm,
              format,
              isSpecial,
              tags,
              cheap: isEarly || isLate,
              seatsLeft: Number.isFinite(seatsLeft) && seatsLeft >= 0 ? seatsLeft : null,
              seatsTotal: Number.isFinite(seatsTotal) && seatsTotal > 0 ? seatsTotal : null,
              checkedAt
            };
          })
          .filter(Boolean);
      } catch {
        return [];
      }
    })
  );

  results.forEach((arr) => showtimes.push(...arr));
  return { theaters, showtimes, movieMetaByNorm };
}

async function fetchMegaboxSeoulShowtimes(dateYmd) {
  const playDe = dateYmd.replace(/-/g, '');
  const branchMap = new Map(MEGABOX_SEOUL_BRANCHES.map((b) => [b.brchNo, b]));

  // 동적 지점 목록 조회 시도 (더 부티크 목동현대백화점 등 누락 지점 자동 보완)
  try {
    const initBody = new URLSearchParams({
      masterType: 'brch',
      detailType: 'area',
      areaCd: '10',
      firstAt: 'Y',
      playDe
    }).toString();
    const initResp = await fetch(MEGABOX_API_URL, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
        Accept: 'application/json, text/javascript, */*; q=0.01',
        'X-Requested-With': 'XMLHttpRequest',
        'User-Agent': BROWSER_UA,
        Referer: 'https://www.megabox.co.kr/theater/time',
        Origin: 'https://www.megabox.co.kr'
      },
      body: initBody
    });
    if (initResp.ok) {
      const initJson = await initResp.json();
      const areaBranches = initJson?.megaMap?.areaBrchList || [];
      areaBranches.forEach((ab) => {
        if (String(ab.areaCd || '10') !== '10') return;
        const bNo = String(ab.brchNo || '').trim();
        const bNm = String(ab.brchNm || '').trim();
        if (!bNo || !bNm || branchMap.has(bNo)) return;
        const key = normBranchKey(bNm);
        const meta = MEGABOX_NAME_META[key];
        if (meta) {
          branchMap.set(bNo, { brchNo: bNo, ...meta });
        }
      });
    }
  } catch {
    // 정적 16개 지점 목록으로 계속 진행
  }

  const branches = Array.from(branchMap.values()).slice(0, 18);
  const theaters = [];
  const showtimes = [];

  const results = await Promise.all(
    branches.map(async (b) => {
      theaters.push({
        id: b.id,
        name: b.name,
        brand: b.id === 's59' ? '독립·기타' : '메가박스',
        region: '서울',
        district: b.district,
        zone: b.zone,
        url: `https://www.megabox.co.kr/theater/time?brchNo=${b.brchNo}`
      });

      try {
        const body = new URLSearchParams({
          brchNo: b.brchNo,
          playDe,
          brchNo1: b.brchNo,
          masterType: 'brch',
          detailType: 'area',
          firstAt: 'N'
        }).toString();

        const resp = await fetch(MEGABOX_API_URL, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
            Accept: 'application/json, text/javascript, */*; q=0.01',
            'X-Requested-With': 'XMLHttpRequest',
            'User-Agent': BROWSER_UA,
            Referer: `https://www.megabox.co.kr/theater/time?brchNo=${b.brchNo}`,
            Origin: 'https://www.megabox.co.kr'
          },
          body
        });
        if (!resp.ok) return [];
        const data = await resp.json();
        const rows = data?.megaMap?.movieFormList || [];

        return rows
          .map((r, idx) => {
            const title = cleanMovieTitle(r.movieNm || r.rpstMovieNm);
            const startTime = normalizeTime(r.playStartTime);
            if (!title || !startTime) return null;
            const endTime = normalizeTime(r.playEndTime);
            const ageRating = normalizeAgeRating(r.admisClassCdNm || r.watchGradeNm);

            const screenNm = String(r.theabExpoNm || '일반관').trim();
            const { format, isSpecial } = detectFormat(screenNm, r.playKindNm || '');
            const mins = effectiveMinutes(startTime);
            const tyNm = String(r.playTyCdNm || '');
            const isLate = tyNm.includes('심야') || mins >= 22 * 60;
            const isEarly = !isLate && (tyNm.includes('조조') || (mins >= 360 && mins < 10 * 60 + 30));
            const tags = [];
            if (isEarly) tags.push('조조');
            if (isLate) tags.push('심야');
            extractEventTagsFromRawTitle(r.movieNm || r.rpstMovieNm).forEach((tg) => {
              if (!tags.includes(tg)) tags.push(tg);
            });

            // 잔여 좌석은 롯데시네마 전용 정책에 따라 타 브랜드는 null 유지
            return {
              id: `${dateYmd}_${b.id}_${r.playSchdlNo || idx}_${startTime}`,
              date: dateYmd,
              theaterId: b.id,
              theaterName: b.name,
              movieId: `live_mv_${title}`,
              movieTitle: title,
              time: startTime,
              endTime: endTime || null,
              ageRating: ageRating || null,
              hall: screenNm,
              format,
              isSpecial,
              tags,
              cheap: isEarly || isLate,
              seatsLeft: null,
              seatsTotal: null,
              checkedAt: null
            };
          })
          .filter(Boolean);
      } catch {
        return [];
      }
    })
  );

  results.forEach((arr) => showtimes.push(...arr));
  return { theaters, showtimes };
}

function dedupShowtimes(list) {
  const byKey = new Map();
  list.forEach((s) => {
    if (!s) return;
    const hallKey = String(s.hall || '').replace(/\s+/g, '');
    const key = `${s.date}_${s.theaterId}_${hallKey}_${s.time}_${normTitleKey(s.movieTitle)}`;
    const prev = byKey.get(key);
    if (!prev) {
      byKey.set(key, s);
      return;
    }
    if (prev.seatsLeft === null && s.seatsLeft !== null) {
      byKey.set(key, s);
    } else if (!prev.endTime && s.endTime) {
      byKey.set(key, { ...prev, endTime: s.endTime });
    }
  });
  return Array.from(byKey.values());
}

function inferRuntimeFromShowtime(startHHMM, endHHMM) {
  if (!startHHMM || !endHHMM) return null;
  const startEff = effectiveMinutes(startHHMM);
  const [eh, em] = String(endHHMM).split(':').map(Number);
  if (!Number.isFinite(eh) || !Number.isFinite(em)) return null;
  let endMins = eh * 60 + em;
  if (endMins < startEff) endMins += 1440;
  const diff = endMins - startEff;
  // 예고편 약 10분 제외 보정
  if (diff >= 50 && diff <= 300) return Math.max(45, diff - 10);
  return null;
}

function buildMoviesListFromShowtimes(showtimes, dateParam, lotteMovieMetaByNorm) {
  const movieMap = new Map();
  showtimes.forEach((s) => {
    if (!s.movieTitle) return;
    const nk = normTitleKey(s.movieTitle);
    const lotteMeta = nk && lotteMovieMetaByNorm ? lotteMovieMetaByNorm.get(nk) : null;
    const realAge = s.ageRating || lotteMeta?.ageRating || '';
    const realRuntime = lotteMeta?.runtime || inferRuntimeFromShowtime(s.time, s.endTime);

    if (!movieMap.has(s.movieId)) {
      movieMap.set(s.movieId, {
        id: s.movieId,
        title: s.movieTitle,
        status: 'now',
        releaseDate: lotteMeta?.releaseDate || dateParam,
        genres: ['상영작'],
        director: '',
        cast: '',
        runtime: realRuntime || 115,
        _realRuntime: Boolean(realRuntime),
        ageRating: realAge || '12세',
        _realRating: Boolean(realAge),
        bookingRate: 0,
        score: 0,
        formats: new Set(['2D']),
        tagline: ''
      });
    } else {
      const cur = movieMap.get(s.movieId);
      if (!cur._realRating && realAge) {
        cur.ageRating = realAge;
        cur._realRating = true;
      }
      if (!cur._realRuntime && realRuntime) {
        cur.runtime = realRuntime;
        cur._realRuntime = true;
      }
    }
    if (s.format) {
      movieMap.get(s.movieId).formats.add(s.format);
    }
  });
  return Array.from(movieMap.values()).map((m) => ({
    ...m,
    formats: Array.from(m.formats)
  }));
}

export async function onRequestGet(context) {
  const { request, env } = context;
  const reqUrl = new URL(request.url);
  const dateParam = reqUrl.searchParams.get('date') || getKstTodayYmd();

  if (!/^20\d{2}-\d{2}-\d{2}$/.test(dateParam)) {
    return jsonResponse({ ok: false, error: '날짜 형식은 YYYY-MM-DD 이어야 합니다.' }, 400);
  }

  const normalizedCacheUrl = new URL(reqUrl.origin + reqUrl.pathname);
  normalizedCacheUrl.searchParams.set('date', dateParam);

  const cache = caches.default;
  const cacheKey = new Request(normalizedCacheUrl.toString(), { method: 'GET' });
  const cached = await cache.match(cacheKey);
  if (cached) {
    return cached;
  }

  const checkedAt = getKstHhmm();
  const diagnostics = {
    lotte: { ok: false, showtimes: 0, error: '' },
    staticFeed: { ok: false, cgv: 0, megabox: 0, indep: 0, updatedAt: '', error: '' },
    megaboxLiveFallback: { ok: false, showtimes: 0, error: '' }
  };

  async function loadFeedForDate() {
    // 1) 외부 SHOWTIMES_JSON_URL이 지정된 경우 (단일 날짜 및 dates[dateParam] 구조 모두 호환)
    if (env.SHOWTIMES_JSON_URL && /^https:\/\//i.test(env.SHOWTIMES_JSON_URL)) {
      try {
        const feedResp = await fetch(env.SHOWTIMES_JSON_URL, { cache: 'no-cache' });
        if (feedResp.ok) {
          const feedJson = await feedResp.json();
          if (feedJson?.dates?.[dateParam]) {
            const d = feedJson.dates[dateParam];
            return {
              updatedAt: feedJson.updatedAt || '',
              theaters: d.theaters || [],
              showtimes: d.showtimes || []
            };
          }
          if (Array.isArray(feedJson?.showtimes)) {
            const filtered = feedJson.showtimes.filter((s) => !s.date || s.date === dateParam);
            return {
              updatedAt: feedJson.generatedAt || feedJson.updatedAt || '',
              theaters: feedJson.theaters || [],
              showtimes: filtered
            };
          }
        }
      } catch {
        // 정적 에셋 또는 실시간 조회로 폴백
      }
    }

    // 2) 정적 파일(/data/showtimes.json) 안전 조회 (SPA HTML 폴백 방어 포함)
    if (!env.ASSETS) return null;
    try {
      const assetResp = await env.ASSETS.fetch(new URL('/data/showtimes.json', request.url));
      if (!assetResp.ok) return null;
      const ctype = (assetResp.headers.get('content-type') || '').toLowerCase();
      if (ctype.includes('text/html')) return null;
      const json = await assetResp.json();
      const day = json?.dates?.[dateParam];
      if (!day || !Array.isArray(day.showtimes)) return null;
      return {
        updatedAt: json.updatedAt || '',
        theaters: day.theaters || [],
        showtimes: day.showtimes || []
      };
    } catch {
      return null;
    }
  }

  const [lotteRes, staticRes] = await Promise.allSettled([
    fetchLotteSeoulShowtimes(dateParam, checkedAt),
    loadFeedForDate()
  ]);

  const theaterMap = new Map();
  let rawMergedShowtimes = [];
  let lotteMovieMetaByNorm = null;

  if (lotteRes.status === 'fulfilled') {
    diagnostics.lotte.ok = true;
    diagnostics.lotte.showtimes = lotteRes.value.showtimes.length;
    lotteMovieMetaByNorm = lotteRes.value.movieMetaByNorm;
    lotteRes.value.theaters.forEach((t) => theaterMap.set(t.id, t));
    rawMergedShowtimes.push(...lotteRes.value.showtimes);
  } else {
    diagnostics.lotte.error = String(lotteRes.reason?.message || lotteRes.reason || '조회 실패');
  }

  let hasMegaboxInStatic = false;
  if (staticRes.status === 'fulfilled' && staticRes.value && staticRes.value.showtimes.length > 0) {
    const sf = staticRes.value;
    const nonLotteShows = sf.showtimes
      .filter((s) => !String(s.theaterName || '').includes('롯데시네마'))
      .map((s) => ({
        ...s,
        endTime: normalizeTime(s.endTime) || null,
        ageRating: normalizeAgeRating(s.ageRating) || null,
        seatsLeft: null,
        seatsTotal: null,
        checkedAt: null
      }));
    diagnostics.staticFeed.ok = true;
    diagnostics.staticFeed.updatedAt = sf.updatedAt;
    diagnostics.staticFeed.cgv = nonLotteShows.filter((s) => String(s.theaterName || '').includes('CGV')).length;
    diagnostics.staticFeed.megabox = nonLotteShows.filter((s) => String(s.theaterName || '').includes('메가박스')).length;
    diagnostics.staticFeed.indep =
      nonLotteShows.length - diagnostics.staticFeed.cgv - diagnostics.staticFeed.megabox;
    hasMegaboxInStatic = diagnostics.staticFeed.megabox > 0;

    sf.theaters.forEach((t) => {
      if (t && t.id && t.brand !== '롯데시네마') {
        theaterMap.set(t.id, t);
      }
    });
    rawMergedShowtimes.push(...nonLotteShows);
  } else if (staticRes.status === 'rejected') {
    diagnostics.staticFeed.error = String(staticRes.reason?.message || staticRes.reason || '읽기 실패');
  }

  if (!hasMegaboxInStatic) {
    try {
      const megaVal = await fetchMegaboxSeoulShowtimes(dateParam);
      diagnostics.megaboxLiveFallback.ok = true;
      diagnostics.megaboxLiveFallback.showtimes = megaVal.showtimes.length;
      megaVal.theaters.forEach((t) => theaterMap.set(t.id, t));
      rawMergedShowtimes.push(...megaVal.showtimes);
    } catch (err) {
      diagnostics.megaboxLiveFallback.error = String(err?.message || err || '조회 실패');
    }
  }

  const showtimes = dedupShowtimes(rawMergedShowtimes);
  const theaters = Array.from(theaterMap.values());

  if (
    showtimes.length === 0 &&
    !diagnostics.lotte.ok &&
    !diagnostics.staticFeed.ok &&
    !diagnostics.megaboxLiveFallback.ok
  ) {
    return jsonResponse(
      {
        ok: false,
        date: dateParam,
        error: '상영시간표 서버 응답을 가져오지 못했습니다.',
        diagnostics,
        showtimes: []
      },
      502
    );
  }

  const payload = {
    ok: true,
    date: dateParam,
    generatedAt: new Date().toISOString(),
    source: diagnostics.staticFeed.ok ? 'LOTTE_LIVE+STATIC_FEED' : 'LOTTE+MEGABOX_LIVE',
    diagnostics,
    theaters,
    movies: buildMoviesListFromShowtimes(showtimes, dateParam, lotteMovieMetaByNorm),
    showtimes
  };

  const out = jsonResponse(payload, 200, {
    'Cache-Control': `public, max-age=${CACHE_TTL_SECONDS}`
  });
  context.waitUntil(cache.put(cacheKey, out.clone()));
  return out;
}
