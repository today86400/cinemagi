#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
무비막이 — 주요 영화제 수상작 자동 수집기 (최고상 + 주요 본상 통합)
출력 경로: data/awards.json

동작 방식:
1. 내장 검증 시드(SEED_AWARDS)와 기존 data/awards.json을 기본 베이스로 로드합니다.
   (네트워크 일시 장애 시에도 기존 데이터가 절대 유실되지 않도록 보호)
2. Wikidata 공식 SPARQL 엔드포인트(무료·무인증)를 영화제별로 질의하여
   최고상뿐만 아니라 심사위원대상·감독상·남우/여우주연상·조연상·각본/각색상·
   국제장편영화상·장편애니메이션상·신인감독상 등 주요 부문 수상작을 자동 수집합니다.
   - 영화 항목 직접 수상(P166) + 인물 수상 후 작품 한정자(P166 + pq:P1686) 동시 지원
   - TMDB 영화 ID(P4947), 한국어 제목/별칭, 한국어 위키백과 문서명, 원제/영문 제목 동시 추출
3. 한국어 위키백과 MediaWiki API(무료·무인증)에서 최신 청룡영화상·백상예술대상 회차 문서를
   보조 파싱하여 국내 시상식 최신 수상작 반영 속도를 높입니다.
4. (선택) TMDB_API_KEY 환경변수가 설정된 경우, 한국어 제목이 아직 없는 해외 신작의
   국내 개봉 한국어 제목을 TMDB API로 자동 보강합니다.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    import requests
except ImportError:
    requests = None  # --offline-seed 모드 지원

ROOT_DIR = Path(__file__).resolve().parent.parent
OUTPUT_PATH = ROOT_DIR / "data" / "awards.json"

WIKIDATA_SPARQL_URL = "https://query.wikidata.org/sparql"
KO_WIKI_API_URL = "https://ko.wikipedia.org/w/api.php"
TMDB_API_BASE = "https://api.themoviedb.org/3"

USER_AGENT = (
    "CinemagiAwardsBot/2.0 "
    "(https://github.com/actions; automated film festival awards updater)"
)

FESTIVALS_ORDER = [
    "칸 영화제",
    "베네치아 영화제",
    "베를린 영화제",
    "아카데미 시상식",
    "청룡영화상",
    "백상예술대상",
]

# 한국어 위키백과 문서 제목 뒤의 동음이의어 꼬리표 제거용 정규식
WIKI_DISAMBIG_RE = re.compile(
    r"\s*\((?:\d{4}년\s*)?(?:대한민국의\s*|한국\s*|미국의\s*|프랑스의\s*|일본의\s*|영국의\s*|이탈리아의\s*|독일의\s*)?(?:영화|장편\s*영화|애니메이션(?:\s*영화)?)\)\s*$"
)
HANGUL_RE = re.compile(r"[가-힣]")


def now_kst_iso() -> str:
    kst = dt.timezone(dt.timedelta(hours=9))
    return dt.datetime.now(tz=kst).isoformat(timespec="seconds")


def clean_title_variant(raw: str) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    s = WIKI_DISAMBIG_RE.sub("", s).strip()
    s = s.strip("《》〈〉<>\"'“”‘’")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def norm_title_key(raw: str) -> str:
    s = clean_title_variant(raw)
    if ";" in s:
        s = s.split(";")[-1].strip()
    s = re.sub(r"\[[^\]]*\]", "", s)
    s = re.sub(r"<[^>]*>", "", s)
    s = re.sub(r"\([^)]*\)", "", s)
    s = re.sub(r"[^가-힣a-zA-Z0-9]", "", s).lower()
    return s


# 제외할 비극장·단편·공로·기술 세부 부문 키워드
EXCLUDE_AWARD_KEYWORDS = (
    "short film",
    "short subject",
    "단편",
    "honorary",
    "lifetime achievement",
    "공로상",
    "명예",
    "television",
    "tv ",
    "방송",
    "연극",
    "뮤지컬",
    "예능",
    "교양",
    "documentary short",
    "sound",
    "음향",
    "visual effects",
    "시각효과",
    "makeup",
    "hairstyling",
    "분장",
    "costume",
    "의상",
    "production design",
    "art direction",
    "미술",
    "film editing",
    "편집",
    "cinematography",
    "촬영",
    "original score",
    "original song",
    "음악상",
    "주제가",
    "popular",
    "인기",
    "최다 관객",
    "fipresci",
    "queer",
    "teddy",
    "ecumenical",
)

# 확정 Wikidata Q-ID 매핑 (빠르고 정확한 1순위 매핑)
EXACT_QID_CATEGORY_MAP: Dict[str, Tuple[str, str, str]] = {
    "Q179808": ("칸 영화제", "황금종려상", "top"),
    "Q164200": ("칸 영화제", "심사위원상", "major"),
    "Q209459": ("베네치아 영화제", "황금사자상", "top"),
    "Q944480": ("베네치아 영화제", "심사위원대상", "major"),
    "Q1337827": ("베네치아 영화제", "감독상", "major"),
    "Q20001886": ("베네치아 영화제", "심사위원특별상", "major"),
    "Q2089923": ("베네치아 영화제", "남우주연상", "major"),
    "Q2089918": ("베네치아 영화제", "여우주연상", "major"),
    "Q1444982": ("베네치아 영화제", "각본상", "major"),
    "Q154590": ("베를린 영화제", "황금곰상", "top"),
    "Q819973": ("베를린 영화제", "남우주연상", "major"),
    "Q97274487": ("청룡영화상", "여우주연상", "major"),
    "Q97516007": ("청룡영화상", "여우조연상", "major"),
    "Q97671312": ("청룡영화상", "남우조연상", "major"),
    "Q97671311": ("청룡영화상", "신인감독상", "major"),
    "Q97671310": ("청룡영화상", "신인남우상", "major"),
}


def classify_award_category(
    festival: str, award_qid: str, label_ko: str, label_en: str
) -> Optional[Tuple[str, str]]:
    """
    위키데이터/위키백과 상 이름(한/영)을 정규화된 (부문명, 등급['top'|'major'])으로 분류합니다.
    단편·공로·방송·세부 기술상 등은 None을 반환해 자동 제외합니다.
    """
    if award_qid in EXACT_QID_CATEGORY_MAP:
        mapped_fest, cat, tier = EXACT_QID_CATEGORY_MAP[award_qid]
        if mapped_fest == festival:
            return (cat, tier)

    ko = (label_ko or "").strip()
    en = (label_en or "").strip().lower()
    merged_low = f"{ko.lower()} {en}"

    for bad in EXCLUDE_AWARD_KEYWORDS:
        if bad in merged_low:
            return None

    # 백상예술대상의 경우 TV/연극 부문 철저 배제
    if festival == "백상예술대상":
        if any(w in merged_low for w in ("television", "theatre", "theater", "drama", "variety", "educational")):
            return None

    # 1. 최고상 (tier = "top")
    if festival == "칸 영화제" and ("황금종려상" in ko or "palme d'or" in en or "golden palm" in en):
        return ("황금종려상", "top")
    if festival == "베네치아 영화제" and ("황금사자상" in ko or "golden lion" in en):
        return ("황금사자상", "top")
    if festival == "베를린 영화제" and ("황금곰상" in ko or "golden bear" in en):
        return ("황금곰상", "top")
    if festival == "아카데미 시상식" and (
        ko in ("아카데미 작품상", "작품상") or "best picture" in en or "best motion picture" in en
    ):
        return ("작품상", "top")
    if festival == "청룡영화상" and ("최우수작품상" in ko.replace(" ", "") or "best film" in en or "best picture" in en):
        return ("최우수작품상", "top")
    if festival == "백상예술대상":
        if ("대상" in ko and "백상예술대상" != ko and ("영화" in ko or "grand prize" in en)) or (
            "grand prize" in en and "film" in en
        ):
            return ("영화 대상", "top")
        if ("작품상" in ko and ("영화" in ko or "television" not in en)) or ("best film" in en):
            return ("영화 작품상", "top")

    # 2. 심사위원상 계열 (tier = "major")
    if "심사위원대상" in ko.replace(" ", "") or "grand prix" in en or "grand jury prize" in en:
        return ("심사위원대상", "major")
    if "심사위원특별상" in ko.replace(" ", "") or "special jury prize" in en:
        return ("심사위원특별상", "major")
    if "심사위원상" in ko.replace(" ", "") or "jury prize" in en:
        return ("심사위원상", "major")

    # 3. 감독상 / 신인감독상
    if "신인감독" in ko.replace(" ", "") or "new director" in en or "caméra d'or" in en or "camera d'or" in en:
        return ("황금카메라상" if festival == "칸 영화제" else "신인감독상", "major")
    if "감독상" in ko or "best director" in en or ("silver lion" in en and "director" in en):
        return ("감독상", "major")

    # 4. 연기상 (주연 / 조연 / 신인)
    if "신인남우" in ko.replace(" ", "") or "남자신인" in ko.replace(" ", "") or "best new actor" in en:
        return ("신인남우상", "major")
    if "신인여우" in ko.replace(" ", "") or "여자신인" in ko.replace(" ", "") or "best new actress" in en:
        return ("신인여우상", "major")
    if "신인연기" in ko.replace(" ", "") or "mastroianni" in en:
        return ("신인연기상", "major")

    if "남우조연" in ko.replace(" ", "") or "남자조연" in ko.replace(" ", "") or "supporting actor" in en:
        return ("남우조연상", "major")
    if "여우조연" in ko.replace(" ", "") or "여자조연" in ko.replace(" ", "") or "supporting actress" in en:
        return ("여우조연상", "major")
    if "supporting performance" in en or ("조연상" in ko and "남" not in ko and "여" not in ko):
        return ("조연상", "major")

    if "남우주연" in ko.replace(" ", "") or "남자최우수연기" in ko.replace(" ", "") or "best actor" in en:
        return ("남우주연상", "major")
    if "여우주연" in ko.replace(" ", "") or "여자최우수연기" in ko.replace(" ", "") or "best actress" in en:
        return ("여우주연상", "major")
    if "leading performance" in en or "최우수연기상" in ko.replace(" ", "") or ko.endswith("주연상"):
        return ("주연상", "major")

    # 5. 각본·각색·국제장편·장편애니메이션
    if "각색상" in ko or "adapted screenplay" in en:
        return ("각색상", "major")
    if "각본상" in ko or "시나리오상" in ko or "screenplay" in en or "osella" in en:
        return ("각본상", "major")
    if "국제장편" in ko.replace(" ", "") or "외국어영화" in ko.replace(" ", "") or "international feature" in en or "foreign language film" in en:
        return ("국제장편영화상", "major")
    if "장편애니메이션" in ko.replace(" ", "") or "장편 애니메이션" in ko or "animated feature" in en:
        return ("장편애니메이션상", "major")

    return None


