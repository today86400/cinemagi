#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
무비막이 — KOBIS 기반 서울(25개 구) + 경기도(27개 시·군) 전체 상영관 13일 상영시간표 & 초경량 상영유무 인덱스 수집기
생성 파일:
 1) data/availability.json : 날짜 × 극장 × 상영 영화 횟수 요약표 (~150KB, 날짜 클릭 전 '상영 없음' vs '미오픈' 0.01초 판별용)
 2) data/days/YYYY-MM-DD_seoul.json & data/days/YYYY-MM-DD_gyeonggi.json : 지역·날짜별 분할 시간표 (대용량 단일 파일 병목 제거)
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import time
from typing import Any

import requests

KST = timezone(timedelta(hours=9))
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

KOBIS_PAGE_URL = "https://www.kobis.or.kr/kobis/business/mast/thea/findTheaterSchedule.do"
KOBIS_SCHEDULE_URL = "https://www.kobis.or.kr/kobis/business/mast/thea/findSchedule.do"
KOBIS_SCHEDULE_XLS_URL = "https://www.kobis.or.kr/kobis/business/mast/thea/findScheduleXls.do"
LOTTE_API_URL = "https://www.lottecinema.co.kr/LCWS/Ticketing/TicketingData.aspx"

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
DAYS_DIR = DATA_DIR / "days"
AVAIL_JSON = DATA_DIR / "availability.json"
LEGACY_JSON = DATA_DIR / "showtimes.json"

