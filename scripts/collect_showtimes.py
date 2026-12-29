#!/usr/bin/env python3
"""
무비막이 — CGV · 메가박스 · 디트릭스(독립·예술관/씨네Q) 서울 상영시간표 자동 수집기
하루 2회(오전 7시, 오후 3시 KST) 13일치 data/showtimes.json을 갱신하며,
롯데시네마 실시간 시간표 및 잔여 좌석은 functions/api/showtimes.js가 실시간 병합합니다.
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

KST = timezone(timedelta(hours=9))
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

MEGABOX_API_URL = "https://www.megabox.co.kr/on/oh/ohc/Brch/schedulePage.do"
CGV_MCP_THEATERS_URL = "https://mcp.aka.page/api/cgv/theaters"
CGV_MCP_TIMETABLE_URL = "https://mcp.aka.page/api/cgv/timetable"
MEGABOX_MCP_THEATERS_URL = "https://mcp.aka.page/api/megabox/theaters"
DTRYX_MCP_SEATS_URL = "https://mcp.aka.page/api/dtryx/seats"

# 영업 종료된 지점(명동역씨네라이브러리 등) 제외 목록
CLOSED_CGV_KEYS = {"명동역씨네라이브러리", "명동역"}

# index.html DEFAULT_THEATERS ID 매핑 (CGV 서울 26곳, 1:1 매핑 보장)
CGV_SEOUL_MAP = {
    "대학로": {"id": "s01", "name": "CGV 대학로", "district": "종로구", "zone": "도심·용산권"},
    "피카디리1958": {"id": "s02", "name": "CGV 피카디리1958", "district": "종로구", "zone": "도심·용산권"},
    "동대문": {"id": "s06", "name": "CGV 동대문", "district": "중구", "zone": "도심·용산권"},
    "명동": {"id": "s07", "name": "CGV 명동", "district": "중구", "zone": "도심·용산권"},
    "용산아이파크몰": {"id": "s12", "name": "CGV 용산아이파크몰", "district": "용산구", "zone": "도심·용산권"},
    "강남": {"id": "s14", "name": "CGV 강남", "district": "강남구", "zone": "강남·동남권"},
    "압구정": {"id": "s15", "name": "CGV 압구정", "district": "강남구", "zone": "강남·동남권"},
    "청담씨네시티": {"id": "s16", "name": "CGV 청담씨네시티", "district": "강남구", "zone": "강남·동남권"},
    "천호": {"id": "s24", "name": "CGV 천호", "district": "강동구", "zone": "강남·동남권"},
    "고덕강일": {"id": "s25", "name": "CGV 고덕강일", "district": "강동구", "zone": "강남·동남권"},
    "홍대": {"id": "s28", "name": "CGV 홍대", "district": "마포구", "zone": "홍대·서북권"},
    "연남": {"id": "s29", "name": "CGV 연남", "district": "마포구", "zone": "홍대·서북권"},
    "신촌아트레온": {"id": "s35", "name": "CGV 신촌아트레온", "district": "서대문구", "zone": "홍대·서북권"},
    "불광": {"id": "s40", "name": "CGV 불광", "district": "은평구", "zone": "홍대·서북권"},
    "영등포": {"id": "s42", "name": "CGV 영등포타임스퀘어", "district": "영등포구", "zone": "영등포·서남권"},
    "영등포타임스퀘어": {"id": "s42", "name": "CGV 영등포타임스퀘어", "district": "영등포구", "zone": "영등포·서남권"},
    "여의도": {"id": "s43", "name": "CGV 여의도", "district": "영등포구", "zone": "영등포·서남권"},
    "구로": {"id": "s48", "name": "CGV 구로", "district": "구로구", "zone": "영등포·서남권"},
    "등촌": {"id": "s53", "name": "CGV 등촌", "district": "강서구", "zone": "영등포·서남권"},
    "왕십리": {"id": "s64", "name": "CGV 왕십리", "district": "성동구", "zone": "왕십리·동북권"},
    "강변": {"id": "s65", "name": "CGV 강변", "district": "광진구", "zone": "왕십리·동북권"},
    "상봉": {"id": "s71", "name": "CGV 상봉", "district": "중랑구", "zone": "왕십리·동북권"},
    "성신여대입구": {"id": "s74", "name": "CGV 성신여대입구", "district": "성북구", "zone": "왕십리·동북권"},
    "미아": {"id": "s76", "name": "CGV 미아", "district": "강북구", "zone": "왕십리·동북권"},
    "수유": {"id": "s77", "name": "CGV 수유", "district": "강북구", "zone": "왕십리·동북권"},
    "방학": {"id": "s79", "name": "CGV 방학", "district": "도봉구", "zone": "왕십리·동북권"},
    "중계": {"id": "s80", "name": "CGV 중계", "district": "노원구", "zone": "왕십리·동북권"},
}

MEGABOX_SEOUL_BRANCHES = [
    {"brchNo": "1351", "id": "s17", "name": "메가박스 코엑스", "district": "강남구", "zone": "강남·동남권"},
    {"brchNo": "1372", "id": "s20", "name": "메가박스 강남", "district": "서초구", "zone": "강남·동남권"},
    {"brchNo": "1371", "id": "s21", "name": "메가박스 센트럴", "district": "서초구", "zone": "강남·동남권"},
    {"brchNo": "1381", "id": "s23", "name": "메가박스 송파파크하비오", "district": "송파구", "zone": "강남·동남권"},
    {"brchNo": "1341", "id": "s27", "name": "메가박스 강동", "district": "강동구", "zone": "강남·동남권"},
    {"brchNo": "1003", "id": "s09", "name": "메가박스 동대문", "district": "중구", "zone": "도심·용산권"},
    {"brchNo": "1212", "id": "s31", "name": "메가박스 홍대", "district": "마포구", "zone": "홍대·서북권"},
    {"brchNo": "1211", "id": "s32", "name": "메가박스 상암월드컵경기장", "district": "마포구", "zone": "홍대·서북권"},
    {"brchNo": "1202", "id": "s36", "name": "메가박스 신촌", "district": "서대문구", "zone": "홍대·서북권"},
    {"brchNo": "1572", "id": "s54", "name": "메가박스 마곡", "district": "강서구", "zone": "영등포·서남권"},
    {"brchNo": "1571", "id": "s55", "name": "메가박스 화곡", "district": "강서구", "zone": "영등포·서남권"},
    {"brchNo": "1581", "id": "s56", "name": "메가박스 목동", "district": "양천구", "zone": "영등포·서남권"},
    {"brchNo": "1561", "id": "s58", "name": "메가박스 이수", "district": "동작구", "zone": "영등포·서남권"},
    {"brchNo": "0090", "id": "s67", "name": "메가박스 구의이스트폴", "district": "광진구", "zone": "왕십리·동북권"},
    {"brchNo": "1431", "id": "s68", "name": "메가박스 군자", "district": "광진구", "zone": "왕십리·동북권"},
    {"brchNo": "1311", "id": "s73", "name": "메가박스 상봉", "district": "중랑구", "zone": "왕십리·동북권"},
]

MEGABOX_DYNAMIC_MAP = {
    "더부티크목동현대백화점": {"id": "s57", "name": "메가박스 더 부티크 목동현대백화점", "district": "양천구", "zone": "영등포·서남권"},
    "목동현대백화점": {"id": "s57", "name": "메가박스 더 부티크 목동현대백화점", "district": "양천구", "zone": "영등포·서남권"},
    "구의이스트폴": {"id": "s67", "name": "메가박스 구의이스트폴", "district": "광진구", "zone": "왕십리·동북권"},
}

# 서울 독립·예술영화관 & 씨네Q 매핑 (디트릭스 / 독립관 통합 매칭)
INDEP_SEOUL_MAP = [
    (["씨네큐브"], {"id": "s03", "name": "씨네큐브 광화문", "brand": "독립·기타", "district": "종로구", "zone": "도심·용산권", "url": "https://www.icinecube.com/"}),
    (["에무시네마", "에무"], {"id": "s04", "name": "에무시네마", "brand": "독립·기타", "district": "종로구", "zone": "도심·용산권", "url": "https://www.dtryx.com/"}),
    (["실버영화관", "낭만극장"], {"id": "s05", "name": "실버영화관", "brand": "독립·기타", "district": "종로구", "zone": "도심·용산권", "url": "https://www.dtryx.com/"}),
    (["서울아트시네마"], {"id": "s10", "name": "서울아트시네마", "brand": "독립·기타", "district": "중구", "zone": "도심·용산권", "url": "https://www.cinematheque.seoul.kr/"}),
    (["오재미동", "오!재미동"], {"id": "s11", "name": "충무로영상센터 오!재미동", "brand": "독립·기타", "district": "중구", "zone": "도심·용산권", "url": "https://www.ohzemidong.co.kr/"}),
    (["상상마당대치", "상상마당시네마대치"], {"id": "s19", "name": "KT&G 상상마당시네마 대치", "brand": "독립·기타", "district": "강남구", "zone": "강남·동남권", "url": "https://www.dtryx.com/"}),
    (["상상마당", "상상마당홍대"], {"id": "s33", "name": "KT&G 상상마당시네마 홍대", "brand": "독립·기타", "district": "마포구", "zone": "홍대·서북권", "url": "https://www.dtryx.com/"}),
    (["인디스페이스"], {"id": "s34", "name": "인디스페이스", "brand": "독립·기타", "district": "마포구", "zone": "홍대·서북권", "url": "https://indiespace.kr/"}),
    (["아트하우스모모", "모모"], {"id": "s37", "name": "아트하우스 모모", "brand": "독립·기타", "district": "서대문구", "zone": "홍대·서북권", "url": "https://www.dtryx.com/"}),
    (["라이카시네마", "라이카"], {"id": "s38", "name": "라이카시네마", "brand": "독립·기타", "district": "서대문구", "zone": "홍대·서북권", "url": "https://laikacinema.com/"}),
    (["필름포럼"], {"id": "s39", "name": "필름포럼", "brand": "독립·기타", "district": "서대문구", "zone": "홍대·서북권", "url": "https://www.dtryx.com/"}),
    (["쇼타임즈"], {"id": "s45", "name": "쇼타임즈", "brand": "독립·기타", "district": "영등포구", "zone": "영등포·서남권", "url": "https://www.dtryx.com/"}),
    (["씨네q신도림", "씨네큐신도림", "신도림씨네q"], {"id": "s46", "name": "씨네Q 신도림", "brand": "씨네Q", "district": "구로구", "zone": "영등포·서남권", "url": "https://www.cineq.co.kr/Theater/Location?TheaterCode=1001"}),
    (["아트나인"], {"id": "s59", "name": "아트나인", "brand": "독립·기타", "district": "동작구", "zone": "영등포·서남권", "url": "https://www.dtryx.com/"}),
    (["자체휴강"], {"id": "s63", "name": "자체휴강시네마", "brand": "독립·기타", "district": "관악구", "zone": "영등포·서남권", "url": "https://www.instagram.com/"}),
    (["ku시네마테크", "건국대"], {"id": "s69", "name": "KU시네마테크", "brand": "독립·기타", "district": "광진구", "zone": "왕십리·동북권", "url": "https://kucinema.net/"}),
    (["아리랑시네센터", "아리랑"], {"id": "s75", "name": "아리랑시네센터", "brand": "독립·기타", "district": "성북구", "zone": "왕십리·동북권", "url": "https://cine.arirang.go.kr/"}),
    (["더숲", "더숲아트시네마"], {"id": "s83", "name": "더숲 아트시네마", "brand": "독립·기타", "district": "노원구", "zone": "왕십리·동북권", "url": "https://www.forest6.co.kr/"}),
    (["한국영상자료원", "시네마테크kofa", "kofa"], {"id": "s84", "name": "한국영상자료원 시네마테크KOFA", "brand": "독립·기타", "district": "마포구", "zone": "홍대·서북권", "url": "https://www.koreafilm.or.kr/"}),
]


def normalize_time(raw: Any) -> str:
    s = str(raw or "").strip()
    m = re.search(r"(\d{1,2}):(\d{2})", s)
    if m:
        return f"{int(m.group(1)):02d}:{m.group(2)}"
    if re.fullmatch(r"\d{4}", s):
        return f"{s[:2]}:{s[2:]}"
    return ""


def effective_minutes(hhmm: str) -> int:
    parts = hhmm.split(":")
    if len(parts) != 2:
        return 0
    h, m = int(parts[0]), int(parts[1])
    raw = h * 60 + m
    return raw + 1440 if h < 6 else raw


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
    )
    return t.strip()


def detect_format(screen_name: str, extra: str = "", is_indep_venue: bool = False) -> tuple[str, bool]:
    s = f"{screen_name} {extra}".upper()
    if "IMAX" in s or "아이맥스" in s:
        return "IMAX", True
    if "DOLBY CINEMA" in s or "돌비시네마" in s or "돌비 시네마" in s:
        return "돌비 시네마", True
    if "ATMOS" in s or "애트모스" in s or "돌비" in s:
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
    if any(
        k in s
        for k in (
            "샤롯데",
            "부티크",
            "씨네컴포트",
            "리클라이너",
            "스위트",
            "골드클래스",
            "템퍼",
            "씨네드쉐프",
            "프라이빗",
            "리저브",
        )
    ):
        return "프리미엄관", True
    if is_indep_venue or any(k in s for k in ("아르떼", "아트하우스", "필름소사이어티", "씨네필")):
        return "아트하우스·독립영화관", True
    return "2D", False


def infer_district_from_text(text: str) -> str:
    m = re.search(r"([가-힣]+구)", str(text or ""))
    return m.group(1) if m else "서울"


def infer_zone_from_district(district: str) -> str:
    if district in ("강남구", "서초구", "송파구", "강동구"):
        return "강남·동남권"
    if district in ("종로구", "중구", "용산구"):
        return "도심·용산권"
    if district in ("마포구", "서대문구", "은평구"):
        return "홍대·서북권"
    if district in ("영등포구", "구로구", "금천구", "강서구", "양천구", "동작구", "관악구"):
        return "영등포·서남권"
    return "왕십리·동북권"


def normalize_cgv_branch_key(name: str) -> str:
    return re.sub(r"^(CGV\s*)", "", str(name or "").strip(), flags=re.I).replace(" ", "")


def resolve_megabox_branches(session: requests.Session, ymd_compact: str) -> list[dict]:
    by_no = {b["brchNo"]: dict(b) for b in MEGABOX_SEOUL_BRANCHES}
    known_ids = {b["id"] for b in MEGABOX_SEOUL_BRANCHES}

    # 1) 메가박스 공식 지역 지점 목록(firstAt=Y)에서 누락된 서울 지점(목동현대백화점 등) 자동 탐색
    try:
        r = session.post(
            MEGABOX_API_URL,
            headers={
                "User-Agent": BROWSER_UA,
                "X-Requested-With": "XMLHttpRequest",
                "Referer": "https://www.megabox.co.kr/theater/time",
                "Origin": "https://www.megabox.co.kr",
            },
            data={"masterType": "brch", "detailType": "area", "areaCd": "10", "firstAt": "Y", "playDe": ymd_compact},
            timeout=15,
        )
        if r.ok:
            area_list = ((r.json().get("megaMap") or {}).get("areaBrchList")) or []
            for ab in area_list:
                if str(ab.get("areaCd") or "10") != "10":
                    continue
                bno = str(ab.get("brchNo") or "").strip()
                bnm = str(ab.get("brchNm") or "").strip()
                if not bno or bno in by_no:
                    continue
                norm = re.sub(r"^(메가박스\s*)", "", bnm).replace(" ", "")
                meta = MEGABOX_DYNAMIC_MAP.get(norm)
                if meta and meta["id"] not in known_ids:
                    by_no[bno] = {"brchNo": bno, **meta}
                    known_ids.add(meta["id"])
    except Exception:
        pass

    # 2) 만약 s57(더 부티크 목동현대백화점)이 아직 없다면 MCP 극장 검색 폴백
    if "s57" not in known_ids:
        try:
            mr = session.get(MEGABOX_MCP_THEATERS_URL, params={"keyword": "목동", "limit": 10}, timeout=12)
            if mr.ok:
                mp = mr.json()
                items = mp.get("theaters") or mp.get("data", {}).get("theaters") or mp.get("items") or (mp if isinstance(mp, list) else [])
                for it in items:
                    bno = str(it.get("theaterId") or it.get("brchNo") or it.get("code") or "").strip()
                    bnm = str(it.get("theaterName") or it.get("name") or it.get("brchNm") or "").strip()
                    if bno and "현대" in bnm and bno not in by_no:
                        by_no[bno] = {"brchNo": bno, **MEGABOX_DYNAMIC_MAP["더부티크목동현대백화점"]}
                        known_ids.add("s57")
                        break
        except Exception:
            pass

    return list(by_no.values())


def fetch_cgv_for_date(date_ymd: str, session: requests.Session) -> tuple[list[dict], list[dict], str | None]:
    ymd_compact = date_ymd.replace("-", "")
    theaters: list[dict] = []
    showtimes: list[dict] = []

    try:
        r = session.get(
            CGV_MCP_THEATERS_URL,
            params={"playDate": ymd_compact, "regionCode": "01"},
            timeout=20,
        )
        r.raise_for_status()
        payload = r.json()
    except Exception as exc:
        return theaters, showtimes, f"CGV 극장 목록 조회 실패: {exc}"

    raw_theaters = (
        payload.get("theaters")
        or payload.get("data", {}).get("theaters")
        or payload.get("items")
        or (payload if isinstance(payload, list) else [])
    )

    seen_ids: set[str] = set()
    for th in raw_theaters:
        code = str(th.get("theaterCode") or th.get("siteNo") or th.get("code") or "").strip()
        raw_name = str(th.get("theaterName") or th.get("name") or th.get("siteNm") or "").strip()
        if not code or not raw_name:
            continue

        key = normalize_cgv_branch_key(raw_name)
        if key in CLOSED_CGV_KEYS:
            continue

        mapped = CGV_SEOUL_MAP.get(key)
        district = mapped["district"] if mapped else infer_district_from_text(th.get("address", ""))
        zone = mapped["zone"] if mapped else infer_zone_from_district(district)
        tid = mapped["id"] if mapped else f"cgv_{code}"
        tname = mapped["name"] if mapped else (raw_name if raw_name.upper().startswith("CGV") else f"CGV {raw_name}")

        if tid not in seen_ids:
            seen_ids.add(tid)
            theaters.append({
                "id": tid,
                "name": tname,
                "brand": "CGV",
                "region": "서울",
                "district": district,
                "zone": zone,
                "address": str(th.get("address") or f"서울 {district}"),
                "url": f"https://cgv.co.kr/cnm/cgvChart/theater?siteNo={code}",
            })

        try:
            tr = session.get(
                CGV_MCP_TIMETABLE_URL,
                params={"playDate": ymd_compact, "theaterCode": code},
                timeout=20,
            )
            if not tr.ok:
                continue
            tdata = tr.json()
            rows = (
                tdata.get("timetable")
                or tdata.get("data", {}).get("timetable")
                or tdata.get("items")
                or (tdata if isinstance(tdata, list) else [])
            )
            for idx, it in enumerate(rows):
                title = clean_movie_title(it.get("movieName") or it.get("movieTitle") or it.get("movNm"))
                start_time = normalize_time(it.get("startTime") or it.get("playStartTime") or it.get("scnStrtTm"))
                if not title or not start_time:
                    continue

                hall = str(it.get("hallName") or it.get("screenName") or it.get("scnsNm") or "일반관").strip()
                extra = f"{it.get('screenType') or ''} {it.get('format') or ''} {it.get('movieType') or ''}"
                fmt, is_special = detect_format(hall, extra)
                mins = effective_minutes(start_time)
                is_late = mins >= 22 * 60
                is_early = (not is_late) and (360 <= mins < 10 * 60 + 30)
                tags = []
                if is_early:
                    tags.append("조조")
                if is_late:
                    tags.append("심야")

                showtimes.append({
                    "id": f"{date_ymd}_{tid}_{code}_{idx}_{start_time}",
                    "date": date_ymd,
                    "theaterId": tid,
                    "theaterName": tname,
                    "movieId": f"live_mv_{title}",
                    "movieTitle": title,
                    "time": start_time,
                    "hall": hall,
                    "format": fmt,
                    "isSpecial": is_special,
                    "tags": tags,
                    "cheap": bool(tags),
                    "seatsLeft": None,
                    "seatsTotal": None,
                    "checkedAt": None,
                })
        except Exception:
            continue
        time.sleep(0.1)

    return theaters, showtimes, None


def fetch_megabox_for_date(
    date_ymd: str,
    session: requests.Session,
    branches: list[dict],
) -> tuple[list[dict], list[dict], str | None]:
    ymd_compact = date_ymd.replace("-", "")
    theaters: list[dict] = []
    showtimes: list[dict] = []
    ok_count = 0

    for b in branches:
        theaters.append({
            "id": b["id"],
            "name": b["name"],
            "brand": "메가박스",
            "region": "서울",
            "district": b["district"],
            "zone": b["zone"],
            "address": f"서울 {b['district']}",
            "url": f"https://www.megabox.co.kr/theater/time?brchNo={b['brchNo']}",
        })
        try:
            r = session.post(
                MEGABOX_API_URL,
                headers={
                    "User-Agent": BROWSER_UA,
                    "Accept": "application/json, text/javascript, */*; q=0.01",
                    "X-Requested-With": "XMLHttpRequest",
                    "Referer": f"https://www.megabox.co.kr/theater/time?brchNo={b['brchNo']}",
                    "Origin": "https://www.megabox.co.kr",
                },
                data={
                    "brchNo": b["brchNo"],
                    "brchNo1": b["brchNo"],
                    "playDe": ymd_compact,
                    "masterType": "brch",
                    "detailType": "area",
                    "firstAt": "N",
                },
                timeout=20,
            )
            if not r.ok:
                continue
            data = r.json()
            rows = (data.get("megaMap") or {}).get("movieFormList") or []
            if rows:
                ok_count += 1
            for idx, it in enumerate(rows):
                title = clean_movie_title(it.get("movieNm") or it.get("rpstMovieNm"))
                start_time = normalize_time(it.get("playStartTime"))
                if not title or not start_time:
                    continue
                hall = str(it.get("theabExpoNm") or it.get("theabNo") or "일반관").strip()
                fmt, is_special = detect_format(
                    hall,
                    f"{it.get('playKindNm') or ''} {it.get('playTyCdNm') or ''}",
                )
                mins = effective_minutes(start_time)
                ty_nm = str(it.get("playTyCdNm") or "")
                is_late = ("심야" in ty_nm) or (mins >= 22 * 60)
                is_early = (not is_late) and (("조조" in ty_nm) or (360 <= mins < 10 * 60 + 30))
                tags = []
                if is_early:
                    tags.append("조조")
                if is_late:
                    tags.append("심야")

                showtimes.append({
                    "id": f"{date_ymd}_{b['id']}_{it.get('playSchdlNo') or idx}_{start_time}",
                    "date": date_ymd,
                    "theaterId": b["id"],
                    "theaterName": b["name"],
                    "movieId": f"live_mv_{title}",
                    "movieTitle": title,
                    "time": start_time,
                    "hall": hall,
                    "format": fmt,
                    "isSpecial": is_special,
                    "tags": tags,
                    "cheap": bool(tags),
                    "seatsLeft": None,
                    "seatsTotal": None,
                    "checkedAt": None,
                })
        except Exception:
            continue
        time.sleep(0.08)

    err = None if ok_count > 0 else "메가박스 응답 0건"
    return theaters, showtimes, err


def match_indep_theater(raw_cinema_name: str) -> dict | None:
    norm = re.sub(r"[^가-힣a-zA-Z0-9!]", "", str(raw_cinema_name or "")).lower()
    if not norm:
        return None
    for keywords, meta in INDEP_SEOUL_MAP:
        for kw in keywords:
            if kw.replace(" ", "").lower() in norm:
                return meta
    return None


def fetch_dtryx_for_date(date_ymd: str, session: requests.Session) -> tuple[list[dict], list[dict], str | None]:
    theaters_map: dict[str, dict] = {}
    showtimes: list[dict] = []
    seen_show_keys: set[str] = set()

    queries = [
        {"region": "서울", "playDate": date_ymd, "limit": 200},
        {"brandCode": "cineq", "cinemaCode": "1001", "playDate": date_ymd, "limit": 200},
    ]

    last_err: str | None = None
    for q_params in queries:
        try:
            r = session.get(DTRYX_MCP_SEATS_URL, params=q_params, timeout=25)
            if not r.ok:
                continue
            payload = r.json()
            rows = (
                payload.get("seats")
                or payload.get("schedules")
                or payload.get("timetable")
                or payload.get("items")
                or payload.get("data", {}).get("seats")
                or payload.get("data", {}).get("items")
                or (payload if isinstance(payload, list) else [])
            )
            for idx, it in enumerate(rows):
                raw_th = str(
                    it.get("cinemaName")
                    or it.get("theaterName")
                    or ("씨네Q 신도림" if q_params.get("brandCode") == "cineq" else "")
                ).strip()
                meta = match_indep_theater(raw_th)
                if not meta:
                    continue

                title = clean_movie_title(it.get("movieName") or it.get("movieTitle") or it.get("title"))
                start_time = normalize_time(it.get("startTime") or it.get("playStartTime") or it.get("time"))
                if not title or not start_time:
                    continue

                tid = meta["id"]
                tname = meta["name"]
                hall = str(it.get("screenName") or it.get("hallName") or it.get("theaterHall") or "1관").strip()
                dedup_key = f"{date_ymd}_{tid}_{hall}_{start_time}_{title}"
                if dedup_key in seen_show_keys:
                    continue
                seen_show_keys.add(dedup_key)

                theaters_map[tid] = {
                    "id": tid,
                    "name": tname,
                    "brand": meta["brand"],
                    "region": "서울",
                    "district": meta["district"],
                    "zone": meta["zone"],
                    "address": f"서울 {meta['district']}",
                    "url": meta["url"],
                }

                is_indep_venue = meta["brand"] == "독립·기타"
                fmt, is_special = detect_format(
                    hall,
                    str(it.get("format") or it.get("playKindName") or ""),
                    is_indep_venue=is_indep_venue,
                )
                mins = effective_minutes(start_time)
                is_late = mins >= 22 * 60
                is_early = (not is_late) and (360 <= mins < 10 * 60 + 30)
                tags = []
                if is_early:
                    tags.append("조조")
                if is_late:
                    tags.append("심야")

                showtimes.append({
                    "id": f"{date_ymd}_{tid}_dt_{idx}_{start_time}",
                    "date": date_ymd,
                    "theaterId": tid,
                    "theaterName": tname,
                    "movieId": f"live_mv_{title}",
                    "movieTitle": title,
                    "time": start_time,
                    "hall": hall,
                    "format": fmt,
                    "isSpecial": is_special,
                    "tags": tags,
                    "cheap": bool(tags),
                    "seatsLeft": None,
                    "seatsTotal": None,
                    "checkedAt": None,
                })
        except Exception as exc:
            last_err = str(exc)
            continue

    return list(theaters_map.values()), showtimes, (None if showtimes else last_err)


def main() -> None:
    now_kst = datetime.now(KST)
    days = int(os.environ.get("COLLECT_DAYS", "13"))
    target_dates = [(now_kst + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days)]

    session = requests.Session()
    session.headers.update({"User-Agent": BROWSER_UA, "Accept-Language": "ko-KR,ko;q=0.9"})

    megabox_branches = resolve_megabox_branches(session, target_dates[0].replace("-", ""))

    out_dates: dict[str, Any] = {}
    for d in target_dates:
        cgv_th, cgv_st, cgv_err = fetch_cgv_for_date(d, session)
        mb_th, mb_st, mb_err = fetch_megabox_for_date(d, session, megabox_branches)
        dt_th, dt_st, dt_err = fetch_dtryx_for_date(d, session)

        th_map = {t["id"]: t for t in (cgv_th + mb_th + dt_th)}
        out_dates[d] = {
            "theaters": list(th_map.values()),
            "showtimes": cgv_st + mb_st + dt_st,
            "diagnostics": {
                "cgvCount": len(cgv_st),
                "cgvError": cgv_err,
                "megaboxCount": len(mb_st),
                "megaboxError": mb_err,
                "indepCount": len(dt_st),
                "indepError": dt_err,
            },
        }
        print(
            f"[{d}] CGV={len(cgv_st)} (err={cgv_err}) | "
            f"Megabox={len(mb_st)} (err={mb_err}) | "
            f"Indep/CineQ={len(dt_st)} (err={dt_err})"
        )

    out_path = Path("data/showtimes.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updatedAt": now_kst.strftime("%Y-%m-%d %H:%M KST"),
        "dates": out_dates,
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {out_path} ({out_path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