# ============================================================================
# 내장 검증 시드 카탈로그 (2000~2026 주요 영화제 최고상 + 주요 본상 수상작)
# ============================================================================
SEED_AWARDS: List[Dict[str, Any]] = [
    # --- 2025~2026 최신 주요 수상작 (최고상 + 감독·연기·각본·심사위원상 등) ---
    {
        "titles": ["가능한 사랑", "만약의 사랑", "Possible Love"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "심사위원대상", "tier": "major", "year": 2026},
            {"festival": "청룡영화상", "category": "남우주연상", "tier": "major", "year": 2026},
            {"festival": "청룡영화상", "category": "여우주연상", "tier": "major", "year": 2026},
            {"festival": "청룡영화상", "category": "여우조연상", "tier": "major", "year": 2026},
            {"festival": "청룡영화상", "category": "각본상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["호프", "HOPE"],
        "awards": [
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2026},
        ],
    },
    {
        "titles": ["세계의 주인"],
        "awards": [
            {"festival": "백상예술대상", "category": "감독상", "tier": "major", "year": 2026},
            {"festival": "백상예술대상", "category": "신인여우상", "tier": "major", "year": 2026},
            {"festival": "청룡영화상", "category": "감독상", "tier": "major", "year": 2026},
            {"festival": "청룡영화상", "category": "신인여우상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["왕과 사는 남자"],
        "awards": [
            {"festival": "백상예술대상", "category": "영화 대상", "tier": "top", "year": 2026},
            {"festival": "백상예술대상", "category": "신인남우상", "tier": "major", "year": 2026},
            {"festival": "청룡영화상", "category": "신인남우상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["어쩔수가없다", "No Other Choice"],
        "awards": [
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2025},
            {"festival": "청룡영화상", "category": "감독상", "tier": "major", "year": 2025},
            {"festival": "청룡영화상", "category": "여우주연상", "tier": "major", "year": 2025},
            {"festival": "청룡영화상", "category": "남우조연상", "tier": "major", "year": 2025},
            {"festival": "백상예술대상", "category": "영화 작품상", "tier": "top", "year": 2026},
            {"festival": "백상예술대상", "category": "남우조연상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["군체"],
        "awards": [
            {"festival": "청룡영화상", "category": "남우조연상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["경주기행"],
        "awards": [
            {"festival": "청룡영화상", "category": "신인감독상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["얼굴"],
        "awards": [
            {"festival": "백상예술대상", "category": "남우주연상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["만약에 우리"],
        "awards": [
            {"festival": "백상예술대상", "category": "여우주연상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["휴민트"],
        "awards": [
            {"festival": "백상예술대상", "category": "여우조연상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["굿뉴스"],
        "awards": [
            {"festival": "백상예술대상", "category": "각본상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["3670"],
        "awards": [
            {"festival": "백상예술대상", "category": "신인감독상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["원 배틀 애프터 어나더", "One Battle After Another"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 2026},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 2026},
            {"festival": "아카데미 시상식", "category": "남우조연상", "tier": "major", "year": 2026},
            {"festival": "아카데미 시상식", "category": "각색상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["씨너스: 죄인들", "씨너스:죄인들", "씨너스", "Sinners"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "남우주연상", "tier": "major", "year": 2026},
            {"festival": "아카데미 시상식", "category": "각본상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["햄넷", "Hamnet"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "여우주연상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["웨폰", "Weapons"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "여우조연상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["센티멘탈 밸류", "센티멘털 밸류", "Sentimental Value"],
        "awards": [
            {"festival": "칸 영화제", "category": "심사위원대상", "tier": "major", "year": 2025},
            {"festival": "아카데미 시상식", "category": "국제장편영화상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["케이팝 데몬 헌터스", "KPop Demon Hunters"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "장편애니메이션상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["피오르드", "피오르", "피요르드", "Fjord"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 2026},
        ],
    },
    {
        "titles": ["미노타우로스", "Minotaur"],
        "awards": [
            {"festival": "칸 영화제", "category": "심사위원대상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["꿈속의 모험", "꿈 속의 모험"],
        "awards": [
            {"festival": "칸 영화제", "category": "심사위원상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["파더랜드", "Fatherland"],
        "awards": [
            {"festival": "칸 영화제", "category": "감독상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["블랙볼", "The Black Ball"],
        "awards": [
            {"festival": "칸 영화제", "category": "감독상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["시대의 인간"],
        "awards": [
            {"festival": "칸 영화제", "category": "각본상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["비겁자", "Cowards"],
        "awards": [
            {"festival": "칸 영화제", "category": "남우주연상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["갑자기 병세가 악화되다", "All of a Sudden"],
        "awards": [
            {"festival": "칸 영화제", "category": "여우주연상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["마리가 뭐 어때서", "우먼 언노운", "미지의 여자", "Woman Unknown", "Kvinde Ukendt"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "황금사자상", "tier": "top", "year": 2026},
            {"festival": "베네치아 영화제", "category": "여우주연상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["와일드 호스 나인", "Wild Horse Nine"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "남우주연상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["나자", "NAZA"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "심사위원특별상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["앙 봉 프티 솔다", "착한 꼬마 병사", "Un bon petit soldat"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "각본상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["옐로 레터스", "옐로우 레터", "노란 편지", "Yellow Letters"],
        "awards": [
            {"festival": "베를린 영화제", "category": "황금곰상", "tier": "top", "year": 2026},
        ],
    },
    {
        "titles": ["쿠르툴루스", "셀베이션", "Kurtuluş", "Salvation"],
        "awards": [
            {"festival": "베를린 영화제", "category": "심사위원대상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["퀸 앳 시", "Queen at Sea"],
        "awards": [
            {"festival": "베를린 영화제", "category": "심사위원상", "tier": "major", "year": 2026},
            {"festival": "베를린 영화제", "category": "조연상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["에브리바디 딕스 빌 에반스", "모두가 빌 에반스를 좋아한다", "Everybody Digs Bill Evans"],
        "awards": [
            {"festival": "베를린 영화제", "category": "감독상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["로즈", "Rose"],
        "awards": [
            {"festival": "베를린 영화제", "category": "주연상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["니나 로자", "Nina Roza"],
        "awards": [
            {"festival": "베를린 영화제", "category": "각본상", "tier": "major", "year": 2026},
        ],
    },
    {
        "titles": ["그저 사고였을 뿐", "심플 액시던트", "It Was Just an Accident"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 2025},
        ],
    },
    {
        "titles": ["시라트", "Sirāt", "Sirat"],
        "awards": [
            {"festival": "칸 영화제", "category": "심사위원상", "tier": "major", "year": 2025},
        ],
    },
    {
        "titles": ["사운드 오브 폴링", "Sound of Falling"],
        "awards": [
            {"festival": "칸 영화제", "category": "심사위원상", "tier": "major", "year": 2025},
        ],
    },
    {
        "titles": ["시크릿 에이전트", "The Secret Agent"],
        "awards": [
            {"festival": "칸 영화제", "category": "감독상", "tier": "major", "year": 2025},
            {"festival": "칸 영화제", "category": "남우주연상", "tier": "major", "year": 2025},
        ],
    },
    {
        "titles": ["영 마더스", "어린 엄마들", "Young Mothers"],
        "awards": [
            {"festival": "칸 영화제", "category": "각본상", "tier": "major", "year": 2025},
        ],
    },
    {
        "titles": ["리틀 시스터", "The Little Sister"],
        "awards": [
            {"festival": "칸 영화제", "category": "여우주연상", "tier": "major", "year": 2025},
        ],
    },
    {
        "titles": ["파더 마더 시스터 브라더", "Father Mother Sister Brother"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "황금사자상", "tier": "top", "year": 2025},
        ],
    },
    {
        "titles": ["드림스", "사랑을 꿈꿀 때", "Dreams"],
        "awards": [
            {"festival": "베를린 영화제", "category": "황금곰상", "tier": "top", "year": 2025},
        ],
    },
    {
        "titles": ["블루 트레일", "The Blue Trail"],
        "awards": [
            {"festival": "베를린 영화제", "category": "심사위원대상", "tier": "major", "year": 2025},
        ],
    },
    {
        "titles": ["메시지", "The Message"],
        "awards": [
            {"festival": "베를린 영화제", "category": "심사위원상", "tier": "major", "year": 2025},
        ],
    },
    {
        "titles": ["삶의 터전", "Living the Land"],
        "awards": [
            {"festival": "베를린 영화제", "category": "감독상", "tier": "major", "year": 2025},
        ],
    },
    {
        "titles": ["콘티넨탈 '25", "콘티넨탈 25", "Kontinental '25"],
        "awards": [
            {"festival": "베를린 영화제", "category": "각본상", "tier": "major", "year": 2025},
        ],
    },
    {
        "titles": ["다리가 있다면 걷어찰 텐데", "If I Had Legs I'd Kick You"],
        "awards": [
            {"festival": "베를린 영화제", "category": "주연상", "tier": "major", "year": 2025},
        ],
    },
    {
        "titles": ["블루 문", "Blue Moon"],
        "awards": [
            {"festival": "베를린 영화제", "category": "조연상", "tier": "major", "year": 2025},
        ],
    },
    # --- 2023~2025 아카데미·칸·베네치아·베를린·청룡·백상 주요 상영/재개봉 다빈도 수상작 ---
    {
        "tmdbId": 1064213,
        "titles": ["아노라", "Anora"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 2024},
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 2025},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 2025},
            {"festival": "아카데미 시상식", "category": "여우주연상", "tier": "major", "year": 2025},
            {"festival": "아카데미 시상식", "category": "각본상", "tier": "major", "year": 2025},
        ],
    },
    {
        "tmdbId": 549509,
        "titles": ["브루탈리스트", "The Brutalist"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "감독상", "tier": "major", "year": 2024},
            {"festival": "아카데미 시상식", "category": "남우주연상", "tier": "major", "year": 2025},
        ],
    },
    {
        "tmdbId": 933260,
        "titles": ["서브스턴스", "더 서브스턴스", "The Substance"],
        "awards": [
            {"festival": "칸 영화제", "category": "각본상", "tier": "major", "year": 2024},
        ],
    },
    {
        "tmdbId": 974576,
        "titles": ["콘클라베", "Conclave"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "각색상", "tier": "major", "year": 2025},
        ],
    },
    {
        "tmdbId": 823219,
        "titles": ["플로우", "Flow"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "장편애니메이션상", "tier": "major", "year": 2025},
        ],
    },
    {
        "tmdbId": 1013850,
        "titles": ["리얼 페인", "A Real Pain"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "남우조연상", "tier": "major", "year": 2025},
        ],
    },
    {
        "tmdbId": 974950,
        "titles": ["에밀리아 페레즈", "Emilia Pérez"],
        "awards": [
            {"festival": "칸 영화제", "category": "심사위원상", "tier": "major", "year": 2024},
            {"festival": "칸 영화제", "category": "여우주연상", "tier": "major", "year": 2024},
            {"festival": "아카데미 시상식", "category": "여우조연상", "tier": "major", "year": 2025},
        ],
    },
    {
        "tmdbId": 1000837,
        "titles": ["아임 스틸 히어", "I'm Still Here"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "각본상", "tier": "major", "year": 2024},
            {"festival": "아카데미 시상식", "category": "국제장편영화상", "tier": "major", "year": 2025},
        ],
    },
    {
        "titles": ["우리가 빛이라 상상하는 모든 것", "All We Imagine as Light"],
        "awards": [
            {"festival": "칸 영화제", "category": "심사위원대상", "tier": "major", "year": 2024},
        ],
    },
    {
        "titles": ["그랜드 투어", "Grand Tour"],
        "awards": [
            {"festival": "칸 영화제", "category": "감독상", "tier": "major", "year": 2024},
        ],
    },
    {
        "titles": ["카인즈 오브 카인드니스", "Kinds of Kindness"],
        "awards": [
            {"festival": "칸 영화제", "category": "남우주연상", "tier": "major", "year": 2024},
        ],
    },
    {
        "titles": ["룸 넥스트 도어", "더 룸 넥스트 도어", "The Room Next Door"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "황금사자상", "tier": "top", "year": 2024},
        ],
    },
    {
        "titles": ["베르밀리오", "Vermiglio"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "심사위원대상", "tier": "major", "year": 2024},
        ],
    },
    {
        "titles": ["베이비걸", "Babygirl"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "여우주연상", "tier": "major", "year": 2024},
        ],
    },
    {
        "titles": ["다호메이", "Dahomey"],
        "awards": [
            {"festival": "베를린 영화제", "category": "황금곰상", "tier": "top", "year": 2024},
        ],
    },
    {
        "titles": ["여행자의 필요", "A Traveler's Needs"],
        "awards": [
            {"festival": "베를린 영화제", "category": "심사위원대상", "tier": "major", "year": 2024},
        ],
    },
    {
        "titles": ["어 디퍼런트 맨", "A Different Man"],
        "awards": [
            {"festival": "베를린 영화제", "category": "주연상", "tier": "major", "year": 2024},
        ],
    },
    {
        "titles": ["하얼빈", "Harbin"],
        "awards": [
            {"festival": "백상예술대상", "category": "영화 작품상", "tier": "top", "year": 2025},
            {"festival": "백상예술대상", "category": "영화 대상", "tier": "top", "year": 2025},
        ],
    },
    {
        "titles": ["파묘", "Exhuma"],
        "awards": [
            {"festival": "백상예술대상", "category": "감독상", "tier": "major", "year": 2024},
            {"festival": "백상예술대상", "category": "여우주연상", "tier": "major", "year": 2024},
            {"festival": "백상예술대상", "category": "신인남우상", "tier": "major", "year": 2024},
            {"festival": "청룡영화상", "category": "감독상", "tier": "major", "year": 2024},
            {"festival": "청룡영화상", "category": "여우주연상", "tier": "major", "year": 2024},
        ],
    },
    {
        "titles": ["서울의 봄", "12.12: The Day"],
        "awards": [
            {"festival": "백상예술대상", "category": "영화 대상", "tier": "top", "year": 2024},
            {"festival": "백상예술대상", "category": "영화 작품상", "tier": "top", "year": 2024},
            {"festival": "백상예술대상", "category": "남우주연상", "tier": "major", "year": 2024},
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2024},
            {"festival": "청룡영화상", "category": "남우주연상", "tier": "major", "year": 2024},
        ],
    },
    {
        "tmdbId": 872585,
        "titles": ["오펜하이머", "Oppenheimer"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 2024},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 2024},
            {"festival": "아카데미 시상식", "category": "남우주연상", "tier": "major", "year": 2024},
            {"festival": "아카데미 시상식", "category": "남우조연상", "tier": "major", "year": 2024},
        ],
    },
    {
        "tmdbId": 792307,
        "titles": ["가여운 것들", "Poor Things"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "황금사자상", "tier": "top", "year": 2023},
            {"festival": "아카데미 시상식", "category": "여우주연상", "tier": "major", "year": 2024},
        ],
    },
    {
        "tmdbId": 915935,
        "titles": ["추락의 해부", "Anatomy of a Fall"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 2023},
            {"festival": "아카데미 시상식", "category": "각본상", "tier": "major", "year": 2024},
        ],
    },
    {
        "tmdbId": 467244,
        "titles": ["존 오브 인터레스트", "The Zone of Interest"],
        "awards": [
            {"festival": "칸 영화제", "category": "심사위원대상", "tier": "major", "year": 2023},
            {"festival": "아카데미 시상식", "category": "국제장편영화상", "tier": "major", "year": 2024},
        ],
    },
    {
        "tmdbId": 840430,
        "titles": ["바튼 아카데미", "The Holdovers"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "여우조연상", "tier": "major", "year": 2024},
        ],
    },
    {
        "tmdbId": 508883,
        "titles": ["그대들은 어떻게 살 것인가", "The Boy and the Heron"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "장편애니메이션상", "tier": "major", "year": 2024},
        ],
    },
    {
        "tmdbId": 1050035,
        "titles": ["괴물", "Monster"],
        "awards": [
            {"festival": "칸 영화제", "category": "각본상", "tier": "major", "year": 2023},
        ],
    },
    {
        "tmdbId": 976893,
        "titles": ["퍼펙트 데이즈", "Perfect Days"],
        "awards": [
            {"festival": "칸 영화제", "category": "남우주연상", "tier": "major", "year": 2023},
        ],
    },
    {
        "titles": ["프렌치 수프", "전가복", "The Taste of Things"],
        "awards": [
            {"festival": "칸 영화제", "category": "감독상", "tier": "major", "year": 2023},
        ],
    },
    {
        "titles": ["사랑은 낙엽을 타고", "Fallen Leaves"],
        "awards": [
            {"festival": "칸 영화제", "category": "심사위원상", "tier": "major", "year": 2023},
        ],
    },
    {
        "titles": ["마른 풀에 관하여", "About Dry Grasses"],
        "awards": [
            {"festival": "칸 영화제", "category": "여우주연상", "tier": "major", "year": 2023},
        ],
    },
    {
        "titles": ["악은 존재하지 않는다", "Evil Does Not Exist"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "심사위원대상", "tier": "major", "year": 2023},
        ],
    },
    {
        "titles": ["프리실라", "Priscilla"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "여우주연상", "tier": "major", "year": 2023},
        ],
    },
    {
        "titles": ["아다망에서", "On the Adamant"],
        "awards": [
            {"festival": "베를린 영화제", "category": "황금곰상", "tier": "top", "year": 2023},
        ],
    },
    {
        "titles": ["어파이어", "Afire"],
        "awards": [
            {"festival": "베를린 영화제", "category": "심사위원대상", "tier": "major", "year": 2023},
        ],
    },
    # --- 한국 대표 수상작 및 극장 재개봉 대표 명작 ---
    {
        "tmdbId": 705996,
        "titles": ["헤어질 결심", "Decision to Leave"],
        "awards": [
            {"festival": "칸 영화제", "category": "감독상", "tier": "major", "year": 2022},
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2022},
            {"festival": "청룡영화상", "category": "감독상", "tier": "major", "year": 2022},
            {"festival": "청룡영화상", "category": "남우주연상", "tier": "major", "year": 2022},
            {"festival": "청룡영화상", "category": "여우주연상", "tier": "major", "year": 2022},
            {"festival": "청룡영화상", "category": "각본상", "tier": "major", "year": 2022},
            {"festival": "백상예술대상", "category": "영화 대상", "tier": "top", "year": 2023},
            {"festival": "백상예술대상", "category": "감독상", "tier": "major", "year": 2023},
            {"festival": "백상예술대상", "category": "여우주연상", "tier": "major", "year": 2023},
        ],
    },
    {
        "tmdbId": 736732,
        "titles": ["브로커", "Broker"],
        "awards": [
            {"festival": "칸 영화제", "category": "남우주연상", "tier": "major", "year": 2022},
        ],
    },
    {
        "titles": ["밀수", "Smugglers"],
        "awards": [
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2023},
        ],
    },
    {
        "titles": ["콘크리트 유토피아", "Concrete Utopia"],
        "awards": [
            {"festival": "청룡영화상", "category": "감독상", "tier": "major", "year": 2023},
            {"festival": "청룡영화상", "category": "남우주연상", "tier": "major", "year": 2023},
        ],
    },
    {
        "titles": ["올빼미", "The Night Owl"],
        "awards": [
            {"festival": "백상예술대상", "category": "영화 작품상", "tier": "top", "year": 2023},
            {"festival": "백상예술대상", "category": "남우주연상", "tier": "major", "year": 2023},
            {"festival": "백상예술대상", "category": "신인감독상", "tier": "major", "year": 2023},
            {"festival": "청룡영화상", "category": "신인감독상", "tier": "major", "year": 2023},
        ],
    },
    {
        "titles": ["다음 소희", "Next Sohee"],
        "awards": [
            {"festival": "백상예술대상", "category": "각본상", "tier": "major", "year": 2023},
            {"festival": "청룡영화상", "category": "각본상", "tier": "major", "year": 2023},
        ],
    },
    {
        "titles": ["모가디슈", "Escape from Mogadishu"],
        "awards": [
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2021},
            {"festival": "청룡영화상", "category": "감독상", "tier": "major", "year": 2021},
            {"festival": "백상예술대상", "category": "영화 대상", "tier": "top", "year": 2022},
            {"festival": "백상예술대상", "category": "영화 작품상", "tier": "top", "year": 2022},
        ],
    },
    {
        "titles": ["자산어보", "The Book of Fish"],
        "awards": [
            {"festival": "백상예술대상", "category": "영화 대상", "tier": "top", "year": 2021},
            {"festival": "청룡영화상", "category": "남우주연상", "tier": "major", "year": 2021},
            {"festival": "청룡영화상", "category": "각본상", "tier": "major", "year": 2021},
        ],
    },
    {
        "titles": ["삼진그룹 영어토익반"],
        "awards": [
            {"festival": "백상예술대상", "category": "영화 작품상", "tier": "top", "year": 2021},
        ],
    },
    {
        "titles": ["남산의 부장들", "The Man Standing Next"],
        "awards": [
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2020},
            {"festival": "백상예술대상", "category": "남우주연상", "tier": "major", "year": 2020},
        ],
    },
    {
        "tmdbId": 496243,
        "titles": ["기생충", "Parasite"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 2019},
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 2020},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 2020},
            {"festival": "아카데미 시상식", "category": "각본상", "tier": "major", "year": 2020},
            {"festival": "아카데미 시상식", "category": "국제장편영화상", "tier": "major", "year": 2020},
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2019},
            {"festival": "청룡영화상", "category": "감독상", "tier": "major", "year": 2019},
            {"festival": "청룡영화상", "category": "여우주연상", "tier": "major", "year": 2019},
            {"festival": "백상예술대상", "category": "영화 대상", "tier": "top", "year": 2020},
            {"festival": "백상예술대상", "category": "영화 작품상", "tier": "top", "year": 2020},
        ],
    },
    {
        "tmdbId": 615643,
        "titles": ["미나리", "Minari"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "여우조연상", "tier": "major", "year": 2021},
        ],
    },
    {
        "tmdbId": 545611,
        "titles": ["에브리씽 에브리웨어 올 앳 원스", "Everything Everywhere All at Once"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 2023},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 2023},
            {"festival": "아카데미 시상식", "category": "여우주연상", "tier": "major", "year": 2023},
            {"festival": "아카데미 시상식", "category": "남우조연상", "tier": "major", "year": 2023},
            {"festival": "아카데미 시상식", "category": "여우조연상", "tier": "major", "year": 2023},
            {"festival": "아카데미 시상식", "category": "각본상", "tier": "major", "year": 2023},
        ],
    },
    {
        "titles": ["더 웨일", "The Whale"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "남우주연상", "tier": "major", "year": 2023},
        ],
    },
    {
        "titles": ["서부 전선 이상 없다", "All Quiet on the Western Front"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "국제장편영화상", "tier": "major", "year": 2023},
        ],
    },
    {
        "titles": ["기예르모 델 토로의 피노키오", "Guillermo del Toro's Pinocchio"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "장편애니메이션상", "tier": "major", "year": 2023},
        ],
    },
    {
        "titles": ["슬픔의 삼각형", "Triangle of Sadness"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 2022},
        ],
    },
    {
        "titles": ["클로즈", "Close"],
        "awards": [
            {"festival": "칸 영화제", "category": "심사위원대상", "tier": "major", "year": 2022},
        ],
    },
    {
        "titles": ["알카라스의 여름", "Alcarràs"],
        "awards": [
            {"festival": "베를린 영화제", "category": "황금곰상", "tier": "top", "year": 2022},
        ],
    },
    {
        "titles": ["소설가의 영화", "The Novelist's Film"],
        "awards": [
            {"festival": "베를린 영화제", "category": "심사위원대상", "tier": "major", "year": 2022},
        ],
    },
    {
        "titles": ["도망친 여자", "The Woman Who Ran"],
        "awards": [
            {"festival": "베를린 영화제", "category": "감독상", "tier": "major", "year": 2020},
        ],
    },
    {
        "titles": ["인트로덕션", "Introduction"],
        "awards": [
            {"festival": "베를린 영화제", "category": "각본상", "tier": "major", "year": 2021},
        ],
    },
    {
        "titles": ["밤의 해변에서 혼자", "On the Beach at Night Alone"],
        "awards": [
            {"festival": "베를린 영화제", "category": "여우주연상", "tier": "major", "year": 2017},
        ],
    },
    {
        "titles": ["이니셰린의 밴시", "The Banshees of Inisherin"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "남우주연상", "tier": "major", "year": 2022},
            {"festival": "베네치아 영화제", "category": "각본상", "tier": "major", "year": 2022},
        ],
    },
    {
        "titles": ["타르", "TÁR"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "여우주연상", "tier": "major", "year": 2022},
        ],
    },
    {
        "titles": ["코다", "CODA"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 2022},
            {"festival": "아카데미 시상식", "category": "남우조연상", "tier": "major", "year": 2022},
            {"festival": "아카데미 시상식", "category": "각색상", "tier": "major", "year": 2022},
        ],
    },
    {
        "titles": ["파워 오브 도그", "The Power of the Dog"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "감독상", "tier": "major", "year": 2021},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 2022},
        ],
    },
    {
        "titles": ["드라이브 마이 카", "Drive My Car"],
        "awards": [
            {"festival": "칸 영화제", "category": "각본상", "tier": "major", "year": 2021},
            {"festival": "아카데미 시상식", "category": "국제장편영화상", "tier": "major", "year": 2022},
        ],
    },
    {
        "titles": ["사랑할 땐 누구나 최악이 된다", "The Worst Person in the World"],
        "awards": [
            {"festival": "칸 영화제", "category": "여우주연상", "tier": "major", "year": 2021},
        ],
    },
    {
        "titles": ["티탄", "Titane"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 2021},
        ],
    },
    {
        "titles": ["노매드랜드", "Nomadland"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "황금사자상", "tier": "top", "year": 2020},
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 2021},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 2021},
            {"festival": "아카데미 시상식", "category": "여우주연상", "tier": "major", "year": 2021},
        ],
    },
    {
        "titles": ["더 파더", "The Father"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "남우주연상", "tier": "major", "year": 2021},
            {"festival": "아카데미 시상식", "category": "각색상", "tier": "major", "year": 2021},
        ],
    },
    {
        "titles": ["어나더 라운드", "Another Round"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "국제장편영화상", "tier": "major", "year": 2021},
        ],
    },
    {
        "titles": ["소울", "Soul"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "장편애니메이션상", "tier": "major", "year": 2021},
        ],
    },
    {
        "tmdbId": 475557,
        "titles": ["조커", "Joker"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "황금사자상", "tier": "top", "year": 2019},
            {"festival": "아카데미 시상식", "category": "남우주연상", "tier": "major", "year": 2020},
        ],
    },
    {
        "titles": ["타오르는 여인의 초상", "Portrait of a Lady on Fire"],
        "awards": [
            {"festival": "칸 영화제", "category": "각본상", "tier": "major", "year": 2019},
        ],
    },
    {
        "tmdbId": 490132,
        "titles": ["그린 북", "Green Book"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 2019},
            {"festival": "아카데미 시상식", "category": "남우조연상", "tier": "major", "year": 2019},
            {"festival": "아카데미 시상식", "category": "각본상", "tier": "major", "year": 2019},
        ],
    },
    {
        "titles": ["로마", "Roma"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "황금사자상", "tier": "top", "year": 2018},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 2019},
            {"festival": "아카데미 시상식", "category": "국제장편영화상", "tier": "major", "year": 2019},
        ],
    },
    {
        "titles": ["보헤미안 랩소디", "Bohemian Rhapsody"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "남우주연상", "tier": "major", "year": 2019},
        ],
    },
    {
        "titles": ["더 페이버릿: 여왕의 여자", "더 페이버릿", "The Favourite"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "심사위원대상", "tier": "major", "year": 2018},
            {"festival": "베네치아 영화제", "category": "여우주연상", "tier": "major", "year": 2018},
            {"festival": "아카데미 시상식", "category": "여우주연상", "tier": "major", "year": 2019},
        ],
    },
    {
        "titles": ["스파이더맨: 뉴 유니버스", "Spider-Man: Into the Spider-Verse"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "장편애니메이션상", "tier": "major", "year": 2019},
        ],
    },
    {
        "titles": ["어느 가족", "Shoplifters"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 2018},
        ],
    },
    {
        "titles": ["콜드 워", "Cold War"],
        "awards": [
            {"festival": "칸 영화제", "category": "감독상", "tier": "major", "year": 2018},
        ],
    },
    {
        "titles": ["가버나움", "Capernaum"],
        "awards": [
            {"festival": "칸 영화제", "category": "심사위원상", "tier": "major", "year": 2018},
        ],
    },
    {
        "titles": ["셰이프 오브 워터: 사랑의 모양", "셰이프 오브 워터", "The Shape of Water"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "황금사자상", "tier": "top", "year": 2017},
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 2018},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 2018},
        ],
    },
    {
        "titles": ["콜 미 바이 유어 네임", "Call Me by Your Name"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "각색상", "tier": "major", "year": 2018},
        ],
    },
    {
        "titles": ["겟 아웃", "Get Out"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "각본상", "tier": "major", "year": 2018},
        ],
    },
    {
        "titles": ["코코", "Coco"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "장편애니메이션상", "tier": "major", "year": 2018},
        ],
    },
    {
        "titles": ["쓰리 빌보드", "Three Billboards Outside Ebbing, Missouri"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "각본상", "tier": "major", "year": 2017},
            {"festival": "아카데미 시상식", "category": "여우주연상", "tier": "major", "year": 2018},
            {"festival": "아카데미 시상식", "category": "남우조연상", "tier": "major", "year": 2018},
        ],
    },
    {
        "titles": ["문라이트", "Moonlight"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 2017},
            {"festival": "아카데미 시상식", "category": "남우조연상", "tier": "major", "year": 2017},
            {"festival": "아카데미 시상식", "category": "각색상", "tier": "major", "year": 2017},
        ],
    },
    {
        "tmdbId": 313369,
        "titles": ["라라랜드", "La La Land"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "여우주연상", "tier": "major", "year": 2016},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 2017},
            {"festival": "아카데미 시상식", "category": "여우주연상", "tier": "major", "year": 2017},
        ],
    },
    {
        "titles": ["맨체스터 바이 더 씨", "Manchester by the Sea"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "남우주연상", "tier": "major", "year": 2017},
            {"festival": "아카데미 시상식", "category": "각본상", "tier": "major", "year": 2017},
        ],
    },
    {
        "titles": ["더 스퀘어", "The Square"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 2017},
        ],
    },
    {
        "titles": ["나, 다니엘 블레이크", "I, Daniel Blake"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 2016},
        ],
    },
    {
        "titles": ["스포트라이트", "Spotlight"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 2016},
            {"festival": "아카데미 시상식", "category": "각본상", "tier": "major", "year": 2016},
        ],
    },
    {
        "titles": ["인사이드 아웃", "Inside Out"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "장편애니메이션상", "tier": "major", "year": 2016},
        ],
    },
    {
        "titles": ["캐롤", "Carol"],
        "awards": [
            {"festival": "칸 영화제", "category": "여우주연상", "tier": "major", "year": 2015},
        ],
    },
    {
        "titles": ["사울의 아들", "Son of Saul"],
        "awards": [
            {"festival": "칸 영화제", "category": "심사위원대상", "tier": "major", "year": 2015},
            {"festival": "아카데미 시상식", "category": "국제장편영화상", "tier": "major", "year": 2016},
        ],
    },
    {
        "tmdbId": 244786,
        "titles": ["위플래쉬", "Whiplash"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "남우조연상", "tier": "major", "year": 2015},
        ],
    },
    {
        "titles": ["버드맨", "Birdman"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 2015},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 2015},
            {"festival": "아카데미 시상식", "category": "각본상", "tier": "major", "year": 2015},
        ],
    },
    {
        "titles": ["그랜드 부다페스트 호텔", "The Grand Budapest Hotel"],
        "awards": [
            {"festival": "베를린 영화제", "category": "심사위원대상", "tier": "major", "year": 2014},
        ],
    },
    {
        "titles": ["보이후드", "Boyhood"],
        "awards": [
            {"festival": "베를린 영화제", "category": "감독상", "tier": "major", "year": 2014},
            {"festival": "아카데미 시상식", "category": "여우조연상", "tier": "major", "year": 2015},
        ],
    },
    {
        "titles": ["노예 12년", "12 Years a Slave"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 2014},
            {"festival": "아카데미 시상식", "category": "여우조연상", "tier": "major", "year": 2014},
            {"festival": "아카데미 시상식", "category": "각색상", "tier": "major", "year": 2014},
        ],
    },
    {
        "titles": ["그녀", "Her"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "각본상", "tier": "major", "year": 2014},
        ],
    },
    {
        "titles": ["가장 따뜻한 색, 블루", "Blue Is the Warmest Colour"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 2013},
        ],
    },
    {
        "titles": ["인사이드 르윈", "Inside Llewyn Davis"],
        "awards": [
            {"festival": "칸 영화제", "category": "심사위원대상", "tier": "major", "year": 2013},
        ],
    },
    {
        "titles": ["아무르", "Amour"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 2012},
            {"festival": "아카데미 시상식", "category": "국제장편영화상", "tier": "major", "year": 2013},
        ],
    },
    {
        "titles": ["더 헌트", "The Hunt"],
        "awards": [
            {"festival": "칸 영화제", "category": "남우주연상", "tier": "major", "year": 2012},
        ],
    },
    {
        "titles": ["마스터", "The Master"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "감독상", "tier": "major", "year": 2012},
            {"festival": "베네치아 영화제", "category": "남우주연상", "tier": "major", "year": 2012},
        ],
    },
    {
        "titles": ["피에타", "Pietà"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "황금사자상", "tier": "top", "year": 2012},
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2012},
        ],
    },
    {
        "titles": ["트리 오브 라이프", "The Tree of Life"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 2011},
        ],
    },
    {
        "titles": ["드라이브", "Drive"],
        "awards": [
            {"festival": "칸 영화제", "category": "감독상", "tier": "major", "year": 2011},
        ],
    },
    {
        "titles": ["씨민과 나데르의 별거", "A Separation"],
        "awards": [
            {"festival": "베를린 영화제", "category": "황금곰상", "tier": "top", "year": 2011},
            {"festival": "아카데미 시상식", "category": "국제장편영화상", "tier": "major", "year": 2012},
        ],
    },
    {
        "titles": ["시", "Poetry"],
        "awards": [
            {"festival": "칸 영화제", "category": "각본상", "tier": "major", "year": 2010},
        ],
    },
    {
        "titles": ["박쥐", "Thirst"],
        "awards": [
            {"festival": "칸 영화제", "category": "심사위원상", "tier": "major", "year": 2009},
        ],
    },
    {
        "titles": ["밀양", "Secret Sunshine"],
        "awards": [
            {"festival": "칸 영화제", "category": "여우주연상", "tier": "major", "year": 2007},
        ],
    },
    {
        "tmdbId": 670,
        "titles": ["올드보이", "Oldboy"],
        "awards": [
            {"festival": "칸 영화제", "category": "심사위원대상", "tier": "major", "year": 2004},
            {"festival": "청룡영화상", "category": "감독상", "tier": "major", "year": 2003},
            {"festival": "청룡영화상", "category": "남우주연상", "tier": "major", "year": 2003},
            {"festival": "백상예술대상", "category": "감독상", "tier": "major", "year": 2004},
            {"festival": "백상예술대상", "category": "남우주연상", "tier": "major", "year": 2004},
        ],
    },
    {
        "titles": ["오아시스", "Oasis"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "감독상", "tier": "major", "year": 2002},
            {"festival": "베네치아 영화제", "category": "신인연기상", "tier": "major", "year": 2002},
        ],
    },
    {
        "titles": ["취화선", "Chi-hwa-seon"],
        "awards": [
            {"festival": "칸 영화제", "category": "감독상", "tier": "major", "year": 2002},
        ],
    },
    {
        "tmdbId": 843,
        "titles": ["화양연화", "In the Mood for Love"],
        "awards": [
            {"festival": "칸 영화제", "category": "남우주연상", "tier": "major", "year": 2000},
        ],
    },
    {
        "titles": ["해피 투게더", "Happy Together"],
        "awards": [
            {"festival": "칸 영화제", "category": "감독상", "tier": "major", "year": 1997},
        ],
    },
    {
        "tmdbId": 6977,
        "titles": ["노인을 위한 나라는 없다", "No Country for Old Men"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 2008},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 2008},
            {"festival": "아카데미 시상식", "category": "남우조연상", "tier": "major", "year": 2008},
            {"festival": "아카데미 시상식", "category": "각색상", "tier": "major", "year": 2008},
        ],
    },
    {
        "titles": ["데어 윌 비 블러드", "There Will Be Blood"],
        "awards": [
            {"festival": "베를린 영화제", "category": "감독상", "tier": "major", "year": 2008},
            {"festival": "아카데미 시상식", "category": "남우주연상", "tier": "major", "year": 2008},
        ],
    },
    {
        "titles": ["색, 계", "색계", "Lust, Caution"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "황금사자상", "tier": "top", "year": 2007},
        ],
    },
    {
        "titles": ["브로크백 마운틴", "Brokeback Mountain"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "황금사자상", "tier": "top", "year": 2005},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 2006},
            {"festival": "아카데미 시상식", "category": "각색상", "tier": "major", "year": 2006},
        ],
    },
    {
        "tmdbId": 38,
        "titles": ["이터널 선샤인", "Eternal Sunshine of the Spotless Mind"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "각본상", "tier": "major", "year": 2005},
        ],
    },
    {
        "titles": ["피아니스트", "The Pianist"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 2002},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 2003},
            {"festival": "아카데미 시상식", "category": "남우주연상", "tier": "major", "year": 2003},
        ],
    },
    {
        "tmdbId": 129,
        "titles": ["센과 치히로의 행방불명", "Spirited Away"],
        "awards": [
            {"festival": "베를린 영화제", "category": "황금곰상", "tier": "top", "year": 2002},
            {"festival": "아카데미 시상식", "category": "장편애니메이션상", "tier": "major", "year": 2003},
        ],
    },
    {
        "titles": ["반지의 제왕: 왕의 귀환", "The Lord of the Rings: The Return of the King"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 2004},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 2004},
            {"festival": "아카데미 시상식", "category": "각색상", "tier": "major", "year": 2004},
        ],
    },
    {
        "titles": ["글래디에이터", "Gladiator"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 2001},
            {"festival": "아카데미 시상식", "category": "남우주연상", "tier": "major", "year": 2001},
        ],
    },
    {
        "titles": ["패왕별희", "패왕별희 디 오리지널", "Farewell My Concubine"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 1993},
        ],
    },
    {
        "titles": ["펄프 픽션", "Pulp Fiction"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 1994},
            {"festival": "아카데미 시상식", "category": "각본상", "tier": "major", "year": 1995},
        ],
    },
    {
        "titles": ["비정성시", "A City of Sadness"],
        "awards": [
            {"festival": "베네치아 영화제", "category": "황금사자상", "tier": "top", "year": 1989},
        ],
    },
    {
        "tmdbId": 1255,
        "titles": ["괴물", "The Host"],
        "awards": [
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2006},
            {"festival": "백상예술대상", "category": "영화 작품상", "tier": "top", "year": 2007},
        ],
    },
    {
        "titles": ["살인의 추억", "Memories of Murder"],
        "awards": [
            {"festival": "백상예술대상", "category": "영화 대상", "tier": "top", "year": 2003},
        ],
    },
    {
        "titles": ["마더", "Mother"],
        "awards": [
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2009},
        ],
    },
    {
        "titles": ["친절한 금자씨", "Lady Vengeance"],
        "awards": [
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2005},
            {"festival": "청룡영화상", "category": "여우주연상", "tier": "major", "year": 2005},
        ],
    },
    {
        "titles": ["아가씨", "The Handmaiden"],
        "awards": [
            {"festival": "백상예술대상", "category": "영화 대상", "tier": "top", "year": 2017},
            {"festival": "청룡영화상", "category": "여우주연상", "tier": "major", "year": 2016},
        ],
    },
    {
        "titles": ["곡성", "The Wailing"],
        "awards": [
            {"festival": "백상예술대상", "category": "영화 작품상", "tier": "top", "year": 2017},
            {"festival": "청룡영화상", "category": "감독상", "tier": "major", "year": 2016},
        ],
    },
    {
        "titles": ["1987", "1987: When the Day Comes"],
        "awards": [
            {"festival": "백상예술대상", "category": "영화 대상", "tier": "top", "year": 2018},
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2018},
            {"festival": "청룡영화상", "category": "남우주연상", "tier": "major", "year": 2018},
        ],
    },
    {
        "titles": ["택시운전사", "A Taxi Driver"],
        "awards": [
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2017},
            {"festival": "청룡영화상", "category": "남우주연상", "tier": "major", "year": 2017},
        ],
    },
    {
        "titles": ["내부자들", "Inside Men"],
        "awards": [
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2016},
            {"festival": "청룡영화상", "category": "남우주연상", "tier": "major", "year": 2016},
            {"festival": "백상예술대상", "category": "남우주연상", "tier": "major", "year": 2016},
        ],
    },
    {
        "titles": ["암살", "Assassination"],
        "awards": [
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2015},
            {"festival": "백상예술대상", "category": "영화 작품상", "tier": "top", "year": 2016},
        ],
    },
    {
        "titles": ["베테랑", "Veteran"],
        "awards": [
            {"festival": "청룡영화상", "category": "감독상", "tier": "major", "year": 2015},
            {"festival": "백상예술대상", "category": "감독상", "tier": "major", "year": 2016},
        ],
    },
    {
        "titles": ["변호인", "The Attorney"],
        "awards": [
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2014},
            {"festival": "청룡영화상", "category": "남우주연상", "tier": "major", "year": 2014},
            {"festival": "백상예술대상", "category": "영화 대상", "tier": "top", "year": 2014},
            {"festival": "백상예술대상", "category": "영화 작품상", "tier": "top", "year": 2014},
        ],
    },
    {
        "titles": ["공동경비구역 JSA", "Joint Security Area"],
        "awards": [
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2000},
        ],
    },
    {
        "titles": ["봄여름가을겨울 그리고 봄", "Spring, Summer, Fall, Winter... and Spring"],
        "awards": [
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2003},
        ],
    },
    {
        "titles": ["공작", "The Spy Gone North"],
        "awards": [
            {"festival": "백상예술대상", "category": "영화 작품상", "tier": "top", "year": 2019},
            {"festival": "청룡영화상", "category": "감독상", "tier": "major", "year": 2018},
        ],
    },
    {
        "titles": ["남한산성", "The Fortress"],
        "awards": [
            {"festival": "백상예술대상", "category": "영화 작품상", "tier": "top", "year": 2018},
            {"festival": "청룡영화상", "category": "각본상", "tier": "major", "year": 2017},
        ],
    },
    {
        "titles": ["광해, 왕이 된 남자", "Masquerade"],
        "awards": [
            {"festival": "백상예술대상", "category": "영화 작품상", "tier": "top", "year": 2013},
        ],
    },
    {
        "titles": ["아저씨", "The Man from Nowhere"],
        "awards": [
            {"festival": "백상예술대상", "category": "영화 작품상", "tier": "top", "year": 2011},
        ],
    },
    {
        "titles": ["국가대표", "Take Off"],
        "awards": [
            {"festival": "백상예술대상", "category": "영화 작품상", "tier": "top", "year": 2010},
        ],
    },
    {
        "titles": ["소원", "Hope"],
        "awards": [
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2013},
            {"festival": "청룡영화상", "category": "각본상", "tier": "major", "year": 2013},
        ],
    },
    {
        "titles": ["부당거래", "The Unjust"],
        "awards": [
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2011},
            {"festival": "청룡영화상", "category": "감독상", "tier": "major", "year": 2011},
            {"festival": "청룡영화상", "category": "각본상", "tier": "major", "year": 2011},
        ],
    },
    {
        "titles": ["의형제", "Secret Reunion"],
        "awards": [
            {"festival": "청룡영화상", "category": "최우수작품상", "tier": "top", "year": 2010},
        ],
    },
    {
        "titles": ["디판", "Dheepan"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 2015},
        ],
    },
    {
        "titles": ["윈터 슬립", "Winter Sleep"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 2014},
        ],
    },
    {
        "titles": ["4개월, 3주... 그리고 2일", "4개월 3주 그리고 2일", "4 Months, 3 Weeks and 2 Days"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 2007},
        ],
    },
    {
        "titles": ["어둠 속의 댄서", "Dancer in the Dark"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 2000},
            {"festival": "칸 영화제", "category": "여우주연상", "tier": "major", "year": 2000},
        ],
    },
    {
        "titles": ["지옥의 묵시록", "Apocalypse Now"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 1979},
        ],
    },
    {
        "titles": ["택시 드라이버", "Taxi Driver"],
        "awards": [
            {"festival": "칸 영화제", "category": "황금종려상", "tier": "top", "year": 1976},
        ],
    },
    {
        "titles": ["택시", "Taxi"],
        "awards": [
            {"festival": "베를린 영화제", "category": "황금곰상", "tier": "top", "year": 2015},
        ],
    },
    {
        "titles": ["백일염화", "Black Coal, Thin Ice"],
        "awards": [
            {"festival": "베를린 영화제", "category": "황금곰상", "tier": "top", "year": 2014},
            {"festival": "베를린 영화제", "category": "남우주연상", "tier": "major", "year": 2014},
        ],
    },
    {
        "titles": ["매그놀리아", "Magnolia"],
        "awards": [
            {"festival": "베를린 영화제", "category": "황금곰상", "tier": "top", "year": 2000},
        ],
    },
    {
        "titles": ["센스 앤 센서빌리티", "Sense and Sensibility"],
        "awards": [
            {"festival": "베를린 영화제", "category": "황금곰상", "tier": "top", "year": 1996},
            {"festival": "아카데미 시상식", "category": "각색상", "tier": "major", "year": 1996},
        ],
    },
    {
        "titles": ["디파티드", "The Departed"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 2007},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 2007},
            {"festival": "아카데미 시상식", "category": "각색상", "tier": "major", "year": 2007},
        ],
    },
    {
        "titles": ["시카고", "Chicago"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 2003},
            {"festival": "아카데미 시상식", "category": "여우조연상", "tier": "major", "year": 2003},
        ],
    },
    {
        "titles": ["뷰티풀 마인드", "A Beautiful Mind"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 2002},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 2002},
            {"festival": "아카데미 시상식", "category": "여우조연상", "tier": "major", "year": 2002},
            {"festival": "아카데미 시상식", "category": "각색상", "tier": "major", "year": 2002},
        ],
    },
    {
        "titles": ["타이타닉", "Titanic"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 1998},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 1998},
        ],
    },
    {
        "titles": ["포레스트 검프", "Forrest Gump"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 1995},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 1995},
            {"festival": "아카데미 시상식", "category": "남우주연상", "tier": "major", "year": 1995},
            {"festival": "아카데미 시상식", "category": "각색상", "tier": "major", "year": 1995},
        ],
    },
    {
        "titles": ["쉰들러 리스트", "Schindler's List"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 1994},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 1994},
            {"festival": "아카데미 시상식", "category": "각색상", "tier": "major", "year": 1994},
        ],
    },
    {
        "titles": ["양들의 침묵", "The Silence of the Lambs"],
        "awards": [
            {"festival": "베를린 영화제", "category": "감독상", "tier": "major", "year": 1991},
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 1992},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 1992},
            {"festival": "아카데미 시상식", "category": "남우주연상", "tier": "major", "year": 1992},
            {"festival": "아카데미 시상식", "category": "여우주연상", "tier": "major", "year": 1992},
            {"festival": "아카데미 시상식", "category": "각색상", "tier": "major", "year": 1992},
        ],
    },
    {
        "titles": ["대부 2", "대부2", "The Godfather Part II"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 1975},
            {"festival": "아카데미 시상식", "category": "감독상", "tier": "major", "year": 1975},
            {"festival": "아카데미 시상식", "category": "남우조연상", "tier": "major", "year": 1975},
            {"festival": "아카데미 시상식", "category": "각색상", "tier": "major", "year": 1975},
        ],
    },
    {
        "titles": ["대부", "The Godfather"],
        "awards": [
            {"festival": "아카데미 시상식", "category": "작품상", "tier": "top", "year": 1973},
            {"festival": "아카데미 시상식", "category": "남우주연상", "tier": "major", "year": 1973},
            {"festival": "아카데미 시상식", "category": "각색상", "tier": "major", "year": 1973},
        ],
    },
]