MASTER_THEATERS: list[dict[str, Any]] = [
  {
    "id": "s01",
    "theaCd": "001127",
    "name": "CGV 대학로",
    "brand": "CGV",
    "region": "서울",
    "district": "종로구",
    "zone": "도심·용산권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s02",
    "theaCd": "001099",
    "name": "CGV 피카디리1958",
    "brand": "CGV",
    "region": "서울",
    "district": "종로구",
    "zone": "도심·용산권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s03",
    "theaCd": "001083",
    "name": "씨네큐브 광화문",
    "brand": "독립·기타",
    "region": "서울",
    "district": "종로구",
    "zone": "도심·용산권",
    "url": "https://www.icinecube.com/"
  },
  {
    "id": "s04",
    "theaCd": "001237",
    "name": "에무시네마",
    "brand": "독립·기타",
    "region": "서울",
    "district": "종로구",
    "zone": "도심·용산권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "s05",
    "theaCd": "001227",
    "name": "실버영화관",
    "brand": "독립·기타",
    "region": "서울",
    "district": "종로구",
    "zone": "도심·용산권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "s06",
    "theaCd": "001247",
    "name": "CGV 동대문",
    "brand": "CGV",
    "region": "서울",
    "district": "중구",
    "zone": "도심·용산권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s07",
    "theaCd": "001057",
    "name": "CGV 명동",
    "brand": "CGV",
    "region": "서울",
    "district": "중구",
    "zone": "도심·용산권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s08",
    "theaCd": "001102",
    "extraTheaCds": [
      "001105"
    ],
    "lotteId": "1001",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 에비뉴엘(명동)",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "중구",
    "zone": "도심·용산권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1001"
  },
  {
    "id": "s10",
    "theaCd": "001062",
    "name": "서울아트시네마",
    "brand": "독립·기타",
    "region": "서울",
    "district": "중구",
    "zone": "도심·용산권",
    "url": "https://www.cinematheque.seoul.kr/"
  },
  {
    "id": "s12",
    "theaCd": "001088",
    "name": "CGV 용산아이파크몰",
    "brand": "CGV",
    "region": "서울",
    "district": "용산구",
    "zone": "도심·용산권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s13",
    "theaCd": "001208",
    "lotteId": "1014",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 용산",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "용산구",
    "zone": "도심·용산권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1014"
  },
  {
    "id": "s14",
    "theaCd": "001123",
    "name": "CGV 강남",
    "brand": "CGV",
    "region": "서울",
    "district": "강남구",
    "zone": "강남·동남권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s15",
    "theaCd": "001111",
    "name": "CGV 압구정",
    "brand": "CGV",
    "region": "서울",
    "district": "강남구",
    "zone": "강남·동남권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s16",
    "theaCd": "001186",
    "name": "CGV 청담씨네시티",
    "brand": "CGV",
    "region": "서울",
    "district": "강남구",
    "zone": "강남·동남권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s17",
    "theaCd": "001003",
    "name": "메가박스 코엑스",
    "brand": "메가박스",
    "region": "서울",
    "district": "강남구",
    "zone": "강남·동남권",
    "url": "https://www.megabox.co.kr/theater/time?brchNo=1351"
  },
  {
    "id": "s18",
    "theaCd": "001277",
    "lotteId": "1023",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 도곡",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "강남구",
    "zone": "강남·동남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1023"
  },
  {
    "id": "s20",
    "theaCd": "001101",
    "name": "메가박스 강남",
    "brand": "메가박스",
    "region": "서울",
    "district": "서초구",
    "zone": "강남·동남권",
    "url": "https://www.megabox.co.kr/theater/time?brchNo=1372"
  },
  {
    "id": "s21",
    "theaCd": "001030",
    "name": "메가박스 센트럴",
    "brand": "메가박스",
    "region": "서울",
    "district": "서초구",
    "zone": "강남·동남권",
    "url": "https://www.megabox.co.kr/theater/time?brchNo=1371"
  },
  {
    "id": "s22",
    "theaCd": "001224",
    "extraTheaCds": [
      "001225"
    ],
    "lotteId": "1016",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 월드타워",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "송파구",
    "zone": "강남·동남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1016"
  },
  {
    "id": "s23",
    "theaCd": "001241",
    "name": "메가박스 송파파크하비오",
    "brand": "메가박스",
    "region": "서울",
    "district": "송파구",
    "zone": "강남·동남권",
    "url": "https://www.megabox.co.kr/theater/time?brchNo=1381"
  },
  {
    "id": "s24",
    "theaCd": "001230",
    "name": "CGV 천호",
    "brand": "CGV",
    "region": "서울",
    "district": "강동구",
    "zone": "강남·동남권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s25",
    "theaCd": "001298",
    "name": "CGV 고덕강일",
    "brand": "CGV",
    "region": "서울",
    "district": "강동구",
    "zone": "강남·동남권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s26",
    "theaCd": "001096",
    "lotteId": "9010",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 강동",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "강동구",
    "zone": "강남·동남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=9010"
  },
  {
    "id": "s27",
    "theaCd": "001258",
    "name": "메가박스 강동",
    "brand": "메가박스",
    "region": "서울",
    "district": "강동구",
    "zone": "강남·동남권",
    "url": "https://www.megabox.co.kr/theater/time?brchNo=1341"
  },
  {
    "id": "s28",
    "theaCd": "001222",
    "name": "CGV 홍대",
    "brand": "CGV",
    "region": "서울",
    "district": "마포구",
    "zone": "홍대·서북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s29",
    "theaCd": "001283",
    "name": "CGV 연남",
    "brand": "CGV",
    "region": "서울",
    "district": "마포구",
    "zone": "홍대·서북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s30",
    "theaCd": "001144",
    "lotteId": "1005",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 홍대입구",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "마포구",
    "zone": "홍대·서북권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1005"
  },
  {
    "id": "s31",
    "theaCd": "001272",
    "name": "메가박스 홍대",
    "brand": "메가박스",
    "region": "서울",
    "district": "마포구",
    "zone": "홍대·서북권",
    "url": "https://www.megabox.co.kr/theater/time?brchNo=1212"
  },
  {
    "id": "s32",
    "theaCd": "001267",
    "name": "메가박스 상암월드컵경기장",
    "brand": "메가박스",
    "region": "서울",
    "district": "마포구",
    "zone": "홍대·서북권",
    "url": "https://www.megabox.co.kr/theater/time?brchNo=1211"
  },
  {
    "id": "s33",
    "theaCd": "001146",
    "name": "KT&G 상상마당시네마 홍대",
    "brand": "독립·기타",
    "region": "서울",
    "district": "마포구",
    "zone": "홍대·서북권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "s34",
    "theaCd": "001193",
    "name": "인디스페이스",
    "brand": "독립·기타",
    "region": "서울",
    "district": "마포구",
    "zone": "홍대·서북권",
    "url": "https://indiespace.kr/"
  },
  {
    "id": "s35",
    "theaCd": "001205",
    "name": "CGV 신촌아트레온",
    "brand": "CGV",
    "region": "서울",
    "district": "서대문구",
    "zone": "홍대·서북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s37",
    "theaCd": "001148",
    "name": "아트하우스 모모",
    "brand": "독립·기타",
    "region": "서울",
    "district": "서대문구",
    "zone": "홍대·서북권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "s38",
    "theaCd": "001282",
    "name": "라이카시네마",
    "brand": "독립·기타",
    "region": "서울",
    "district": "서대문구",
    "zone": "홍대·서북권",
    "url": "https://laikacinema.com/"
  },
  {
    "id": "s39",
    "theaCd": "001149",
    "name": "필름포럼",
    "brand": "독립·기타",
    "region": "서울",
    "district": "서대문구",
    "zone": "홍대·서북권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "s40",
    "theaCd": "001106",
    "name": "CGV 불광",
    "brand": "CGV",
    "region": "서울",
    "district": "은평구",
    "zone": "홍대·서북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s41",
    "theaCd": "001239",
    "lotteId": "1021",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 은평(롯데몰)",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "은평구",
    "zone": "홍대·서북권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1021"
  },
  {
    "id": "s42",
    "theaCd": "001158",
    "name": "CGV 영등포타임스퀘어",
    "brand": "CGV",
    "region": "서울",
    "district": "영등포구",
    "zone": "영등포·서남권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s43",
    "theaCd": "001034",
    "name": "CGV 여의도",
    "brand": "CGV",
    "region": "서울",
    "district": "영등포구",
    "zone": "영등포·서남권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s44",
    "theaCd": "001104",
    "lotteId": "1002",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 영등포",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "영등포구",
    "zone": "영등포·서남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1002"
  },
  {
    "id": "s46",
    "theaCd": "001248",
    "name": "씨네Q 신도림",
    "brand": "씨네Q",
    "region": "서울",
    "district": "구로구",
    "zone": "영등포·서남권",
    "url": "https://www.cineq.co.kr/Theater/Location?TheaterCode=1001"
  },
  {
    "id": "s47",
    "theaCd": "001217",
    "lotteId": "1015",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 신도림",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "구로구",
    "zone": "영등포·서남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1015"
  },
  {
    "id": "s48",
    "theaCd": "001017",
    "name": "CGV 구로",
    "brand": "CGV",
    "region": "서울",
    "district": "구로구",
    "zone": "영등포·서남권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s49",
    "theaCd": "001202",
    "lotteId": "1013",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 가산디지털",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "금천구",
    "zone": "영등포·서남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1013"
  },
  {
    "id": "s50",
    "theaCd": "001226",
    "lotteId": "1017",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 독산",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "금천구",
    "zone": "영등포·서남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1017"
  },
  {
    "id": "s51",
    "theaCd": "001188",
    "extraTheaCds": [
      "001189"
    ],
    "lotteId": "1009",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 김포공항",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "강서구",
    "zone": "영등포·서남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1009"
  },
  {
    "id": "s52",
    "theaCd": "001234",
    "lotteId": "1018",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 가양",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "강서구",
    "zone": "영등포·서남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1018"
  },
  {
    "id": "s53",
    "theaCd": "001270",
    "name": "CGV 등촌",
    "brand": "CGV",
    "region": "서울",
    "district": "강서구",
    "zone": "영등포·서남권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s54",
    "theaCd": "001246",
    "name": "메가박스 마곡",
    "brand": "메가박스",
    "region": "서울",
    "district": "강서구",
    "zone": "영등포·서남권",
    "url": "https://www.megabox.co.kr/theater/time?brchNo=1572"
  },
  {
    "id": "s55",
    "theaCd": "001228",
    "name": "메가박스 화곡",
    "brand": "메가박스",
    "region": "서울",
    "district": "강서구",
    "zone": "영등포·서남권",
    "url": "https://www.megabox.co.kr/theater/time?brchNo=1571"
  },
  {
    "id": "s56",
    "theaCd": "001112",
    "name": "메가박스 목동",
    "brand": "메가박스",
    "region": "서울",
    "district": "양천구",
    "zone": "영등포·서남권",
    "url": "https://www.megabox.co.kr/theater/time?brchNo=1581"
  },
  {
    "id": "s57",
    "theaCd": "001291",
    "name": "메가박스 더 부티크 목동현대백화점",
    "brand": "메가박스",
    "region": "서울",
    "district": "양천구",
    "zone": "영등포·서남권",
    "url": "https://www.megabox.co.kr/"
  },
  {
    "id": "s58",
    "theaCd": "001125",
    "name": "메가박스 이수",
    "brand": "메가박스",
    "region": "서울",
    "district": "동작구",
    "zone": "영등포·서남권",
    "url": "https://www.megabox.co.kr/theater/time?brchNo=1561"
  },
  {
    "id": "s59",
    "theaCd": "001197",
    "name": "아트나인",
    "brand": "독립·기타",
    "region": "서울",
    "district": "동작구",
    "zone": "영등포·서남권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "s60",
    "theaCd": "001290",
    "lotteId": "1024",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 신대방(구로디지털역)",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "동작구",
    "zone": "영등포·서남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1024"
  },
  {
    "id": "s61",
    "theaCd": "001198",
    "lotteId": "1012",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 서울대입구",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "관악구",
    "zone": "영등포·서남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1012"
  },
  {
    "id": "s62",
    "theaCd": "001155",
    "lotteId": "1007",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 신림",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "관악구",
    "zone": "영등포·서남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1007"
  },
  {
    "id": "s64",
    "theaCd": "001154",
    "name": "CGV 왕십리",
    "brand": "CGV",
    "region": "서울",
    "district": "성동구",
    "zone": "왕십리·동북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s65",
    "theaCd": "001016",
    "name": "CGV 강변",
    "brand": "CGV",
    "region": "서울",
    "district": "광진구",
    "zone": "왕십리·동북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s66",
    "theaCd": "001121",
    "extraTheaCds": [
      "001122"
    ],
    "lotteId": "1004",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 건대입구",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "광진구",
    "zone": "왕십리·동북권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1004"
  },
  {
    "id": "s67",
    "theaCd": "001299",
    "name": "메가박스 구의이스트폴",
    "brand": "메가박스",
    "region": "서울",
    "district": "광진구",
    "zone": "왕십리·동북권",
    "url": "https://www.megabox.co.kr/theater/time?brchNo=0090"
  },
  {
    "id": "s68",
    "theaCd": "001268",
    "name": "메가박스 군자",
    "brand": "메가박스",
    "region": "서울",
    "district": "광진구",
    "zone": "왕십리·동북권",
    "url": "https://www.megabox.co.kr/theater/time?brchNo=1431"
  },
  {
    "id": "s69",
    "theaCd": "001166",
    "name": "KU시네마테크",
    "brand": "독립·기타",
    "region": "서울",
    "district": "광진구",
    "zone": "왕십리·동북권",
    "url": "https://kucinema.net/"
  },
  {
    "id": "s70",
    "theaCd": "001164",
    "lotteId": "1008",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 청량리",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "동대문구",
    "zone": "왕십리·동북권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1008"
  },
  {
    "id": "s71",
    "theaCd": "001236",
    "name": "CGV 상봉",
    "brand": "CGV",
    "region": "서울",
    "district": "중랑구",
    "zone": "왕십리·동북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s72",
    "theaCd": "001281",
    "lotteId": "9083",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 중랑",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "중랑구",
    "zone": "왕십리·동북권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=9083"
  },
  {
    "id": "s73",
    "theaCd": "001159",
    "name": "메가박스 상봉",
    "brand": "메가박스",
    "region": "서울",
    "district": "중랑구",
    "zone": "왕십리·동북권",
    "url": "https://www.megabox.co.kr/theater/time?brchNo=1311"
  },
  {
    "id": "s74",
    "theaCd": "001271",
    "name": "CGV 성신여대입구",
    "brand": "CGV",
    "region": "서울",
    "district": "성북구",
    "zone": "왕십리·동북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s75",
    "theaCd": "001098",
    "name": "아리랑시네센터",
    "brand": "독립·기타",
    "region": "서울",
    "district": "성북구",
    "zone": "왕십리·동북권",
    "url": "https://cine.arirang.go.kr/"
  },
  {
    "id": "s76",
    "theaCd": "001124",
    "name": "CGV 미아",
    "brand": "CGV",
    "region": "서울",
    "district": "강북구",
    "zone": "왕십리·동북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s77",
    "theaCd": "001257",
    "name": "CGV 수유",
    "brand": "CGV",
    "region": "서울",
    "district": "강북구",
    "zone": "왕십리·동북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s78",
    "theaCd": "001244",
    "lotteId": "1022",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 수유",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "강북구",
    "zone": "왕십리·동북권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1022"
  },
  {
    "id": "s79",
    "theaCd": "001289",
    "name": "CGV 방학",
    "brand": "CGV",
    "region": "서울",
    "district": "도봉구",
    "zone": "왕십리·동북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s80",
    "theaCd": "001203",
    "name": "CGV 중계",
    "brand": "CGV",
    "region": "서울",
    "district": "노원구",
    "zone": "왕십리·동북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s81",
    "theaCd": "001109",
    "lotteId": "1003",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 노원",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "노원구",
    "zone": "왕십리·동북권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1003"
  },
  {
    "id": "s82",
    "theaCd": "001235",
    "lotteId": "1019",
    "lotteDiv": "1|0001",
    "name": "롯데시네마 수락산",
    "brand": "롯데시네마",
    "region": "서울",
    "district": "노원구",
    "zone": "왕십리·동북권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1019"
  },
  {
    "id": "s83",
    "theaCd": "001240",
    "name": "더숲 아트시네마",
    "brand": "독립·기타",
    "region": "서울",
    "district": "노원구",
    "zone": "왕십리·동북권",
    "url": "https://www.forest6.co.kr/"
  },
  {
    "id": "s88",
    "theaCd": "001245",
    "name": "CINE de CHEF 용산아이파크몰",
    "brand": "CGV",
    "region": "서울",
    "district": "용산구",
    "zone": "도심·용산권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema?siteNo=0013"
  },
  {
    "id": "s87",
    "theaCd": "001128",
    "name": "CINE de CHEF 압구정",
    "brand": "CGV",
    "region": "서울",
    "district": "강남구",
    "zone": "강남·동남권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s86",
    "theaCd": "001284",
    "name": "CGV Salon 서초",
    "brand": "CGV",
    "region": "서울",
    "district": "서초구",
    "zone": "강남·동남권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s85",
    "theaCd": "001251",
    "name": "CGV 건대입구",
    "brand": "CGV",
    "region": "서울",
    "district": "광진구",
    "zone": "왕십리·동북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "s89",
    "theaCd": "001243",
    "name": "메가박스 창동",
    "brand": "메가박스",
    "region": "서울",
    "district": "도봉구",
    "zone": "왕십리·동북권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "s90",
    "theaCd": "001103",
    "name": "허리우드클래식",
    "brand": "독립·기타",
    "region": "서울",
    "district": "종로구",
    "zone": "도심·용산권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "s91",
    "theaCd": "001300",
    "name": "서울영화센터",
    "brand": "독립·기타",
    "region": "서울",
    "district": "중구",
    "zone": "도심·용산권",
    "url": "https://www.kobis.or.kr/"
  },
  {
    "id": "s92",
    "theaCd": "001242",
    "name": "픽처하우스",
    "brand": "독립·기타",
    "region": "서울",
    "district": "강남구",
    "zone": "강남·동남권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "s93",
    "theaCd": "001301",
    "name": "모노플렉스 강남",
    "brand": "독립·기타",
    "region": "서울",
    "district": "강남구",
    "zone": "강남·동남권",
    "url": "https://www.monoplex.com/"
  },
  {
    "id": "s95",
    "theaCd": "001126",
    "name": "잠실자동차극장",
    "brand": "독립·기타",
    "region": "서울",
    "district": "송파구",
    "zone": "강남·동남권",
    "url": "http://www.jamsilmovie.com/"
  },
  {
    "id": "s94",
    "theaCd": "001297",
    "name": "베스트슬립 시네마 앳 라이즈",
    "brand": "독립·기타",
    "region": "서울",
    "district": "마포구",
    "zone": "홍대·서북권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g001",
    "theaCd": "002247",
    "name": "1939시네마",
    "brand": "독립·기타",
    "region": "경기",
    "district": "가평군",
    "zone": "하남·남양주·동북권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g002",
    "theaCd": "002283",
    "name": "조종시네마",
    "brand": "독립·기타",
    "region": "경기",
    "district": "가평군",
    "zone": "하남·남양주·동북권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g003",
    "theaCd": "002291",
    "name": "글로스터 호텔 킨텍스 x 모노플렉스",
    "brand": "독립·기타",
    "region": "경기",
    "district": "고양시",
    "zone": "고양·파주·김포권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g004",
    "theaCd": "002059",
    "lotteId": "9095",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 라페스타(일산)",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "고양시",
    "zone": "고양·파주·김포권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=9095"
  },
  {
    "id": "g005",
    "theaCd": "002229",
    "name": "메가박스 고양스타필드",
    "brand": "메가박스",
    "region": "경기",
    "district": "고양시",
    "zone": "고양·파주·김포권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g006",
    "theaCd": "002222",
    "name": "메가박스 백석벨라시타",
    "brand": "메가박스",
    "region": "경기",
    "district": "고양시",
    "zone": "고양·파주·김포권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g007",
    "theaCd": "002180",
    "name": "메가박스 킨텍스",
    "brand": "메가박스",
    "region": "경기",
    "district": "고양시",
    "zone": "고양·파주·김포권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g008",
    "theaCd": "002296",
    "name": "CGV 고양백석",
    "brand": "CGV",
    "region": "경기",
    "district": "고양시",
    "zone": "고양·파주·김포권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g009",
    "theaCd": "002261",
    "name": "CGV 고양행신",
    "brand": "CGV",
    "region": "경기",
    "district": "고양시",
    "zone": "고양·파주·김포권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g010",
    "theaCd": "002126",
    "name": "CGV 일산",
    "brand": "CGV",
    "region": "경기",
    "district": "고양시",
    "zone": "고양·파주·김포권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g011",
    "theaCd": "002209",
    "name": "CGV 화정",
    "brand": "CGV",
    "region": "경기",
    "district": "고양시",
    "zone": "고양·파주·김포권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g012",
    "theaCd": "002063",
    "lotteId": "9132",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 광명",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "광명시",
    "zone": "부천·안양·서남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=9132"
  },
  {
    "id": "g013",
    "theaCd": "002050",
    "lotteId": "3025",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 광명아울렛",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "광명시",
    "zone": "부천·안양·서남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3025"
  },
  {
    "id": "g014",
    "theaCd": "002289",
    "name": "메가박스 광명소하",
    "brand": "메가박스",
    "region": "경기",
    "district": "광명시",
    "zone": "부천·안양·서남권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g015",
    "theaCd": "002281",
    "name": "메가박스 광명AK플라자",
    "brand": "메가박스",
    "region": "경기",
    "district": "광명시",
    "zone": "부천·안양·서남권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g016",
    "theaCd": "002287",
    "name": "CGV 광명역",
    "brand": "CGV",
    "region": "경기",
    "district": "광명시",
    "zone": "부천·안양·서남권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g017",
    "theaCd": "002312",
    "name": "멜리에스 빈티지 시네마",
    "brand": "독립·기타",
    "region": "경기",
    "district": "광주시",
    "zone": "성남·용인·수원권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g018",
    "theaCd": "002231",
    "name": "CGV 경기광주",
    "brand": "CGV",
    "region": "경기",
    "district": "광주시",
    "zone": "성남·용인·수원권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g019",
    "theaCd": "002055",
    "lotteId": "3026",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 구리아울렛",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "구리시",
    "zone": "하남·남양주·동북권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3026"
  },
  {
    "id": "g020",
    "theaCd": "002220",
    "name": "CGV 구리",
    "brand": "CGV",
    "region": "경기",
    "district": "구리시",
    "zone": "하남·남양주·동북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g021",
    "theaCd": "002300",
    "name": "CGV 구리갈매",
    "brand": "CGV",
    "region": "경기",
    "district": "구리시",
    "zone": "하남·남양주·동북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g022",
    "theaCd": "002216",
    "lotteId": "3031",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 산본피트인",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "군포시",
    "zone": "부천·안양·서남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3031"
  },
  {
    "id": "g023",
    "theaCd": "002290",
    "name": "메가박스 금정AK플라자",
    "brand": "메가박스",
    "region": "경기",
    "district": "군포시",
    "zone": "부천·안양·서남권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g024",
    "theaCd": "002240",
    "name": "메가박스 김포한강신도시",
    "brand": "메가박스",
    "region": "경기",
    "district": "김포시",
    "zone": "고양·파주·김포권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g025",
    "theaCd": "002304",
    "name": "포포시네마",
    "brand": "독립·기타",
    "region": "경기",
    "district": "김포시",
    "zone": "고양·파주·김포권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g026",
    "theaCd": "002273",
    "name": "CGV 김포",
    "brand": "CGV",
    "region": "경기",
    "district": "김포시",
    "zone": "고양·파주·김포권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g027",
    "theaCd": "002048",
    "name": "CGV 김포운양",
    "brand": "CGV",
    "region": "경기",
    "district": "김포시",
    "zone": "고양·파주·김포권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g028",
    "theaCd": "002041",
    "name": "CGV 김포한강",
    "brand": "CGV",
    "region": "경기",
    "district": "김포시",
    "zone": "고양·파주·김포권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g030",
    "theaCd": "002272",
    "lotteId": "3046",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 별내",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "남양주시",
    "zone": "하남·남양주·동북권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3046"
  },
  {
    "id": "g031",
    "theaCd": "002184",
    "lotteId": "3010",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 진접",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "남양주시",
    "zone": "하남·남양주·동북권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3010"
  },
  {
    "id": "g032",
    "theaCd": "002269",
    "name": "메가박스 남양주현대아울렛 스페이스원",
    "brand": "메가박스",
    "region": "경기",
    "district": "남양주시",
    "zone": "하남·남양주·동북권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g033",
    "theaCd": "002054",
    "name": "메가박스 별내",
    "brand": "메가박스",
    "region": "경기",
    "district": "남양주시",
    "zone": "하남·남양주·동북권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g034",
    "theaCd": "002122",
    "name": "메가박스 평내호평역",
    "brand": "메가박스",
    "region": "경기",
    "district": "남양주시",
    "zone": "하남·남양주·동북권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g035",
    "theaCd": "002308",
    "name": "씨네Q 남양주다산점",
    "brand": "씨네Q",
    "region": "경기",
    "district": "남양주시",
    "zone": "하남·남양주·동북권",
    "url": "https://www.cineq.co.kr/"
  },
  {
    "id": "g036",
    "theaCd": "002297",
    "name": "CGV 남양주 화도",
    "brand": "CGV",
    "region": "경기",
    "district": "남양주시",
    "zone": "하남·남양주·동북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g037",
    "theaCd": "002292",
    "name": "CGV 다산",
    "brand": "CGV",
    "region": "경기",
    "district": "남양주시",
    "zone": "하남·남양주·동북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g038",
    "theaCd": "002074",
    "name": "동광극장(구 문화극장3관)",
    "brand": "독립·기타",
    "region": "경기",
    "district": "동두천시",
    "zone": "하남·남양주·동북권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g039",
    "theaCd": "002073",
    "name": "문화극장 1관",
    "brand": "독립·기타",
    "region": "경기",
    "district": "동두천시",
    "zone": "하남·남양주·동북권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g040",
    "theaCd": "002286",
    "name": "문화극장 2관",
    "brand": "독립·기타",
    "region": "경기",
    "district": "동두천시",
    "zone": "하남·남양주·동북권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g041",
    "theaCd": "002301",
    "name": "CGV 동두천",
    "brand": "CGV",
    "region": "경기",
    "district": "동두천시",
    "zone": "하남·남양주·동북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g042",
    "theaCd": "002187",
    "lotteId": "3011",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 부천(신중동역)",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "부천시",
    "zone": "부천·안양·서남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3011"
  },
  {
    "id": "g043",
    "theaCd": "002252",
    "name": "메가박스 부천스타필드시티",
    "brand": "메가박스",
    "region": "경기",
    "district": "부천시",
    "zone": "부천·안양·서남권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g044",
    "theaCd": "002057",
    "name": "CGV 부천",
    "brand": "CGV",
    "region": "경기",
    "district": "부천시",
    "zone": "부천·안양·서남권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g045",
    "theaCd": "002045",
    "name": "CGV 부천역",
    "brand": "CGV",
    "region": "경기",
    "district": "부천시",
    "zone": "부천·안양·서남권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g046",
    "theaCd": "002258",
    "name": "CGV 부천옥길",
    "brand": "CGV",
    "region": "경기",
    "district": "부천시",
    "zone": "부천·안양·서남권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g047",
    "theaCd": "002150",
    "name": "CGV 소풍",
    "brand": "CGV",
    "region": "경기",
    "district": "부천시",
    "zone": "부천·안양·서남권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g048",
    "theaCd": "002113",
    "name": "CGV 역곡",
    "brand": "CGV",
    "region": "경기",
    "district": "부천시",
    "zone": "부천·안양·서남권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g049",
    "theaCd": "002244",
    "lotteId": "3041",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 성남중앙",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "성남시",
    "zone": "성남·용인·수원권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3041"
  },
  {
    "id": "g050",
    "theaCd": "002230",
    "lotteId": "3037",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 위례",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "성남시",
    "zone": "성남·용인·수원권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3037"
  },
  {
    "id": "g051",
    "theaCd": "002213",
    "lotteId": "3047",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 판교",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "성남시",
    "zone": "성남·용인·수원권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3047"
  },
  {
    "id": "g052",
    "theaCd": "002102",
    "name": "메가박스 분당",
    "brand": "메가박스",
    "region": "경기",
    "district": "성남시",
    "zone": "성남·용인·수원권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g053",
    "theaCd": "002112",
    "name": "메가박스 성남모란",
    "brand": "메가박스",
    "region": "경기",
    "district": "성남시",
    "zone": "성남·용인·수원권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g054",
    "theaCd": "002047",
    "name": "CGV 서현",
    "brand": "CGV",
    "region": "경기",
    "district": "성남시",
    "zone": "성남·용인·수원권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g055",
    "theaCd": "002011",
    "name": "CGV 야탑",
    "brand": "CGV",
    "region": "경기",
    "district": "성남시",
    "zone": "성남·용인·수원권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g056",
    "theaCd": "002010",
    "name": "CGV 오리",
    "brand": "CGV",
    "region": "경기",
    "district": "성남시",
    "zone": "성남·용인·수원권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g057",
    "theaCd": "002085",
    "lotteId": "3030",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 광교",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "수원시",
    "zone": "성남·용인·수원권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3030"
  },
  {
    "id": "g058",
    "theaCd": "002264",
    "lotteId": "9130",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 북수원",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "수원시",
    "zone": "성남·용인·수원권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=9130"
  },
  {
    "id": "g059",
    "theaCd": "002249",
    "lotteId": "3043",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 서수원",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "수원시",
    "zone": "성남·용인·수원권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3043"
  },
  {
    "id": "g060",
    "theaCd": "002049",
    "lotteId": "3024",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 수원",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "수원시",
    "zone": "성남·용인·수원권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3024"
  },
  {
    "id": "g061",
    "theaCd": "002007",
    "name": "메가박스 수원",
    "brand": "메가박스",
    "region": "경기",
    "district": "수원시",
    "zone": "성남·용인·수원권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g062",
    "theaCd": "002037",
    "name": "메가박스 수원남문",
    "brand": "메가박스",
    "region": "경기",
    "district": "수원시",
    "zone": "성남·용인·수원권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g063",
    "theaCd": "002309",
    "name": "메가박스 수원스타필드",
    "brand": "메가박스",
    "region": "경기",
    "district": "수원시",
    "zone": "성남·용인·수원권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g064",
    "theaCd": "002306",
    "name": "메가박스 수원인계",
    "brand": "메가박스",
    "region": "경기",
    "district": "수원시",
    "zone": "성남·용인·수원권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g065",
    "theaCd": "002303",
    "name": "메가박스 수원AK플라자",
    "brand": "메가박스",
    "region": "경기",
    "district": "수원시",
    "zone": "성남·용인·수원권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g066",
    "theaCd": "002259",
    "name": "CGV 광교",
    "brand": "CGV",
    "region": "경기",
    "district": "수원시",
    "zone": "성남·용인·수원권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g067",
    "theaCd": "002116",
    "name": "CGV 동수원",
    "brand": "CGV",
    "region": "경기",
    "district": "수원시",
    "zone": "성남·용인·수원권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g068",
    "theaCd": "002182",
    "lotteId": "9088",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 시화",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "시흥시",
    "zone": "부천·안양·서남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=9088"
  },
  {
    "id": "g069",
    "theaCd": "002282",
    "lotteId": "3049",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 시흥장현",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "시흥시",
    "zone": "부천·안양·서남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3049"
  },
  {
    "id": "g070",
    "theaCd": "002228",
    "name": "메가박스 시흥배곧",
    "brand": "메가박스",
    "region": "경기",
    "district": "시흥시",
    "zone": "부천·안양·서남권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g071",
    "theaCd": "002265",
    "name": "메가박스 시흥정왕",
    "brand": "메가박스",
    "region": "경기",
    "district": "시흥시",
    "zone": "부천·안양·서남권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g072",
    "theaCd": "002233",
    "name": "CGV 배곧",
    "brand": "CGV",
    "region": "경기",
    "district": "시흥시",
    "zone": "부천·안양·서남권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g073",
    "theaCd": "002124",
    "lotteId": "3012",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 센트럴락(안산)",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "안산시",
    "zone": "부천·안양·서남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3012"
  },
  {
    "id": "g074",
    "theaCd": "002106",
    "extraTheaCds": [
      "002107"
    ],
    "lotteId": "3004",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 안산",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "안산시",
    "zone": "부천·안양·서남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3004"
  },
  {
    "id": "g075",
    "theaCd": "002068",
    "lotteId": "3028",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 안산고잔",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "안산시",
    "zone": "부천·안양·서남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3028"
  },
  {
    "id": "g076",
    "theaCd": "002087",
    "name": "메가박스 안산중앙",
    "brand": "메가박스",
    "region": "경기",
    "district": "안산시",
    "zone": "부천·안양·서남권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g077",
    "theaCd": "002211",
    "name": "명화극장",
    "brand": "독립·기타",
    "region": "경기",
    "district": "안산시",
    "zone": "부천·안양·서남권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g078",
    "theaCd": "002118",
    "name": "CGV 안산",
    "brand": "CGV",
    "region": "경기",
    "district": "안산시",
    "zone": "부천·안양·서남권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g079",
    "theaCd": "001207",
    "lotteId": "9106",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 안성",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "안성시",
    "zone": "화성·평택·남부권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=9106"
  },
  {
    "id": "g080",
    "theaCd": "002268",
    "name": "메가박스 안성스타필드",
    "brand": "메가박스",
    "region": "경기",
    "district": "안성시",
    "zone": "화성·평택·남부권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g081",
    "theaCd": "002236",
    "name": "CGV 안성",
    "brand": "CGV",
    "region": "경기",
    "district": "안성시",
    "zone": "화성·평택·남부권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g082",
    "theaCd": "002217",
    "lotteId": "3032",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 안양일번가",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "안양시",
    "zone": "부천·안양·서남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3032"
  },
  {
    "id": "g083",
    "theaCd": "002204",
    "extraTheaCds": [
      "002205"
    ],
    "lotteId": "3018",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 평촌(범계역)",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "안양시",
    "zone": "부천·안양·서남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3018"
  },
  {
    "id": "g084",
    "theaCd": "002214",
    "name": "CGV 범계",
    "brand": "CGV",
    "region": "경기",
    "district": "안양시",
    "zone": "부천·안양·서남권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g085",
    "theaCd": "002179",
    "name": "CGV 평촌",
    "brand": "CGV",
    "region": "경기",
    "district": "안양시",
    "zone": "부천·안양·서남권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g086",
    "theaCd": "002257",
    "name": "장흥자동차극장",
    "brand": "독립·기타",
    "region": "경기",
    "district": "양주시",
    "zone": "하남·남양주·동북권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g087",
    "theaCd": "002260",
    "name": "CGV 양주옥정",
    "brand": "CGV",
    "region": "경기",
    "district": "양주시",
    "zone": "하남·남양주·동북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g088",
    "theaCd": "002189",
    "name": "양평시네마",
    "brand": "독립·기타",
    "region": "경기",
    "district": "양평군",
    "zone": "하남·남양주·동북권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g089",
    "theaCd": "002310",
    "name": "메가박스 동탄역점",
    "brand": "메가박스",
    "region": "경기",
    "district": "화성시",
    "zone": "화성·평택·남부권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g090",
    "theaCd": "002253",
    "name": "CGV 오산중앙",
    "brand": "CGV",
    "region": "경기",
    "district": "오산시",
    "zone": "화성·평택·남부권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g091",
    "theaCd": "002251",
    "lotteId": "3044",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 수지",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "용인시",
    "zone": "성남·용인·수원권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3044"
  },
  {
    "id": "g092",
    "theaCd": "002238",
    "lotteId": "3039",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 용인기흥",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "용인시",
    "zone": "성남·용인·수원권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3039"
  },
  {
    "id": "g093",
    "theaCd": "002246",
    "lotteId": "3040",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 용인역북",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "용인시",
    "zone": "성남·용인·수원권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3040"
  },
  {
    "id": "g094",
    "theaCd": "002262",
    "name": "메가박스 용인기흥",
    "brand": "메가박스",
    "region": "경기",
    "district": "용인시",
    "zone": "성남·용인·수원권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g095",
    "theaCd": "002245",
    "name": "메가박스 용인테크노밸리",
    "brand": "메가박스",
    "region": "경기",
    "district": "용인시",
    "zone": "성남·용인·수원권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g096",
    "theaCd": "002237",
    "name": "씨네Q 광교상현",
    "brand": "씨네Q",
    "region": "경기",
    "district": "용인시",
    "zone": "성남·용인·수원권",
    "url": "https://www.cineq.co.kr/"
  },
  {
    "id": "g097",
    "theaCd": "002241",
    "name": "한국민속촌 자동차극장",
    "brand": "독립·기타",
    "region": "경기",
    "district": "용인시",
    "zone": "성남·용인·수원권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g098",
    "theaCd": "002279",
    "name": "CGV 기흥",
    "brand": "CGV",
    "region": "경기",
    "district": "용인시",
    "zone": "성남·용인·수원권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g099",
    "theaCd": "002188",
    "name": "CGV 동백",
    "brand": "CGV",
    "region": "경기",
    "district": "용인시",
    "zone": "성남·용인·수원권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g100",
    "theaCd": "002125",
    "name": "CGV 신세계경기",
    "brand": "CGV",
    "region": "경기",
    "district": "용인시",
    "zone": "성남·용인·수원권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g101",
    "theaCd": "002232",
    "name": "CGV 용인",
    "brand": "CGV",
    "region": "경기",
    "district": "용인시",
    "zone": "성남·용인·수원권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g102",
    "theaCd": "002294",
    "name": "CGV DRIVE IN 용인크랙사이드",
    "brand": "CGV",
    "region": "경기",
    "district": "용인시",
    "zone": "성남·용인·수원권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g103",
    "theaCd": "002221",
    "lotteId": "3033",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 의정부민락",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "의정부시",
    "zone": "하남·남양주·동북권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3033"
  },
  {
    "id": "g104",
    "theaCd": "002218",
    "name": "메가박스 의정부민락",
    "brand": "메가박스",
    "region": "경기",
    "district": "의정부시",
    "zone": "하남·남양주·동북권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g105",
    "theaCd": "001192",
    "name": "CGV 의정부",
    "brand": "CGV",
    "region": "경기",
    "district": "의정부시",
    "zone": "하남·남양주·동북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g106",
    "theaCd": "002061",
    "name": "CGV 이천",
    "brand": "CGV",
    "region": "경기",
    "district": "이천시",
    "zone": "성남·용인·수원권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g107",
    "theaCd": "002302",
    "lotteId": "9113",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 파주롯데아울렛",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "파주시",
    "zone": "고양·파주·김포권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=9113"
  },
  {
    "id": "g108",
    "theaCd": "002266",
    "lotteId": "9126",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 파주야당",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "파주시",
    "zone": "고양·파주·김포권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=9126"
  },
  {
    "id": "g109",
    "theaCd": "002225",
    "lotteId": "3034",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 파주운정",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "파주시",
    "zone": "고양·파주·김포권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3034"
  },
  {
    "id": "g110",
    "theaCd": "002052",
    "name": "메가박스 파주금촌",
    "brand": "메가박스",
    "region": "경기",
    "district": "파주시",
    "zone": "고양·파주·김포권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g111",
    "theaCd": "002226",
    "name": "메가박스 파주운정",
    "brand": "메가박스",
    "region": "경기",
    "district": "파주시",
    "zone": "고양·파주·김포권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g112",
    "theaCd": "001280",
    "name": "밀크북 바이 모노플렉스",
    "brand": "독립·기타",
    "region": "경기",
    "district": "파주시",
    "zone": "고양·파주·김포권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g113",
    "theaCd": "002149",
    "name": "자유로자동차극장",
    "brand": "독립·기타",
    "region": "경기",
    "district": "파주시",
    "zone": "고양·파주·김포권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g114",
    "theaCd": "002254",
    "name": "퍼스트가든 자동차극장",
    "brand": "독립·기타",
    "region": "경기",
    "district": "파주시",
    "zone": "고양·파주·김포권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g115",
    "theaCd": "002219",
    "name": "헤이리시네마",
    "brand": "독립·기타",
    "region": "경기",
    "district": "파주시",
    "zone": "고양·파주·김포권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g116",
    "theaCd": "002046",
    "name": "CGV 파주문산",
    "brand": "CGV",
    "region": "경기",
    "district": "파주시",
    "zone": "고양·파주·김포권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g117",
    "theaCd": "002313",
    "name": "CGV 파주운정",
    "brand": "CGV",
    "region": "경기",
    "district": "파주시",
    "zone": "고양·파주·김포권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g118",
    "theaCd": "002175",
    "lotteId": "3029",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 송탄",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "평택시",
    "zone": "화성·평택·남부권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3029"
  },
  {
    "id": "g119",
    "theaCd": "002042",
    "name": "메가박스 평택비전",
    "brand": "메가박스",
    "region": "경기",
    "district": "평택시",
    "zone": "화성·평택·남부권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g120",
    "theaCd": "002140",
    "name": "평택호자동차극장",
    "brand": "독립·기타",
    "region": "경기",
    "district": "평택시",
    "zone": "화성·평택·남부권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g121",
    "theaCd": "002176",
    "name": "CGV 평택",
    "brand": "CGV",
    "region": "경기",
    "district": "평택시",
    "zone": "화성·평택·남부권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g122",
    "theaCd": "002284",
    "name": "CGV 평택고덕",
    "brand": "CGV",
    "region": "경기",
    "district": "평택시",
    "zone": "화성·평택·남부권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g123",
    "theaCd": "002200",
    "name": "CGV 평택소사",
    "brand": "CGV",
    "region": "경기",
    "district": "평택시",
    "zone": "화성·평택·남부권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g124",
    "theaCd": "002154",
    "name": "광릉수목원자동차극장",
    "brand": "독립·기타",
    "region": "경기",
    "district": "포천시",
    "zone": "하남·남양주·동북권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g125",
    "theaCd": "002248",
    "name": "포천자동차극장",
    "brand": "독립·기타",
    "region": "경기",
    "district": "포천시",
    "zone": "하남·남양주·동북권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g126",
    "theaCd": "002255",
    "name": "포천클라우드시네마",
    "brand": "독립·기타",
    "region": "경기",
    "district": "포천시",
    "zone": "하남·남양주·동북권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g127",
    "theaCd": "002263",
    "name": "CGV 포천",
    "brand": "CGV",
    "region": "경기",
    "district": "포천시",
    "zone": "하남·남양주·동북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g128",
    "theaCd": "002275",
    "lotteId": "9129",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 하남미사",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "하남시",
    "zone": "하남·남양주·동북권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=9129"
  },
  {
    "id": "g129",
    "theaCd": "002235",
    "name": "메가박스 미사강변",
    "brand": "메가박스",
    "region": "경기",
    "district": "하남시",
    "zone": "하남·남양주·동북권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g130",
    "theaCd": "002223",
    "name": "메가박스 하남스타필드",
    "brand": "메가박스",
    "region": "경기",
    "district": "하남시",
    "zone": "하남·남양주·동북권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g131",
    "theaCd": "002243",
    "name": "CGV 스타필드시티위례",
    "brand": "CGV",
    "region": "경기",
    "district": "하남시",
    "zone": "하남·남양주·동북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g132",
    "theaCd": "002270",
    "name": "CGV 하남미사",
    "brand": "CGV",
    "region": "경기",
    "district": "하남시",
    "zone": "하남·남양주·동북권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g133",
    "theaCd": "002276",
    "extraTheaCds": [
      "002277"
    ],
    "lotteId": "3048",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 동탄",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "화성시",
    "zone": "화성·평택·남부권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3048"
  },
  {
    "id": "g134",
    "theaCd": "002119",
    "lotteId": "3017",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 병점",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "화성시",
    "zone": "화성·평택·남부권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3017"
  },
  {
    "id": "g135",
    "theaCd": "002224",
    "lotteId": "3036",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 향남",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "화성시",
    "zone": "화성·평택·남부권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=3036"
  },
  {
    "id": "g136",
    "theaCd": "002072",
    "name": "메가박스 동탄",
    "brand": "메가박스",
    "region": "경기",
    "district": "화성시",
    "zone": "화성·평택·남부권",
    "url": "https://www.megabox.co.kr/theater/time"
  },
  {
    "id": "g137",
    "theaCd": "002305",
    "name": "씨네Q 동탄",
    "brand": "씨네Q",
    "region": "경기",
    "district": "화성시",
    "zone": "화성·평택·남부권",
    "url": "https://www.cineq.co.kr/"
  },
  {
    "id": "g138",
    "theaCd": "002285",
    "name": "안영채 X 모노플렉스",
    "brand": "독립·기타",
    "region": "경기",
    "district": "화성시",
    "zone": "화성·평택·남부권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g139",
    "theaCd": "002293",
    "name": "화성시 작은영화관",
    "brand": "독립·기타",
    "region": "경기",
    "district": "화성시",
    "zone": "화성·평택·남부권",
    "url": "https://www.dtryx.com/"
  },
  {
    "id": "g140",
    "theaCd": "002185",
    "name": "CGV 동탄",
    "brand": "CGV",
    "region": "경기",
    "district": "화성시",
    "zone": "화성·평택·남부권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g141",
    "theaCd": "002299",
    "name": "CGV 동탄그랑파사쥬",
    "brand": "CGV",
    "region": "경기",
    "district": "화성시",
    "zone": "화성·평택·남부권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g142",
    "theaCd": "002234",
    "name": "CGV 동탄역",
    "brand": "CGV",
    "region": "경기",
    "district": "화성시",
    "zone": "화성·평택·남부권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g143",
    "theaCd": "002256",
    "name": "CGV 동탄호수공원",
    "brand": "CGV",
    "region": "경기",
    "district": "화성시",
    "zone": "화성·평택·남부권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g144",
    "theaCd": "002250",
    "name": "CGV 화성봉담",
    "brand": "CGV",
    "region": "경기",
    "district": "화성시",
    "zone": "화성·평택·남부권",
    "url": "https://cgv.co.kr/cnm/movieBook/cinema"
  },
  {
    "id": "g145",
    "theaCd": "",
    "lotteId": "9100",
    "lotteDiv": "1|0002",
    "name": "롯데시네마 인덕원",
    "brand": "롯데시네마",
    "region": "경기",
    "district": "안양시",
    "zone": "부천·안양·서남권",
    "url": "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0002&cinemaID=9100"
  }
]

