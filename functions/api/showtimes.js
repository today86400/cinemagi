/**
 * 무비막이 — 서울권 실시간 상영시간표(롯데시네마 실시간 잔여석 + KOBIS 영화관입장권통합전산망 CGV·메가박스·씨네Q·독립관) 중계 함수
 * 경로:
 *  - /api/showtimes?date=YYYY-MM-DD               (롯데시네마 실시간 + 정적 피드 또는 KOBIS 배치 안내)
 *  - /api/showtimes?date=YYYY-MM-DD&kobisBatch=1  (KOBIS 실시간 배치 1~3: Cloudflare 50 subrequest 한도 안전 분할)
 */

const LOTTE_CACHE_TTL_SECONDS = 180;
const KOBIS_CACHE_TTL_SECONDS = 600;
const BROWSER_UA =
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';

const LOTTE_API_URL = 'https://www.lottecinema.co.kr/LCWS/Ticketing/TicketingData.aspx';
const KOBIS_PAGE_URL = 'https://www.kobis.or.kr/kobis/business/mast/thea/findTheaterSchedule.do';
const KOBIS_SCHEDULE_URL = 'https://www.kobis.or.kr/kobis/business/mast/thea/findSchedule.do';
const KOBIS_SCHEDULE_XLS_URL = 'https://www.kobis.or.kr/kobis/business/mast/thea/findScheduleXls.do';

// 서울 롯데시네마 지점 매핑 (실시간 잔여 좌석 연동)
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