# ============================================================================
# Wikidata SPARQL 영화제별 질의 정의
# ============================================================================
FESTIVAL_SPARQL_BLOCKS: Dict[str, str] = {
    "칸 영화제": """
      {
        VALUES ?root { wd:Q42369 wd:Q28444913 }
        { ?award wdt:P1027 ?root . }
        UNION { ?award wdt:P361+ ?root . }
        UNION { ?root wdt:P527 ?award . }
        UNION { VALUES ?award { wd:Q179808 wd:Q164200 } }
      }
    """,
    "베네치아 영화제": """
      {
        { wd:Q1444982 wdt:P361 ?vGroup . ?award wdt:P361+ ?vGroup . }
        UNION { ?award wdt:P1027 wd:Q49024 . }
        UNION { ?award wdt:P361+ wd:Q49025 . }
        UNION {
          VALUES ?award {
            wd:Q209459 wd:Q944480 wd:Q1337827 wd:Q20001886
            wd:Q2089923 wd:Q2089918 wd:Q1444982
          }
        }
      }
    """,
    "베를린 영화제": """
      {
        VALUES ?root { wd:Q130871 wd:Q708135 }
        { ?award wdt:P1027 ?root . }
        UNION { ?award wdt:P361+ ?root . }
        UNION { ?root wdt:P527 ?award . }
        UNION { VALUES ?award { wd:Q154590 wd:Q819973 } }
      }
    """,
    "아카데미 시상식": """
      {
        { wd:Q19020 wdt:P527 ?award . }
        UNION { ?award wdt:P361+ wd:Q19020 . }
      }
    """,
    "청룡영화상": """
      {
        wd:Q97274487 wdt:P361 ?bdGroup .
        { ?award wdt:P361+ ?bdGroup . }
        UNION { ?bdGroup wdt:P527 ?award . }
      }
    """,
    "백상예술대상": """
      {
        { ?award wdt:P361+ wd:Q483826 . }
        UNION { wd:Q483826 wdt:P527 ?award . }
      }
    """,
}