TRAILING_FORMAT_PAREN_RE = re.compile(
    r"\s*\((?:디지털[^)]*|필름[^)]*|더빙[^)]*|자막[^)]*|한글자막[^)]*|영문자막[^)]*|배리어프리[^)]*|"
    r"무대인사[^)]*|GV[^)]*|시사회[^)]*|얼터너티브[^)]*|라이브뷰잉[^)]*|LIVE\s*VIEWING[^)]*|"
    r"2D[^)]*|3D[^)]*|4D[^)]*|4K[^)]*|IMAX[^)]*|DOLBY[^)]*|ATMOS[^)]*|SCREENX[^)]*|MX4D[^)]*|"
    r"SUPER[^)]*|LASER[^)]*|LED[^)]*|광음[^)]*|샤롯데[^)]*|리클라이너[^)]*|부티크[^)]*|프리미엄[^)]*)\)\s*$",
    flags=re.I,
)


def normalize_time(raw: Any) -> str:
    s = str(raw or "").strip()
    m = re.match(r"^(\d{1,2}):(\d{2})$", s) or re.match(r"^(\d{2})(\d{2})$", s)
    if not m:
        return ""
    hh, mm = int(m.group(1)), int(m.group(2))
    if mm < 0 or mm > 59:
        return ""
    if 24 <= hh < 32:
        hh -= 24
    if hh < 0 or hh > 23:
        return ""
    return f"{hh:02d}:{mm:02d}"


