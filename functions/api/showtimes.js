/**
 * 무비막이 — 서울 + 경기도 통합 실시간 상영시간표 & 사전 상영유무 스캔 API (Cloudflare Pages Functions)
 * 특징:
 *  - Cloudflare Workers 단일 요청 50 subrequest 한도를 절대 초과하지 않는 마이크로 청크 아키텍처
 *  - ?scanAvailability=1&pairs=YYYY-MM-DD:id,... : 선택한 구·시 극장의 13일 상영 유무(상영 없음 vs 미오픈) 고속 스캔
 *  - ?date=YYYY-MM-DD&theaterIds=id1,id2,...    : 선택한 지역 극장 최대 12곳씩 온디맨드 실시간 KOBIS 스트리밍
 *  - ?date=YYYY-MM-DD&onlyLotte=1&lotteScope=...: 서울·경기 롯데시네마 실시간 잔여 좌석 분할 조회
 */

const LOTTE_API_URL = 'https://www.lottecinema.co.kr/LCWS/Ticketing/TicketingData.aspx';
const KOBIS_PAGE_URL = 'https://www.kobis.or.kr/kobis/business/mast/thea/findTheaterSchedule.do';
const KOBIS_SCHEDULE_URL = 'https://www.kobis.or.kr/kobis/business/mast/thea/findSchedule.do';
const KOBIS_SCHEDULE_XLS_URL = 'https://www.kobis.or.kr/kobis/business/mast/thea/findScheduleXls.do';

const BROWSER_UA =
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';

const LOTTE_CACHE_TTL_SECONDS = 180;
const KOBIS_CACHE_TTL_SECONDS = 1500;
const DEFAULT_CLUB_TOKEN_HASH = '241b9d8896bd464447544b61c0794382bb2b21772e13e5dfd8bbe3932668fa2a';