def build_festival_sparql(award_graph_block: str, min_year: int = 1985) -> str:
    return f"""
SELECT DISTINCT
  ?film ?tmdbId ?imdbId
  ?filmKo ?filmEn ?origTitle
  ?award ?awardKo ?awardEn
  ?year
WHERE {{
  {award_graph_block}

  {{
    ?film p:P166 ?stmt .
    ?stmt ps:P166 ?award .
  }}
  UNION
  {{
    ?recipient p:P166 ?stmt .
    ?stmt ps:P166 ?award ;
          pq:P1686 ?film .
  }}

  ?film wdt:P31/wdt:P279* wd:Q11424 .
  MINUS {{ ?film wdt:P31/wdt:P279* wd:Q24862 . }}
  MINUS {{ ?film wdt:P31/wdt:P279* wd:Q5398426 . }}

  OPTIONAL {{ ?stmt pq:P585 ?pit . }}
  OPTIONAL {{ ?stmt pq:P805 ?ceremony . ?ceremony wdt:P585 ?cpit . }}
  OPTIONAL {{ ?film wdt:P577 ?pubDate . }}

  BIND(COALESCE(YEAR(?pit), YEAR(?cpit), YEAR(?pubDate)) AS ?year)
  FILTER(BOUND(?year) && ?year >= {min_year} && ?year <= YEAR(NOW()) + 1)

  OPTIONAL {{ ?film wdt:P4947 ?tmdbId . }}
  OPTIONAL {{ ?film wdt:P345 ?imdbId . }}
  OPTIONAL {{ ?film rdfs:label ?filmKo . FILTER(LANG(?filmKo) = "ko") }}
  OPTIONAL {{ ?film rdfs:label ?filmEn . FILTER(LANG(?filmEn) = "en") }}
  OPTIONAL {{ ?film wdt:P1476 ?origTitle . }}
  OPTIONAL {{ ?award rdfs:label ?awardKo . FILTER(LANG(?awardKo) = "ko") }}
  OPTIONAL {{ ?award rdfs:label ?awardEn . FILTER(LANG(?awardEn) = "en") }}
}}
"""