def effective_minutes(hhmm: str) -> int:
    parts = hhmm.split(":")
    if len(parts) != 2:
        return 0
    h, m = int(parts[0]), int(parts[1])
    raw = h * 60 + m
    return raw + 1440 if h < 6 else raw


def extract_event_tags(raw: Any) -> list[str]:
    s = str(raw or "")
    out: list[str] = []
    if re.search(r"무대인사", s, flags=re.I):
        out.append("무대인사")
    if re.search(r"\bGV\b|관객과의\s*대화|시네마\s*토크", s, flags=re.I):
        out.append("GV")
    if re.search(r"라이브\s*뷰잉|LIVE\s*VIEWING", s, flags=re.I):
        out.append("라이브뷰잉")
    if re.search(r"시사회", s, flags=re.I):
        out.append("시사회")
    return out


def clean_movie_title(raw: Any) -> str:
    t = str(raw or "").strip()
    if ";" in t:
        t = t.split(";")[-1].strip()
    t = re.sub(
        r"^\[(무대인사|GV|자막|더빙|단독|특가|재개봉|기획전|스페셜|시사회|라이브뷰잉)[^\]]*\]\s*",
        "",
        t,
        flags=re.I,
    )
    t = re.sub(
        r"\s*\[(무대인사|GV|자막|더빙|단독|특가|재개봉|기획전|스페셜|시사회)\]\s*$",
        "",
        t,
        flags=re.I,
    ).strip()
    for _ in range(3):
        nxt = TRAILING_FORMAT_PAREN_RE.sub("", t).strip()
        if nxt == t or not nxt:
            break
        t = nxt
    return t


