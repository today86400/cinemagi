#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
무비막이 — KOBIS(영화관입장권통합전산망) 기반 서울 CGV · 메가박스 · 씨네Q · 독립·예술영화관 13일치 상영시간표 자동 수집기
하루 2회(오전 7시, 오후 3시 KST) data/showtimes.json을 갱신하여 초기 응답 속도를 더욱 높여 줍니다.
(수집 전이거나 아직 캐시가 없는 날짜도 functions/api/showtimes.js의 실시간 KOBIS 배치 폴백으로 즉시 조회됩니다.)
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

ROOT_DIR = Path(__file__).resolve().parent.parent
OUTPUT_JSON = ROOT_DIR / "data" / "showtimes.json"

# KOBIS 서울 비롯데 상영관 67곳 (CGV 30 + 메가박스 17 + 씨네Q 1 + 독립·예술관 19)
KOBIS_SEOUL_THEATERS: list[dict[str, str]] = [
    # CGV (30곳)
    {"theaCd": "001127", "id": "s01", "name": "CGV 대학로", "brand": "CGV", "district": "종로구", "zone": "도심·용산권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001099", "id": "s02", "name": "CGV 피카디리1958", "brand": "CGV", "district": "종로구", "zone": "도심·용산권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001247", "id": "s06", "name": "CGV 동대문", "brand": "CGV", "district": "중구", "zone": "도심·용산권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001057", "id": "s07", "name": "CGV 명동", "brand": "CGV", "district": "중구", "zone": "도심·용산권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001088", "id": "s12", "name": "CGV 용산아이파크몰", "brand": "CGV", "district": "용산구", "zone": "도심·용산권", "url": "https://cgv.co.kr/cnm/movieBook/cinema?siteNo=0013"},
    {"theaCd": "001245", "id": "s88", "name": "CINE de CHEF 용산아이파크몰", "brand": "CGV", "district": "용산구", "zone": "도심·용산권", "url": "https://cgv.co.kr/cnm/movieBook/cinema?siteNo=0013"},
    {"theaCd": "001123", "id": "s14", "name": "CGV 강남", "brand": "CGV", "district": "강남구", "zone": "강남·동남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema?siteNo=0056"},
    {"theaCd": "001111", "id": "s15", "name": "CGV 압구정", "brand": "CGV", "district": "강남구", "zone": "강남·동남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001128", "id": "s87", "name": "CINE de CHEF 압구정", "brand": "CGV", "district": "강남구", "zone": "강남·동남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001186", "id": "s16", "name": "CGV 청담씨네시티", "brand": "CGV", "district": "강남구", "zone": "강남·동남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema?siteNo=0107"},
    {"theaCd": "001284", "id": "s86", "name": "CGV Salon 서초", "brand": "CGV", "district": "서초구", "zone": "강남·동남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001230", "id": "s24", "name": "CGV 천호", "brand": "CGV", "district": "강동구", "zone": "강남·동남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001298", "id": "s25", "name": "CGV 고덕강일", "brand": "CGV", "district": "강동구", "zone": "강남·동남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001222", "id": "s28", "name": "CGV 홍대", "brand": "CGV", "district": "마포구", "zone": "홍대·서북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001283", "id": "s29", "name": "CGV 연남", "brand": "CGV", "district": "마포구", "zone": "홍대·서북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001205", "id": "s35", "name": "CGV 신촌아트레온", "brand": "CGV", "district": "서대문구", "zone": "홍대·서북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001106", "id": "s40", "name": "CGV 불광", "brand": "CGV", "district": "은평구", "zone": "홍대·서북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001158", "id": "s42", "name": "CGV 영등포타임스퀘어", "brand": "CGV", "district": "영등포구", "zone": "영등포·서남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001034", "id": "s43", "name": "CGV 여의도", "brand": "CGV", "district": "영등포구", "zone": "영등포·서남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001017", "id": "s48", "name": "CGV 구로", "brand": "CGV", "district": "구로구", "zone": "영등포·서남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema?siteNo=0010"},
    {"theaCd": "001270", "id": "s53", "name": "CGV 등촌", "brand": "CGV", "district": "강서구", "zone": "영등포·서남권", "url": "https://cgv.co.kr/cnm/movieBook/cinema?siteNo=0230"},
    {"theaCd": "001154", "id": "s64", "name": "CGV 왕십리", "brand": "CGV", "district": "성동구", "zone": "왕십리·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema?siteNo=0074"},
    {"theaCd": "001016", "id": "s65", "name": "CGV 강변", "brand": "CGV", "district": "광진구", "zone": "왕십리·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001251", "id": "s85", "name": "CGV 건대입구", "brand": "CGV", "district": "광진구", "zone": "왕십리·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001236", "id": "s71", "name": "CGV 상봉", "brand": "CGV", "district": "중랑구", "zone": "왕십리·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001271", "id": "s74", "name": "CGV 성신여대입구", "brand": "CGV", "district": "성북구", "zone": "왕십리·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001124", "id": "s76", "name": "CGV 미아", "brand": "CGV", "district": "강북구", "zone": "왕십리·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001257", "id": "s77", "name": "CGV 수유", "brand": "CGV", "district": "강북구", "zone": "왕십리·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001289", "id": "s79", "name": "CGV 방학", "brand": "CGV", "district": "도봉구", "zone": "왕십리·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema"},
    {"theaCd": "001203", "id": "s80", "name": "CGV 중계", "brand": "CGV", "district": "노원구", "zone": "왕십리·동북권", "url": "https://cgv.co.kr/cnm/movieBook/cinema?siteNo=0131"},
    # 메가박스 (17곳)
    {"theaCd": "001003", "id": "s17", "name": "메가박스 코엑스", "brand": "메가박스", "district": "강남구", "zone": "강남·동남권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1351"},
    {"theaCd": "001101", "id": "s20", "name": "메가박스 강남", "brand": "메가박스", "district": "서초구", "zone": "강남·동남권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1372"},
    {"theaCd": "001030", "id": "s21", "name": "메가박스 센트럴", "brand": "메가박스", "district": "서초구", "zone": "강남·동남권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1371"},
    {"theaCd": "001241", "id": "s23", "name": "메가박스 송파파크하비오", "brand": "메가박스", "district": "송파구", "zone": "강남·동남권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1381"},
    {"theaCd": "001258", "id": "s27", "name": "메가박스 강동", "brand": "메가박스", "district": "강동구", "zone": "강남·동남권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1341"},
    {"theaCd": "001272", "id": "s31", "name": "메가박스 홍대", "brand": "메가박스", "district": "마포구", "zone": "홍대·서북권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1212"},
    {"theaCd": "001267", "id": "s32", "name": "메가박스 상암월드컵경기장", "brand": "메가박스", "district": "마포구", "zone": "홍대·서북권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1211"},
    {"theaCd": "001117", "id": "s36", "name": "메가박스 신촌", "brand": "메가박스", "district": "서대문구", "zone": "홍대·서북권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1202"},
    {"theaCd": "001246", "id": "s54", "name": "메가박스 마곡", "brand": "메가박스", "district": "강서구", "zone": "영등포·서남권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1572"},
    {"theaCd": "001228", "id": "s55", "name": "메가박스 화곡", "brand": "메가박스", "district": "강서구", "zone": "영등포·서남권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1571"},
    {"theaCd": "001112", "id": "s56", "name": "메가박스 목동", "brand": "메가박스", "district": "양천구", "zone": "영등포·서남권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1581"},
    {"theaCd": "001291", "id": "s57", "name": "메가박스 더 부티크 목동현대백화점", "brand": "메가박스", "district": "양천구", "zone": "영등포·서남권", "url": "https://www.megabox.co.kr/theater/time"},
    {"theaCd": "001125", "id": "s58", "name": "메가박스 이수", "brand": "메가박스", "district": "동작구", "zone": "영등포·서남권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1561"},
    {"theaCd": "001299", "id": "s67", "name": "메가박스 구의이스트폴", "brand": "메가박스", "district": "광진구", "zone": "왕십리·동북권", "url": "https://www.megabox.co.kr/theater/time?brchNo=0090"},
    {"theaCd": "001268", "id": "s68", "name": "메가박스 군자", "brand": "메가박스", "district": "광진구", "zone": "왕십리·동북권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1431"},
    {"theaCd": "001159", "id": "s73", "name": "메가박스 상봉", "brand": "메가박스", "district": "중랑구", "zone": "왕십리·동북권", "url": "https://www.megabox.co.kr/theater/time?brchNo=1311"},
    {"theaCd": "001243", "id": "s89", "name": "메가박스 창동", "brand": "메가박스", "district": "도봉구", "zone": "왕십리·동북권", "url": "https://www.megabox.co.kr/theater/time"},
    # 씨네Q (1곳)
    {"theaCd": "001248", "id": "s46", "name": "씨네Q 신도림", "brand": "씨네Q", "district": "구로구", "zone": "영등포·서남권", "url": "https://www.cineq.co.kr/Theater/Location?TheaterCode=1001"},
    # 독립·예술·특수관 (19곳)
    {"theaCd": "001083", "id": "s03", "name": "씨네큐브 광화문", "brand": "독립·기타", "district": "종로구", "zone": "도심·용산권", "url": "https://www.icinecube.com/"},
    {"theaCd": "001237", "id": "s04", "name": "에무시네마", "brand": "독립·기타", "district": "종로구", "zone": "도심·용산권", "url": "https://www.dtryx.com/"},
    {"theaCd": "001227", "id": "s05", "name": "실버영화관", "brand": "독립·기타", "district": "종로구", "zone": "도심·용산권", "url": "https://www.dtryx.com/"},
    {"theaCd": "001103", "id": "s90", "name": "허리우드클래식", "brand": "독립·기타", "district": "종로구", "zone": "도심·용산권", "url": "https://www.dtryx.com/"},
    {"theaCd": "001062", "id": "s10", "name": "서울아트시네마", "brand": "독립·기타", "district": "중구", "zone": "도심·용산권", "url": "https://www.cinematheque.seoul.kr/"},
    {"theaCd": "001300", "id": "s91", "name": "서울영화센터", "brand": "독립·기타", "district": "중구", "zone": "도심·용산권", "url": "https://www.kobis.or.kr/"},
    {"theaCd": "001242", "id": "s92", "name": "픽처하우스", "brand": "독립·기타", "district": "강남구", "zone": "강남·동남권", "url": "https://www.dtryx.com/"},
    {"theaCd": "001301", "id": "s93", "name": "모노플렉스 강남", "brand": "독립·기타", "district": "강남구", "zone": "강남·동남권", "url": "https://www.monoplex.com/"},
    {"theaCd": "001126", "id": "s95", "name": "잠실자동차극장", "brand": "독립·기타", "district": "송파구", "zone": "강남·동남권", "url": "http://www.jamsilmovie.com/"},
    {"theaCd": "001146", "id": "s33", "name": "KT&G 상상마당시네마 홍대", "brand": "독립·기타", "district": "마포구", "zone": "홍대·서북권", "url": "https://www.dtryx.com/"},
    {"theaCd": "001193", "id": "s34", "name": "인디스페이스", "brand": "독립·기타", "district": "마포구", "zone": "홍대·서북권", "url": "https://indiespace.kr/"},
    {"theaCd": "001297", "id": "s94", "name": "베스트슬립 시네마 앳 라이즈", "brand": "독립·기타", "district": "마포구", "zone": "홍대·서북권", "url": "https://www.dtryx.com/"},
    {"theaCd": "001148", "id": "s37", "name": "아트하우스 모모", "brand": "독립·기타", "district": "서대문구", "zone": "홍대·서북권", "url": "https://www.dtryx.com/"},
    {"theaCd": "001282", "id": "s38", "name": "라이카시네마", "brand": "독립·기타", "district": "서대문구", "zone": "홍대·서북권", "url": "https://laikacinema.com/"},
    {"theaCd": "001149", "id": "s39", "name": "필름포럼", "brand": "독립·기타", "district": "서대문구", "zone": "홍대·서북권", "url": "https://www.dtryx.com/"},
    {"theaCd": "001197", "id": "s59", "name": "아트나인", "brand": "독립·기타", "district": "동작구", "zone": "영등포·서남권", "url": "https://www.dtryx.com/"},
    {"theaCd": "001166", "id": "s69", "name": "KU시네마테크", "brand": "독립·기타", "district": "광진구", "zone": "왕십리·동북권", "url": "https://kucinema.net/"},
    {"theaCd": "001098", "id": "s75", "name": "아리랑시네센터", "brand": "독립·기타", "district": "성북구", "zone": "왕십리·동북권", "url": "https://cine.arirang.go.kr/"},
    {"theaCd": "001240", "id": "s83", "name": "더숲 아트시네마", "brand": "독립·기타", "district": "노원구", "zone": "왕십리·동북권", "url": "https://www.forest6.co.kr/"},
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


def norm_title_key(raw: Any) -> str:
    s = clean_movie_title(raw)
    s = re.sub(r"\[[^\]]*\]", "", s)
    s = re.sub(r"<[^>]*>", "", s)
    s = re.sub(r"\([^)]*\)", "", s)
    s = re.sub(r"[^가-힣a-zA-Z0-9]", "", s).lower()
    return s


def detect_format(screen_name: str, extra_text: str = "", is_indep: bool = False) -> tuple[str, bool]:
    s = f"{screen_name or ''} {extra_text or ''}".upper()
    if "IMAX" in s or "아이맥스" in s:
        return "IMAX", True
    if any(k in s for k in ("DOLBY CINEMA", "DOLBYCINEMA", "돌비시네마", "돌비 시네마")):
        return "돌비 시네마", True
    if any(k in s for k in ("ATMOS", "애트모스", "돌비", "DOLBY")):
        return "돌비 애트모스", True
    if any(k in s for k in ("4DX", "MX4D", "SUPER 4D", "수퍼4D")):
        return "4DX·MX4D", True
    if "SCREENX" in s or "스크린X" in s:
        return "SCREENX", True
    if any(k in s for k in ("SUPER PLEX", "수퍼플렉스", "SUPERPLEX")):
        return "수퍼플렉스", True
    if "광음" in s:
        return "광음시네마", True
    if any(k in s for k in ("LED", "수퍼 S", "오닉스")):
        return "LED", True
    if any(
        k in s
        for k in (
            "샤롯데",
            "부티크",
            "씨네컴포트",
            "리클라이너",
            "스위트",
            "CINE DE CHEF",
            "씨네드쉐프",
            "TEMPUR",
            "템퍼",
            "GOLD CLASS",
            "골드클래스",
            "PRIVATE BOX",
            "PREMIUM",
            "SALON",
        )
    ):
        return "프리미엄관", True
    if is_indep or any(k in s for k in ("아르떼", "아트하우스", "필름소사이어티", "아트나인")):
        return "아트하우스·독립영화관", True
    return "2D", False


def open_kobis_session() -> tuple[requests.Session, str]:
    sess = requests.Session()
    sess.headers.update({"User-Agent": BROWSER_UA})
    r = sess.get(KOBIS_PAGE_URL, timeout=25)
    r.raise_for_status()
    html = r.text
    m = (
        re.search(r"findSchedule\.do\?CSRFToken=([A-Za-z0-9_=-]+)", html)
        or re.search(r"CSRFToken=([A-Za-z0-9_=-]{16,})", html)
        or re.search(r'name=["\']CSRFToken["\'][^>]*value=["\']([A-Za-z0-9_=-]+)["\']', html, flags=re.I)
    )
    csrf = m.group(1) if m else ""
    return sess, csrf


def fetch_one_theater_schedule(
    sess: requests.Session, csrf: str, th: dict[str, str], date_ymd: str
) -> list[dict[str, Any]]:
    show_dt = date_ymd.replace("-", "")
    headers = {
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "X-Requested-With": "XMLHttpRequest",
        "Referer": KOBIS_PAGE_URL,
        "Origin": "https://www.kobis.or.kr",
    }
    rows: list[dict[str, Any]] = []
    if csrf:
        try:
            r = sess.post(
                f"{KOBIS_SCHEDULE_URL}?CSRFToken={csrf}",
                headers=headers,
                data={"theaCd": th["theaCd"], "showDt": show_dt},
                timeout=20,
            )
            if r.ok:
                j = r.json()
                if isinstance(j.get("schedule"), list):
                    rows = j["schedule"]
        except Exception:
            rows = []

    if not rows:
        try:
            r2 = sess.post(
                KOBIS_SCHEDULE_XLS_URL,
                headers=headers,
                data={"theaCd": th["theaCd"], "showDt": show_dt, "fn_success": "exportSurveyToExcel"},
                timeout=20,
            )
            if r2.ok:
                j2 = r2.json()
                rows = j2.get("rs") or j2.get("schedule") or []
        except Exception:
            rows = []

    out: list[dict[str, Any]] = []
    is_indep = th["brand"] == "독립·기타"
    for r_idx, row in enumerate(rows):
        raw_nm = str(row.get("movieNm") or "").strip()
        title = clean_movie_title(raw_nm)
        if not title:
            continue
        hall = str(row.get("scrnNm") or "일반관").strip()
        fmt, is_special = detect_format(hall, raw_nm, is_indep)
        ev_tags = extract_event_tags(raw_nm)
        raw_times = [x.strip() for x in str(row.get("showTm") or "").split(",") if x.strip()]

        for t_idx, rtm in enumerate(raw_times):
            st = normalize_time(rtm)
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

            out.append(
                {
                    "id": f"{date_ymd}_{th['id']}_k{r_idx}_{t_idx}_{st}",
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
                }
            )
    return out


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

    existing_dates: dict[str, Any] = {}
    if OUTPUT_JSON.exists():
        try:
            prev = json.loads(OUTPUT_JSON.read_text(encoding="utf-8"))
            if isinstance(prev, dict) and isinstance(prev.get("dates"), dict):
                existing_dates = prev["dates"]
        except Exception:
            existing_dates = {}

    sess, csrf = open_kobis_session()
    print(f"[INFO] KOBIS 세션 연결 완료 (CSRF 토큰 길이: {len(csrf)}), 수집 일수: {collect_days}일")

    theaters_meta = [
        {
            "id": t["id"],
            "name": t["name"],
            "brand": t["brand"],
            "region": "서울",
            "district": t["district"],
            "zone": t["zone"],
            "url": t["url"],
        }
        for t in KOBIS_SEOUL_THEATERS
    ]

    new_dates: dict[str, Any] = {}
    for date_ymd in target_dates:
        day_shows: list[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [
                pool.submit(fetch_one_theater_schedule, sess, csrf, th, date_ymd)
                for th in KOBIS_SEOUL_THEATERS
            ]
            for fut in futures:
                day_shows.extend(fut.result())

        deduped = dedup_showtimes(day_shows)
        cgv_cnt = sum(1 for x in deduped if "CGV" in x["theaterName"] or "CINE de CHEF" in x["theaterName"])
        mega_cnt = sum(1 for x in deduped if "메가박스" in x["theaterName"])
        indep_cnt = len(deduped) - cgv_cnt - mega_cnt
        print(f"  [{date_ymd}] 합계 {len(deduped)}회 (CGV {cgv_cnt} / 메가박스 {mega_cnt} / 독립·씨네Q {indep_cnt})")

        # 일시 장애 시 기존 정상 수집분 보호
        prev_day = existing_dates.get(date_ymd)
        if not deduped and prev_day and isinstance(prev_day.get("showtimes"), list) and prev_day["showtimes"]:
            new_dates[date_ymd] = prev_day
        else:
            new_dates[date_ymd] = {
                "theaters": theaters_meta,
                "showtimes": deduped,
            }
        time.sleep(0.3)

    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(
        json.dumps(
            {
                "updatedAt": datetime.now(KST).isoformat(timespec="seconds"),
                "dates": new_dates,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"[OK] {OUTPUT_JSON} 저장 완료")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