def fetch_korean_aliases_batch(session: "requests.Session", qids: List[str]) -> Dict[str, List[str]]:
    """수집된 영화 Q-ID들의 한국어 별칭(skos:altLabel)과 한국어 위키백과 문서명을 일괄 조회합니다."""
    aliases_by_qid: Dict[str, List[str]] = {}
    if not qids:
        return aliases_by_qid

    chunk_size = 120
    for idx in range(0, len(qids), chunk_size):
        chunk = qids[idx : idx + chunk_size]
        values_str = " ".join(f"wd:{q}" for q in chunk if re.match(r"^Q\d+$", q))
        if not values_str:
            continue
        query = f"""
SELECT DISTINCT ?film ?altKo ?koWikiTitle WHERE {{
  VALUES ?film {{ {values_str} }}
  OPTIONAL {{ ?film skos:altLabel ?altKo . FILTER(LANG(?altKo) = "ko") }}
  OPTIONAL {{
    ?article schema:about ?film ;
             schema:isPartOf <https://ko.wikipedia.org/> ;
             schema:name ?koWikiTitle .
  }}
}}
"""
        try:
            resp = session.get(
                WIKIDATA_SPARQL_URL,
                params={"query": query, "format": "json"},
                timeout=35,
            )
            if resp.status_code != 200:
                continue
            rows = resp.json().get("results", {}).get("bindings", [])
            for r in rows:
                fq = r.get("film", {}).get("value", "").rsplit("/", 1)[-1]
                if not fq:
                    continue
                bucket = aliases_by_qid.setdefault(fq, [])
                for field in ("koWikiTitle", "altKo"):
                    val = clean_title_variant(r.get(field, {}).get("value", ""))
                    if val and val not in bucket:
                        bucket.append(val)
            time.sleep(1.0)
        except Exception as exc:
            print(f"[WARN] 한국어 별칭 배치 조회 실패: {exc}", file=sys.stderr)
    return aliases_by_qid