const MASTER_THEATERS = [{"id": "s01", "theaCd": "001127", "name": "CGV 대학로", "brand": "CGV", "region": "서울", "district": "종로구", "zone": "도심·용산권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s02", "theaCd": "001099", "name": "CGV 피카디리1958", "brand": "CGV", "region": "서울", "district": "종로구", "zone": "도심·용산권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s03", "theaCd": "001083", "name": "씨네큐브 광화문", "brand": "독립·기타", "region": "서울", "district": "종로구", "zone": "도심·용산권", "url": "https://www.icinecube.com/"}, {"id": "s04", "theaCd": "001237", "name": "에무시네마", "brand": "독립·기타", "region": "서울", "district": "종로구", "zone": "도심·용산권", "url": "https://www.dtryx.com/"}, {"id": "s05", "theaCd": "001227", "name": "실버영화관", "brand": "독립·기타", "region": "서울", "district": "종로구", "zone": "도심·용산권", "url": "https://www.dtryx.com/"}, {"id": "s06", "theaCd": "001247", "name": "CGV 동대문", "brand": "CGV", "region": "서울", "district": "중구", "zone": "도심·용산권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s07", "theaCd": "001057", "name": "CGV 명동", "brand": "CGV", "region": "서울", "district": "중구", "zone": "도심·용산권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s08", "theaCd": "001102", "extraTheaCds": ["001105"], "lotteId": "1001", "lotteDiv": "1|0001", "name": "롯데시네마 에비뉴엘(명동)", "brand": "롯데시네마", "region": "서울", "district": "중구", "zone": "도심·용산권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1001"}, {"id": "s10", "theaCd": "001062", "name": "서울아트시네마", "brand": "독립·기타", "region": "서울", "district": "중구", "zone": "도심·용산권", "url": "https://www.cinematheque.seoul.kr/"}, {"id": "s12", "theaCd": "001088", "name": "CGV 용산아이파크몰", "brand": "CGV", "region": "서울", "district": "용산구", "zone": "도심·용산권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s13", "theaCd": "001208", "lotteId": "1014", "lotteDiv": "1|0001", "name": "롯데시네마 용산", "brand": "롯데시네마", "region": "서울", "district": "용산구", "zone": "도심·용산권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1014"}, {"id": "s14", "theaCd": "001123", "name": "CGV 강남", "brand": "CGV", "region": "서울", "district": "강남구", "zone": "강남·동남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s15", "theaCd": "001111", "name": "CGV 압구정", "brand": "CGV", "region": "서울", "district": "강남구", "zone": "강남·동남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s16", "theaCd": "001186", "name": "CGV 청담씨네시티", "brand": "CGV", "region": "서울", "district": "강남구", "zone": "강남·동남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s17", "theaCd": "001003", "name": "메가박스 코엑스", "brand": "메가박스", "region": "서울", "district": "강남구", "zone": "강남·동남권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1351"}, {"id": "s18", "theaCd": "001277", "lotteId": "1023", "lotteDiv": "1|0001", "name": "롯데시네마 도곡", "brand": "롯데시네마", "region": "서울", "district": "강남구", "zone": "강남·동남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1023"}, {"id": "s20", "theaCd": "001101", "name": "메가박스 강남", "brand": "메가박스", "region": "서울", "district": "서초구", "zone": "강남·동남권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1372"}, {"id": "s21", "theaCd": "001030", "name": "메가박스 센트럴", "brand": "메가박스", "region": "서울", "district": "서초구", "zone": "강남·동남권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1371"}, {"id": "s22", "theaCd": "001224", "extraTheaCds": ["001225"], "lotteId": "1016", "lotteDiv": "1|0001", "name": "롯데시네마 월드타워", "brand": "롯데시네마", "region": "서울", "district": "송파구", "zone": "강남·동남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1016"}, {"id": "s23", "theaCd": "001241", "name": "메가박스 송파파크하비오", "brand": "메가박스", "region": "서울", "district": "송파구", "zone": "강남·동남권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1381"}, {"id": "s24", "theaCd": "001230", "name": "CGV 천호", "brand": "CGV", "region": "서울", "district": "강동구", "zone": "강남·동남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s25", "theaCd": "001298", "name": "CGV 고덕강일", "brand": "CGV", "region": "서울", "district": "강동구", "zone": "강남·동남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s26", "theaCd": "001096", "lotteId": "9010", "lotteDiv": "1|0001", "name": "롯데시네마 강동", "brand": "롯데시네마", "region": "서울", "district": "강동구", "zone": "강남·동남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=9010"}, {"id": "s27", "theaCd": "001258", "name": "메가박스 강동", "brand": "메가박스", "region": "서울", "district": "강동구", "zone": "강남·동남권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1341"}, {"id": "s28", "theaCd": "001222", "name": "CGV 홍대", "brand": "CGV", "region": "서울", "district": "마포구", "zone": "홍대·서북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s29", "theaCd": "001283", "name": "CGV 연남", "brand": "CGV", "region": "서울", "district": "마포구", "zone": "홍대·서북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s30", "theaCd": "001144", "lotteId": "1005", "lotteDiv": "1|0001", "name": "롯데시네마 홍대입구", "brand": "롯데시네마", "region": "서울", "district": "마포구", "zone": "홍대·서북권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1005"}, {"id": "s31", "theaCd": "001272", "name": "메가박스 홍대", "brand": "메가박스", "region": "서울", "district": "마포구", "zone": "홍대·서북권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1212"}, {"id": "s32", "theaCd": "001267", "name": "메가박스 상암월드컵경기장", "brand": "메가박스", "region": "서울", "district": "마포구", "zone": "홍대·서북권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1211"}, {"id": "s33", "theaCd": "001146", "name": "KT&G 상상마당시네마 홍대", "brand": "독립·기타", "region": "서울", "district": "마포구", "zone": "홍대·서북권", "url": "https://www.dtryx.com/"}, {"id": "s34", "theaCd": "001193", "name": "인디스페이스", "brand": "독립·기타", "region": "서울", "district": "마포구", "zone": "홍대·서북권", "url": "https://indiespace.kr/"}, {"id": "s35", "theaCd": "001205", "name": "CGV 신촌아트레온", "brand": "CGV", "region": "서울", "district": "서대문구", "zone": "홍대·서북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s37", "theaCd": "001148", "name": "아트하우스 모모", "brand": "독립·기타", "region": "서울", "district": "서대문구", "zone": "홍대·서북권", "url": "https://www.dtryx.com/"}, {"id": "s38", "theaCd": "001282", "name": "라이카시네마", "brand": "독립·기타", "region": "서울", "district": "서대문구", "zone": "홍대·서북권", "url": "https://laikacinema.com/"}, {"id": "s39", "theaCd": "001149", "name": "필름포럼", "brand": "독립·기타", "region": "서울", "district": "서대문구", "zone": "홍대·서북권", "url": "https://www.dtryx.com/"}, {"id": "s40", "theaCd": "001106", "name": "CGV 불광", "brand": "CGV", "region": "서울", "district": "은평구", "zone": "홍대·서북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s41", "theaCd": "001239", "lotteId": "1021", "lotteDiv": "1|0001", "name": "롯데시네마 은평(롯데몰)", "brand": "롯데시네마", "region": "서울", "district": "은평구", "zone": "홍대·서북권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1021"}, {"id": "s42", "theaCd": "001158", "name": "CGV 영등포타임스퀘어", "brand": "CGV", "region": "서울", "district": "영등포구", "zone": "영등포·서남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s43", "theaCd": "001034", "name": "CGV 여의도", "brand": "CGV", "region": "서울", "district": "영등포구", "zone": "영등포·서남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s44", "theaCd": "001104", "lotteId": "1002", "lotteDiv": "1|0001", "name": "롯데시네마 영등포", "brand": "롯데시네마", "region": "서울", "district": "영등포구", "zone": "영등포·서남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1002"}, {"id": "s46", "theaCd": "001248", "name": "씨네Q 신도림", "brand": "씨네Q", "region": "서울", "district": "구로구", "zone": "영등포·서남권", "url": "https://www.cineq.co.kr/Theater/Location?TheaterCode=1001"}, {"id": "s47", "theaCd": "001217", "lotteId": "1015", "lotteDiv": "1|0001", "name": "롯데시네마 신도림", "brand": "롯데시네마", "region": "서울", "district": "구로구", "zone": "영등포·서남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1015"}, {"id": "s48", "theaCd": "001017", "name": "CGV 구로", "brand": "CGV", "region": "서울", "district": "구로구", "zone": "영등포·서남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s49", "theaCd": "001202", "lotteId": "1013", "lotteDiv": "1|0001", "name": "롯데시네마 가산디지털", "brand": "롯데시네마", "region": "서울", "district": "금천구", "zone": "영등포·서남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1013"}, {"id": "s50", "theaCd": "001226", "lotteId": "1017", "lotteDiv": "1|0001", "name": "롯데시네마 독산", "brand": "롯데시네마", "region": "서울", "district": "금천구", "zone": "영등포·서남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1017"}, {"id": "s51", "theaCd": "001188", "extraTheaCds": ["001189"], "lotteId": "1009", "lotteDiv": "1|0001", "name": "롯데시네마 김포공항", "brand": "롯데시네마", "region": "서울", "district": "강서구", "zone": "영등포·서남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1009"}, {"id": "s52", "theaCd": "001234", "lotteId": "1018", "lotteDiv": "1|0001", "name": "롯데시네마 가양", "brand": "롯데시네마", "region": "서울", "district": "강서구", "zone": "영등포·서남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1018"}, {"id": "s53", "theaCd": "001270", "name": "CGV 등촌", "brand": "CGV", "region": "서울", "district": "강서구", "zone": "영등포·서남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s54", "theaCd": "001246", "name": "메가박스 마곡", "brand": "메가박스", "region": "서울", "district": "강서구", "zone": "영등포·서남권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1572"}, {"id": "s55", "theaCd": "001228", "name": "메가박스 화곡", "brand": "메가박스", "region": "서울", "district": "강서구", "zone": "영등포·서남권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1571"}, {"id": "s56", "theaCd": "001112", "name": "메가박스 목동", "brand": "메가박스", "region": "서울", "district": "양천구", "zone": "영등포·서남권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1581"}, {"id": "s57", "theaCd": "001291", "name": "메가박스 더 부티크 목동현대백화점", "brand": "메가박스", "region": "서울", "district": "양천구", "zone": "영등포·서남권", "url": "https://www.megabox.co.kr/"}, {"id": "s58", "theaCd": "001125", "name": "메가박스 이수", "brand": "메가박스", "region": "서울", "district": "동작구", "zone": "영등포·서남권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1561"}, {"id": "s59", "theaCd": "001197", "name": "아트나인", "brand": "독립·기타", "region": "서울", "district": "동작구", "zone": "영등포·서남권", "url": "https://www.dtryx.com/"}, {"id": "s60", "theaCd": "001290", "lotteId": "1024", "lotteDiv": "1|0001", "name": "롯데시네마 신대방(구로디지털역)", "brand": "롯데시네마", "region": "서울", "district": "동작구", "zone": "영등포·서남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1024"}, {"id": "s61", "theaCd": "001198", "lotteId": "1012", "lotteDiv": "1|0001", "name": "롯데시네마 서울대입구", "brand": "롯데시네마", "region": "서울", "district": "관악구", "zone": "영등포·서남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1012"}, {"id": "s62", "theaCd": "001155", "lotteId": "1007", "lotteDiv": "1|0001", "name": "롯데시네마 신림", "brand": "롯데시네마", "region": "서울", "district": "관악구", "zone": "영등포·서남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1007"}, {"id": "s64", "theaCd": "001154", "name": "CGV 왕십리", "brand": "CGV", "region": "서울", "district": "성동구", "zone": "왕십리·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s65", "theaCd": "001016", "name": "CGV 강변", "brand": "CGV", "region": "서울", "district": "광진구", "zone": "왕십리·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s66", "theaCd": "001121", "extraTheaCds": ["001122"], "lotteId": "1004", "lotteDiv": "1|0001", "name": "롯데시네마 건대입구", "brand": "롯데시네마", "region": "서울", "district": "광진구", "zone": "왕십리·동북권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1004"}, {"id": "s67", "theaCd": "001299", "name": "메가박스 구의이스트폴", "brand": "메가박스", "region": "서울", "district": "광진구", "zone": "왕십리·동북권", "url": "https://www.megabox.co.kr/theater/time?brchNo=0090"}, {"id": "s68", "theaCd": "001268", "name": "메가박스 군자", "brand": "메가박스", "region": "서울", "district": "광진구", "zone": "왕십리·동북권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1431"}, {"id": "s69", "theaCd": "001166", "name": "KU시네마테크", "brand": "독립·기타", "region": "서울", "district": "광진구", "zone": "왕십리·동북권", "url": "https://kucinema.net/"}, {"id": "s70", "theaCd": "001164", "lotteId": "1008", "lotteDiv": "1|0001", "name": "롯데시네마 청량리", "brand": "롯데시네마", "region": "서울", "district": "동대문구", "zone": "왕십리·동북권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1008"}, {"id": "s71", "theaCd": "001236", "name": "CGV 상봉", "brand": "CGV", "region": "서울", "district": "중랑구", "zone": "왕십리·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s72", "theaCd": "001281", "lotteId": "9083", "lotteDiv": "1|0001", "name": "롯데시네마 중랑", "brand": "롯데시네마", "region": "서울", "district": "중랑구", "zone": "왕십리·동북권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=9083"}, {"id": "s73", "theaCd": "001159", "name": "메가박스 상봉", "brand": "메가박스", "region": "서울", "district": "중랑구", "zone": "왕십리·동북권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1311"}, {"id": "s74", "theaCd": "001271", "name": "CGV 성신여대입구", "brand": "CGV", "region": "서울", "district": "성북구", "zone": "왕십리·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s75", "theaCd": "001098", "name": "아리랑시네센터", "brand": "독립·기타", "region": "서울", "district": "성북구", "zone": "왕십리·동북권", "url": "https://cine.arirang.go.kr/"}, {"id": "s76", "theaCd": "001124", "name": "CGV 미아", "brand": "CGV", "region": "서울", "district": "강북구", "zone": "왕십리·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s77", "theaCd": "001257", "name": "CGV 수유", "brand": "CGV", "region": "서울", "district": "강북구", "zone": "왕십리·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s78", "theaCd": "001244", "lotteId": "1022", "lotteDiv": "1|0001", "name": "롯데시네마 수유", "brand": "롯데시네마", "region": "서울", "district": "강북구", "zone": "왕십리·동북권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1022"}, {"id": "s79", "theaCd": "001289", "name": "CGV 방학", "brand": "CGV", "region": "서울", "district": "도봉구", "zone": "왕십리·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s80", "theaCd": "001203", "name": "CGV 중계", "brand": "CGV", "region": "서울", "district": "노원구", "zone": "왕십리·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s81", "theaCd": "001109", "lotteId": "1003", "lotteDiv": "1|0001", "name": "롯데시네마 노원", "brand": "롯데시네마", "region": "서울", "district": "노원구", "zone": "왕십리·동북권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1003"}, {"id": "s82", "theaCd": "001235", "lotteId": "1019", "lotteDiv": "1|0001", "name": "롯데시네마 수락산", "brand": "롯데시네마", "region": "서울", "district": "노원구", "zone": "왕십리·동북권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1019"}, {"id": "s83", "theaCd": "001240", "name": "더숲 아트시네마", "brand": "독립·기타", "region": "서울", "district": "노원구", "zone": "왕십리·동북권", "url": "https://www.forest6.co.kr/"}, {"id": "s88", "theaCd": "001245", "name": "CINE de CHEF 용산아이파크몰", "brand": "CGV", "region": "서울", "district": "용산구", "zone": "도심·용산권", "url": "https://cgv.co.kr/cnm/movieBook/cinema?siteNo=0013"}, {"id": "s87", "theaCd": "001128", "name": "CINE de CHEF 압구정", "brand": "CGV", "region": "서울", "district": "강남구", "zone": "강남·동남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s86", "theaCd": "001284", "name": "CGV Salon 서초", "brand": "CGV", "region": "서울", "district": "서초구", "zone": "강남·동남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s85", "theaCd": "001251", "name": "CGV 건대입구", "brand": "CGV", "region": "서울", "district": "광진구", "zone": "왕십리·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "s89", "theaCd": "001243", "name": "메가박스 창동", "brand": "메가박스", "region": "서울", "district": "도봉구", "zone": "왕십리·동북권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "s90", "theaCd": "001103", "name": "허리우드클래식", "brand": "독립·기타", "region": "서울", "district": "종로구", "zone": "도심·용산권", "url": "https://www.dtryx.com/"}, {"id": "s91", "theaCd": "001300", "name": "서울영화센터", "brand": "독립·기타", "region": "서울", "district": "중구", "zone": "도심·용산권", "url": "https://www.kobis.or.kr/"}, {"id": "s92", "theaCd": "001242", "name": "픽처하우스", "brand": "독립·기타", "region": "서울", "district": "강남구", "zone": "강남·동남권", "url": "https://www.dtryx.com/"}, {"id": "s93", "theaCd": "001301", "name": "모노플렉스 강남", "brand": "독립·기타", "region": "서울", "district": "강남구", "zone": "강남·동남권", "url": "https://www.monoplex.com/"}, {"id": "s95", "theaCd": "001126", "name": "잠실자동차극장", "brand": "독립·기타", "region": "서울", "district": "송파구", "zone": "강남·동남권", "url": "http://www.jamsilmovie.com/"}, {"id": "s94", "theaCd": "001297", "name": "베스트슬립 시네마 앳 라이즈", "brand": "독립·기타", "region": "서울", "district": "마포구", "zone": "홍대·서북권", "url": "https://www.dtryx.com/"}, {"id": "g001", "theaCd": "002247", "name": "1939시네마", "brand": "독립·기타", "region": "경기", "district": "가평군", "zone": "하남·남양주·동북권", "url": "https://www.dtryx.com/"}, {"id": "g002", "theaCd": "002283", "name": "조종시네마", "brand": "독립·기타", "region": "경기", "district": "가평군", "zone": "하남·남양주·동북권", "url": "https://www.dtryx.com/"}, {"id": "g003", "theaCd": "002291", "name": "글로스터 호텔 킨텍스 x 모노플렉스", "brand": "독립·기타", "region": "경기", "district": "고양시", "zone": "고양·파주·김포권", "url": "https://www.dtryx.com/"}, {"id": "g004", "theaCd": "002059", "lotteId": "9095", "lotteDiv": "1|0002", "name": "롯데시네마 라페스타(일산)", "brand": "롯데시네마", "region": "경기", "district": "고양시", "zone": "고양·파주·김포권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=9095"}, {"id": "g005", "theaCd": "002229", "name": "메가박스 고양스타필드", "brand": "메가박스", "region": "경기", "district": "고양시", "zone": "고양·파주·김포권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g006", "theaCd": "002222", "name": "메가박스 백석벨라시타", "brand": "메가박스", "region": "경기", "district": "고양시", "zone": "고양·파주·김포권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g007", "theaCd": "002180", "name": "메가박스 킨텍스", "brand": "메가박스", "region": "경기", "district": "고양시", "zone": "고양·파주·김포권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g008", "theaCd": "002296", "name": "CGV 고양백석", "brand": "CGV", "region": "경기", "district": "고양시", "zone": "고양·파주·김포권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g009", "theaCd": "002261", "name": "CGV 고양행신", "brand": "CGV", "region": "경기", "district": "고양시", "zone": "고양·파주·김포권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g010", "theaCd": "002126", "name": "CGV 일산", "brand": "CGV", "region": "경기", "district": "고양시", "zone": "고양·파주·김포권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g011", "theaCd": "002209", "name": "CGV 화정", "brand": "CGV", "region": "경기", "district": "고양시", "zone": "고양·파주·김포권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g012", "theaCd": "002063", "lotteId": "9132", "lotteDiv": "1|0002", "name": "롯데시네마 광명", "brand": "롯데시네마", "region": "경기", "district": "광명시", "zone": "부천·안양·서남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=9132"}, {"id": "g013", "theaCd": "002050", "lotteId": "3025", "lotteDiv": "1|0002", "name": "롯데시네마 광명아울렛", "brand": "롯데시네마", "region": "경기", "district": "광명시", "zone": "부천·안양·서남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3025"}, {"id": "g014", "theaCd": "002289", "name": "메가박스 광명소하", "brand": "메가박스", "region": "경기", "district": "광명시", "zone": "부천·안양·서남권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g015", "theaCd": "002281", "name": "메가박스 광명AK플라자", "brand": "메가박스", "region": "경기", "district": "광명시", "zone": "부천·안양·서남권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g016", "theaCd": "002287", "name": "CGV 광명역", "brand": "CGV", "region": "경기", "district": "광명시", "zone": "부천·안양·서남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g017", "theaCd": "002312", "name": "멜리에스 빈티지 시네마", "brand": "독립·기타", "region": "경기", "district": "광주시", "zone": "성남·용인·수원권", "url": "https://www.dtryx.com/"}, {"id": "g018", "theaCd": "002231", "name": "CGV 경기광주", "brand": "CGV", "region": "경기", "district": "광주시", "zone": "성남·용인·수원권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g019", "theaCd": "002055", "lotteId": "3026", "lotteDiv": "1|0002", "name": "롯데시네마 구리아울렛", "brand": "롯데시네마", "region": "경기", "district": "구리시", "zone": "하남·남양주·동북권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3026"}, {"id": "g020", "theaCd": "002220", "name": "CGV 구리", "brand": "CGV", "region": "경기", "district": "구리시", "zone": "하남·남양주·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g021", "theaCd": "002300", "name": "CGV 구리갈매", "brand": "CGV", "region": "경기", "district": "구리시", "zone": "하남·남양주·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g022", "theaCd": "002216", "lotteId": "3031", "lotteDiv": "1|0002", "name": "롯데시네마 산본피트인", "brand": "롯데시네마", "region": "경기", "district": "군포시", "zone": "부천·안양·서남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3031"}, {"id": "g023", "theaCd": "002290", "name": "메가박스 금정AK플라자", "brand": "메가박스", "region": "경기", "district": "군포시", "zone": "부천·안양·서남권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g024", "theaCd": "002240", "name": "메가박스 김포한강신도시", "brand": "메가박스", "region": "경기", "district": "김포시", "zone": "고양·파주·김포권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g025", "theaCd": "002304", "name": "포포시네마", "brand": "독립·기타", "region": "경기", "district": "김포시", "zone": "고양·파주·김포권", "url": "https://www.dtryx.com/"}, {"id": "g026", "theaCd": "002273", "name": "CGV 김포", "brand": "CGV", "region": "경기", "district": "김포시", "zone": "고양·파주·김포권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g027", "theaCd": "002048", "name": "CGV 김포운양", "brand": "CGV", "region": "경기", "district": "김포시", "zone": "고양·파주·김포권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g028", "theaCd": "002041", "name": "CGV 김포한강", "brand": "CGV", "region": "경기", "district": "김포시", "zone": "고양·파주·김포권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g030", "theaCd": "002272", "lotteId": "3046", "lotteDiv": "1|0002", "name": "롯데시네마 별내", "brand": "롯데시네마", "region": "경기", "district": "남양주시", "zone": "하남·남양주·동북권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3046"}, {"id": "g031", "theaCd": "002184", "lotteId": "3010", "lotteDiv": "1|0002", "name": "롯데시네마 진접", "brand": "롯데시네마", "region": "경기", "district": "남양주시", "zone": "하남·남양주·동북권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3010"}, {"id": "g032", "theaCd": "002269", "name": "메가박스 남양주현대아울렛 스페이스원", "brand": "메가박스", "region": "경기", "district": "남양주시", "zone": "하남·남양주·동북권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g033", "theaCd": "002054", "name": "메가박스 별내", "brand": "메가박스", "region": "경기", "district": "남양주시", "zone": "하남·남양주·동북권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g034", "theaCd": "002122", "name": "메가박스 평내호평역", "brand": "메가박스", "region": "경기", "district": "남양주시", "zone": "하남·남양주·동북권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g035", "theaCd": "002308", "name": "씨네Q 남양주다산점", "brand": "씨네Q", "region": "경기", "district": "남양주시", "zone": "하남·남양주·동북권", "url": "https://www.cineq.co.kr/"}, {"id": "g036", "theaCd": "002297", "name": "CGV 남양주 화도", "brand": "CGV", "region": "경기", "district": "남양주시", "zone": "하남·남양주·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g037", "theaCd": "002292", "name": "CGV 다산", "brand": "CGV", "region": "경기", "district": "남양주시", "zone": "하남·남양주·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g038", "theaCd": "002074", "name": "동광극장(구 문화극장3관)", "brand": "독립·기타", "region": "경기", "district": "동두천시", "zone": "하남·남양주·동북권", "url": "https://www.dtryx.com/"}, {"id": "g039", "theaCd": "002073", "name": "문화극장 1관", "brand": "독립·기타", "region": "경기", "district": "동두천시", "zone": "하남·남양주·동북권", "url": "https://www.dtryx.com/"}, {"id": "g040", "theaCd": "002286", "name": "문화극장 2관", "brand": "독립·기타", "region": "경기", "district": "동두천시", "zone": "하남·남양주·동북권", "url": "https://www.dtryx.com/"}, {"id": "g041", "theaCd": "002301", "name": "CGV 동두천", "brand": "CGV", "region": "경기", "district": "동두천시", "zone": "하남·남양주·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g042", "theaCd": "002187", "lotteId": "3011", "lotteDiv": "1|0002", "name": "롯데시네마 부천(신중동역)", "brand": "롯데시네마", "region": "경기", "district": "부천시", "zone": "부천·안양·서남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3011"}, {"id": "g043", "theaCd": "002252", "name": "메가박스 부천스타필드시티", "brand": "메가박스", "region": "경기", "district": "부천시", "zone": "부천·안양·서남권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g044", "theaCd": "002057", "name": "CGV 부천", "brand": "CGV", "region": "경기", "district": "부천시", "zone": "부천·안양·서남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g045", "theaCd": "002045", "name": "CGV 부천역", "brand": "CGV", "region": "경기", "district": "부천시", "zone": "부천·안양·서남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g046", "theaCd": "002258", "name": "CGV 부천옥길", "brand": "CGV", "region": "경기", "district": "부천시", "zone": "부천·안양·서남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g047", "theaCd": "002150", "name": "CGV 소풍", "brand": "CGV", "region": "경기", "district": "부천시", "zone": "부천·안양·서남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g048", "theaCd": "002113", "name": "CGV 역곡", "brand": "CGV", "region": "경기", "district": "부천시", "zone": "부천·안양·서남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g049", "theaCd": "002244", "lotteId": "3041", "lotteDiv": "1|0002", "name": "롯데시네마 성남중앙", "brand": "롯데시네마", "region": "경기", "district": "성남시", "zone": "성남·용인·수원권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3041"}, {"id": "g050", "theaCd": "002230", "lotteId": "3037", "lotteDiv": "1|0002", "name": "롯데시네마 위례", "brand": "롯데시네마", "region": "경기", "district": "성남시", "zone": "성남·용인·수원권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3037"}, {"id": "g051", "theaCd": "002213", "lotteId": "3047", "lotteDiv": "1|0002", "name": "롯데시네마 판교", "brand": "롯데시네마", "region": "경기", "district": "성남시", "zone": "성남·용인·수원권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3047"}, {"id": "g052", "theaCd": "002102", "name": "메가박스 분당", "brand": "메가박스", "region": "경기", "district": "성남시", "zone": "성남·용인·수원권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g053", "theaCd": "002112", "name": "메가박스 성남모란", "brand": "메가박스", "region": "경기", "district": "성남시", "zone": "성남·용인·수원권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g054", "theaCd": "002047", "name": "CGV 서현", "brand": "CGV", "region": "경기", "district": "성남시", "zone": "성남·용인·수원권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g055", "theaCd": "002011", "name": "CGV 야탑", "brand": "CGV", "region": "경기", "district": "성남시", "zone": "성남·용인·수원권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g056", "theaCd": "002010", "name": "CGV 오리", "brand": "CGV", "region": "경기", "district": "성남시", "zone": "성남·용인·수원권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g057", "theaCd": "002085", "lotteId": "3030", "lotteDiv": "1|0002", "name": "롯데시네마 광교", "brand": "롯데시네마", "region": "경기", "district": "수원시", "zone": "성남·용인·수원권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3030"}, {"id": "g058", "theaCd": "002264", "lotteId": "9130", "lotteDiv": "1|0002", "name": "롯데시네마 북수원", "brand": "롯데시네마", "region": "경기", "district": "수원시", "zone": "성남·용인·수원권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=9130"}, {"id": "g059", "theaCd": "002249", "lotteId": "3043", "lotteDiv": "1|0002", "name": "롯데시네마 서수원", "brand": "롯데시네마", "region": "경기", "district": "수원시", "zone": "성남·용인·수원권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3043"}, {"id": "g060", "theaCd": "002049", "lotteId": "3024", "lotteDiv": "1|0002", "name": "롯데시네마 수원", "brand": "롯데시네마", "region": "경기", "district": "수원시", "zone": "성남·용인·수원권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3024"}, {"id": "g061", "theaCd": "002007", "name": "메가박스 수원", "brand": "메가박스", "region": "경기", "district": "수원시", "zone": "성남·용인·수원권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g062", "theaCd": "002037", "name": "메가박스 수원남문", "brand": "메가박스", "region": "경기", "district": "수원시", "zone": "성남·용인·수원권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g063", "theaCd": "002309", "name": "메가박스 수원스타필드", "brand": "메가박스", "region": "경기", "district": "수원시", "zone": "성남·용인·수원권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g064", "theaCd": "002306", "name": "메가박스 수원인계", "brand": "메가박스", "region": "경기", "district": "수원시", "zone": "성남·용인·수원권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g065", "theaCd": "002303", "name": "메가박스 수원AK플라자", "brand": "메가박스", "region": "경기", "district": "수원시", "zone": "성남·용인·수원권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g066", "theaCd": "002259", "name": "CGV 광교", "brand": "CGV", "region": "경기", "district": "수원시", "zone": "성남·용인·수원권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g067", "theaCd": "002116", "name": "CGV 동수원", "brand": "CGV", "region": "경기", "district": "수원시", "zone": "성남·용인·수원권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g068", "theaCd": "002182", "lotteId": "9088", "lotteDiv": "1|0002", "name": "롯데시네마 시화", "brand": "롯데시네마", "region": "경기", "district": "시흥시", "zone": "부천·안양·서남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=9088"}, {"id": "g069", "theaCd": "002282", "lotteId": "3049", "lotteDiv": "1|0002", "name": "롯데시네마 시흥장현", "brand": "롯데시네마", "region": "경기", "district": "시흥시", "zone": "부천·안양·서남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3049"}, {"id": "g070", "theaCd": "002228", "name": "메가박스 시흥배곧", "brand": "메가박스", "region": "경기", "district": "시흥시", "zone": "부천·안양·서남권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g071", "theaCd": "002265", "name": "메가박스 시흥정왕", "brand": "메가박스", "region": "경기", "district": "시흥시", "zone": "부천·안양·서남권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g072", "theaCd": "002233", "name": "CGV 배곧", "brand": "CGV", "region": "경기", "district": "시흥시", "zone": "부천·안양·서남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g073", "theaCd": "002124", "lotteId": "3012", "lotteDiv": "1|0002", "name": "롯데시네마 센트럴락(안산)", "brand": "롯데시네마", "region": "경기", "district": "안산시", "zone": "부천·안양·서남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3012"}, {"id": "g074", "theaCd": "002106", "extraTheaCds": ["002107"], "lotteId": "3004", "lotteDiv": "1|0002", "name": "롯데시네마 안산", "brand": "롯데시네마", "region": "경기", "district": "안산시", "zone": "부천·안양·서남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3004"}, {"id": "g075", "theaCd": "002068", "lotteId": "3028", "lotteDiv": "1|0002", "name": "롯데시네마 안산고잔", "brand": "롯데시네마", "region": "경기", "district": "안산시", "zone": "부천·안양·서남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3028"}, {"id": "g076", "theaCd": "002087", "name": "메가박스 안산중앙", "brand": "메가박스", "region": "경기", "district": "안산시", "zone": "부천·안양·서남권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g077", "theaCd": "002211", "name": "명화극장", "brand": "독립·기타", "region": "경기", "district": "안산시", "zone": "부천·안양·서남권", "url": "https://www.dtryx.com/"}, {"id": "g078", "theaCd": "002118", "name": "CGV 안산", "brand": "CGV", "region": "경기", "district": "안산시", "zone": "부천·안양·서남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g079", "theaCd": "001207", "lotteId": "9106", "lotteDiv": "1|0002", "name": "롯데시네마 안성", "brand": "롯데시네마", "region": "경기", "district": "안성시", "zone": "화성·평택·남부권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=9106"}, {"id": "g080", "theaCd": "002268", "name": "메가박스 안성스타필드", "brand": "메가박스", "region": "경기", "district": "안성시", "zone": "화성·평택·남부권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g081", "theaCd": "002236", "name": "CGV 안성", "brand": "CGV", "region": "경기", "district": "안성시", "zone": "화성·평택·남부권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g082", "theaCd": "002217", "lotteId": "3032", "lotteDiv": "1|0002", "name": "롯데시네마 안양일번가", "brand": "롯데시네마", "region": "경기", "district": "안양시", "zone": "부천·안양·서남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3032"}, {"id": "g083", "theaCd": "002204", "extraTheaCds": ["002205"], "lotteId": "3018", "lotteDiv": "1|0002", "name": "롯데시네마 평촌(범계역)", "brand": "롯데시네마", "region": "경기", "district": "안양시", "zone": "부천·안양·서남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3018"}, {"id": "g084", "theaCd": "002214", "name": "CGV 범계", "brand": "CGV", "region": "경기", "district": "안양시", "zone": "부천·안양·서남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g085", "theaCd": "002179", "name": "CGV 평촌", "brand": "CGV", "region": "경기", "district": "안양시", "zone": "부천·안양·서남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g086", "theaCd": "002257", "name": "장흥자동차극장", "brand": "독립·기타", "region": "경기", "district": "양주시", "zone": "하남·남양주·동북권", "url": "https://www.dtryx.com/"}, {"id": "g087", "theaCd": "002260", "name": "CGV 양주옥정", "brand": "CGV", "region": "경기", "district": "양주시", "zone": "하남·남양주·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g088", "theaCd": "002189", "name": "양평시네마", "brand": "독립·기타", "region": "경기", "district": "양평군", "zone": "하남·남양주·동북권", "url": "https://www.dtryx.com/"}, {"id": "g089", "theaCd": "002310", "name": "메가박스 동탄역점", "brand": "메가박스", "region": "경기", "district": "화성시", "zone": "화성·평택·남부권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g090", "theaCd": "002253", "name": "CGV 오산중앙", "brand": "CGV", "region": "경기", "district": "오산시", "zone": "화성·평택·남부권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g091", "theaCd": "002251", "lotteId": "3044", "lotteDiv": "1|0002", "name": "롯데시네마 수지", "brand": "롯데시네마", "region": "경기", "district": "용인시", "zone": "성남·용인·수원권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3044"}, {"id": "g092", "theaCd": "002238", "lotteId": "3039", "lotteDiv": "1|0002", "name": "롯데시네마 용인기흥", "brand": "롯데시네마", "region": "경기", "district": "용인시", "zone": "성남·용인·수원권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3039"}, {"id": "g093", "theaCd": "002246", "lotteId": "3040", "lotteDiv": "1|0002", "name": "롯데시네마 용인역북", "brand": "롯데시네마", "region": "경기", "district": "용인시", "zone": "성남·용인·수원권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3040"}, {"id": "g094", "theaCd": "002262", "name": "메가박스 용인기흥", "brand": "메가박스", "region": "경기", "district": "용인시", "zone": "성남·용인·수원권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g095", "theaCd": "002245", "name": "메가박스 용인테크노밸리", "brand": "메가박스", "region": "경기", "district": "용인시", "zone": "성남·용인·수원권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g096", "theaCd": "002237", "name": "씨네Q 광교상현", "brand": "씨네Q", "region": "경기", "district": "용인시", "zone": "성남·용인·수원권", "url": "https://www.cineq.co.kr/"}, {"id": "g097", "theaCd": "002241", "name": "한국민속촌 자동차극장", "brand": "독립·기타", "region": "경기", "district": "용인시", "zone": "성남·용인·수원권", "url": "https://www.dtryx.com/"}, {"id": "g098", "theaCd": "002279", "name": "CGV 기흥", "brand": "CGV", "region": "경기", "district": "용인시", "zone": "성남·용인·수원권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g099", "theaCd": "002188", "name": "CGV 동백", "brand": "CGV", "region": "경기", "district": "용인시", "zone": "성남·용인·수원권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g100", "theaCd": "002125", "name": "CGV 신세계경기", "brand": "CGV", "region": "경기", "district": "용인시", "zone": "성남·용인·수원권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g101", "theaCd": "002232", "name": "CGV 용인", "brand": "CGV", "region": "경기", "district": "용인시", "zone": "성남·용인·수원권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g102", "theaCd": "002294", "name": "CGV DRIVE IN 용인크랙사이드", "brand": "CGV", "region": "경기", "district": "용인시", "zone": "성남·용인·수원권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g103", "theaCd": "002221", "lotteId": "3033", "lotteDiv": "1|0002", "name": "롯데시네마 의정부민락", "brand": "롯데시네마", "region": "경기", "district": "의정부시", "zone": "하남·남양주·동북권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3033"}, {"id": "g104", "theaCd": "002218", "name": "메가박스 의정부민락", "brand": "메가박스", "region": "경기", "district": "의정부시", "zone": "하남·남양주·동북권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g105", "theaCd": "001192", "name": "CGV 의정부", "brand": "CGV", "region": "경기", "district": "의정부시", "zone": "하남·남양주·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g106", "theaCd": "002061", "name": "CGV 이천", "brand": "CGV", "region": "경기", "district": "이천시", "zone": "성남·용인·수원권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g107", "theaCd": "002302", "lotteId": "9113", "lotteDiv": "1|0002", "name": "롯데시네마 파주롯데아울렛", "brand": "롯데시네마", "region": "경기", "district": "파주시", "zone": "고양·파주·김포권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=9113"}, {"id": "g108", "theaCd": "002266", "lotteId": "9126", "lotteDiv": "1|0002", "name": "롯데시네마 파주야당", "brand": "롯데시네마", "region": "경기", "district": "파주시", "zone": "고양·파주·김포권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=9126"}, {"id": "g109", "theaCd": "002225", "lotteId": "3034", "lotteDiv": "1|0002", "name": "롯데시네마 파주운정", "brand": "롯데시네마", "region": "경기", "district": "파주시", "zone": "고양·파주·김포권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3034"}, {"id": "g110", "theaCd": "002052", "name": "메가박스 파주금촌", "brand": "메가박스", "region": "경기", "district": "파주시", "zone": "고양·파주·김포권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g111", "theaCd": "002226", "name": "메가박스 파주운정", "brand": "메가박스", "region": "경기", "district": "파주시", "zone": "고양·파주·김포권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g112", "theaCd": "001280", "name": "밀크북 바이 모노플렉스", "brand": "독립·기타", "region": "경기", "district": "파주시", "zone": "고양·파주·김포권", "url": "https://www.dtryx.com/"}, {"id": "g113", "theaCd": "002149", "name": "자유로자동차극장", "brand": "독립·기타", "region": "경기", "district": "파주시", "zone": "고양·파주·김포권", "url": "https://www.dtryx.com/"}, {"id": "g114", "theaCd": "002254", "name": "퍼스트가든 자동차극장", "brand": "독립·기타", "region": "경기", "district": "파주시", "zone": "고양·파주·김포권", "url": "https://www.dtryx.com/"}, {"id": "g115", "theaCd": "002219", "name": "헤이리시네마", "brand": "독립·기타", "region": "경기", "district": "파주시", "zone": "고양·파주·김포권", "url": "https://www.dtryx.com/"}, {"id": "g116", "theaCd": "002046", "name": "CGV 파주문산", "brand": "CGV", "region": "경기", "district": "파주시", "zone": "고양·파주·김포권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g117", "theaCd": "002313", "name": "CGV 파주운정", "brand": "CGV", "region": "경기", "district": "파주시", "zone": "고양·파주·김포권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g118", "theaCd": "002175", "lotteId": "3029", "lotteDiv": "1|0002", "name": "롯데시네마 송탄", "brand": "롯데시네마", "region": "경기", "district": "평택시", "zone": "화성·평택·남부권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3029"}, {"id": "g119", "theaCd": "002042", "name": "메가박스 평택비전", "brand": "메가박스", "region": "경기", "district": "평택시", "zone": "화성·평택·남부권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g120", "theaCd": "002140", "name": "평택호자동차극장", "brand": "독립·기타", "region": "경기", "district": "평택시", "zone": "화성·평택·남부권", "url": "https://www.dtryx.com/"}, {"id": "g121", "theaCd": "002176", "name": "CGV 평택", "brand": "CGV", "region": "경기", "district": "평택시", "zone": "화성·평택·남부권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g122", "theaCd": "002284", "name": "CGV 평택고덕", "brand": "CGV", "region": "경기", "district": "평택시", "zone": "화성·평택·남부권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g123", "theaCd": "002200", "name": "CGV 평택소사", "brand": "CGV", "region": "경기", "district": "평택시", "zone": "화성·평택·남부권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g124", "theaCd": "002154", "name": "광릉수목원자동차극장", "brand": "독립·기타", "region": "경기", "district": "포천시", "zone": "하남·남양주·동북권", "url": "https://www.dtryx.com/"}, {"id": "g125", "theaCd": "002248", "name": "포천자동차극장", "brand": "독립·기타", "region": "경기", "district": "포천시", "zone": "하남·남양주·동북권", "url": "https://www.dtryx.com/"}, {"id": "g126", "theaCd": "002255", "name": "포천클라우드시네마", "brand": "독립·기타", "region": "경기", "district": "포천시", "zone": "하남·남양주·동북권", "url": "https://www.dtryx.com/"}, {"id": "g127", "theaCd": "002263", "name": "CGV 포천", "brand": "CGV", "region": "경기", "district": "포천시", "zone": "하남·남양주·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g128", "theaCd": "002275", "lotteId": "9129", "lotteDiv": "1|0002", "name": "롯데시네마 하남미사", "brand": "롯데시네마", "region": "경기", "district": "하남시", "zone": "하남·남양주·동북권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=9129"}, {"id": "g129", "theaCd": "002235", "name": "메가박스 미사강변", "brand": "메가박스", "region": "경기", "district": "하남시", "zone": "하남·남양주·동북권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g130", "theaCd": "002223", "name": "메가박스 하남스타필드", "brand": "메가박스", "region": "경기", "district": "하남시", "zone": "하남·남양주·동북권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g131", "theaCd": "002243", "name": "CGV 스타필드시티위례", "brand": "CGV", "region": "경기", "district": "하남시", "zone": "하남·남양주·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g132", "theaCd": "002270", "name": "CGV 하남미사", "brand": "CGV", "region": "경기", "district": "하남시", "zone": "하남·남양주·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g133", "theaCd": "002276", "extraTheaCds": ["002277"], "lotteId": "3048", "lotteDiv": "1|0002", "name": "롯데시네마 동탄", "brand": "롯데시네마", "region": "경기", "district": "화성시", "zone": "화성·평택·남부권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3048"}, {"id": "g134", "theaCd": "002119", "lotteId": "3017", "lotteDiv": "1|0002", "name": "롯데시네마 병점", "brand": "롯데시네마", "region": "경기", "district": "화성시", "zone": "화성·평택·남부권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3017"}, {"id": "g135", "theaCd": "002224", "lotteId": "3036", "lotteDiv": "1|0002", "name": "롯데시네마 향남", "brand": "롯데시네마", "region": "경기", "district": "화성시", "zone": "화성·평택·남부권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3036"}, {"id": "g136", "theaCd": "002072", "name": "메가박스 동탄", "brand": "메가박스", "region": "경기", "district": "화성시", "zone": "화성·평택·남부권", "url": "https://www.megabox.co.kr/theater/time"}, {"id": "g137", "theaCd": "002305", "name": "씨네Q 동탄", "brand": "씨네Q", "region": "경기", "district": "화성시", "zone": "화성·평택·남부권", "url": "https://www.cineq.co.kr/"}, {"id": "g138", "theaCd": "002285", "name": "안영채 X 모노플렉스", "brand": "독립·기타", "region": "경기", "district": "화성시", "zone": "화성·평택·남부권", "url": "https://www.dtryx.com/"}, {"id": "g139", "theaCd": "002293", "name": "화성시 작은영화관", "brand": "독립·기타", "region": "경기", "district": "화성시", "zone": "화성·평택·남부권", "url": "https://www.dtryx.com/"}, {"id": "g140", "theaCd": "002185", "name": "CGV 동탄", "brand": "CGV", "region": "경기", "district": "화성시", "zone": "화성·평택·남부권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g141", "theaCd": "002299", "name": "CGV 동탄그랑파사쥬", "brand": "CGV", "region": "경기", "district": "화성시", "zone": "화성·평택·남부권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g142", "theaCd": "002234", "name": "CGV 동탄역", "brand": "CGV", "region": "경기", "district": "화성시", "zone": "화성·평택·남부권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g143", "theaCd": "002256", "name": "CGV 동탄호수공원", "brand": "CGV", "region": "경기", "district": "화성시", "zone": "화성·평택·남부권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g144", "theaCd": "002250", "name": "CGV 화성봉담", "brand": "CGV", "region": "경기", "district": "화성시", "zone": "화성·평택·남부권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"}, {"id": "g145", "theaCd": "", "lotteId": "9100", "lotteDiv": "1|0002", "name": "롯데시네마 인덕원", "brand": "롯데시네마", "region": "경기", "district": "안양시", "zone": "부천·안양·서남권", "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=9100"}];
const THEATER_BY_ID = new Map(MASTER_THEATERS.map((t) => [t.id, t]));
const LOTTE_THEATERS_SEOUL = MASTER_THEATERS.filter((t) => t.brand === '롯데시네마' && t.lotteDiv === '1|0001');
const LOTTE_THEATERS_GG = MASTER_THEATERS.filter((t) => t.brand === '롯데시네마' && t.lotteDiv === '1|0002');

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