// KOBIS(영화관입장권통합전산망) 서울 상영관 코드 매핑 — CGV 30곳 + 메가박스 17곳 + 씨네Q 1곳 + 독립·예술관 19곳 (총 67곳)
const KOBIS_SEOUL_THEATERS = [
  // --- CGV (30곳) ---
  { theaCd: '001127', id: 's01', name: 'CGV 대학로', brand: 'CGV', district: '종로구', zone: '도심·용산권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001099', id: 's02', name: 'CGV 피카디리1958', brand: 'CGV', district: '종로구', zone: '도심·용산권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001247', id: 's06', name: 'CGV 동대문', brand: 'CGV', district: '중구', zone: '도심·용산권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001057', id: 's07', name: 'CGV 명동', brand: 'CGV', district: '중구', zone: '도심·용산권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001088', id: 's12', name: 'CGV 용산아이파크몰', brand: 'CGV', district: '용산구', zone: '도심·용산권', url: 'https://cgv.co.kr/cnm/movieBook/cinema?siteNo=0013' },
  { theaCd: '001245', id: 's88', name: 'CINE de CHEF 용산아이파크몰', brand: 'CGV', district: '용산구', zone: '도심·용산권', url: 'https://cgv.co.kr/cnm/movieBook/cinema?siteNo=0013' },
  { theaCd: '001123', id: 's14', name: 'CGV 강남', brand: 'CGV', district: '강남구', zone: '강남·동남권', url: 'https://cgv.co.kr/cnm/movieBook/cinema?siteNo=0056' },
  { theaCd: '001111', id: 's15', name: 'CGV 압구정', brand: 'CGV', district: '강남구', zone: '강남·동남권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001128', id: 's87', name: 'CINE de CHEF 압구정', brand: 'CGV', district: '강남구', zone: '강남·동남권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001186', id: 's16', name: 'CGV 청담씨네시티', brand: 'CGV', district: '강남구', zone: '강남·동남권', url: 'https://cgv.co.kr/cnm/movieBook/cinema?siteNo=0107' },
  { theaCd: '001284', id: 's86', name: 'CGV Salon 서초', brand: 'CGV', district: '서초구', zone: '강남·동남권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001230', id: 's24', name: 'CGV 천호', brand: 'CGV', district: '강동구', zone: '강남·동남권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001298', id: 's25', name: 'CGV 고덕강일', brand: 'CGV', district: '강동구', zone: '강남·동남권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001222', id: 's28', name: 'CGV 홍대', brand: 'CGV', district: '마포구', zone: '홍대·서북권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001283', id: 's29', name: 'CGV 연남', brand: 'CGV', district: '마포구', zone: '홍대·서북권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001205', id: 's35', name: 'CGV 신촌아트레온', brand: 'CGV', district: '서대문구', zone: '홍대·서북권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001106', id: 's40', name: 'CGV 불광', brand: 'CGV', district: '은평구', zone: '홍대·서북권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001158', id: 's42', name: 'CGV 영등포타임스퀘어', brand: 'CGV', district: '영등포구', zone: '영등포·서남권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001034', id: 's43', name: 'CGV 여의도', brand: 'CGV', district: '영등포구', zone: '영등포·서남권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001017', id: 's48', name: 'CGV 구로', brand: 'CGV', district: '구로구', zone: '영등포·서남권', url: 'https://cgv.co.kr/cnm/movieBook/cinema?siteNo=0010' },
  { theaCd: '001270', id: 's53', name: 'CGV 등촌', brand: 'CGV', district: '강서구', zone: '영등포·서남권', url: 'https://cgv.co.kr/cnm/movieBook/cinema?siteNo=0230' },
  { theaCd: '001154', id: 's64', name: 'CGV 왕십리', brand: 'CGV', district: '성동구', zone: '왕십리·동북권', url: 'https://cgv.co.kr/cnm/movieBook/cinema?siteNo=0074' },
  { theaCd: '001016', id: 's65', name: 'CGV 강변', brand: 'CGV', district: '광진구', zone: '왕십리·동북권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001251', id: 's85', name: 'CGV 건대입구', brand: 'CGV', district: '광진구', zone: '왕십리·동북권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001236', id: 's71', name: 'CGV 상봉', brand: 'CGV', district: '중랑구', zone: '왕십리·동북권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001271', id: 's74', name: 'CGV 성신여대입구', brand: 'CGV', district: '성북구', zone: '왕십리·동북권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001124', id: 's76', name: 'CGV 미아', brand: 'CGV', district: '강북구', zone: '왕십리·동북권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001257', id: 's77', name: 'CGV 수유', brand: 'CGV', district: '강북구', zone: '왕십리·동북권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001289', id: 's79', name: 'CGV 방학', brand: 'CGV', district: '도봉구', zone: '왕십리·동북권', url: 'https://cgv.co.kr/cnm/movieBook/cinema' },
  { theaCd: '001203', id: 's80', name: 'CGV 중계', brand: 'CGV', district: '노원구', zone: '왕십리·동북권', url: 'https://cgv.co.kr/cnm/movieBook/cinema?siteNo=0131' },

  // --- 메가박스 (17곳) ---
  { theaCd: '001003', id: 's17', name: '메가박스 코엑스', brand: '메가박스', district: '강남구', zone: '강남·동남권', url: 'https://www.megabox.co.kr/theater/time?brchNo=1351' },
  { theaCd: '001101', id: 's20', name: '메가박스 강남', brand: '메가박스', district: '서초구', zone: '강남·동남권', url: 'https://www.megabox.co.kr/theater/time?brchNo=1372' },
  { theaCd: '001030', id: 's21', name: '메가박스 센트럴', brand: '메가박스', district: '서초구', zone: '강남·동남권', url: 'https://www.megabox.co.kr/theater/time?brchNo=1371' },
  { theaCd: '001241', id: 's23', name: '메가박스 송파파크하비오', brand: '메가박스', district: '송파구', zone: '강남·동남권', url: 'https://www.megabox.co.kr/theater/time?brchNo=1381' },
  { theaCd: '001258', id: 's27', name: '메가박스 강동', brand: '메가박스', district: '강동구', zone: '강남·동남권', url: 'https://www.megabox.co.kr/theater/time?brchNo=1341' },
  { theaCd: '001272', id: 's31', name: '메가박스 홍대', brand: '메가박스', district: '마포구', zone: '홍대·서북권', url: 'https://www.megabox.co.kr/theater/time?brchNo=1212' },
  { theaCd: '001267', id: 's32', name: '메가박스 상암월드컵경기장', brand: '메가박스', district: '마포구', zone: '홍대·서북권', url: 'https://www.megabox.co.kr/theater/time?brchNo=1211' },
  { theaCd: '001117', id: 's36', name: '메가박스 신촌', brand: '메가박스', district: '서대문구', zone: '홍대·서북권', url: 'https://www.megabox.co.kr/theater/time?brchNo=1202' },
  { theaCd: '001246', id: 's54', name: '메가박스 마곡', brand: '메가박스', district: '강서구', zone: '영등포·서남권', url: 'https://www.megabox.co.kr/theater/time?brchNo=1572' },
  { theaCd: '001228', id: 's55', name: '메가박스 화곡', brand: '메가박스', district: '강서구', zone: '영등포·서남권', url: 'https://www.megabox.co.kr/theater/time?brchNo=1571' },
  { theaCd: '001112', id: 's56', name: '메가박스 목동', brand: '메가박스', district: '양천구', zone: '영등포·서남권', url: 'https://www.megabox.co.kr/theater/time?brchNo=1581' },
  { theaCd: '001291', id: 's57', name: '메가박스 더 부티크 목동현대백화점', brand: '메가박스', district: '양천구', zone: '영등포·서남권', url: 'https://www.megabox.co.kr/theater/time' },
  { theaCd: '001125', id: 's58', name: '메가박스 이수', brand: '메가박스', district: '동작구', zone: '영등포·서남권', url: 'https://www.megabox.co.kr/theater/time?brchNo=1561' },
  { theaCd: '001299', id: 's67', name: '메가박스 구의이스트폴', brand: '메가박스', district: '광진구', zone: '왕십리·동북권', url: 'https://www.megabox.co.kr/theater/time?brchNo=0090' },
  { theaCd: '001268', id: 's68', name: '메가박스 군자', brand: '메가박스', district: '광진구', zone: '왕십리·동북권', url: 'https://www.megabox.co.kr/theater/time?brchNo=1431' },
  { theaCd: '001159', id: 's73', name: '메가박스 상봉', brand: '메가박스', district: '중랑구', zone: '왕십리·동북권', url: 'https://www.megabox.co.kr/theater/time?brchNo=1311' },
  { theaCd: '001243', id: 's89', name: '메가박스 창동', brand: '메가박스', district: '도봉구', zone: '왕십리·동북권', url: 'https://www.megabox.co.kr/theater/time' },

  // --- 씨네Q (1곳) ---
  { theaCd: '001248', id: 's46', name: '씨네Q 신도림', brand: '씨네Q', district: '구로구', zone: '영등포·서남권', url: 'https://www.cineq.co.kr/Theater/Location?TheaterCode=1001' },

  // --- 독립·예술·특수관 (19곳) ---
  { theaCd: '001083', id: 's03', name: '씨네큐브 광화문', brand: '독립·기타', district: '종로구', zone: '도심·용산권', url: 'https://www.icinecube.com/' },
  { theaCd: '001237', id: 's04', name: '에무시네마', brand: '독립·기타', district: '종로구', zone: '도심·용산권', url: 'https://www.dtryx.com/' },
  { theaCd: '001227', id: 's05', name: '실버영화관', brand: '독립·기타', district: '종로구', zone: '도심·용산권', url: 'https://www.dtryx.com/' },
  { theaCd: '001103', id: 's90', name: '허리우드클래식', brand: '독립·기타', district: '종로구', zone: '도심·용산권', url: 'https://www.dtryx.com/' },
  { theaCd: '001062', id: 's10', name: '서울아트시네마', brand: '독립·기타', district: '중구', zone: '도심·용산권', url: 'https://www.cinematheque.seoul.kr/' },
  { theaCd: '001300', id: 's91', name: '서울영화센터', brand: '독립·기타', district: '중구', zone: '도심·용산권', url: 'https://www.kobis.or.kr/' },
  { theaCd: '001242', id: 's92', name: '픽처하우스', brand: '독립·기타', district: '강남구', zone: '강남·동남권', url: 'https://www.dtryx.com/' },
  { theaCd: '001301', id: 's93', name: '모노플렉스 강남', brand: '독립·기타', district: '강남구', zone: '강남·동남권', url: 'https://www.monoplex.com/' },
  { theaCd: '001126', id: 's95', name: '잠실자동차극장', brand: '독립·기타', district: '송파구', zone: '강남·동남권', url: 'http://www.jamsilmovie.com/' },
  { theaCd: '001146', id: 's33', name: 'KT&G 상상마당시네마 홍대', brand: '독립·기타', district: '마포구', zone: '홍대·서북권', url: 'https://www.dtryx.com/' },
  { theaCd: '001193', id: 's34', name: '인디스페이스', brand: '독립·기타', district: '마포구', zone: '홍대·서북권', url: 'https://indiespace.kr/' },
  { theaCd: '001297', id: 's94', name: '베스트슬립 시네마 앳 라이즈', brand: '독립·기타', district: '마포구', zone: '홍대·서북권', url: 'https://www.dtryx.com/' },
  { theaCd: '001148', id: 's37', name: '아트하우스 모모', brand: '독립·기타', district: '서대문구', zone: '홍대·서북권', url: 'https://www.dtryx.com/' },
  { theaCd: '001282', id: 's38', name: '라이카시네마', brand: '독립·기타', district: '서대문구', zone: '홍대·서북권', url: 'https://laikacinema.com/' },
  { theaCd: '001149', id: 's39', name: '필름포럼', brand: '독립·기타', district: '서대문구', zone: '홍대·서북권', url: 'https://www.dtryx.com/' },
  { theaCd: '001197', id: 's59', name: '아트나인', brand: '독립·기타', district: '동작구', zone: '영등포·서남권', url: 'https://www.dtryx.com/' },
  { theaCd: '001166', id: 's69', name: 'KU시네마테크', brand: '독립·기타', district: '광진구', zone: '왕십리·동북권', url: 'https://kucinema.net/' },
  { theaCd: '001098', id: 's75', name: '아리랑시네센터', brand: '독립·기타', district: '성북구', zone: '왕십리·동북권', url: 'https://cine.arirang.go.kr/' },
  { theaCd: '001240', id: 's83', name: '더숲 아트시네마', brand: '독립·기타', district: '노원구', zone: '왕십리·동북권', url: 'https://www.forest6.co.kr/' }
];