def collect_from_wikidata(session: "requests.Session") -> List[Dict[str, Any]]:
    collected_by_qid: Dict[str, Dict[str, Any]] = {}

    for festival in FESTIVALS_ORDER:
        block = FESTIVAL_SPARQL_BLOCKS[festival]
        query = build_festival_sparql(block, min_year=1985)
        print(f"[INFO] Wikidata SPARQL 조회 중: {festival}...")
        try:
            resp = session.get(
                WIKIDATA_SPARQL_URL,
                params={"query": query, "format": "json"},
                timeout=45,
            )
            if resp.status_code != 200:
                print(
                    f"[WARN] {festival} SPARQL 응답 코드 {resp.status_code}",
                    file=sys.stderr,
                )
                time.sleep(2.0)
                continue
            bindings = resp.json().get("results", {}).get("bindings", [])
        except Exception as exc:
            print(f"[WARN] {festival} SPARQL 오류: {exc}", file=sys.stderr)
            time.sleep(2.0)
            continue

        matched_cnt = 0
        for row in bindings:
            film_uri = row.get("film", {}).get("value", "")
            film_qid = film_uri.rsplit("/", 1)[-1] if film_uri else ""
            award_uri = row.get("award", {}).get("value", "")
            award_qid = award_uri.rsplit("/", 1)[-1] if award_uri else ""
            if not film_qid.startswith("Q"):
                continue

            award_ko = row.get("awardKo", {}).get("value", "")
            award_en = row.get("awardEn", {}).get("value", "")
            classified = classify_award_category(festival, award_qid, award_ko, award_en)
            if not classified:
                continue
            category, tier = classified

            try:
                year = int(float(row.get("year", {}).get("value", "0")))
            except ValueError:
                continue
            if year < 1970 or year > dt.datetime.now().year + 1:
                continue

            item = collected_by_qid.setdefault(
                film_qid,
                {
                    "wikidataId": film_qid,
                    "tmdbId": None,
                    "imdbId": None,
                    "titles": [],
                    "awards": [],
                },
            )

            raw_tmdb = row.get("tmdbId", {}).get("value", "").strip()
            if raw_tmdb.isdigit() and not item["tmdbId"]:
                item["tmdbId"] = int(raw_tmdb)

            raw_imdb = row.get("imdbId", {}).get("value", "").strip()
            if raw_imdb.startswith("tt") and not item["imdbId"]:
                item["imdbId"] = raw_imdb

            for t_field in ("filmKo", "origTitle", "filmEn"):
                cleaned = clean_title_variant(row.get(t_field, {}).get("value", ""))
                if cleaned and cleaned not in item["titles"]:
                    item["titles"].append(cleaned)

            aw_obj = {
                "festival": festival,
                "category": category,
                "tier": tier,
                "year": year,
            }
            if not any(
                a["festival"] == festival
                and a["category"] == category
                and a["year"] == year
                for a in item["awards"]
            ):
                item["awards"].append(aw_obj)
                matched_cnt += 1

        print(f"[INFO] {festival}: 유효 수상 내역 {matched_cnt}건 추출")
        time.sleep(1.5)

    # 한국어 위키백과 문서명 및 별칭 보강
    alias_map = fetch_korean_aliases_batch(session, list(collected_by_qid.keys()))
    for qid, extra_titles in alias_map.items():
        target = collected_by_qid.get(qid)
        if not target:
            continue
        # 한국어 제목을 앞쪽에 배치
        for t in reversed(extra_titles):
            if t and t not in target["titles"]:
                if HANGUL_RE.search(t):
                    target["titles"].insert(0, t)
                else:
                    target["titles"].append(t)

    return [v for v in collected_by_qid.values() if v["titles"] and v["awards"]]


