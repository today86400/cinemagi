#!/usr/bin/env python3
"""
무비막이 — CGV · 메가박스 서울 상영시간표 자동 수집기 (GitHub Actions용)
하루 2회(오전 7시, 오후 3시 KST) 실행되어 data/showtimes.json을 갱신합니다.
롯데시네마 실시간 시간표 및 남은 좌석은 functions/api/showtimes.js가 실시간으로 합쳐서 제공합니다.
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

# index.html DEFAULT_THEATERS ID 매핑 (CGV 서울 26곳)
CGV_SEOUL_MAP = {
    "대학로": {"id": "s01", "name": "CGV 대학로", "district": "종로구", "zone": "도심·용산권"},
    "피카디리1958": {"id": "s02", "name": "CGV 피카디리1958", "district": "종로구", "zone": "도심·용산권"},
    "동대문": {"id": "s06", "name": "CGV 동대문", "district": "중구", "zone": "도심·용산권"},
    "명동": {"id": "s07", "name": "CGV 명동", "district": "중구", "zone": "도심·용산권"},
    "명동역씨네라이브러리": {"id": "s07", "name": "CGV 명동", "district": "중구", "zone": "도심·용산권"},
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
    {"brchNo": "1431", "id": "s68", "name": "메가박스 군자", "district": "광진구", "zone": "왕십리·동북권"},
    {"brchNo": "1311", "id": "s73", "name": "메가박스 상봉", "district": "중랑구", "zone": "왕십리·동북권"},
]


def normalize_time(raw: Any) -> str:
    s = str(raw or "").strip()
    m = re.search(r"(\d{1,2}):(\d{2})", s)
    if m:
        return f"{int(m.group(1)):02d}:{m.group(2)}"
    if re.fullmatch(r"\d{4}", s):
        return f"{s[:2]}:{s[2:]}"
    return ""


def time_to_minutes(hhmm: str) -> int:
    parts = hhmm.split(":")
    if len(parts) != 2:
        return 0
    return int(parts[0]) * 60 + int(parts[1])


def detect_format(screen_name: str, extra: str = "") -> tuple[str, bool]:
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
    if any(k in s for k in ("샤롯데", "부티크", "씨네컴포트", "리클라이너", "스위트", "골드클래스", "템퍼", "씨네드쉐프", "프라이빗")):
        return "프리미엄관", True
    if any(k in s for k in ("아르떼", "아트하우스", "필름소사이어티")):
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
                title = str(it.get("movieName") or it.get("movieTitle") or it.get("movNm") or "").strip()
                start_time = normalize_time(it.get("startTime") or it.get("playStartTime") or it.get("scnStrtTm"))
                if not title or not start_time:
                    continue

                hall = str(it.get("hallName") or it.get("screenName") or it.get("scnsNm") or "일반관").strip()
                extra = f"{it.get('screenType') or ''} {it.get('format') or ''} {it.get('movieType') or ''}"
                fmt, is_special = detect_format(hall, extra)
                mins = time_to_minutes(start_time)
                tags = []
                if mins < 10 * 60 + 30:
                    tags.append("조조")
                if mins >= 22 * 60:
                    tags.append("심야")

                showtimes.append({
                    "id": f"{date_ymd}_{tid}_{idx}_{start_time}",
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
        time.sleep(0.15)

    return theaters, showtimes, None


def fetch_megabox_for_date(date_ymd: str, session: requests.Session) -> tuple[list[dict], list[dict], str | None]:
    ymd_compact = date_ymd.replace("-", "")
    theaters: list[dict] = []
    showtimes: list[dict] = []
    ok_count = 0

    for b in MEGABOX_SEOUL_BRANCHES:
        theaters.append({
            "id": b["id"],
            "name": b["name"],
            "brand": "메가박스",
            "region": "서울",
            "district": b["district"],
            "zone": b["zone"],
            "address": f"서울 {b['district']}",
            "url": f"https://www.megabox.co.kr/theater?brchNo={b['brchNo']}",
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
                title = str(it.get("movieNm") or it.get("rpstMovieNm") or "").strip()
                start_time = normalize_time(it.get("playStartTime"))
                if not title or not start_time:
                    continue
                hall = str(it.get("theabExpoNm") or it.get("theabNo") or "일반관").strip()
                fmt, is_special = detect_format(
                    hall,
                    f"{it.get('playKindNm') or ''} {it.get('playTyCdNm') or ''}",
                )
                mins = time_to_minutes(start_time)
                tags = []
                if it.get("playTyCdNm") == "조조" or mins < 10 * 60 + 30:
                    tags.append("조조")
                if it.get("playTyCdNm") == "심야" or mins >= 22 * 60:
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
        time.sleep(0.1)

    err = None if ok_count > 0 else "메가박스 응답 0건"
    return theaters, showtimes, err


def main() -> None:
    now_kst = datetime.now(KST)
    days = int(os.environ.get("COLLECT_DAYS", "4"))
    target_dates = [(now_kst + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days)]

    session = requests.Session()
    session.headers.update({"User-Agent": BROWSER_UA, "Accept-Language": "ko-KR,ko;q=0.9"})

    out_dates: dict[str, Any] = {}
    summary: dict[str, Any] = {}

    for d in target_dates:
        cgv_th, cgv_st, cgv_err = fetch_cgv_for_date(d, session)
        mb_th, mb_st, mb_err = fetch_megabox_for_date(d, session)

        # theater dedup
        th_map = {t["id"]: t for t in (cgv_th + mb_th)}
        out_dates[d] = {
            "theaters": list(th_map.values()),
            "showtimes": cgv_st + mb_st,
            "diagnostics": {
                "cgvCount": len(cgv_st),
                "cgvError": cgv_err,
                "megaboxCount": len(mb_st),
                "megaboxError": mb_err,
            },
        }
        summary[d] = out_dates[d]["diagnostics"]
        print(f"[{d}] CGV={len(cgv_st)} (err={cgv_err}) | Megabox={len(mb_st)} (err={mb_err})")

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