function wrapEdgeCachedForClient(cachedResp, request) {
  return new Response(cachedResp.body, {
    status: cachedResp.status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'private, no-store, max-age=0',
      ...buildCorsHeaders(request)
    }
  });
}

function storeEdgeCacheAndRespondPrivate(context, cache, cacheKey, payload, ttlSeconds, request) {
  const serialized = JSON.stringify(payload);
  const edgeResp = new Response(serialized, {
    status: 200,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': `public, max-age=${ttlSeconds}`
    }
  });
  context.waitUntil(cache.put(cacheKey, edgeResp));
  return new Response(serialized, {
    status: 200,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'private, no-store, max-age=0',
      ...buildCorsHeaders(request)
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
    s.includes('DOLBY VISION') ||
    s.includes('DOLBYVISION') ||
    /\bDVA\b/.test(s) ||
    s.includes('돌비시네마') ||
    s.includes('돌비 시네마') ||
    s.includes('돌비비전') ||
    s.includes('돌비 비전')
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
    s.includes('샤롯데') || s.includes('CHARLOTTE') || s.includes('부티크') || s.includes('씨네컴포트') ||
    s.includes('리클라이너') || s.includes('스위트') || s.includes('CINE DE CHEF') || s.includes('씨네드쉐프') ||
    s.includes('TEMPUR') || s.includes('템퍼') || s.includes('GOLD CLASS') || s.includes('골드클래스') ||
    s.includes('PRIVATE BOX') || s.includes('PREMIUM') || s.includes('SALON')
  ) {
    return { format: '프리미엄관', isSpecial: true };
  }
  if (isIndepBrand || s.includes('아르떼') || s.includes('아트하우스') || s.includes('필름소사이어티') || s.includes('아트나인')) {
    return { format: '아트하우스·독립영화관', isSpecial: true };
  }
  return { format: '2D', isSpecial: false };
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

// 롯데시네마 실시간 조회 (단일 호출당 최대 23개 지점으로 제한하여 Cloudflare 50 subrequest 안전 보장)
async function fetchLotteBatchShowtimes(dateYmd, checkedAt, targetLotteTheaters) {
  const targets = (targetLotteTheaters || []).filter((t) => t && t.lotteId && t.lotteDiv).slice(0, 23);
  if (targets.length === 0) {
    return { theaters: [], respondedTheaterIds: [], activeTheaterIds: [], showtimes: [], movieMetaByNorm: new Map() };
  }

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

  const showtimes = [];
  const respondedTheaterIds = [];
  const activeTheaterIds = [];
  const results = await Promise.all(
    targets.map(async (th) => {
      try {
        const seqData = await postLotte({
          MethodName: 'GetPlaySequence',
          channelType: 'HO',
          osType: 'W',
          osVersion: BROWSER_UA,
          playDate: dateYmd,
          cinemaID: `${th.lotteDiv}|${th.lotteId}`,
          representationMovieCode: ''
        });

        if (!seqData || !seqData.PlaySeqs || !Array.isArray(seqData.PlaySeqs.Items)) {
          return { id: th.id, ok: false, items: [] };
        }
        const items = seqData.PlaySeqs.Items;
        const parsedItems = items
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
              id: `${dateYmd}_${th.id}_${it.ScreenID || idx}_${it.PlaySequence || idx}_${startTime}`,
              date: dateYmd,
              theaterId: th.id,
              theaterName: th.name,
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
        return { id: th.id, ok: true, items: parsedItems };
      } catch {
        return { id: th.id, ok: false, items: [] };
      }
    })
  );

  results.forEach((res) => {
    if (res.ok) respondedTheaterIds.push(res.id);
    if (res.items.length > 0) {
      activeTheaterIds.push(res.id);
      showtimes.push(...res.items);
    }
  });
  return { theaters: targets, respondedTheaterIds, activeTheaterIds, showtimes, movieMetaByNorm };
}

// ============================================================================
// KOBIS(영화관입장권통합전산망) 실시간 상영시간표 조회기 (서울·경기 전 브랜드 지원)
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
  if (!theaCd) return [];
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

  if (session.csrfToken && !session.csrfBroken) {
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
      session.csrfBroken = true;
    } catch {
      session.csrfBroken = true;
    }
  }

  const xlsBody = new URLSearchParams({
    theaCd,
    showDt,
    fn_success: 'exportSurveyToExcel'
  }).toString();
  const xlsResp = await fetch(KOBIS_SCHEDULE_XLS_URL, { method: 'POST', headers, body: xlsBody });
  if (!xlsResp.ok) {
    throw new Error(`KOBIS XLS HTTP ${xlsResp.status}`);
  }
  const xlsJson = await xlsResp.json().catch(() => null);
  if (!xlsJson || typeof xlsJson !== 'object') {
    throw new Error('KOBIS XLS invalid JSON');
  }
  return Array.isArray(xlsJson.rs) ? xlsJson.rs : Array.isArray(xlsJson.schedule) ? xlsJson.schedule : [];
}