def norm_title_key(t: Any) -> str:
    s = str(t or "").strip()
    if ";" in s:
        s = s.split(";")[-1].strip()
    s = re.sub(r"\[[^\]]*\]", "", s)
    s = re.sub(r"<[^>]*>", "", s)
    s = re.sub(r"\([^)]*\)", "", s)
    s = re.sub(r"(?:^|[\s._·-])(4dx|imax|screenx|dolby|atmos|mx4d|laser|2d|3d|4k)(?=$|[\s._·-])", " ", s, flags=re.I)
    s = re.sub(r"(4dx|imax|screenx|dolby|atmos|mx4d|2d|3d|4k)$", "", s, flags=re.I)
    s = re.sub(r"(더빙판|자막판|더빙|자막|감독판|확장판|리마스터링|디지털)$", "", s)
    return re.sub(r"[^가-힣a-zA-Z0-9]", "", s).lower()


def detect_format(screen_name: str, extra_text: str = "", is_indep: bool = False) -> tuple[str, bool]:
    s = f"{screen_name} {extra_text}".upper()
    if "IMAX" in s or "아이맥스" in s:
        return "IMAX", True
    if (
        "DOLBY CINEMA" in s
        or "DOLBYCINEMA" in s
        or "DOLBY VISION" in s
        or "DOLBYVISION" in s
        or re.search(r"\bDVA\b", s)
        or "돌비시네마" in s
        or "돌비 시네마" in s
        or "돌비비전" in s
        or "돌비 비전" in s
    ):
        return "돌비 시네마", True
    if "ATMOS" in s or "애트모스" in s or "돌비" in s or "DOLBY" in s:
        return "돌비 애트모스", True
    if "4DX" in s or "MX4D" in s or "SUPER 4D" in s or "수퍼4D" in s:
        return "4DX·MX4D", True
    if "SCREENX" in s or "스크린X" in s:
        return "SCREENX", True
    if "SUPER PLEX" in s or "수퍼플렉스" in s or "SUPERPLEX" in s:
        return "수퍼플렉스", True
    if "광음" in s:
        return "광음시네마", True
    if "LED" in s or "수퍼 S" in s or "오닉스" in s:
        return "LED", True
    if any(k in s for k in ("샤롯데", "CHARLOTTE", "부티크", "씨네컴포트", "리클라이너", "스위트", "CINE DE CHEF", "씨네드쉐프", "TEMPUR", "템퍼", "GOLD CLASS", "골드클래스", "PRIVATE BOX", "PREMIUM", "SALON")):
        return "프리미엄관", True
    if is_indep or any(k in s for k in ("아르떼", "아트하우스", "필름소사이어티", "아트나인")):
        return "아트하우스·독립영화관", True
    return "2D", False