// Cloudflare Workers 단일 호출당 50 subrequest 제한 내에 여유 있게 들어오도록 3개 배치(23·22·22개)로 분할
const KOBIS_BATCHES = {
  '1': KOBIS_SEOUL_THEATERS.slice(0, 23),
  '2': KOBIS_SEOUL_THEATERS.slice(23, 45),
  '3': KOBIS_SEOUL_THEATERS.slice(45)
};

const DEFAULT_CLUB_TOKEN_HASH = '241b9d8896bd464447544b61c0794382bb2b21772e13e5dfd8bbe3932668fa2a';

function buildCorsHeaders(request) {
  const reqOrigin = request?.headers?.get('Origin') || '';
  const selfOrigin = request ? new URL(request.url).origin : '';
  const headers = { Vary: 'Origin' };
  if (reqOrigin && reqOrigin === selfOrigin) {
    headers['Access-Control-Allow-Origin'] = selfOrigin;
    headers['Access-Control-Allow-Methods'] = 'GET, OPTIONS';
    headers['Access-Control-Allow-Headers'] = 'Content-Type, X-Club-Token';
  }
  return headers;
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
  const m = s.match(/^(\d{1,2}):(\d{2})$/) || s.match(/^(\d{2})(\d{2})$/);
  if (!m) return '';
  let hh = Number(m[1]);
  const mm = Number(m[2]);
  if (!Number.isFinite(hh) || !Number.isFinite(mm) || mm < 0 || mm > 59) return '';
  if (hh >= 24 && hh < 32) hh -= 24;
  if (hh < 0 || hh > 23) return '';
  return `${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}`;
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

const TRAILING_FORMAT_PAREN_RE =
  /\s*\((?:디지털[^)]*|필름[^)]*|더빙[^)]*|자막[^)]*|한글자막[^)]*|영문자막[^)]*|배리어프리[^)]*|무대인사[^)]*|GV[^)]*|시사회[^)]*|얼터너티브[^)]*|라이브뷰잉[^)]*|LIVE\s*VIEWING[^)]*|2D[^)]*|3D[^)]*|4D[^)]*|4K[^)]*|IMAX[^)]*|DOLBY[^)]*|ATMOS[^)]*|SCREENX[^)]*|MX4D[^)]*|SUPER[^)]*|LASER[^)]*|LED[^)]*|광음[^)]*|샤롯데[^)]*|리클라이너[^)]*|부티크[^)]*|프리미엄[^)]*)\)\s*$/i;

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
  for (let i = 0; i < 3; i++) {
    const next = t.replace(TRAILING_FORMAT_PAREN_RE, '').trim();
    if (next === t || !next) break;
    t = next;
  }
  return t;
}