function parseKobisRowsForTheater(rows, th, dateYmd) {
  const isIndep = th.brand === '독립·기타';
  const local = [];
  for (let i = 0; i < rows.length; i++) {
    const row = rows[i] || {};
    const rawMovieNm = String(row.movieNm || '').trim();
    const title = cleanMovieTitle(rawMovieNm);
    if (!title) continue;

    const hall = String(row.scrnNm || '일반관').trim();
    const eventTags = extractEventTagsFromRawTitle(rawMovieNm);
    const { format, isSpecial } = detectFormat(hall, rawMovieNm, isIndep);

    const timesRaw = String(row.showTm || '')
      .split(',')
      .map((x) => x.trim())
      .filter(Boolean);

    for (let tIdx = 0; tIdx < timesRaw.length; tIdx++) {
      const startTime = normalizeTime(timesRaw[tIdx]);
      if (!startTime) continue;

      const mins = effectiveMinutes(startTime);
      const isLate = mins >= 22 * 60;
      const isEarly = !isLate && mins >= 360 && mins < 10 * 60 + 30;
      const tags = [];
      if (isEarly) tags.push('조조');
      if (isLate) tags.push('심야');
      eventTags.forEach((tg) => {
        if (!tags.includes(tg)) tags.push(tg);
      });

      const safeHall = hall.replace(/[^가-힣a-zA-Z0-9]/g, '') || String(i);
      local.push({
        id: `${dateYmd}_${th.id}_${safeHall}_${tIdx}_${startTime}`,
        date: dateYmd,
        theaterId: th.id,
        theaterName: th.name,
        movieId: `live_mv_${title}`,
        movieTitle: title,
        time: startTime,
        endTime: null,
        ageRating: null,
        hall,
        format,
        isSpecial,
        tags,
        cheap: isEarly || isLate,
        seatsLeft: null,
        seatsTotal: null,
        checkedAt: null
      });
    }
  }
  return local;
}