def open_kobis_session() -> tuple[requests.Session, str]:
    sess = requests.Session()
    sess.headers.update({"User-Agent": BROWSER_UA, "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8"})
    resp = sess.get(KOBIS_PAGE_URL, timeout=20)
    resp.raise_for_status()
    html = resp.text
    m = (
        re.search(r"findSchedule\.do\?CSRFToken=([A-Za-z0-9_=-]+)", html)
        or re.search(r"CSRFToken=([A-Za-z0-9_=-]{16,})", html)
        or re.search(r"name=.CSRFToken.[^>]*value=.([A-Za-z0-9_=-]+).", html, re.I)
    )
    return sess, (m.group(1) if m else "")


def fetch_raw_rows(sess: requests.Session, csrf: str, thea_cd: str, show_dt: str) -> tuple[list[dict[str, Any]], bool]:
    if not thea_cd:
        return [], True
    headers = {
        "User-Agent": BROWSER_UA,
        "Referer": KOBIS_PAGE_URL,
        "Origin": "https://www.kobis.or.kr",
        "X-Requested-With": "XMLHttpRequest",
        "Accept": "application/json, text/javascript, */*; q=0.01",
    }
    if csrf:
        try:
            r = sess.post(f"{KOBIS_SCHEDULE_URL}?CSRFToken={csrf}", data={"theaCd": thea_cd, "showDt": show_dt}, headers=headers, timeout=15)
            if r.ok:
                j = r.json()
                if isinstance(j.get("schedule"), list):
                    return j["schedule"], True
        except Exception:
            pass
    try:
        r2 = sess.post(KOBIS_SCHEDULE_XLS_URL, data={"theaCd": thea_cd, "showDt": show_dt, "fn_success": "exportSurveyToExcel"}, headers=headers, timeout=15)
        if r2.ok:
            j2 = r2.json()
            if isinstance(j2.get("rs"), list):
                return j2["rs"], True
            if isinstance(j2.get("schedule"), list):
                return j2["schedule"], True
    except Exception:
        pass
    return [], False