# ============================================================================
# 한국어 위키백과 최신 청룡영화상·백상예술대상 문서 보조 수집기
# ============================================================================
KO_DOMESTIC_SECTION_PATTERNS: List[Tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"최우수\s*작품상"), "최우수작품상", "top"),
    (re.compile(r"영화\s*부문\s*대상|영화\s*대상"), "영화 대상", "top"),
    (re.compile(r"영화\s*(?:부문\s*)?작품상"), "영화 작품상", "top"),
    (re.compile(r"(?:영화\s*)?신인\s*감독상"), "신인감독상", "major"),
    (re.compile(r"(?:영화\s*)?감독상"), "감독상", "major"),
    (re.compile(r"남우\s*주연상|영화\s*남자\s*최우수\s*연기상"), "남우주연상", "major"),
    (re.compile(r"여우\s*주연상|영화\s*여자\s*최우수\s*연기상"), "여우주연상", "major"),
    (re.compile(r"남우\s*조연상|영화\s*남자\s*조연상"), "남우조연상", "major"),
    (re.compile(r"여우\s*조연상|영화\s*여자\s*조연상"), "여우조연상", "major"),
    (re.compile(r"신인\s*남우상|영화\s*남자\s*신인\s*연기상"), "신인남우상", "major"),
    (re.compile(r"신인\s*여우상|영화\s*여자\s*신인\s*연기상"), "신인여우상", "major"),
    (re.compile(r"(?:영화\s*)?(?:각본상|시나리오상)"), "각본상", "major"),
]