async function fetchKobisForTheaterList(dateYmd, targetTheaters, sharedSession = null) {
  const list = (targetTheaters || []).filter((t) => t && t.theaCd).slice(0, 14);
  if (list.length === 0) return { theaters: [], showtimes: [], openTheaterIds: [], respondedTheaterIds: [] };

  const showDt = dateYmd.replace(/-/g, '');
  const session = sharedSession || (await openKobisSession());
  const showtimes = [];
  const openTheaterIds = [];
  const respondedTheaterIds = [];

  const results = await Promise.all(
    list.map(async (th) => {
      try {
        const codes = [th.theaCd, ...(Array.isArray(th.extraTheaCds) ? th.extraTheaCds : [])].filter(Boolean);
        const allRows = [];
        for (const cd of codes) {
          const r = await fetchKobisTheaterScheduleRows(cd, showDt, session);
          if (r.length > 0) allRows.push(...r);
        }
        const parsed = parseKobisRowsForTheater(allRows, th, dateYmd);
        return { id: th.id, ok: true, open: parsed.length > 0, parsed };
      } catch {
        return { id: th.id, ok: false, open: false, parsed: [] };
      }
    })
  );

  results.forEach((r) => {
    if (r.ok) respondedTheaterIds.push(r.id);
    if (r.open) openTheaterIds.push(r.id);
    showtimes.push(...r.parsed);
  });
  return { theaters: list, showtimes, openTheaterIds, respondedTheaterIds };
}