def fetch_one_theater_schedule(sess: requests.Session, csrf: str, th: dict[str, Any], date_ymd: str) -> tuple[str, bool, list[dict[str, Any]]]:
    show_dt = date_ymd.replace("-", "")
    codes = [c for c in ([th.get("theaCd", "")] + list(th.get("extraTheaCds") or [])) if c]
    rows: list[dict[str, Any]] = []
    any_ok = False
    for cd in codes:
        part, ok = fetch_raw_rows(sess, csrf, cd, show_dt)
        if ok:
            any_ok = True
        rows.extend(part)
    if not rows:
        return th["id"], any_ok, []

    is_indep = th["brand"] == "독립·기타"
    out: list[dict[str, Any]] = []
    for i, row in enumerate(rows):
        raw_nm = str(row.get("movieNm") or "").strip()
        title = clean_movie_title(raw_nm)
        if not title:
            continue
        hall = str(row.get("scrnNm") or "일반관").strip()
        ev_tags = extract_event_tags(raw_nm)
        fmt, is_special = detect_format(hall, raw_nm, is_indep)
        times_raw = [x.strip() for x in str(row.get("showTm") or "").split(",") if x.strip()]
        for t_idx, tr in enumerate(times_raw):
            st = normalize_time(tr)
            if not st:
                continue
            mins = effective_minutes(st)
            is_late = mins >= 22 * 60
            is_early = (not is_late) and (360 <= mins < 10 * 60 + 30)
            tags: list[str] = []
            if is_early:
                tags.append("조조")
            if is_late:
                tags.append("심야")
            for tg in ev_tags:
                if tg not in tags:
                    tags.append(tg)
            safe_hall = re.sub(r"[^가-힣a-zA-Z0-9]", "", hall) or str(i)
            out.append({
                "id": f"{date_ymd}_{th['id']}_{safe_hall}_{t_idx}_{st}",
                "date": date_ymd,
                "theaterId": th["id"],
                "theaterName": th["name"],
                "movieId": f"live_mv_{title}",
                "movieTitle": title,
                "time": st,
                "endTime": None,
                "ageRating": None,
                "hall": hall,
                "format": fmt,
                "isSpecial": is_special,
                "tags": tags,
                "cheap": bool(is_early or is_late),
                "seatsLeft": None,
                "seatsTotal": None,
                "checkedAt": None,
            })
    return th["id"], True, out