def parse_ko_wiki_ceremony_wikitext(
    festival: str, year: int, wikitext: str
) -> List[Dict[str, Any]]:
    """한국어 위키백과 시상식 문서에서 '수상' 표시가 붙은 줄의 작품명([[작품]])을 추출합니다."""
    results: List[Dict[str, Any]] = []
    current_cat: Optional[Tuple[str, str]] = None
    in_tv_or_theater = False

    for raw_line in wikitext.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        # 섹션 헤더 감지 (== 영화 부문 ==, === 감독상 === 등)
        if line.startswith("="):
            hdr = line.strip("= ").strip()
            if festival == "백상예술대상":
                if any(k in hdr for k in ("방송", "TV", "연극", "뮤지컬")):
                    in_tv_or_theater = True
                    current_cat = None
                    continue
                if "영화" in hdr:
                    in_tv_or_theater = False
            if not in_tv_or_theater:
                matched_sec = None
                for pat, cat_name, tier in KO_DOMESTIC_SECTION_PATTERNS:
                    if pat.search(hdr):
                        matched_sec = (cat_name, tier)
                        break
                if matched_sec:
                    current_cat = matched_sec
                elif line.startswith("===") or line.startswith("=="):
                    # 다른 세부 기술상 헤더로 넘어간 경우 초기화
                    if any(k in hdr for k in ("촬영", "편집", "음악", "미술", "기술", "예술", "인기", "관객", "단편")):
                        current_cat = None
            continue

        if in_tv_or_theater or not current_cat:
            continue

        # 후보 목록 중 '수상' 표기가 있는 항목만 추출
        if "수상" not in line and "'''" not in line:
            continue
        if "후보" in line and "수상" not in line:
            continue

        # 《[[영화제목]]》 또는 [[영화제목|표시제목]] 추출
        guillemet_links = re.findall(r"[《〈<]\s*\[\[([^\]|]+)(?:\|([^\]]+))?\]\]\s*[》〉>]", line)
        candidates = guillemet_links
        if not candidates and "수상" in line:
            # '* [[작품명]] - 감독명 수상' 형태 지원 (첫 링크 우선)
            plain_links = re.findall(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", line)
            if plain_links:
                candidates = [plain_links[0]]

        for target_page, display_label in candidates:
            title = clean_title_variant(display_label or target_page)
            alt = clean_title_variant(target_page)
            if not title or len(title) > 50:
                continue
            titles = [title]
            if alt and alt not in titles:
                titles.append(alt)
            results.append(
                {
                    "titles": titles,
                    "awards": [
                        {
                            "festival": festival,
                            "category": current_cat[0],
                            "tier": current_cat[1],
                            "year": year,
                        }
                    ],
                }
            )
    return results


def collect_recent_korean_ceremonies_from_wikipedia(
    session: "requests.Session",
) -> List[Dict[str, Any]]:
    """최근 4개년 청룡영화상·백상예술대상 한국어 위키백과 회차 문서를 자동 점검합니다."""
    cur_year = dt.datetime.now().year
    extracted: List[Dict[str, Any]] = []

    # 청룡영화상: 2023년 = 제44회 (year - 1979)
    # 백상예술대상: 2024년 = 제60회 (year - 1964)
    targets: List[Tuple[str, int, str]] = []
    for y in range(cur_year - 3, cur_year + 1):
        bd_ed = y - 1979
        bs_ed = y - 1964
        if bd_ed >= 40:
            targets.append(("청룡영화상", y, f"제{bd_ed}회 청룡영화상"))
        if bs_ed >= 56:
            targets.append(("백상예술대상", y, f"제{bs_ed}회 백상예술대상"))

    for festival, year, page_title in targets:
        try:
            resp = session.get(
                KO_WIKI_API_URL,
                params={
                    "action": "parse",
                    "page": page_title,
                    "prop": "wikitext",
                    "format": "json",
                },
                timeout=20,
            )
            if resp.status_code != 200:
                continue
            data = resp.json()
            wikitext = data.get("parse", {}).get("wikitext", {}).get("*", "")
            if not wikitext:
                continue
            parsed = parse_ko_wiki_ceremony_wikitext(festival, year, wikitext)
            if parsed:
                print(f"[INFO] 한국어 위키백과 '{page_title}': {len(parsed)}건 보강")
                extracted.extend(parsed)
            time.sleep(0.5)
        except Exception as exc:
            print(f"[WARN] 위키백과 '{page_title}' 조회 실패: {exc}", file=sys.stderr)

    return extracted


# ============================================================================
# 선택적 TMDB 한국어 개봉 제목 자동 보강
# ============================================================================
def enrich_missing_korean_titles_via_tmdb(
    session: "requests.Session", items: List[Dict[str, Any]], api_key: str
) -> None:
    if not api_key:
        return
    candidates = [
        it
        for it in items
        if it.get("tmdbId")
        and not any(HANGUL_RE.search(t) for t in it.get("titles", []))
    ]
    if not candidates:
        return

    print(f"[INFO] TMDB 한국어 제목 보강 대상: {len(candidates)}편 (최대 80편 처리)")
    # 최신 수상작 우선 보강
    candidates.sort(
        key=lambda x: max((a.get("year", 0) for a in x.get("awards", [])), default=0),
        reverse=True,
    )
    for it in candidates[:80]:
        tid = it["tmdbId"]
        try:
            resp = session.get(
                f"{TMDB_API_BASE}/movie/{tid}",
                params={"api_key": api_key, "language": "ko-KR"},
                timeout=10,
            )
            if resp.status_code != 200:
                continue
            info = resp.json()
            ko_title = clean_title_variant(info.get("title", ""))
            orig_title = clean_title_variant(info.get("original_title", ""))
            if ko_title and ko_title not in it["titles"]:
                if HANGUL_RE.search(ko_title):
                    it["titles"].insert(0, ko_title)
                else:
                    it["titles"].append(ko_title)
            if orig_title and orig_title not in it["titles"]:
                it["titles"].append(orig_title)
            time.sleep(0.15)
        except Exception:
            continue


# ============================================================================
# 병합·중복 제거(동명이인/동명 영화 연도 분리 지원)
# ============================================================================
def item_year_span(item: Dict[str, Any]) -> Tuple[int, int]:
    years = [int(a["year"]) for a in item.get("awards", []) if a.get("year")]
    if not years:
        return (0, 0)
    return (min(years), max(years))


def can_merge_items(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    # 1. Wikidata ID 또는 TMDB ID가 양쪽 모두 있으면 ID 일치 여부로 엄격 판별
    if a.get("wikidataId") and b.get("wikidataId"):
        return a["wikidataId"] == b["wikidataId"]
    if a.get("tmdbId") and b.get("tmdbId"):
        return int(a["tmdbId"]) == int(b["tmdbId"])

    # 2. 정규화된 제목 교집합 확인
    keys_a = {norm_title_key(t) for t in a.get("titles", []) if norm_title_key(t)}
    keys_b = {norm_title_key(t) for t in b.get("titles", []) if norm_title_key(t)}
    if not (keys_a & keys_b):
        return False

    # 3. 동명 이작(예: 2006년 괴물 vs 2023년 괴물) 오병합 방지를 위해 수상 연도 근접성(4년 이내) 확인
    min_a, max_a = item_year_span(a)
    min_b, max_b = item_year_span(b)
    if min_a and min_b:
        if max_a < min_b - 4 or max_b < min_a - 4:
            return False
    return True


def merge_into_catalog(
    catalog: List[Dict[str, Any]], incoming: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    for raw in incoming:
        titles = [
            clean_title_variant(t)
            for t in raw.get("titles", [])
            if clean_title_variant(t)
        ]
        awards = [
            {
                "festival": a["festival"],
                "category": a["category"],
                "tier": a.get("tier", "major"),
                "year": int(a["year"]),
            }
            for a in raw.get("awards", [])
            if a.get("festival") in FESTIVALS_ORDER
            and a.get("category")
            and a.get("year")
        ]
        if not titles or not awards:
            continue

        cand = {
            "wikidataId": raw.get("wikidataId") or None,
            "tmdbId": int(raw["tmdbId"]) if raw.get("tmdbId") else None,
            "imdbId": raw.get("imdbId") or None,
            "titles": titles,
            "awards": awards,
        }

        matched_target = None
        for existing in catalog:
            if can_merge_items(existing, cand):
                matched_target = existing
                break

        if matched_target is None:
            catalog.append(cand)
        else:
            if not matched_target.get("wikidataId") and cand["wikidataId"]:
                matched_target["wikidataId"] = cand["wikidataId"]
            if not matched_target.get("tmdbId") and cand["tmdbId"]:
                matched_target["tmdbId"] = cand["tmdbId"]
            if not matched_target.get("imdbId") and cand["imdbId"]:
                matched_target["imdbId"] = cand["imdbId"]

            existing_norms = {norm_title_key(x) for x in matched_target["titles"]}
            for t in cand["titles"]:
                if t not in matched_target["titles"]:
                    # 한글 제목을 영문보다 우선 배치
                    if HANGUL_RE.search(t) and not any(
                        HANGUL_RE.search(et) for et in matched_target["titles"]
                    ):
                        matched_target["titles"].insert(0, t)
                    elif norm_title_key(t) not in existing_norms or HANGUL_RE.search(t):
                        matched_target["titles"].append(t)
                    existing_norms.add(norm_title_key(t))

            for aw in cand["awards"]:
                if not any(
                    ea["festival"] == aw["festival"]
                    and ea["category"] == aw["category"]
                    and ea["year"] == aw["year"]
                    for ea in matched_target["awards"]
                ):
                    matched_target["awards"].append(aw)

    # 각 영화 내 수상 내역 정렬: 최신 연도순 -> 최고상(top) 우선 -> 영화제 순서
    for it in catalog:
        it["awards"].sort(
            key=lambda a: (
                -int(a["year"]),
                0 if a.get("tier") == "top" else 1,
                FESTIVALS_ORDER.index(a["festival"])
                if a["festival"] in FESTIVALS_ORDER
                else 99,
                a["category"],
            )
        )
        # 불필요한 null 키 정리
        for opt_key in ("wikidataId", "tmdbId", "imdbId"):
            if not it.get(opt_key):
                it.pop(opt_key, None)

    catalog.sort(
        key=lambda it: (
            -max((int(a["year"]) for a in it["awards"]), default=0),
            0 if any(a.get("tier") == "top" for a in it["awards"]) else 1,
            it["titles"][0],
        )
    )
    return catalog


def load_existing_items(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(parsed, dict) and isinstance(parsed.get("items"), list):
            return parsed["items"]
    except Exception as exc:
        print(f"[WARN] 기존 {path} 읽기 실패: {exc}", file=sys.stderr)
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description="주요 영화제 수상작 자동 수집기")
    parser.add_argument(
        "--offline-seed",
        action="store_true",
        help="네트워크 조회 없이 내장 검증 시드와 기존 JSON만 병합해 저장합니다.",
    )
    args = parser.parse_args()

    catalog: List[Dict[str, Any]] = []
    # 1. 기존 data/awards.json + 내장 시드 병합 (데이터 손실 방지)
    existing_items = load_existing_items(OUTPUT_PATH)
    merge_into_catalog(catalog, SEED_AWARDS)
    merge_into_catalog(catalog, existing_items)

    if not args.offline_seed:
        if requests is None:
            print("[ERROR] requests 패키지가 필요합니다.", file=sys.stderr)
            return 1
        session = requests.Session()
        session.headers.update(
            {
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
            }
        )

        # 2. Wikidata SPARQL 자동 수집 (주요 영화제 최고상 + 주요 본상)
        wd_items = collect_from_wikidata(session)
        merge_into_catalog(catalog, wd_items)

        # 3. 한국어 위키백과 최신 청룡·백상 회차 보조 수집
        ko_wiki_items = collect_recent_korean_ceremonies_from_wikipedia(session)
        merge_into_catalog(catalog, ko_wiki_items)

        # 4. (선택) TMDB_API_KEY가 있으면 미번역 신작 한국어 제목 자동 보강
        tmdb_key = os.environ.get("TMDB_API_KEY", "").strip()
        enrich_missing_korean_titles_via_tmdb(session, catalog, tmdb_key)

    total_awards = sum(len(it.get("awards", [])) for it in catalog)
    payload = {
        "updatedAt": now_kst_iso(),
        "festivals": FESTIVALS_ORDER,
        "movieCount": len(catalog),
        "awardCount": total_awards,
        "items": catalog,
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"[OK] {OUTPUT_PATH} 저장 완료 — 영화 {len(catalog)}편 / 수상 내역 {total_awards}건"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