function dedupShowtimes(list) {
  const seen = new Map();
  for (const s of list) {
    const hallKey = String(s.hall || '').replace(/\s+/g, '');
    const key = `${s.date}_${s.theaterId}_${hallKey}_${s.time}_${normTitleKey(s.movieTitle)}`;
    const prev = seen.get(key);
    if (!prev || (prev.seatsLeft === null && s.seatsLeft !== null)) {
      seen.set(key, s);
    }
  }
  return Array.from(seen.values());
}

function buildMoviesListFromShowtimes(showtimes, dateYmd, lotteMetaByNorm = null) {
  const movieMap = new Map();
  showtimes.forEach((s) => {
    const nk = normTitleKey(s.movieTitle);
    const meta = nk && lotteMetaByNorm ? lotteMetaByNorm.get(nk) : null;
    const realAge = s.ageRating || meta?.ageRating || '';
    const realRuntime = meta?.runtime || null;
    const realRelease = meta?.releaseDate || '';

    if (!movieMap.has(s.movieId)) {
      movieMap.set(s.movieId, {
        id: s.movieId,
        title: s.movieTitle,
        status: 'now',
        releaseDate: realRelease || dateYmd,
        genres: ['상영작'],
        runtime: realRuntime || 120,
        ageRating: realAge || '12세',
        _realRating: Boolean(realAge),
        _realRuntime: Boolean(realRuntime),
        bookingRate: 0,
        score: 0,
        isRerelease: false,
        isPresale: true,
        formats: new Set([s.format || '2D'])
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
  if (reqUrl.searchParams.get('authCheck') === '1') {
    const customLabel = env && env.CLUB_LABEL ? String(env.CLUB_LABEL).trim().slice(0, 24) : '';
    return jsonResponse(
      { ok: true, customLabel },
      200,
      { 'Cache-Control': 'private, no-store, max-age=0' },
      request
    );
  }
  const cache = caches.default;

  // -------------------------------------------------------------------------
  // Mode 1: 다중 날짜 × 극장 상영유무(상영 없음 vs 미오픈) 고속 스캔
  // 경로: /api/showtimes?scanAvailability=1&pairs=2026-12-29:s61,2026-12-30:s61,...
  // (단일 요청 최대 15개 페어 = KOBIS 세션 1회 + 최대 15~18 subrequests < 50 안전 한도)
  // -------------------------------------------------------------------------
  if (reqUrl.searchParams.get('scanAvailability') === '1') {
    const rawPairs = (reqUrl.searchParams.get('pairs') || '')
      .split(',')
      .map((x) => x.trim())
      .filter(Boolean)
      .slice(0, 10);

    const parsedPairs = [];
    for (const p of rawPairs) {
      const [dt, tid] = p.split(':');
      const th = THEATER_BY_ID.get(tid);
      if (/^20\d{2}-\d{2}-\d{2}$/.test(dt) && th && th.theaCd) {
        parsedPairs.push({ date: dt, th });
      }
    }

    if (parsedPairs.length === 0) {
      return jsonResponse({ ok: true, results: [] }, 200, {}, request);
    }

    const normScanUrl = new URL(reqUrl.origin + reqUrl.pathname);
    normScanUrl.searchParams.set('scanAvailability', '1');
    normScanUrl.searchParams.set('pairs', parsedPairs.map((p) => `${p.date}:${p.th.id}`).sort().join(','));
    const scanCacheKey = new Request(normScanUrl.toString(), { method: 'GET' });
    const cachedScan = await cache.match(scanCacheKey);
    if (cachedScan) return wrapEdgeCachedForClient(cachedScan, request);

    try {
      const session = await openKobisSession();
      const results = await Promise.all(
        parsedPairs.map(async ({ date, th }) => {
          const showDt = date.replace(/-/g, '');
          try {
            const codes = [th.theaCd, ...(Array.isArray(th.extraTheaCds) ? th.extraTheaCds : [])].filter(Boolean);
            const rows = [];
            for (const cd of codes) {
              const r = await fetchKobisTheaterScheduleRows(cd, showDt, session);
              if (r.length > 0) rows.push(...r);
            }
            const showtimes = dedupShowtimes(parseKobisRowsForTheater(rows, th, date));
            return {
              date,
              theaterId: th.id,
              open: showtimes.length > 0,
              showtimes
            };
          } catch {
            return { date, theaterId: th.id, open: false, failed: true, showtimes: [] };
          }
        })
      );
      return storeEdgeCacheAndRespondPrivate(
        context,
        cache,
        scanCacheKey,
        { ok: true, results },
        KOBIS_CACHE_TTL_SECONDS,
        request
      );
    } catch (err) {
      return jsonResponse({ ok: false, error: String(err?.message || err), results: [] }, 502, {}, request);
    }
  }

  const dateParam = reqUrl.searchParams.get('date') || getKstTodayYmd();
  if (!/^20\d{2}-\d{2}-\d{2}$/.test(dateParam)) {
    return jsonResponse({ ok: false, error: '날짜 형식은 YYYY-MM-DD 이어야 합니다.' }, 400, {}, request);
  }

  const theaterIdsParam = (reqUrl.searchParams.get('theaterIds') || '').trim();
  const onlyLotteParam = reqUrl.searchParams.get('onlyLotte') === '1';
  const lotteScopeParam = (reqUrl.searchParams.get('lotteScope') || 'seoul').trim();
  const regionParam = (reqUrl.searchParams.get('region') || 'seoul').trim();

  // -------------------------------------------------------------------------
  // Mode 2: 롯데시네마 실시간 잔여 좌석 조회 (서울 / 경기1 / 경기2 또는 특정 지점 ID)
  // -------------------------------------------------------------------------
  if (onlyLotteParam) {
    let targetLottes = [];
    if (theaterIdsParam) {
      targetLottes = theaterIdsParam
        .split(',')
        .map((id) => THEATER_BY_ID.get(id.trim()))
        .filter((t) => t && t.brand === '롯데시네마' && t.lotteId)
        .slice(0, 22);
    } else if (lotteScopeParam === 'gg1') {
      targetLottes = LOTTE_THEATERS_GG.slice(0, 18);
    } else if (lotteScopeParam === 'gg2') {
      targetLottes = LOTTE_THEATERS_GG.slice(18);
    } else {
      targetLottes = LOTTE_THEATERS_SEOUL;
    }

    const normLotteUrl = new URL(reqUrl.origin + reqUrl.pathname);
    normLotteUrl.searchParams.set('date', dateParam);
    normLotteUrl.searchParams.set('onlyLotte', '1');
    normLotteUrl.searchParams.set('key', theaterIdsParam ? targetLottes.map((t) => t.id).sort().join(',') : lotteScopeParam);
    const lotteCacheKey = new Request(normLotteUrl.toString(), { method: 'GET' });
    const cachedLotte = await cache.match(lotteCacheKey);
    if (cachedLotte) return wrapEdgeCachedForClient(cachedLotte, request);

    try {
      const checkedAt = getKstHhmm();
      const lotteVal = await fetchLotteBatchShowtimes(dateParam, checkedAt, targetLottes);
      const showtimes = dedupShowtimes(lotteVal.showtimes);
      const payload = {
        ok: true,
        onlyLotte: true,
        date: dateParam,
        lotteScope: lotteScopeParam,
        generatedAt: new Date().toISOString(),
        coveredTheaterIds: lotteVal.respondedTheaterIds,
        activeTheaterIds: lotteVal.activeTheaterIds,
        theaters: lotteVal.theaters,
        movies: buildMoviesListFromShowtimes(showtimes, dateParam, lotteVal.movieMetaByNorm),
        showtimes
      };
      return storeEdgeCacheAndRespondPrivate(context, cache, lotteCacheKey, payload, LOTTE_CACHE_TTL_SECONDS, request);
    } catch (err) {
      return jsonResponse({ ok: false, error: String(err?.message || err), showtimes: [] }, 502, {}, request);
    }
  }

  // -------------------------------------------------------------------------
  // Mode 3: 팝콘각 방식 마이크로 청크 KOBIS 실시간 스트리밍 (최대 12개 극장/호출)
  // 경로: /api/showtimes?date=YYYY-MM-DD&theaterIds=g001,g002,...
  // -------------------------------------------------------------------------
  if (theaterIdsParam) {
    const targets = theaterIdsParam
      .split(',')
      .map((id) => THEATER_BY_ID.get(id.trim()))
      .filter((t) => t && t.theaCd)
      .slice(0, 12);

    if (targets.length === 0) {
      return jsonResponse({ ok: true, date: dateParam, coveredTheaterIds: [], theaters: [], movies: [], showtimes: [] }, 200, {}, request);
    }

    const normChunkUrl = new URL(reqUrl.origin + reqUrl.pathname);
    normChunkUrl.searchParams.set('date', dateParam);
    normChunkUrl.searchParams.set('theaterIds', targets.map((t) => t.id).sort().join(','));
    const chunkCacheKey = new Request(normChunkUrl.toString(), { method: 'GET' });
    const cachedChunk = await cache.match(chunkCacheKey);
    if (cachedChunk) return wrapEdgeCachedForClient(cachedChunk, request);

    try {
      const kobisVal = await fetchKobisForTheaterList(dateParam, targets);
      const showtimes = dedupShowtimes(kobisVal.showtimes);
      const payload = {
        ok: true,
        date: dateParam,
        source: 'KOBIS_MICRO_CHUNK',
        coveredTheaterIds: kobisVal.respondedTheaterIds,
        openTheaterIds: kobisVal.openTheaterIds,
        theaters: targets,
        movies: buildMoviesListFromShowtimes(showtimes, dateParam, null),
        showtimes
      };
      return storeEdgeCacheAndRespondPrivate(context, cache, chunkCacheKey, payload, KOBIS_CACHE_TTL_SECONDS, request);
    } catch (err) {
      return jsonResponse({ ok: false, date: dateParam, error: String(err?.message || err), showtimes: [] }, 502, {}, request);
    }
  }

  // -------------------------------------------------------------------------
  // Mode 4: 기본 날짜/지역 초기 로드 (정적 샤드 JSON 우선 + 실시간 롯데 좌석 병합)
  // 경로: /api/showtimes?date=YYYY-MM-DD&region=seoul|gyeonggi|all
  // -------------------------------------------------------------------------
  const normBaseUrl = new URL(reqUrl.origin + reqUrl.pathname);
  normBaseUrl.searchParams.set('date', dateParam);
  normBaseUrl.searchParams.set('region', regionParam);
  const baseCacheKey = new Request(normBaseUrl.toString(), { method: 'GET' });
  const cachedBase = await cache.match(baseCacheKey);
  if (cachedBase) return wrapEdgeCachedForClient(cachedBase, request);

  async function loadShardedStaticForRegion(regKey) {
    if (!env.ASSETS) return null;
    try {
      const shardResp = await env.ASSETS.fetch(new URL(`/data/days/${dateParam}_${regKey}.json`, request.url));
      if (shardResp.ok && !(shardResp.headers.get('content-type') || '').includes('text/html')) {
        const j = await shardResp.json();
        if (Array.isArray(j?.showtimes)) return j;
      }
    } catch {}
    if (regKey === 'seoul') {
      try {
        const legResp = await env.ASSETS.fetch(new URL('/data/showtimes.json', request.url));
        if (legResp.ok && !(legResp.headers.get('content-type') || '').includes('text/html')) {
          const j = await legResp.json();
          const day = j?.dates?.[dateParam];
          if (day && Array.isArray(day.showtimes)) {
            return {
              updatedAt: j.updatedAt || '',
              coveredTheaterIds: (day.theaters || []).map((t) => t.id),
              theaters: day.theaters || [],
              showtimes: day.showtimes
            };
          }
        }
      } catch {}
    }
    return null;
  }

  const checkedAt = getKstHhmm();
  const wantSeoul = regionParam === 'seoul' || regionParam === 'all';
  const wantGyeonggi = regionParam === 'gyeonggi' || regionParam === 'all';

  // 단일 호출에서 외부 fetch는 최대 1개 롯데 배치(<=23회)만 수행하여 50 subrequest 절대 안전 보장
  const lotteInitialTargets = wantSeoul ? LOTTE_THEATERS_SEOUL : LOTTE_THEATERS_GG.slice(0, 18);

  const [lotteRes, seoulStaticRes, ggStaticRes] = await Promise.allSettled([
    fetchLotteBatchShowtimes(dateParam, checkedAt, lotteInitialTargets),
    wantSeoul ? loadShardedStaticForRegion('seoul') : Promise.resolve(null),
    wantGyeonggi ? loadShardedStaticForRegion('gyeonggi') : Promise.resolve(null)
  ]);

  const rawMergedShowtimes = [];
  const coveredSet = new Set();
  const lotteActiveSet = new Set();
  let lotteMeta = null;

  if (lotteRes.status === 'fulfilled') {
    lotteMeta = lotteRes.value.movieMetaByNorm;
    // 응답에 성공한 지점만 coveredSet에 넣고, 실패한 지점은 프론트 KOBIS 마이크로 청크가 자동 백업
    lotteRes.value.respondedTheaterIds.forEach((id) => coveredSet.add(id));
    lotteRes.value.activeTheaterIds.forEach((id) => lotteActiveSet.add(id));
    rawMergedShowtimes.push(...lotteRes.value.showtimes);
  }

  for (const sr of [seoulStaticRes, ggStaticRes]) {
    if (sr.status === 'fulfilled' && sr.value && Array.isArray(sr.value.showtimes) && sr.value.showtimes.length > 0) {
      const sf = sr.value;
      (sf.coveredTheaterIds || (sf.theaters || []).map((t) => t.id)).forEach((id) => coveredSet.add(id));
      // 실시간 롯데 회차(잔여 좌석 포함)가 이미 확보된 지점은 KOBIS 정적 샤드와의 관 이름('5관' vs '제5관') 중복 노출을 원천 차단
      const nonOverlappingStatic = sf.showtimes.filter((s) => !lotteActiveSet.has(s.theaterId));
      rawMergedShowtimes.push(...nonOverlappingStatic);
    }
  }

  const showtimes = dedupShowtimes(rawMergedShowtimes);
  const coveredTheaterIds = Array.from(coveredSet);

  const payload = {
    ok: true,
    date: dateParam,
    region: regionParam,
    generatedAt: new Date().toISOString(),
    coveredTheaterIds,
    activeLotteTheaterIds: Array.from(lotteActiveSet),
    pendingLotteScopes:
      wantGyeonggi && wantSeoul
        ? ['gg1', 'gg2']
        : wantGyeonggi
        ? ['gg2']
        : [],
    theaters: MASTER_THEATERS.filter((t) => coveredSet.has(t.id)),
    movies: buildMoviesListFromShowtimes(showtimes, dateParam, lotteMeta),
    showtimes
  };

  return storeEdgeCacheAndRespondPrivate(context, cache, baseCacheKey, payload, LOTTE_CACHE_TTL_SECONDS, request);
}