function detectFormat(screenName, extraText = '', isIndepBrand = false) {
  const s = `${screenName || ''} ${extraText || ''}`.toUpperCase();
  if (s.includes('IMAX') || s.includes('아이맥스')) return { format: 'IMAX', isSpecial: true };
  if (
    s.includes('DOLBY CINEMA') ||
    s.includes('DOLBYCINEMA') ||
    s.includes('돌비시네마') ||
    s.includes('돌비 시네마')
  ) {
    return { format: '돌비 시네마', isSpecial: true };
  }
  if (s.includes('ATMOS') || s.includes('애트모스') || s.includes('돌비') || s.includes('DOLBY')) {
    return { format: '돌비 애트모스', isSpecial: true };
  }
  if (s.includes('4DX') || s.includes('MX4D') || s.includes('SUPER 4D') || s.includes('수퍼4D')) {
    return { format: '4DX·MX4D', isSpecial: true };
  }
  if (s.includes('SCREENX') || s.includes('스크린X')) return { format: 'SCREENX', isSpecial: true };
  if (s.includes('SUPER PLEX') || s.includes('수퍼플렉스') || s.includes('SUPERPLEX')) {
    return { format: '수퍼플렉스', isSpecial: true };
  }
  if (s.includes('광음')) return { format: '광음시네마', isSpecial: true };
  if (s.includes('LED') || s.includes('수퍼 S') || s.includes('오닉스')) return { format: 'LED', isSpecial: true };
  if (
    s.includes('샤롯데') ||
    s.includes('부티크') ||
    s.includes('씨네컴포트') ||
    s.includes('리클라이너') ||
    s.includes('스위트') ||
    s.includes('CINE DE CHEF') ||
    s.includes('씨네드쉐프') ||
    s.includes('TEMPUR') ||
    s.includes('템퍼') ||
    s.includes('GOLD CLASS') ||
    s.includes('골드클래스') ||
    s.includes('PRIVATE BOX') ||
    s.includes('PREMIUM') ||
    s.includes('SALON')
  ) {
    return { format: '프리미엄관', isSpecial: true };
  }
  if (
    isIndepBrand ||
    s.includes('아르떼') ||
    s.includes('아트하우스') ||
    s.includes('필름소사이어티') ||
    s.includes('아트나인')
  ) {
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
      const mapped = LOTTE_CINEMA_MAP[cid] || LOTTE_NAME_FALLBACK[normBranchKey(rawKrName)] || null;
      const district = mapped ? mapped.district : inferDistrictFromAddress(c.Address || '');
      const zone = mapped ? mapped.zone : inferZoneFromDistrict(district);
      const theaterId = mapped ? mapped.id : `lotte_${cid}`;
      const theaterName = mapped
        ? mapped.name
        : rawKrName.startsWith('롯데시네마')
        ? rawKrName
        : `롯데시네마 ${rawKrName}`;

      theaters.push({
        id: theaterId,
        name: theaterName,
        brand: '롯데시네마',
        region: '서울',
        district,
        zone,
        address: c.Address || '',
        lat: Number(c.Latitude) || null,
        lng: Number(c.Longitude) || null,
        url: `https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=${cid}`
      });

      try {
        const seqData = await postLotte({
          MethodName: 'GetPlaySequence',
          channelType: 'HO',
          osType: 'W',
          osVersion: BROWSER_UA,
          playDate: dateYmd,
          cinemaID: `1|0001|${cid}`,
          representationMovieCode: ''
        });

        const items = seqData?.PlaySeqs?.Items || [];
        return items
          .map((it, idx) => {
            const title = cleanMovieTitle(it.MovieNameKR);
            const startTime = normalizeTime(it.StartTime);
            if (!title || !startTime) return null;
            const endTime = normalizeTime(it.EndTime);
            const nk = normTitleKey(title);
            const metaInfo = nk ? movieMetaByNorm.get(nk) : null;
            const ageRating = normalizeAgeRating(it.ViewGradeNameKR || it.ViewGradeCode) || metaInfo?.ageRating || '';

            const screenNm = String(it.ScreenNameKR || `${it.ScreenNo || 1}관`).trim();
            const extraText = `${it.SpecialType || ''} ${it.SuperTypeNameKR || ''} ${it.FilmNameKR || ''} ${it.SoundTypeNameKR || ''}`;
            const { format, isSpecial } = detectFormat(screenNm, extraText, false);

            const seatsTotal = Number(it.TotalSeatCount);
            const seatsLeft = Number(it.BookingSeatCount);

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

// ============================================================================
// KOBIS(영화관입장권통합전산망) 실시간 상영시간표 배치 수집기 (CGV·메가박스·씨네Q·독립관)
// ============================================================================
async function openKobisSession() {
  const resp = await fetch(KOBIS_PAGE_URL, {
    method: 'GET',
    headers: {
      'User-Agent': BROWSER_UA,
      Accept: 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
      'Accept-Language': 'ko-KR,ko;q=0.9,en-US;q=0.8'
    }
  });
  if (!resp.ok) {
    throw new Error(`KOBIS 세션 페이지 HTTP ${resp.status}`);
  }

  let cookies = [];
  if (typeof resp.headers.getSetCookie === 'function') {
    cookies = resp.headers
      .getSetCookie()
      .map((c) => String(c || '').split(';')[0].trim())
      .filter(Boolean);
  }
  if (cookies.length === 0) {
    const rawSc = resp.headers.get('set-cookie') || '';
    rawSc.split(/,(?=\s*[A-Za-z0-9_.-]+=)/).forEach((part) => {
      const kv = part.split(';')[0].trim();
      if (kv) cookies.push(kv);
    });
  }
  const cookieHeader = cookies.join('; ');
  const html = await resp.text();
  const m =
    html.match(/findSchedule\.do\?CSRFToken=([A-Za-z0-9_=-]+)/) ||
    html.match(/CSRFToken=([A-Za-z0-9_=-]{16,})/) ||
    html.match(/name=["']CSRFToken["'][^>]*value=["']([A-Za-z0-9_=-]+)["']/i) ||
    html.match(/value=["']([A-Za-z0-9_=-]{16,})["'][^>]*name=["']CSRFToken["']/i);

  return {
    csrfToken: m ? m[1] : '',
    cookieHeader
  };
}

async function fetchKobisTheaterScheduleRows(theaCd, showDt, session) {
  const headers = {
    'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
    Accept: 'application/json, text/javascript, */*; q=0.01',
    'X-Requested-With': 'XMLHttpRequest',
    'User-Agent': BROWSER_UA,
    Referer: KOBIS_PAGE_URL,
    Origin: 'https://www.kobis.or.kr'
  };
  if (session.cookieHeader) {
    headers.Cookie = session.cookieHeader;
  }

  // 1차: 공식 findSchedule.do 호출
  if (session.csrfToken) {
    try {
      const url = `${KOBIS_SCHEDULE_URL}?CSRFToken=${encodeURIComponent(session.csrfToken)}`;
      const body = new URLSearchParams({ theaCd, showDt }).toString();
      const resp = await fetch(url, { method: 'POST', headers, body });
      if (resp.ok) {
        const json = await resp.json().catch(() => null);
        if (Array.isArray(json?.schedule)) {
          return json.schedule;
        }
      }
    } catch {
      // 2차 XLS JSON 엔드포인트로 폴백
    }
  }

  // 2차 폴백: findScheduleXls.do
  const xlsBody = new URLSearchParams({
    theaCd,
    showDt,
    fn_success: 'exportSurveyToExcel'
  }).toString();
  const xlsResp = await fetch(KOBIS_SCHEDULE_XLS_URL, { method: 'POST', headers, body: xlsBody });
  if (!xlsResp.ok) return [];
  const xlsJson = await xlsResp.json().catch(() => null);
  return Array.isArray(xlsJson?.rs) ? xlsJson.rs : Array.isArray(xlsJson?.schedule) ? xlsJson.schedule : [];
}

async function fetchKobisBatchShowtimes(dateYmd, batchKey) {
  const targetTheaters = KOBIS_BATCHES[String(batchKey)] || [];
  if (targetTheaters.length === 0) {
    return { theaters: [], showtimes: [] };
  }

  const showDt = dateYmd.replace(/-/g, '');
  const session = await openKobisSession();
  const theaters = targetTheaters.map((t) => ({
    id: t.id,
    name: t.name,
    brand: t.brand,
    region: '서울',
    district: t.district,
    zone: t.zone,
    url: t.url
  }));
  const showtimes = [];

  const results = await Promise.all(
    targetTheaters.map(async (th) => {
      try {
        const rows = await fetchKobisTheaterScheduleRows(th.theaCd, showDt, session);
        const isIndep = th.brand === '독립·기타';
        const local = [];

        rows.forEach((row, rIdx) => {
          const rawMovieNm = String(row.movieNm || '').trim();
          const title = cleanMovieTitle(rawMovieNm);
          if (!title) return;

          const screenNm = String(row.scrnNm || '일반관').trim();
          const { format, isSpecial } = detectFormat(screenNm, rawMovieNm, isIndep);
          const eventTags = extractEventTagsFromRawTitle(rawMovieNm);
          const rawTimes = String(row.showTm || '')
            .split(',')
            .map((x) => x.trim())
            .filter(Boolean);

          rawTimes.forEach((rawTm, tIdx) => {
            const startTime = normalizeTime(rawTm);
            if (!startTime) return;
            const mins = effectiveMinutes(startTime);
            const isLate = mins >= 22 * 60;
            const isEarly = !isLate && mins >= 360 && mins < 10 * 60 + 30;
            const tags = [];
            if (isEarly) tags.push('조조');
            if (isLate) tags.push('심야');
            eventTags.forEach((tg) => {
              if (!tags.includes(tg)) tags.push(tg);
            });

            local.push({
              id: `${dateYmd}_${th.id}_k${rIdx}_${tIdx}_${startTime}`,
              date: dateYmd,
              theaterId: th.id,
              theaterName: th.name,
              movieId: `live_mv_${title}`,
              movieTitle: title,
              time: startTime,
              endTime: null,
              ageRating: null,
              hall: screenNm,
              format,
              isSpecial,
              tags,
              cheap: isEarly || isLate,
              seatsLeft: null,
              seatsTotal: null,
              checkedAt: null
            });
          });
        });

        return local;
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
  if (!(await verifyClubAccess(request, env))) {
    return jsonResponse({ ok: false, code: 'CLUB_AUTH_REQUIRED', error: '모임 입장 확인이 필요합니다.' }, 403, {}, request);
  }
  const reqUrl = new URL(request.url);
  const dateParam = reqUrl.searchParams.get('date') || getKstTodayYmd();
  const kobisBatchParam = reqUrl.searchParams.get('kobisBatch') || '';
  const onlyLotteParam = reqUrl.searchParams.get('onlyLotte') === '1';

  if (!/^20\d{2}-\d{2}-\d{2}$/.test(dateParam)) {
    return jsonResponse({ ok: false, error: '날짜 형식은 YYYY-MM-DD 이어야 합니다.' }, 400);
  }

  const normalizedCacheUrl = new URL(reqUrl.origin + reqUrl.pathname);
  normalizedCacheUrl.searchParams.set('date', dateParam);
  if (kobisBatchParam) {
    normalizedCacheUrl.searchParams.set('kobisBatch', kobisBatchParam);
  } else if (onlyLotteParam) {
    normalizedCacheUrl.searchParams.set('onlyLotte', '1');
  }

  const cache = caches.default;
  const cacheKey = new Request(normalizedCacheUrl.toString(), { method: 'GET' });
  const cached = await cache.match(cacheKey);
  if (cached) {
    return cached;
  }

  // KOBIS 실시간 분할 배치 요청 처리 (CGV · 메가박스 · 씨네Q · 독립·예술관)
  if (kobisBatchParam) {
    if (!KOBIS_BATCHES[kobisBatchParam]) {
      return jsonResponse({ ok: false, error: '유효하지 않은 kobisBatch 번호입니다.' }, 400);
    }
    try {
      const batchVal = await fetchKobisBatchShowtimes(dateParam, kobisBatchParam);
      const showtimes = dedupShowtimes(batchVal.showtimes);
      const payload = {
        ok: true,
        date: dateParam,
        kobisBatch: Number(kobisBatchParam),
        generatedAt: new Date().toISOString(),
        source: `KOBIS_LIVE_BATCH_${kobisBatchParam}`,
        theaters: batchVal.theaters,
        movies: buildMoviesListFromShowtimes(showtimes, dateParam, null),
        showtimes
      };
      const out = jsonResponse(payload, 200, {
        'Cache-Control': `public, max-age=${KOBIS_CACHE_TTL_SECONDS}`
      });
      context.waitUntil(cache.put(cacheKey, out.clone()));
      return out;
    } catch (err) {
      return jsonResponse(
        {
          ok: false,
          date: dateParam,
          kobisBatch: Number(kobisBatchParam),
          error: String(err?.message || err || 'KOBIS 조회 실패'),
          theaters: [],
          movies: [],
          showtimes: []
        },
        502
      );
    }
  }

  // 롯데시네마 잔여석 단독 3분 주기 경량 갱신 요청 처리
  if (onlyLotteParam) {
    try {
      const checkedAt = getKstHhmm();
      const lotteVal = await fetchLotteSeoulShowtimes(dateParam, checkedAt);
      const showtimes = dedupShowtimes(lotteVal.showtimes);
      const payload = {
        ok: true,
        onlyLotte: true,
        date: dateParam,
        generatedAt: new Date().toISOString(),
        theaters: lotteVal.theaters,
        showtimes
      };
      const out = jsonResponse(payload, 200, {
        'Cache-Control': `public, max-age=${LOTTE_CACHE_TTL_SECONDS}`
      });
      context.waitUntil(cache.put(cacheKey, out.clone()));
      return out;
    } catch (err) {
      return jsonResponse({ ok: false, error: String(err?.message || err), showtimes: [] }, 502);
    }
  }

  // 기본 요청: 롯데시네마 실시간(잔여석 포함) + 정적 피드(있을 경우 즉시 통합, 없을 경우 pendingKobisBatches=[1,2,3] 반환)
  const checkedAt = getKstHhmm();
  const diagnostics = {
    lotte: { ok: false, showtimes: 0, error: '' },
    staticFeed: { ok: false, cgv: 0, megabox: 0, indep: 0, updatedAt: '', error: '' }
  };

  async function loadFeedForDate() {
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
      } catch {}
    }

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
  const rawMergedShowtimes = [];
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

  let hasCompleteStaticNonLotte = false;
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
    diagnostics.staticFeed.cgv = nonLotteShows.filter(
      (s) => String(s.theaterName || '').includes('CGV') || String(s.theaterName || '').includes('CINE de CHEF')
    ).length;
    diagnostics.staticFeed.megabox = nonLotteShows.filter((s) => String(s.theaterName || '').includes('메가박스')).length;
    diagnostics.staticFeed.indep = nonLotteShows.length - diagnostics.staticFeed.cgv - diagnostics.staticFeed.megabox;
    hasCompleteStaticNonLotte = diagnostics.staticFeed.cgv > 0 && diagnostics.staticFeed.megabox > 0;

    sf.theaters.forEach((t) => {
      if (t && t.id && t.brand !== '롯데시네마') {
        theaterMap.set(t.id, t);
      }
    });
    rawMergedShowtimes.push(...nonLotteShows);
  } else if (staticRes.status === 'rejected') {
    diagnostics.staticFeed.error = String(staticRes.reason?.message || staticRes.reason || '읽기 실패');
  }

  const showtimes = dedupShowtimes(rawMergedShowtimes);
  const theaters = Array.from(theaterMap.values());
  const pendingKobisBatches = hasCompleteStaticNonLotte ? [] : [1, 2, 3];

  const payload = {
    ok: true,
    date: dateParam,
    generatedAt: new Date().toISOString(),
    source: hasCompleteStaticNonLotte ? 'LOTTE_LIVE+STATIC_FEED' : 'LOTTE_LIVE+KOBIS_BATCHES',
    pendingKobisBatches,
    diagnostics,
    theaters,
    movies: buildMoviesListFromShowtimes(showtimes, dateParam, lotteMovieMetaByNorm),
    showtimes
  };

  const out = jsonResponse(payload, 200, {
    'Cache-Control': `public, max-age=${LOTTE_CACHE_TTL_SECONDS}`
  });
  context.waitUntil(cache.put(cacheKey, out.clone()));
  return out;
}