def fetch_one_lotte_only_schedule(th: dict[str, Any], date_ymd: str) -> tuple[str, bool, list[dict[str, Any]]]:
    lotte_id = str(th.get("lotteId") or "").strip()
    lotte_div = str(th.get("lotteDiv") or "").strip()
    if not lotte_id or not lotte_div:
        return th["id"], False, []
    param_obj = {
        "MethodName": "GetPlaySequence",
        "channelType": "HO",
        "osType": "W",
        "osVersion": BROWSER_UA,
        "playDate": date_ymd,
        "cinemaID": f"{lotte_div}|{lotte_id}",
        "representationMovieCode": "",
    }
    try:
        resp = requests.post(
            LOTTE_API_URL,
            files={"paramList": (None, json.dumps(param_obj, ensure_ascii=False))},
            headers={
                "User-Agent": BROWSER_UA,
                "Referer": "https://www.lottecinema.co.kr/NLCHS/Ticketing",
                "Origin": "https://www.lottecinema.co.kr",
            },
            timeout=15,
        )
        if not resp.ok:
            return th["id"], False, []
        data = resp.json()
        items = ((data or {}).get("PlaySeqs") or {}).get("Items")
        if not isinstance(items, list):
            return th["id"], False, []
        out: list[dict[str, Any]] = []
        for idx, it in enumerate(items):
            raw_nm = str(it.get("MovieNameKR") or "").strip()
            title = clean_movie_title(raw_nm)
            st = normalize_time(it.get("StartTime"))
            if not title or not st:
                continue
            et = normalize_time(it.get("EndTime")) or None
            hall = str(it.get("ScreenNameKR") or f"{it.get('ScreenNo') or 1}관").strip()
            extra_txt = f"{it.get('SpecialType') or ''} {it.get('SuperTypeNameKR') or ''} {it.get('FilmNameKR') or ''} {it.get('SoundTypeNameKR') or ''}"
            fmt, is_special = detect_format(hall, extra_txt, False)
            mins = effective_minutes(st)
            grp_nm = str(it.get("SequenceNoGroupNameKR") or "")
            is_late = ("심야" in grp_nm) or (mins >= 22 * 60)
            is_early = (not is_late) and (("조조" in grp_nm) or (360 <= mins < 10 * 60 + 30))
            tags: list[str] = []
            if is_early:
                tags.append("조조")
            if is_late:
                tags.append("심야")
            for tg in extract_event_tags(raw_nm):
                if tg not in tags:
                    tags.append(tg)
            out.append({
                "id": f"{date_ymd}_{th['id']}_{it.get('ScreenID') or idx}_{it.get('PlaySequence') or idx}_{st}",
                "date": date_ymd,
                "theaterId": th["id"],
                "theaterName": th["name"],
                "movieId": f"live_mv_{title}",
                "movieTitle": title,
                "time": st,
                "endTime": et,
                "ageRating": None,
                "hall": hall,
                "format": fmt,
                "isSpecial": is_special,
                "tags": tags,
                "cheap": bool(is_early or is_late),
                "seatsLeft": None,
                "seatsTotal": None,
                "checkedAt": None,
            })
        return th["id"], True, out
    except Exception:
        return th["id"], False, []


def dedup_showtimes(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: dict[str, dict[str, Any]] = {}
    for s in items:
        hall_key = re.sub(r"\s+", "", str(s.get("hall") or ""))
        key = f"{s['date']}_{s['theaterId']}_{hall_key}_{s['time']}_{norm_title_key(s['movieTitle'])}"
        if key not in seen:
            seen[key] = s
    return list(seen.values())


def main() -> int:
    collect_days = max(1, min(14, int(os.environ.get("COLLECT_DAYS", "13"))))
    now_kst = datetime.now(KST)
    target_dates = [(now_kst + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(collect_days)]
    valid_date_set = set(target_dates)

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    DAYS_DIR.mkdir(parents=True, exist_ok=True)

    # 지난 날짜 샤드 파일 자동 정리 (Git 저장소 비대화 방지)
    for old_file in DAYS_DIR.glob("*.json"):
        m = re.match(r"^(20\d{2}-\d{2}-\d{2})_", old_file.name)
        if m and m.group(1) not in valid_date_set:
            old_file.unlink(missing_ok=True)

    sess, csrf = open_kobis_session()
    kobis_targets = [t for t in MASTER_THEATERS if t.get("theaCd")]
    lotte_only_targets = [t for t in MASTER_THEATERS if not t.get("theaCd") and t.get("lotteId") and t.get("lotteDiv")]
    all_targets = kobis_targets + lotte_only_targets
    seoul_ids = [t["id"] for t in all_targets if t["region"] == "서울"]
    gg_ids = [t["id"] for t in all_targets if t["region"] == "경기"]
    seoul_id_set = set(seoul_ids)
    gg_id_set = set(gg_ids)
    print(f"[INFO] 세션 연결 완료 (전체 {len(all_targets)}곳: KOBIS {len(kobis_targets)} + 롯데단독 {len(lotte_only_targets)})")

    avail_dates: dict[str, Any] = {}
    updated_iso = datetime.now(KST).isoformat(timespec="seconds")

    for date_ymd in target_dates:
        day_shows: list[dict[str, Any]] = []
        responded_ids: list[str] = []
        with ThreadPoolExecutor(max_workers=10) as pool:
            futures = [pool.submit(fetch_one_theater_schedule, sess, csrf, th, date_ymd) for th in kobis_targets]
            futures.extend(pool.submit(fetch_one_lotte_only_schedule, th, date_ymd) for th in lotte_only_targets)
            for fut in futures:
                tid, ok_flag, parsed_rows = fut.result()
                if ok_flag:
                    responded_ids.append(tid)
                day_shows.extend(parsed_rows)
        responded_id_set = set(responded_ids)

        deduped = dedup_showtimes(day_shows)
        seoul_file = DAYS_DIR / f"{date_ymd}_seoul.json"
        gg_file = DAYS_DIR / f"{date_ymd}_gyeonggi.json"

        # KOBIS 일시 점검·네트워크 장애로 전체 0건이 반환될 경우 기존 정상 샤드 보존
        if not deduped and (seoul_file.exists() or gg_file.exists()):
            preserved: list[dict[str, Any]] = []
            for ef in (seoul_file, gg_file):
                if ef.exists():
                    try:
                        ej = json.loads(ef.read_text(encoding="utf-8"))
                        if isinstance(ej.get("showtimes"), list):
                            preserved.extend(ej["showtimes"])
                    except Exception:
                        pass
            if preserved:
                deduped = preserved

        seoul_shows = [s for s in deduped if s["theaterId"] in seoul_id_set]
        gg_shows = [s for s in deduped if s["theaterId"] in gg_id_set]

        open_theaters = sorted({s["theaterId"] for s in deduped})
        movies_matrix: dict[str, dict[str, int]] = {}
        specials_matrix: dict[str, dict[str, int]] = {}
        for s in deduped:
            nk = norm_title_key(s["movieTitle"])
            if nk:
                th_map = movies_matrix.setdefault(nk, {})
                th_map[s["theaterId"]] = th_map.get(s["theaterId"], 0) + 1
            if s.get("isSpecial") and s.get("format"):
                sp_map = specials_matrix.setdefault(str(s["format"]), {})
                sp_map[s["theaterId"]] = sp_map.get(s["theaterId"], 0) + 1

        scanned_valid = [t["id"] for t in all_targets if t["id"] in responded_id_set] or [t["id"] for t in all_targets if t["id"] in open_theaters]
        covered_seoul = [tid for tid in seoul_ids if tid in responded_id_set]
        covered_gg = [tid for tid in gg_ids if tid in responded_id_set]

        avail_dates[date_ymd] = {
            "scanned": scanned_valid,
            "open": open_theaters,
            "movies": movies_matrix,
            "specials": specials_matrix,
        }

        (DAYS_DIR / f"{date_ymd}_seoul.json").write_text(
            json.dumps({
                "updatedAt": updated_iso,
                "date": date_ymd,
                "region": "seoul",
                "coveredTheaterIds": covered_seoul,
                "showtimes": seoul_shows,
            }, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        (DAYS_DIR / f"{date_ymd}_gyeonggi.json").write_text(
            json.dumps({
                "updatedAt": updated_iso,
                "date": date_ymd,
                "region": "gyeonggi",
                "coveredTheaterIds": covered_gg,
                "showtimes": gg_shows,
            }, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        print(f"  [{date_ymd}] 서울 {len(seoul_shows)}회 / 경기 {len(gg_shows)}회 (오픈 극장 {len(open_theaters)}곳)")
        time.sleep(0.25)

    AVAIL_JSON.write_text(
        json.dumps({"updatedAt": updated_iso, "dates": avail_dates}, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    LEGACY_JSON.write_text(
        json.dumps({"updatedAt": updated_iso, "sharded": True}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"[OK] {AVAIL_JSON} 및 지역별 샤드 저장 완료")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
