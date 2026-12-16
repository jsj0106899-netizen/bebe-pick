#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""베베픽 · 육아 체험단 직접 수집기 (독립 수집 버전)

`umbba-radar.com` 같은 외부 목록 사이트를 거치지 않고, **공개된 원문 공고**
(브랜드·블로거가 올린 모집 글)를 직접 찾아 확인한 뒤
`data/campaigns.json`, `data/campaigns.js`(window.CAMPAIGNS_DATA)로 저장합니다.

수집 흐름
---------
1) 공고 후보 찾기 (discovery)
   - 네이버 블로그 검색  : https://search.naver.com/search.naver?where=blog
   - 다음 검색          : https://search.daum.net/search?w=tot
   - (선택) 네이버 검색 오픈 API : NAVER_CLIENT_ID / NAVER_CLIENT_SECRET 키가 있으면
     robots.txt를 건드리지 않는 공식 경로를 먼저 사용합니다 (블로그 blog.json + 웹문서 webkr.json).
   - 인스타그램 공개 게시물(instagram.com/p/…, /reel/…):
     (a) 공개 웹 검색(네이버 웹·다음·Bing HTML)에 `site:instagram.com` 검색어로 드러난
         게시물 주소를 모으고,
     (b) 인스타그램 공개 공지글(블로그 등)에 링크된 인스타그램 게시물 주소를 모읍니다.
2) 후보 원문 확인 (verification)
   - 네이버 블로그 글은 PostView에서 제목·발행일·본문·og:image를 읽습니다.
   - 그 밖의 블로그/브랜드 페이지는 og 태그 + 본문 텍스트를 읽습니다.
   - 인스타그램 게시물은 로그인 없이 공개된 og 메타(작성자·게시일·캡션·og:image)만 읽습니다.
     로그인 벽/내용 없는 페이지는 건너뜁니다. 날짜를 지어내지 않으며, 캡션에서 확인한
     마감일만 사용합니다.
3) 걸러내기
   - 제목/본문에 체험단·서포터즈·증정 같은 모집 신호가 있고,
   - 마감일이 오늘(2026-12-16 KST) 이후이거나 '상시/선착순' 처럼 진행 중임이 확인되고,
   - 후기·리뷰 글, '체험단 사이트 정리' 같은 목록형 글이 아니어야 합니다.
4) 저장
   - 마감임박순 정렬, 같은 브랜드의 같은 마감일 공고는 하나만 남깁니다.
   - 저장 후 `umbba-radar.com` 주소가 하나라도 남으면 실패로 끝냅니다.

예의
----
- 파이썬 3.8+ 표준 라이브러리만 사용합니다. (pip 설치 없음)
- 요청은 **한 번에 하나씩**, 요청 사이 최소 간격(기본 1.3초)을 두고, 실패 시 한 번만
  재시도합니다. 같은 주소는 캐시(`.cache/collector/`)에서 다시 읽어 재요청을 줄입니다.
- User-Agent에 연락처를 넣습니다: 환경변수 `BEBEPICK_CONTACT`(이메일)를 설정하세요.

주의
----
- 네이버/다음 **검색 결과 페이지**는 robots.txt에서 자동 수집을 막고 있습니다
  (`Disallow: /`). 개인 확인용 프로토타입으로만 쓰고, 공개 서비스로 돌리기 전에
  네이버 검색 오픈 API 키를 발급받아 `--engine naver-api` 로 바꾸세요.
  (발급: https://developers.naver.com/apps/#/register — 무료, 하루 25,000회)
- 개별 블로그 글 페이지(blog.naver.com/PostView.naver)는 robots.txt가 막지 않습니다.
- 인스타그램은 로그인 없이 공개 메타(og)만 읽고, 로그인 벽이 뜨거나 내용이 비면 건너뜁니다.
  게시물 원문 캡션을 통째로 옮기지 않고 제목·브랜드·마감일·짧은 요약 + 원문 링크만 보여 줍니다.
- 본문을 그대로 복제하지 않고 제목·브랜드·마감일·요약만 보여 주며, 신청은 원문에서.

사용법
------
    python3 scripts/collect_campaigns.py
    python3 scripts/collect_campaigns.py --verbose
    python3 scripts/collect_campaigns.py --engine naver-api      # 오픈 API 키 사용
    python3 scripts/collect_campaigns.py --refresh               # 캐시 무시
    python3 scripts/collect_campaigns.py --max-fetch 40          # 확인할 원문 수 제한
    python3 scripts/collect_campaigns.py --no-instagram          # 인스타그램 공개 게시물 경로 생략
    python3 scripts/collect_campaigns.py --refresh-instagram     # 인스타그램 검색·게시물만 캐시 무시
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import hashlib
import html as html_lib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

# --------------------------------------------------------------------------
# 설정
# --------------------------------------------------------------------------

KST = dt.timezone(dt.timedelta(hours=9))

CONTACT = os.environ.get("BEBEPICK_CONTACT", "").strip()
USER_AGENT = (
    "BabyPickBot/0.2 (+personal parenting-campaign prototype; single-threaded; "
    + (f"contact: {CONTACT})" if CONTACT else "contact: set BEBEPICK_CONTACT)")
)
REQUEST_TIMEOUT = 25
REQUEST_DELAY = 1.3          # 요청 사이 최소 간격(초). 사이트에 부담을 주지 않기 위함.
RETRY_SLEEP = 4.0
CACHE_TTL_HOURS = 6.0

MAX_POST_AGE_DAYS = 60       # 이보다 오래된 글은 마감일이 살아 있어도 후보에서 뺍니다.
MAX_POST_AGE_WITHOUT_DEADLINE = 7   # 마감일을 못 찾았을 때 허용하는 최근성
NEW_WINDOW_HOURS = 48        # NEW 배지 기준
MAX_PER_BRAND = 3

AGE_LABELS = {
    "pregnancy": "임신",
    "newborn": "신생아",
    "infant": "영아",
    "toddler": "유아",
    "elementary": "초등",
    "all_ages": "전연령",
}
AGE_ORDER = ("pregnancy", "newborn", "infant", "toddler", "elementary")
AGE_BY_LABEL = {v: k for k, v in AGE_LABELS.items()}

TYPE_LABELS = {
    "experience": "체험단",
    "supporters": "서포터즈",
    "giveaway": "증정",
    "kids_model": "키즈모델",
}
TYPE_PRIORITY = ("supporters", "experience", "giveaway", "kids_model")

METHOD_LABELS = {"form": "신청폼", "sns": "SNS 참여"}

# 검색어: 실제로 모집 글이 올라오는 조합만 남겼습니다.
QUERIES = (
    "육아용품 체험단 모집",
    "아기용품 체험단 모집",
    "유아용품 체험단 모집",
    "출산준비물 체험단 모집",
    "육아 서포터즈 모집",
    "아기 서포터즈 모집",
    "유아 체험단 모집",
    "신생아 용품 체험단",
    "기저귀 체험단 모집",
    "분유 체험단 모집",
    "이유식 체험단 모집",
    "아기 물티슈 체험단 모집",
    "유모차 체험단 모집",
    "아기 침구 체험단 모집",
    "아기 장난감 체험단 모집",
    "아기 목욕용품 체험단 모집",
    "임산부 체험단 모집",
    "키즈모델 모집",
    "아기 세제 체험단 모집",
    "아기 로션 체험단 모집",
    "아기 간식 체험단 모집",
    "유아 식기 체험단 모집",
    "아기 옷 체험단 모집",
    "유아 전집 체험단 모집",
    "아기 침대 체험단 모집",
    "육아용품 증정 이벤트 모집",
    "아기 신발 체험단 모집",
    "유아 매트 체험단 모집",
    "아기 욕조 체험단 모집",
    "출산 선물 체험단 모집",
    "임산부 화장품 체험단 모집",
    "아기 영양제 체험단 모집",
    "이유식 큐브 체험단 모집",
    "유아 도서 체험단 모집",
    "아기 목욕타월 체험단 모집",
    "유아 가구 체험단 모집",
)

# 같은 검색어를 '정확도순 · 최신순(1개월) · 최근 1주'로 한 번씩 부릅니다. 결과가 다릅니다.
NAVER_VARIANTS = (
    ("", "정확도순"),
    ("&nso=so%3Add%2Cp%3A1m", "최신순(1개월)"),
    ("&nso=so%3Ar%2Cp%3A1w", "최근 1주"),
)

# 다음 검색은 결과가 적어 앞쪽 검색어만 돌립니다.
DAUM_QUERY_LIMIT = 6

NAVER_SEARCH_URL = "https://search.naver.com/search.naver?where=blog&query={q}"
NAVER_WEB_SEARCH_URL = "https://search.naver.com/search.naver?where=web&query={q}"
DAUM_SEARCH_URL = "https://search.daum.net/search?w=tot&q={q}"
BING_SEARCH_URL = "https://www.bing.com/search?setlang=ko&cc=KR&count=30&q={q}"
NAVER_API_URL = "https://openapi.naver.com/v1/search/blog.json?query={q}&display=100&sort=date"
NAVER_WEB_API_URL = "https://openapi.naver.com/v1/search/webkr.json?query={q}&display=100&sort=date"

# --- 인스타그램 공개 게시물 (2026-12 추가) ---------------------------------
# (a) 공개 웹 검색에 `site:instagram.com` 으로 드러난 게시물 주소.
#     네이버/다음/Bing 모두 인스타그램 게시물(/p/, /reel/)을 잘 색인하지 않아 0건일 때가 많고,
#     네이버 웹 검색은 계정 프로필만 보여 주기도 합니다. 그래도 공개 검색 결과에 주소가 있으면 받습니다.
INSTAGRAM_WEB_QUERIES = (
    'site:instagram.com "체험단 모집" 육아',
    'site:instagram.com "체험단 모집" 아기',
    'site:instagram.com "서포터즈 모집" 육아',
    'site:instagram.com "증정" 이벤트 육아',
)
# (b) 인스타그램 게시물 링크가 걸린 공개 공지글(블로그 등)을 찾는 검색어.
#     최신순(1개월)·최근 1주 두 가지 정렬로만 부릅니다.
INSTAGRAM_ANNOUNCE_QUERIES = (
    "인스타그램 체험단 모집",
    "인스타 체험단 모집",
    "인스타그램 육아 체험단",
    "인스타그램 서포터즈 모집",
    "인스타그램 증정 이벤트",
    "인스타그램 육아 이벤트",
    "인스타 체험단 모음",
)
INSTAGRAM_ANNOUNCE_VARIANTS = (
    ("&nso=so%3Add%2Cp%3A1m", "최신순(1개월)"),
    ("&nso=so%3Ar%2Cp%3A1w", "최근 1주"),
)
INSTAGRAM_POST_URL = re.compile(r"https?://(?:www\.)?instagram\.com/(p|reel|tv)/([A-Za-z0-9_-]{8,})")
INSTAGRAM_PATH = re.compile(r"^/(p|reel|tv)/([A-Za-z0-9_-]{8,})/?$")
MAX_INSTAGRAM_DEFAULT = 40

# --------------------------------------------------------------------------
# 판별 패턴
# --------------------------------------------------------------------------

CAMPAIGN_STRONG = re.compile(r"(체험단|서포터즈|서포터|키즈모델|앰버서더|모델\s*모집)")
CAMPAIGN_ANY = re.compile(r"(체험단|서포터즈|서포터|키즈모델|앰버서더|증정|체험)")
OPEN_SIGNAL = re.compile(r"(모집|신청|응모|접수|공고|선착순|모집\s*중|모집하고|신청\s*받|이벤트)")
REVIEW_WORDS = re.compile(r"(후기|리뷰|사용기|내돈내산|써\s*봤|체험\s*후|사용\s*후|먹어\s*봤|써본|다녀왔|다녀온|받아\s*봤)")
LISTICLE_WORDS = re.compile(r"(사이트|총정리|모음|정리|꿀팁|가이드|찾는\s*법|리스트|순위|베스트|zip)")
PARENTING_WORDS = re.compile(
    r"(육아|아기|유아|신생아|출산|임신|임산부|예비맘|예비\s*맘|맘|키즈|어린이|아동|베이비|"
    r"이유식|기저귀|유모차|젖병|수유|쪽쪽이|물티슈|분유|배냇|스와들|블랭킷|카시트|아기띠|"
    r"하이체어|바운서|점퍼루|치발기|식판|유아식탁|"
    r"돌잔치|어린이집|초등|아이)"
)
PET_WORDS = re.compile(r"(강아지|반려견|반려동물|고양이|반려묘|댕댕|(?<![가-힣])펫|애견| Cats|dogs)")
DOMAIN_BLOCK = re.compile(
    r"((?<![가-힣])라면|샤브|설렁탕|맛집|외식|음식점|어학원|연수|유학|캠프|키즈폰|휴대폰|통신사|요금제|인터넷|"
    r"보험|아파트|분양|부동산|여행|호텔|항공|헬스|다이어트|탈모|치과|한의원)"
)
ONGOING_WORDS = re.compile(r"(상시\s*모집|상시모집|선착순\s*마감|선착순마감|모집\s*중|모집중|모집하고\s*있|신청\s*받고)")

STEP_HEADER_TEXT = re.compile(r"(참여|신청|응모|지원|참가)\s*(방법|안내|절차|스텝|링크)")
STEP_VERB = re.compile(
    r"(팔로우|좋아요|댓글|공유|리그램|리포스트|태그|신청|응모|지원|스토리|업로드|작성|제출|"
    r"클릭|찜|하트|구독|방문|회원가입|입력|링크)"
)
BULLET = re.compile(r"^\s*(?:[-*•▪️·‣∙✔✅☑○●▶►▷📍🔹🔸✨💛💚➡>]\ufe0f?\s*|[①②③④⑤⑥⑦⑧⑨⑩]\s*|[1-9]️⃣\s*|[1-9][.)]\s*|\d{1,2}\s*[.)]\s*)")
SEPARATOR = re.compile(r"^[\s\-=_*.·…~※#]{2,}$")
EMOJI = re.compile(
    r"[\U0001F000-\U0001FAFF\u2190-\u21FF\u2300-\u27BF\u2B00-\u2BFF\uFE0E\uFE0F\u200D\u20E3]+"
)
SECTION_HEADER_TEXT = re.compile(
    r"^(?:[\[\(（\s]*)(모집|활동|제공|혜택|리워드|유의|주의|당첨|선정|일정|기간|제품|미션|마감|발표|참고|공통|신청|참여|대상|인원)"
)
DATE_TOKEN = re.compile(r"(\d{1,2}\s*[./월\-]\s*\d{1,2}|\d{1,2}\s*일|\d{4}\s*년)")
SCHEDULE_KEY = re.compile(r"(모집|접수|신청|응모|마감|기간|발표|활동|업로드)")
DEADLINE_KEY = re.compile(
    r"(모집\s*기간|접수\s*기간|신청\s*기간|응모\s*기간|참여\s*기간|참가\s*기간|이벤트\s*기간|"
    r"공모\s*기간|모집|접수|신청|마감|행사\s*기간)"
)
MULTI_TITLE = re.compile(
    r"(위클리|주간\s*(?:모집|공고)|한눈에|무료\s*체험단|체험딜|\d+\s*선(?:\s|$)|\d+\s*종(?:\s|$)|"
    r"공고\s*모음|모집\s*모음|모집\s*리스트|공구\s*일정)"
)
# 인스타그램 캡션은 '5종 세트', '무료 체험단' 같은 표현이 흔해 모호한 낱말을 뺀 기준을 씁니다.
MULTI_TITLE_STRICT = re.compile(
    r"(위클리|주간\s*(?:모집|공고)|한눈에|공고\s*모음|모집\s*모음|모집\s*리스트|공구\s*일정)"
)
MULTI_BODY = re.compile(r"(?:지원\s*방법|모집\s*대상|신청\s*마감|모집\s*기간|응모\s*기간)\s*[—:\-]")
KEYWORD_STUFFING = re.compile(r"^[\w\s,·]*(?:추천|모집|브랜드|용품)[\w\s,·]*$")
DEADLINE_EXCLUDE = re.compile(r"(발표|당첨|선정|활동|업로드|배송|리뷰\s*기간|체험\s*기간|사용\s*기간|결과|후기\s*(?:마감|기한|작성|제출|업로드))")

GENERIC_BRAND_TOKENS = {
    "아기용품", "육아용품", "유아용품", "출산용품", "임산부", "브랜드", "공식", "신제품", "신상",
    "론칭", "기념", "모집", "공고", "안내", "공지", "이벤트", "블로그", "인스타", "인스타그램",
    "체험단", "서포터즈", "키즈모델", "앰버서더", "서포터", "증정", "후기", "리뷰", "정리",
    "정보", "소식", "안내문", "년도", "개월", "명", "기", "차", "기수", "단독", "특가", "할인",
    "무료", "사은품", "리뉴얼", "컬렉션", "시리즈", "세트", "패키지", "정품", "국내", "최초",
}

ITEM_WORDS = (
    ("기저귀", "기저귀"), ("분유", "분유"), ("이유식", "이유식"), ("물티슈", "물티슈"),
    ("유모차", "유모차"), ("카시트", "카시트"), ("아기띠", "아기띠"), ("젖병", "젖병"),
    ("수유", "수유용품"), ("쪽쪽이", "쪽쪽이"), ("장난감", "장난감"), ("블록", "장난감"),
    ("침구", "침구"), ("스와들", "속싸개"), ("블랭킷", "블랭킷"), ("배냇", "배냇저고리"),
    ("목욕", "목욕용품"), ("식기", "식기"), ("이유식기", "식기"), ("의류", "의류"),
    ("옷", "의류"), ("신발", "신발"), ("로션", "스킨케어"), ("크림", "스킨케어"),
    ("세제", "세제"), ("가습기", "가전"), ("분유포트", "가전"), ("체온계", "가전"),
    ("매트", "매트"), ("놀이", "장난감"), ("책", "도서"), ("교재", "도서"), ("가구", "가구"),
)


# --------------------------------------------------------------------------
# 1. HTTP (예의 있는 단일 스레드 수집 + 캐시)
# --------------------------------------------------------------------------

class Fetcher:
    """요청 간격을 지키고, 결과를 캐시에 저장하는 최소 HTTP 클라이언트."""

    def __init__(self, cache_dir: str | None, refresh: bool = False, delay: float = REQUEST_DELAY):
        self.cache_dir = cache_dir
        self.refresh = refresh
        self.delay = max(0.0, delay)
        self._last = 0.0
        self.network_calls = 0
        self.cache_hits = 0
        if cache_dir:
            os.makedirs(cache_dir, exist_ok=True)

    def _cache_path(self, url: str) -> str | None:
        if not self.cache_dir:
            return None
        key = hashlib.sha1(url.encode("utf-8")).hexdigest()
        return os.path.join(self.cache_dir, key + ".json")

    def _read_cache(self, url: str):
        path = self._cache_path(url)
        if not path or not os.path.exists(path):
            return None
        try:
            with open(path, encoding="utf-8") as fp:
                blob = json.load(fp)
            age = time.time() - float(blob.get("time", 0))
            if age > CACHE_TTL_HOURS * 3600:
                return None
            return blob.get("body") or ""
        except Exception:
            return None

    def _write_cache(self, url: str, body: str) -> None:
        path = self._cache_path(url)
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fp:
                json.dump({"url": url, "time": time.time(), "body": body}, fp)
        except Exception:
            pass

    def _sleep_if_needed(self) -> None:
        wait = self.delay - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)

    def get(self, url: str, accept: str = "text/html,application/xhtml+xml",
            force_refresh: bool = False) -> str | None:
        if not self.refresh and not force_refresh:
            cached = self._read_cache(url)
            if cached is not None:
                self.cache_hits += 1
                return cached

        for attempt in range(2):
            if attempt:
                time.sleep(RETRY_SLEEP)
            self._sleep_if_needed()
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": accept,
                    "Accept-Language": "ko-KR,ko;q=0.9",
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as res:
                    raw = res.read()
                    charset = res.headers.get_content_charset() or "utf-8"
                self._last = time.time()
                self.network_calls += 1
                body = raw.decode(charset, errors="replace")
                self._write_cache(url, body)
                return body
            except (urllib.error.URLError, urllib.error.HTTPError, OSError) as exc:
                self._last = time.time()
                self.network_calls += 1
                if attempt:
                    print(f"    · 요청 실패: {url[:70]} ({exc})", file=sys.stderr)
        return None


# --------------------------------------------------------------------------
# 2. 후보 찾기
# --------------------------------------------------------------------------

@dataclasses.dataclass
class Candidate:
    url: str
    title: str = ""
    age_days: int | None = None      # 검색 결과에 표시된 글 나이(일)
    query: str = ""
    engine: str = ""


REL_DAY = re.compile(r"(\d+)\s*일\s*전")
REL_WEEK = re.compile(r"(\d+)\s*주\s*전")
REL_MONTH = re.compile(r"(\d+)\s*개월\s*전")
ABS_DATE = re.compile(r"(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.")


def relative_age_days(text: str, now: dt.datetime) -> int | None:
    """'3주 전', '2026.08.16.' 같은 표기를 일 단위 나이로 바꿉니다."""
    text = text or ""
    if re.search(r"(방금|초\s*전|분\s*전|시간\s*전|오늘)", text):
        return 0
    if "어제" in text:
        return 1
    m = REL_DAY.search(text)
    if m:
        return int(m.group(1))
    m = REL_WEEK.search(text)
    if m:
        return int(m.group(1)) * 7
    m = REL_MONTH.search(text)
    if m:
        return int(m.group(1)) * 30
    m = ABS_DATE.search(text)
    if m:
        try:
            d = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            return max(0, (now.date() - d).days)
        except ValueError:
            return None
    return None


NAVER_POST_URL = re.compile(r"https://blog\.naver\.com/([A-Za-z0-9_.\-]+)/(\d{6,})")
POST_URL_ANCHOR = re.compile(
    r'<a[^>]+href="(https://blog\.naver\.com/[A-Za-z0-9_.\-]+/\d{6,})"[^>]*>(.{0,600}?)</a>', re.S
)


def harvest_naver_html(fetcher: Fetcher, query: str, now: dt.datetime, variant: str = "",
                       force_refresh: bool = False) -> list[Candidate]:
    """네이버 블로그 검색 결과 HTML에서 글 주소·제목·글 나이를 뽑습니다."""
    url = NAVER_SEARCH_URL.format(q=urllib.parse.quote(query)) + variant
    html = fetcher.get(url, force_refresh=force_refresh)
    if not html:
        return []

    # (1) 결과 카드에 실린 JSON 조각에서 제목/날짜를 먼저 모읍니다.
    meta: dict[str, tuple[str, int | None]] = {}
    decoder = json.JSONDecoder()
    pos = 0
    while True:
        idx = html.find('"url":"https://blog.naver.com/', pos)
        if idx < 0:
            break
        start = html.rfind("{", 0, idx)
        info = None
        for back in range(start, max(-1, start - 3000), -1):
            if html[back] != "{":
                continue
            try:
                obj, _end = decoder.raw_decode(html, back)
            except ValueError:
                continue
            if isinstance(obj, dict) and isinstance(obj.get("url"), str):
                info = obj
                break
        if info:
            post_url = info["url"].split("?")[0]
            age = relative_age_days(str(info.get("dateText") or info.get("dateTime") or ""), now)
            title = html_lib.unescape(str(info.get("title") or ""))
            meta.setdefault(post_url, (title, age))
        pos = idx + 12

    # (2) 카드에서 글 주소 옆 날짜 표기를 읽어 나이를 보완합니다.
    age_by_url: dict[str, int | None] = {}
    for match in POST_URL_ANCHOR.finditer(html):
        post_url = match.group(1)
        inner = re.sub(r"<[^>]+>", " ", match.group(2))
        age = relative_age_days(html_lib.unescape(inner), now)
        if post_url not in age_by_url or (age_by_url[post_url] is None and age is not None):
            age_by_url[post_url] = age

    out: list[Candidate] = []
    seen = set()
    for match in NAVER_POST_URL.finditer(html):
        post_url = match.group(0)
        if post_url in seen:
            continue
        seen.add(post_url)
        title, age = meta.get(post_url, ("", None))
        if age is None:
            age = age_by_url.get(post_url)
        out.append(Candidate(url=post_url, title=title, age_days=age, query=query, engine="naver"))
    return out


DAUM_TITLE_URL = re.compile(
    r'"TITLE":"(.*?)"[\s\S]{0,800}?"(?:TH_MOBILE_WEB_URL_0|TH_WEB_URL_0)":"(https?://[^"]+)"'
)


def harvest_daum(fetcher: Fetcher, query: str, now: dt.datetime, force_refresh: bool = False) -> list[Candidate]:
    """다음 검색 결과에서 글 주소·제목을 뽑습니다. (날짜는 제공되지 않아 확인 단계에서 판단)"""
    url = DAUM_SEARCH_URL.format(q=urllib.parse.quote(query))
    html = fetcher.get(url, force_refresh=force_refresh)
    if not html:
        return []
    out: list[Candidate] = []
    seen = set()
    for match in DAUM_TITLE_URL.finditer(html):
        title = html_lib.unescape(match.group(1)).strip()
        post_url = match.group(2).split("?")[0]
        if post_url in seen:
            continue
        seen.add(post_url)
        out.append(Candidate(url=post_url, title=title, query=query, engine="daum"))
    return out


def harvest_naver_api(fetcher: Fetcher, query: str, now: dt.datetime) -> list[Candidate]:
    """네이버 검색 오픈 API(공식 경로). 키가 있을 때만 사용합니다."""
    client_id = os.environ.get("NAVER_CLIENT_ID", "").strip()
    client_secret = os.environ.get("NAVER_CLIENT_SECRET", "").strip()
    if not (client_id and client_secret):
        return []
    url = NAVER_API_URL.format(q=urllib.parse.quote(query))
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "X-Naver-Client-Id": client_id,
            "X-Naver-Client-Secret": client_secret,
            "Accept": "application/json",
        },
    )
    fetcher._sleep_if_needed()
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as res:
            payload = json.loads(res.read().decode("utf-8"))
        fetcher._last = time.time()
        fetcher.network_calls += 1
    except Exception as exc:
        print(f"    · 오픈 API 실패: {exc}", file=sys.stderr)
        return []

    out: list[Candidate] = []
    for item in payload.get("items") or []:
        post_url = (item.get("link") or "").split("?")[0]
        if not post_url:
            continue
        title = re.sub(r"<[^>]+>", "", html_lib.unescape(item.get("title") or ""))
        age = None
        postdate = str(item.get("postdate") or "")
        if re.fullmatch(r"\d{8}", postdate):
            try:
                d = dt.date(int(postdate[:4]), int(postdate[4:6]), int(postdate[6:8]))
                age = max(0, (now.date() - d).days)
            except ValueError:
                age = None
        out.append(Candidate(url=post_url, title=title, age_days=age, query=query, engine="naver-api"))
    return out


def harvest_naver_api_web(fetcher: Fetcher, query: str, now: dt.datetime) -> list[Candidate]:
    """네이버 검색 오픈 API의 웹문서(webkr) 결과. 블로그 밖 공지글 확인용(공식 경로)."""
    client_id = os.environ.get("NAVER_CLIENT_ID", "").strip()
    client_secret = os.environ.get("NAVER_CLIENT_SECRET", "").strip()
    if not (client_id and client_secret):
        return []
    url = NAVER_WEB_API_URL.format(q=urllib.parse.quote(query))
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "X-Naver-Client-Id": client_id,
            "X-Naver-Client-Secret": client_secret,
            "Accept": "application/json",
        },
    )
    fetcher._sleep_if_needed()
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as res:
            payload = json.loads(res.read().decode("utf-8"))
        fetcher._last = time.time()
        fetcher.network_calls += 1
    except Exception as exc:
        print(f"    · 오픈 API(웹문서) 실패: {exc}", file=sys.stderr)
        return []

    out: list[Candidate] = []
    for item in payload.get("items") or []:
        post_url = (item.get("link") or "").split("?")[0]
        if not post_url:
            continue
        title = re.sub(r"<[^>]+>", "", html_lib.unescape(item.get("title") or ""))
        out.append(Candidate(url=post_url, title=title, query=query, engine="naver-api-web"))
    return out


def canonical_instagram_url(kind: str, code: str) -> str:
    return f"https://www.instagram.com/{kind}/{code}/"


def extract_instagram_links(html: str) -> list[str]:
    """HTML 안의 인스타그램 게시물(/p/, /reel/, /tv/) 주소를 정규화해 돌려줍니다."""
    out: list[str] = []
    seen: set[str] = set()
    for match in INSTAGRAM_POST_URL.finditer(html or ""):
        kind, code = match.group(1), match.group(2)
        if code in seen:
            continue
        seen.add(code)
        out.append(canonical_instagram_url(kind, code))
    return out


def harvest_instagram_web(fetcher: Fetcher, query: str, now: dt.datetime,
                          force_refresh: bool = False, use_bing: bool = True) -> list[Candidate]:
    """공개 웹 검색 결과에서 인스타그램 게시물 주소를 찾습니다.

    네이버 웹 검색(where=web)은 `site:instagram.com` 검색어에서 종종 계정 프로필만 돌려주고,
    다음은 결과가 비며, Bing HTML은 봇에게 빈 결과·엉뚱한 결과를 줄 수 있습니다. 그래도 공개
    결과에 게시물 주소가 있으면 받고, 없으면 0건으로 넘어갑니다. (로그인·우회 없음)
    """
    sources = [
        ("instagram-naver", NAVER_WEB_SEARCH_URL.format(q=urllib.parse.quote(query))),
        ("instagram-daum", DAUM_SEARCH_URL.format(q=urllib.parse.quote(query))),
    ]
    if use_bing:
        sources.append(("instagram-bing", BING_SEARCH_URL.format(q=urllib.parse.quote(query))))
    out: list[Candidate] = []
    seen: set[str] = set()
    for engine, url in sources:
        try:
            html = fetcher.get(url, force_refresh=force_refresh)
        except Exception:
            html = None
        if not html:
            continue
        for link in extract_instagram_links(html):
            if link in seen:
                continue
            seen.add(link)
            out.append(Candidate(url=link, query=query, engine=engine))
    return out


# --------------------------------------------------------------------------
# 3. 원문 읽기 (제목 · 발행일 · 본문 · 대표 이미지)
# --------------------------------------------------------------------------

@dataclasses.dataclass
class Article:
    url: str
    title: str
    body: str
    image: str
    published: dt.datetime | None
    host: str
    instagram_links: list[str] = dataclasses.field(default_factory=list)
    via: str = ""            # "instagram" = 공개 인스타그램 게시물, "" = 블로그·일반 페이지
    account: str = ""        # 인스타그램 계정 표시 이름 (브랜드 힌트)


def _strip_tags(fragment: str) -> str:
    fragment = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", fragment, flags=re.S)
    fragment = re.sub(r"<br\s*/?>|</p>|</div>|</h[1-6]>|</li>|</tr>", "\n", fragment)
    fragment = re.sub(r"<[^>]+>", " ", fragment)
    text = html_lib.unescape(fragment).replace("\u200b", "").replace("\ufeff", "")
    text = re.sub(r"<[^<>]{1,300}>", " ", text)   # 두 번 이스케이프된 태그 조각 정리
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    lines = [ln.strip() for ln in text.split("\n")]
    return "\n".join(ln for ln in lines if ln)


def _meta(html: str, prop: str) -> str:
    for pattern in (
        rf'<meta[^>]+property="{re.escape(prop)}"[^>]+content="([^"]*)"',
        rf'<meta[^>]+content="([^"]*)"[^>]+property="{re.escape(prop)}"',
        rf'<meta[^>]+name="{re.escape(prop)}"[^>]+content="([^"]*)"',
    ):
        match = re.search(pattern, html, re.I)
        if match:
            return html_lib.unescape(match.group(1)).strip()
    return ""


def parse_naver_post(html: str) -> tuple[str, str, str]:
    """네이버 블로그 글 → (제목, 본문, 대표이미지)"""
    title = _meta(html, "og:title")
    if not title:
        match = re.search(r"<title>(.*?)</title>", html, re.S)
        title = html_lib.unescape(match.group(1)).split(":")[0].strip() if match else ""
    image = _meta(html, "og:image")

    body = ""
    start = html.find("se-main-container")
    if start < 0:
        start = html.find("postViewArea")
    if start >= 0:
        fragment = html[start:]
        for end_marker in ("post_footer", "id=\"post_footer\"", "comment_module", "<!-- SE_DOC"):
            cut = fragment.find(end_marker)
            if cut > 0:
                fragment = fragment[:cut]
                break
        body = _strip_tags(fragment)
        body = re.sub(r"^se-main-container[^>]*>?", "", body).strip()
    return title, body, image


def parse_generic_page(html: str) -> tuple[str, str, str]:
    title = _meta(html, "og:title") or _meta(html, "twitter:title")
    if not title:
        match = re.search(r"<title>(.*?)</title>", html, re.S)
        title = html_lib.unescape(match.group(1)).strip() if match else ""
    image = _meta(html, "og:image") or _meta(html, "twitter:image")
    body = ""
    for pattern in (
        r"<article[^>]*>(.*?)</article>",
        r'<div[^>]+(?:id|class)="[^"]*(?:post|entry|content|article)[^"]*"[^>]*>(.*?)</div>\s*</div>',
        r"<main[^>]*>(.*?)</main>",
    ):
        match = re.search(pattern, html, re.S | re.I)
        if match and len(match.group(1)) > 800:
            body = _strip_tags(match.group(1))
            break
    if not body:
        body = _strip_tags(html)
    return title, body, image


PUBLISHED_PATTERNS = (
    re.compile(r'class="se_publishDate[^"]*"[^>]*>\s*([^<]{2,30})<'),
    re.compile(r'<meta[^>]+property="article:published_time"[^>]+content="([^"]+)"'),
    re.compile(r'<time[^>]+datetime="([^"]+)"'),
    re.compile(r'"datePublished"\s*:\s*"([^"]+)"'),
)

REL_PUBLISH = re.compile(r"(\d+)\s*(분|시간|일|주|개월)\s*전")


def parse_published(html: str, now: dt.datetime) -> dt.datetime | None:
    """발행 시각. '6시간 전' 같은 상대 표기도 지금 시각으로 풀어 봅니다."""
    for pattern in PUBLISHED_PATTERNS:
        match = pattern.search(html)
        if not match:
            continue
        raw = match.group(1).strip()

        if re.search(r"(방금|초\s*전|분\s*전|시간\s*전|일\s*전|주\s*전|개월\s*전|어제|오늘)", raw):
            if "어제" in raw:
                return now - dt.timedelta(days=1)
            rel = REL_PUBLISH.search(raw)
            if not rel:
                return now
            amount, unit = int(rel.group(1)), rel.group(2)
            delta = {
                "분": dt.timedelta(minutes=amount),
                "시간": dt.timedelta(hours=amount),
                "일": dt.timedelta(days=amount),
                "주": dt.timedelta(days=7 * amount),
                "개월": dt.timedelta(days=30 * amount),
            }[unit]
            return now - delta

        m = re.match(r"(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.?(?:\s*(\d{1,2}):(\d{2}))?", raw)
        if m:
            try:
                return dt.datetime(
                    int(m.group(1)), int(m.group(2)), int(m.group(3)),
                    int(m.group(4) or 0), int(m.group(5) or 0), tzinfo=KST,
                )
            except ValueError:
                continue
        try:
            parsed = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=KST)
            return parsed.astimezone(KST)
        except ValueError:
            continue
    return None


IG_DESC_RE = re.compile(
    r'^(?:[\d,]+\s+likes?,\s+[\d,]+\s+comments?\s+-\s+)?'
    r'(?P<user>[A-Za-z0-9_.]+)\s+-\s+(?P<date>[A-Z][a-z]+\.?\s+\d{1,2},\s+\d{4}):\s*"(?P<caption>.*)"\s*\.?\s*$',
    re.S,
)
IG_OG_TITLE_RE = re.compile(r'^Instagram의\s+(?P<name>.+?)님\s*:\s*"(?P<caption>.*)"\s*\.?\s*$', re.S)
IG_TW_TITLE_RE = re.compile(r'^(?P<name>.+?)\s*\(@(?P<user>[A-Za-z0-9_.]+)\)')
IG_TAKEN_AT_RE = re.compile(r'"taken_at(?:_timestamp)?":\s*(\d{10})')


def _instagram_kind_code(url: str) -> tuple[str, str] | None:
    parsed = urllib.parse.urlparse(url)
    host = parsed.netloc.lower()
    if host not in ("instagram.com", "www.instagram.com", "m.instagram.com"):
        return None
    match = INSTAGRAM_PATH.match(parsed.path or "")
    if not match:
        return None
    return match.group(1), match.group(2)


def instagram_title(caption: str, limit: int = 78) -> str:
    """캡션 맨 앞줄들을 카드 제목으로 씁니다. (본문 전문은 원문 링크로)"""
    lines: list[str] = []
    for raw in caption.split("\n"):
        line = clean_line(raw.replace("\u2800", " "))
        if not line or SEPARATOR.match(line):
            continue
        if re.fullmatch(r"(?:#[^\s#]+\s*)+", line):    # 해시태그만 있는 줄
            continue
        lines.append(line)
    if not lines:
        return ""
    start = 0
    for idx, line in enumerate(lines[:4]):
        if CAMPAIGN_ANY.search(line):
            start = idx
            break
    title = ""
    for line in lines[start:start + 4]:
        title = f"{title} {line}".strip() if title else line
        if len(title) >= 24:
            break
    if len(title) > limit:
        cut = title[:limit]
        if " " in cut[limit // 2:]:
            cut = cut[: cut.rfind(" ")]
        title = cut.rstrip(" ,·-–—") + "…"
    return title


def brand_hint_from_account(account: str, body: str = "") -> str:
    """인스타그램 계정 표시 이름에서 브랜드 힌트가 될 낱말을 뽑습니다.

    예: '리센트 LISENT' → '리센트', '도울 지구대장' → 본문에 더 자주 나오는 '지구대장'
    """
    name = re.split(r"[|｜/│•·]", account or "")[0]
    name = EMOJI.sub(" ", name).strip()
    tokens = [t for t in name.split() if len(t) >= 2 and t not in GENERIC_BRAND_TOKENS]
    if not tokens:
        return ""
    if body:
        return max(tokens, key=lambda t: (body.count(t), -tokens.index(t)))
    return tokens[0]


def parse_instagram_post(html: str, url: str, now: dt.datetime) -> Article | None:
    """인스타그램 공개 게시물의 로그인 없는 og 메타만 읽습니다.

    - 로그인 벽/내용 없는 페이지는 None을 돌려 쉬워 건너뜁니다.
    - 날짜를 지어내지 않습니다: 게시일은 페이지 데이터의 taken_at(있으면)만 쓰고,
      없으면 og:description의 날짜를 그대로 씁니다.
    """
    desc = _meta(html, "og:description")
    tw_title = _meta(html, "twitter:title")
    og_title = _meta(html, "og:title")

    caption = ""
    username = ""
    date_text = ""
    match = IG_DESC_RE.match(desc or "")
    if match:
        username = match.group("user")
        date_text = match.group("date")
        caption = match.group("caption")
    else:
        match = IG_OG_TITLE_RE.match(og_title or "")
        if match:
            caption = match.group("caption")

    account = ""
    tw = IG_TW_TITLE_RE.match(tw_title or "")
    if tw:
        account = tw.group("name").strip()
        username = username or tw.group("user")
    elif og_title:
        nm = re.match(r'^Instagram의\s+(.+?)님\s*:', og_title)
        if nm:
            account = nm.group(1).strip()
    if not username:
        m_url = re.search(r'instagram\.com/([A-Za-z0-9_.]+)/(?:p|reel|tv)/', html or "")
        if m_url:
            username = m_url.group(1)

    caption = (caption or "").replace("\r\n", "\n").replace("\r", "\n").replace("\u2800", " ").strip()
    caption = re.sub(r"[ \t\u00a0]+", " ", caption)
    caption = unicodedata.normalize("NFC", caption)
    account = unicodedata.normalize("NFC", account or "")
    if len(caption) < 20:
        return None
    if re.search(r"(Log in to Instagram|Create an account or log in|비공개 계정|로그인하고)", caption[:120], re.I):
        return None

    published: dt.datetime | None = None
    taken = IG_TAKEN_AT_RE.search(html or "")
    if taken:
        try:
            published = dt.datetime.fromtimestamp(int(taken.group(1)), KST)
        except (OverflowError, OSError, ValueError):
            published = None
    if published is None and date_text:
        try:
            day = dt.datetime.strptime(date_text.replace(".", ""), "%B %d, %Y")
            published = day.replace(hour=12, tzinfo=KST)
        except ValueError:
            published = None

    image = _meta(html, "og:image") or _meta(html, "twitter:image")
    title = instagram_title(caption)
    if not title:
        return None
    kind_code = _instagram_kind_code(url)
    canonical = canonical_instagram_url(*kind_code) if kind_code else url.split("?")[0]
    return Article(
        url=canonical,
        title=title,
        body=caption,
        image=image,
        published=published,
        host="www.instagram.com",
        instagram_links=[],
        via="instagram",
        account=account,
    )


def load_article(fetcher: Fetcher, url: str, now: dt.datetime,
                 force_refresh: bool = False) -> Article | None:
    host = urllib.parse.urlparse(url).netloc.lower()

    kind_code = _instagram_kind_code(url)
    if kind_code:
        canonical = canonical_instagram_url(*kind_code)
        html = fetcher.get(canonical, force_refresh=force_refresh)
        if not html:
            return None
        return parse_instagram_post(html, canonical, now)

    naver = NAVER_POST_URL.match(url)
    target = url
    if naver:
        target = f"https://blog.naver.com/PostView.naver?blogId={naver.group(1)}&logNo={naver.group(2)}"
    html = fetcher.get(target, force_refresh=force_refresh)
    if not html:
        return None
    if naver:
        title, body, image = parse_naver_post(html)
    else:
        title, body, image = parse_generic_page(html)
    title = re.sub(r"\s*:\s*네이버\s*블로그\s*$", "", title).strip()
    published = parse_published(html, now)
    links = extract_instagram_links(html)
    if not body or len(body) < 120:
        # 본문이 짧아 공고로는 못 쓰지만, 본문 안에 걸린 인스타그램 게시물 링크는 건집니다.
        return Article(url=url, title=title, body="", image="", published=published,
                       host=host, instagram_links=links) if links else None
    return Article(url=url, title=title, body=body, image=image, published=published,
                   host=host, instagram_links=links)


# --------------------------------------------------------------------------
# 4. 본문 정리 · 마감일 · 브랜드 · 유형 · 월령
# --------------------------------------------------------------------------

def clean_line(line: str) -> str:
    line = re.sub(r"https?://\S+", "", line)
    line = re.sub(r"<[^<>]{0,300}>?", " ", line)
    line = BULLET.sub("", line.strip())
    line = EMOJI.sub(" ", line)
    line = re.sub(r"\s+", " ", line)
    line = re.sub(r"^[\s:：\-–—,，·•]+", "", line)
    return line.strip(" -–—·•,")


def _is_step_header(line: str) -> bool:
    return bool(STEP_HEADER_TEXT.search(line)) and len(line) <= 30


EXPLICIT_DATE = re.compile(r"(\d{4})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})")
SHORT_YEAR_DATE = re.compile(r"(?<!\d)(\d{2})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일?")
MD_DATE = re.compile(r"(?<![\d.])(\d{1,2})\s*(?:월\s*(\d{1,2})\s*일|[./]\s*(\d{1,2})(?![\d.]))")
BARE_RANGE_DAY = re.compile(r"[~\-–]\s*(\d{1,2})\s*(?:\([월화수목금토일]\))?\s*일?")
TIME_TOKEN = re.compile(r"(\d{1,2})\s*:\s*(\d{2})")


def _safe_date(year: int, month: int, day: int) -> dt.date | None:
    try:
        return dt.date(year, month, day)
    except ValueError:
        return None


def dates_in_line(line: str, base: dt.date) -> list[tuple[dt.date, int]]:
    """한 줄에서 (날짜, 위치) 목록을 뽑습니다. 연도가 없으면 글이 올라온 해를 기준으로 보정합니다."""
    marks: list[tuple[dt.date, int]] = []
    masked = line

    for match in EXPLICIT_DATE.finditer(line):
        d = _safe_date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        if d:
            marks.append((d, match.start()))
            masked = masked[: match.start()] + " " * (match.end() - match.start()) + masked[match.end():]

    for match in SHORT_YEAR_DATE.finditer(masked):
        d = _safe_date(2000 + int(match.group(1)), int(match.group(2)), int(match.group(3)))
        if d:
            marks.append((d, match.start()))
            masked = masked[: match.start()] + " " * (match.end() - match.start()) + masked[match.end():]

    for match in MD_DATE.finditer(masked):
        month = int(match.group(1))
        day = int(match.group(2) or match.group(3) or 0)
        if not (1 <= month <= 12 and 1 <= day <= 31):
            continue
        year = base.year
        d = _safe_date(year, month, day)
        if d is None:
            continue
        # 글이 올라온 날보다 두 달 넘게 이전이면 다음 해로 봅니다. (12월 글 → 1월 마감)
        if (base - d).days > 60:
            d = _safe_date(year + 1, month, day) or d
        marks.append((d, match.start()))

    # "26. 12. 14 ~ 20(일)" 처럼 뒤쪽이 '일'만 있는 경우
    if marks and re.search(r"[~\-–]", line):
        tail_start = max(pos for _d, pos in marks)
        tail = BARE_RANGE_DAY.search(line, tail_start)
        if tail:
            day = int(tail.group(1))
            last_date = max(d for d, pos in marks if pos == tail_start) if marks else None
            if last_date and 1 <= day <= 31:
                d = _safe_date(last_date.year, last_date.month, day)
                if d and d < last_date:
                    d = _safe_date(last_date.year, last_date.month + 1 if last_date.month < 12 else 1, day) or d
                if d:
                    marks.append((d, tail.start()))

    marks.sort(key=lambda item: item[1])
    return marks


def extract_deadline(body: str, base: dt.date) -> tuple[dt.datetime | None, str | None]:
    """모집 마감일과 그 근거 줄을 찾습니다. (발표일·활동기간은 제외)"""
    best: tuple[int, dt.date, str, str] | None = None
    lines = body.split("\n")
    for raw in lines:
        line = clean_line(raw)
        if not line or len(line) > 120:
            continue
        if not DEADLINE_KEY.search(line) or DEADLINE_EXCLUDE.search(line):
            continue
        marks = dates_in_line(line, base)
        if not marks:
            continue
        deadline_date = max(d for d, _pos in marks)
        priority = 0
        if re.search(r"(모집\s*기간|접수\s*기간|신청\s*기간|응모\s*기간|모집\s*마감|신청\s*마감)", line):
            priority = 2
        elif re.search(r"(마감|까지)", line):
            priority = 2
        elif re.search(r"(모집|접수|신청|응모)", line):
            priority = 1
        time_match = TIME_TOKEN.search(line)
        clock = ""
        if time_match:
            hour, minute = int(time_match.group(1)), int(time_match.group(2))
            if hour <= 23 and minute <= 59:
                clock = f"{hour:02d}:{minute:02d}"
        if best is None or (priority, deadline_date) > (best[0], best[1]):
            best = (priority, deadline_date, clock, line)

    if not best:
        # 제목 바로 아래에 "26. 12. 14(월) ~ 20(일)" 처럼 날짜만 적힌 줄이 있는 경우
        for raw in lines[:40]:
            line = clean_line(raw)
            if not line or len(line) > 60 or DEADLINE_EXCLUDE.search(line):
                continue
            if not re.search(r"[~〜\-–]|까지", line):
                continue
            residue = re.sub(r"[\d\s./()월화수목금토일:,\-–〜~]", "", line)
            if len(residue) > 12:
                continue
            marks = dates_in_line(line, base)
            if not marks:
                continue
            best = (1, max(d for d, _pos in marks), "", line)
            break

    if not best:
        return None, None
    _priority, day, clock, line = best
    hour, minute = (23, 59)
    if clock:
        hour, minute = int(clock[:2]), int(clock[3:])
    return dt.datetime(day.year, day.month, day.day, hour, minute, tzinfo=KST), line


BRAND_STOPWORDS = GENERIC_BRAND_TOKENS | {
    "오늘", "이번", "지금", "정말", "우리", "아이", "첫", "공구", "할인", "마감", "신청", "응모",
    "선착순", "단독", "최대", "전원", "추가", "기간", "대상", "인원", "방법", "혜택", "구성",
    "광고", "협찬", "배송비", "무료배송", "후기", "추천", "이벤트", "육아", "아기", "유아", "아이",
    "키즈", "초등", "신생아", "임산부", "엄마", "아빠", "맘", "베이비", "돌잡이", "패션", "사진",
    "오디션", "카메라테스트", "유치원생", "베이비모델", "아역배우", "패션모델", "스튜디오", "매거진",
    "화보", "보정", "자격", "혜택", "조회", "방법", "안내", "공지", "소식", "정보", "비법", "적성",
    "선물", "상품", "상품을", "출연", "캐스팅", "공개", "임신", "육아템", "참가", "접수", "데뷔",
    "상반기", "하반기", "모집공고", "진행", "예정", "신청서", "게시물", "댓글", "해시태그", "경험",
    "촬영", "촬영기회", "아동복", "쇼핑몰", "매거진", "영상", "기회", "노출", "화면", "사진",
}
BRAND_BAD_ENDING = re.compile(
    r"(하는|되는|있는|없는|같은|위한|많은|주는|오는|가는|좋아|하|되|있|없|같|될|수|등|것|때|분|중|후|전|"
    r"테스트|모집|신청|정리|이벤트|찍기|쓰기|보기|하기|먹기|입기|타기|받기|사기|쉬기)$"
)
BRAND_BATCH = re.compile(r"^\d+\s*(?:기|차|회|명|개|종|호|주년|년|월|원|개월)$")
PRODUCT_WORDS = (
    "밥솥", "내솥", "소음기", "베개", "하이체어", "트라이크", "카시트", "유모차", "기저귀", "물티슈",
    "분유", "젖병", "수유용품", "손수건", "세트", "패드", "매트", "침대", "의자", "식기", "이유식", "옷",
    "로션", "크림", "세제", "가습기", "체온계", "전집", "장난감", "블록", "스와들", "블랭킷", "바디수트",
)


def _brand_token(raw: str) -> str:
    token = raw.strip("'\"“”‘’[](){}·,.-:!?")
    for _ in range(3):
        stripped = re.sub(r"(?:에서|에게|부터|까지|으로|로|과|와|은|는|이|가|의|도|만|에)$", "", token)
        stripped = re.sub(r"(년도|년|기수|개월|명)$", "", stripped).strip()
        if stripped == token:
            break
        token = stripped
    return token


def extract_brand(title: str, body: str) -> str:
    """제목 위치·해시태그·본문 언급 횟수를 점수로 매겨 브랜드명을 고릅니다."""
    scores: dict[str, int] = {}

    def add(token: str, points: int) -> None:
        token = _brand_token(token)
        if not token or len(token) < 2 or len(token) > 20:
            return
        if re.fullmatch(r"[\d\W]+", token) or token in BRAND_STOPWORDS:
            return
        if BRAND_BATCH.match(token) or BRAND_BAD_ENDING.search(token):
            return
        if token.endswith(("용품", "브랜드", "체험단", "서포터즈", "모집", "입니다", "합니다")):
            return
        scores[token] = scores.get(token, 0) + points

    # (1) 제목에서 모집 키워드 앞쪽 낱말. 브랜드는 보통 제품 설명보다 앞에 옵니다.
    title_clean = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", title)
    for match in CAMPAIGN_ANY.finditer(title_clean):
        head = title_clean[: match.start()]
        tokens = [t for t in re.split(r"[\s,·/|+&~]+", head) if t]
        window = tokens[-4:]
        for pos, token in enumerate(window):
            points = 6 - pos          # 앞쪽 낱말이 브랜드일 확률이 높습니다
            if pos == len(window) - 1:
                points += 1           # 키워드에 바로 붙은 낱말 보정
            add(token, points)
        tail = title_clean[match.end():]
        tail_tokens = [t for t in re.split(r"[\s,·/|+&~]+", tail) if t]
        for token in tail_tokens[:1]:
            add(token, 2)

    # (1-b) 제목 앞머리 대괄호는 브랜드인 경우가 많습니다: [멜로우앤] · 【베베숲】
    for token in re.findall(r"^\s*[\[【(]([^\]】)]{2,25})[\]】)]", title):
        add(token.split()[0] if token.split() else token, 6)

    # (2) 해시태그: #모윰체험단 / #베베숲서포터즈
    for token in re.findall(r"#([가-힣A-Za-z][가-힣A-Za-z0-9]{1,15})(?:체험단|서포터즈|서포터|키즈모델|앰버서더)", body):
        add(token, 6)

    # (3) 본문의 브랜드 소개 표현
    for match in re.finditer(r"브랜드\s*[「『\[]?([가-힣A-Za-z0-9]{2,15})", body[:1500]):
        add(match.group(1), 4)
    for match in re.finditer(r"([가-힣A-Za-z0-9]{2,15})\s*에서\s*(?:체험단|서포터즈|신제품|모집)", body[:1200]):
        add(match.group(1), 4)

    if not scores:
        return ""

    for token in list(scores):
        scores[token] += min(2, len(re.findall(re.escape(token), body)))
        if token in title:
            scores[token] += 2

    def order_key(item):
        token, score = item
        pos = title.find(token)
        return (-score, pos if pos >= 0 else 999, len(token))

    best_token = sorted(scores.items(), key=order_key)[0][0]
    best_token = EMOJI.sub("", best_token).strip()
    if not best_token or any(best_token.endswith(word) for word in PRODUCT_WORDS):
        return ""
    # 본문에서 두 번 이상 나오지 않는 낱말은 브랜드로 보지 않습니다.
    if len(re.findall(re.escape(best_token), body)) < 2:
        return ""
    return best_token[:24]


def detect_type(title: str, body: str, via: str = "") -> str:
    head = title + "\n" + body[:600]
    if re.search(r"(키즈모델|아기모델|베이비모델|키즈\s*모델)", title):
        return TYPE_LABELS["kids_model"]
    if re.search(r"(서포터즈|서포터|기자단|앰버서더)", title):
        return TYPE_LABELS["supporters"]
    if re.search(r"(키즈모델|아기모델|베이비모델|모델\s*모집)", head):
        return TYPE_LABELS["kids_model"]
    if re.search(r"(서포터즈|서포터|기자단|앰버서더)", head):
        return TYPE_LABELS["supporters"]
    if re.search(r"(증정|선물\s*이벤트|럭키드로우| giveaway)", head) and not re.search(r"체험단", head):
        return TYPE_LABELS["giveaway"]
    if via == "instagram" and re.search(r"(증정|선물|경품|럭키드로우|giveaway)", head, re.I) \
            and not re.search(r"체험단", head):
        return TYPE_LABELS["giveaway"]
    return TYPE_LABELS["experience"]


def detect_ages(title: str, body: str) -> list[str]:
    """'참여 대상' 줄이 있으면 그 줄을, 없으면 제목과 본문 앞부분에서 두 번 이상 나온 월령만 봐니다."""
    lines = body.split("\n")
    focus: list[str] = []
    for idx, line in enumerate(lines):
        if re.search(r"(참여|응모|모집|지원|신청)\s*대상|대상\s*[:：]", line):
            focus = lines[idx: idx + 3]
            break
    focus_text = "\n".join(focus)
    body_head = body[:800]
    rules = (
        ("pregnancy", r"(임신|임산부|예비맘|예비\s*맘|예비\s*엄마|출산\s*준비|만삭)"),
        ("newborn", r"(신생아|0\s*개월|1\s*개월|2\s*개월|3\s*개월|배냇)"),
        ("infant", r"(영아|돌\s*전|6\s*개월|9\s*개월|12\s*개월|이유식|젖병|쪽쪽이)"),
        ("toddler", r"(유아|아기|키즈|어린이집|18\s*개월|24\s*개월|36\s*개월)"),
        ("elementary", r"(초등|초등학생|7\s*세\s*이상|8\s*세|9\s*세|학령기)"),
    )
    keys: list[str] = []
    for key, pattern in rules:
        regex = re.compile(pattern)
        if regex.search(title) or regex.search(focus_text) or len(regex.findall(body_head)) >= 2:
            keys.append(key)
    if not keys:
        keys.append("all_ages")
    return [AGE_LABELS[k] for k in keys]


def detect_methods(body: str) -> list[str]:
    methods: list[str] = []
    if re.search(r"(신청서|신청\s*폼|구글\s*폼|네이버\s*폼|폼\s*작성|링크\s*신청|지원서)", body):
        methods.append(METHOD_LABELS["form"])
    if re.search(r"(인스타|릴스|리그램|팔로우|댓글|스토리|해시태그)", body):
        methods.append(METHOD_LABELS["sns"])
    return methods


def detect_items(title: str, rewards: list[str]) -> list[str]:
    text = title + " " + " ".join(rewards)
    items: list[str] = []
    for word, label in ITEM_WORDS:
        if word in text and label not in items:
            items.append(label)
        if len(items) >= 4:
            break
    return items


def _chunks(body: str, max_lines: int = 60) -> list[str]:
    """블로그 특유의 짧은 줄바꿈을 문장 덩어리로 묶습니다."""
    out: list[str] = []
    buf: list[str] = []
    for raw in body.split("\n")[:max_lines]:
        line = clean_line(raw)
        if not line or SEPARATOR.match(raw) or line.startswith("#"):
            if buf:
                out.append(" ".join(buf))
                buf = []
            continue
        if len(line) < 22:
            buf.append(line)
            if len(buf) >= 3:
                out.append(" ".join(buf))
                buf = []
            continue
        if buf:
            buf.append(line)
            out.append(" ".join(buf))
            buf = []
        else:
            out.append(line)
    if buf:
        out.append(" ".join(buf))
    return out


def make_summary(body: str, limit: int = 118, title: str = "") -> str:
    """카드에 쓸 핵심 한두 문장. 인사말·서론보다 모집/제공 정보를 먼저 고릅니다."""
    title_key = re.sub(r"[\s\W]+", "", title)
    scored: list[tuple[int, int, str]] = []
    for idx, chunk in enumerate(_chunks(body)):
        if not (20 <= len(chunk) <= 160):
            continue
        compact = re.sub(r"[\s\W]+", "", chunk)
        if title_key and title_key[:14] and title_key[:14] in compact:
            continue
        if chunk.count(",") >= 3 and not re.search(r"(제공|증정|모집\s*합니다|신청)", chunk):
            continue
        score = 0
        if re.search(r"(모집|대상|인원|제공|증정|상당|혜택|리워드|선발)", chunk):
            score += 3
        if re.search(r"\d+\s*(명|만원|개월|세|기|종)", chunk):
            score += 2
        if re.search(r"(안녕하세요|반갑습니다|입니다|블로그|지난번|이번에|소개해|포스팅)", chunk):
            score -= 2
        if STEP_VERB.search(chunk):
            score -= 2
        scored.append((-score, idx, chunk))
    scored.sort()

    picked: list[str] = []
    total = 0
    for _neg, _idx, chunk in scored[:4]:
        if chunk in picked:
            continue
        picked.append(chunk)
        total += len(chunk)
        if total >= limit * 0.8:
            break
    summary = " ".join(picked).strip()
    if not summary:
        summary = " ".join(_chunks(body)[:1])[:limit]
    if len(summary) > limit:
        cut = summary[:limit]
        if " " in cut[-16:]:
            cut = cut[: cut.rindex(" ")]
        summary = cut.rstrip(" ,、·-–—") + "…"
    return summary


def extract_steps(body: str, limit: int = 5) -> list[str]:
    lines = [ln.strip() for ln in body.split("\n")]
    steps: list[str] = []
    in_section = False

    for raw in lines:
        if not raw or SEPARATOR.match(raw):
            if in_section and steps:
                break
            continue
        if _is_step_header(raw):
            in_section = True
            steps = []
            continue
        if not in_section:
            continue
        is_stop = bool(SECTION_HEADER_TEXT.match(clean_line(raw))) and not BULLET.match(raw)
        if is_stop and not STEP_VERB.search(clean_line(raw)):
            if steps:
                break
            in_section = False
            continue
        item = clean_line(raw)
        if not (6 <= len(item) <= 90) or item in steps:
            continue
        if re.search(r"(불가|제외|어렵|주의|유의|제한|취소|말아|삼가)", item):
            continue
        if not STEP_VERB.search(item):
            continue
        steps.append(item)
        if len(steps) >= limit:
            break

    if not steps:
        for raw in lines:
            item = clean_line(raw)
            if not (8 <= len(item) <= 90) or item in steps:
                continue
            if re.search(r"(불가|제외|어렵|주의|유의|제한|취소|삼가)", item):
                continue
            if STEP_VERB.search(item) and (BULLET.match(raw) or re.match(r"^\d", item)):
                steps.append(item)
            if len(steps) >= limit:
                break
    return steps


def extract_schedule(body: str, limit: int = 3) -> list[str]:
    out: list[str] = []
    for raw in body.split("\n"):
        item = clean_line(raw)
        if not item or len(item) > 70 or item in out:
            continue
        if not DATE_TOKEN.search(item) or not SCHEDULE_KEY.search(item):
            continue
        out.append(item)
        if len(out) >= limit:
            break
    return out


def extract_rewards(body: str, limit: int = 3) -> list[str]:
    out: list[str] = []
    for raw in body.split("\n"):
        item = clean_line(raw)
        if not (4 <= len(item) <= 90) or item in out:
            continue
        if item.startswith("#") or item.count("#") >= 2:
            continue
        if not re.search(r"(제공|증정|혜택|리워드|선물|지급|상당)", item):
            continue
        if re.search(r"(불가|제외|어렵|주의|유의|취소)", item):
            continue
        item = re.sub(r"^[✔✅☑📍🔹]*\s*", "", item)
        out.append(item)
        if len(out) >= limit:
            break
    return out


def extract_keywords(body: str, limit: int = 5) -> list[str]:
    out: list[str] = []
    stop = {"체험단", "체험단모집", "모집", "이벤트", "육아", "육아맘", "육아소통", "육아공감",
            "육아일상", "맘스타그램", "인스타", "블로그", "공구", "협찬", "서포터즈"}
    for tag in re.findall(r"#([가-힣A-Za-z][가-힣A-Za-z0-9]{1,14})", body):
        if tag in stop or tag in out:
            continue
        out.append(tag)
        if len(out) >= limit:
            break
    return out


def dday_label(dday: int) -> str:
    if dday < 0:
        return "마감"
    if dday == 0:
        return "오늘마감"
    return f"D-{dday}"


# --------------------------------------------------------------------------
# 5. 검증 → 공고 데이터
# --------------------------------------------------------------------------

@dataclasses.dataclass
class Verdict:
    campaign: dict | None
    reason: str = ""


def build_campaign(article: Article, now: dt.datetime, age_hint: int | None = None,
                   brand_hint: str = "") -> Verdict:
    title = article.title.strip()
    body = article.body
    if not title:
        return Verdict(None, "제목 없음")

    published = article.published
    age_days = (now - published).days if published else age_hint
    base_date = published.date() if published else (now - dt.timedelta(days=age_hint or 0)).date()

    if age_days is not None and age_days > MAX_POST_AGE_DAYS:
        return Verdict(None, f"오래된 글({age_days}일)")

    # 여러 공고를 묶어 소개하는 글(위클리·모음·할인 정리)은 단일 공고가 아니므로 제뀙니다.
    if re.match(r"^\s*[\[【(]?\s*마감", title):
        return Verdict(None, "마감 공지 글")
    if (MULTI_TITLE_STRICT if article.via == "instagram" else MULTI_TITLE).search(title):
        return Verdict(None, "여러 공고 묶음")
    if len(re.findall(r"[·|ㆍ]", title)) >= 2 and CAMPAIGN_ANY.search(title):
        return Verdict(None, "여러 공고 묶음")
    if len(MULTI_BODY.findall(body)) >= 3:
        return Verdict(None, "여러 공고 묶음")
    if article.via != "instagram" and len(re.findall(r"\(\s*\d+\s*명\s*\)", body)) >= 3:
        return Verdict(None, "여러 공고 묶음")
    # 인스타그램 캡션은 [브랜드] 표기가 흔해, 이 규칙은 블로그 글에만 적용합니다.
    if article.via != "instagram" and len(re.findall(r"\[[가-힣A-Za-z]{2,10}\]", body)) >= 4:
        return Verdict(None, "여러 공고 묶음")
    if len(re.findall(r"(?:오늘|내일|이번\s*주)?\s*\(?\d{1,2}/\d{1,2}\)?\s*마감", body)) >= 3:
        return Verdict(None, "여러 공고 묶음")

    # 모집 신호: 제목에 체험단/서포터즈 등이 있고, '모집/신청'이 제목이나 본문 앞부분에 있어야 합니다.
    head = title + "\n" + "\n".join(body.split("\n")[:25])
    strong = bool(CAMPAIGN_STRONG.search(title + body[:900]))
    if not strong and article.via == "instagram":
        # 인스타그램의 육아용품 증정(선물)·무료 체험 이벤트도 공고로 받습니다.
        if re.search(r"(증정|선물|경품|럭키드로우|giveaway|무료|제공|박스|기프트)", title + body[:600], re.I) \
                and re.search(r"(모집|응모|신청|참여|이벤트|댓글|당첨)", title + body[:600]):
            strong = True
    if not strong:
        return Verdict(None, "체험단/서포터즈 신호 없음")
    if not OPEN_SIGNAL.search(head):
        return Verdict(None, "모집/신청 신호 없음")

    if REVIEW_WORDS.search(title) and not OPEN_SIGNAL.search(title):
        return Verdict(None, "후기/리뷰 글")
    if re.search(r"(다녀왔|다녀온|받아\s*봤|써\s*봤|사용해\s*봤|체험해\s*봤|먹어\s*봤|입어\s*봤|개봉기|마무리|돌아보기)", title):
        return Verdict(None, "후기/리뷰 글")
    if DOMAIN_BLOCK.search(title):
        return Verdict(None, "육아 카테고리 아님")
    if re.search(r"(마케팅|상위노출|광고\s*대행|원고료|체험단\s*대행|바이럴)", title + body[:300]):
        return Verdict(None, "광고·마케팅 글")
    if re.search(r"(모집\s*종료|마감\s*되었|종료\s*되었|선정\s*결과|당첨자\s*발표\s*완료)", head):
        return Verdict(None, "모집 종료 글")

    # 육아/출산 카테고리 확인 (인스타그램 캡션은 짧아 기준을 한 단계 낮춥니다)
    title_baby = len(PARENTING_WORDS.findall(title))
    body_baby = len(PARENTING_WORDS.findall(body[:1500]))
    min_body_baby = 2 if article.via == "instagram" else 3
    if title_baby == 0 and body_baby < min_body_baby:
        return Verdict(None, "육아 카테고리 아님")
    pet_hits = len(PET_WORDS.findall(title + body[:1200]))
    if PET_WORDS.search(title):
        return Verdict(None, "반려동물 공고")
    if pet_hits >= 2 and title_baby == 0:
        return Verdict(None, "반려동물 공고")
    if re.search(r"(본\s*포스팅은\s*업체로부터|제공받아\s*작성|협찬받아\s*작성|체험단을\s*통해\s*사용)", head) \
            and not re.search(r"(모집|신청)", title):
        return Verdict(None, "후기/리뷰 글")

    deadline, deadline_line = extract_deadline(body, base_date)
    if deadline and deadline.date() < now.date():
        return Verdict(None, f"마감 지남({deadline:%m/%d})")

    if not deadline:
        ongoing = bool(ONGOING_WORDS.search(body))
        recent = age_days is not None and age_days <= MAX_POST_AGE_WITHOUT_DEADLINE
        if LISTICLE_WORDS.search(title):
            return Verdict(None, "목록형 글(마감일 없음)")
        if not (ongoing or recent):
            return Verdict(None, "마감일·진행중 신호 없음")
        if not recent:
            return Verdict(None, "마감일 없고 오래된 글")

    brand = extract_brand(title, body)
    hint = _brand_token(brand_hint_from_account(brand_hint, body))
    if hint and (len(hint) < 2 or len(hint) > 20 or hint in BRAND_STOPWORDS
                 or BRAND_BATCH.match(hint) or BRAND_BAD_ENDING.search(hint)
                 or hint.endswith(("용품", "브랜드", "체험단", "서포터즈", "모집", "입니다", "합니다"))):
        hint = ""
    # 인스타그램 게시물은 계정 표시 이름(브랜드 공식 계정)이 브랜드명에 가깝습니다.
    if hint and (not brand or (article.via == "instagram" and body.count(hint) >= 2)):
        brand = hint
    if not brand:
        return Verdict(None, "브랜드 확인 불가")

    rewards = extract_rewards(body)
    image = article.image if article.image.startswith("http") else ""
    if re.search(r"(ssl\.pstatic\.net/static/blog/icon|blog\.naver\.com/img/og|static\.blog\.naver)", image):
        image = ""

    dday = (deadline.date() - now.date()).days if deadline else None
    if dday is not None and dday > 120:
        return Verdict(None, f"마감이 너무 멀음({dday}일)")
    if deadline:
        weekday = "월화수목금토일"[deadline.weekday()]
        deadline_label = f"{deadline.month}/{deadline.day}({weekday}) {deadline:%H:%M}"
    else:
        deadline_label = None

    is_new = bool(published and (now - published).total_seconds() <= NEW_WINDOW_HOURS * 3600)

    campaign = {
        "id": hashlib.sha1(article.url.encode("utf-8")).hexdigest()[:16],
        "brand": brand,
        "title": title,
        "type": detect_type(title, body, article.via),
        "types": [detect_type(title, body, article.via)],
        "methods": detect_methods(body),
        "ages": detect_ages(title, body),
        "age_keys": [],
        "deadline_iso": deadline.isoformat() if deadline else None,
        "deadline_label": deadline_label,
        "deadline_text": deadline_line,
        "dday": dday,
        "dday_label": dday_label(dday) if dday is not None else "기간미정",
        "is_new": is_new,
        "image": image,
        "url": article.url,
        "source_url": article.url,
        "summary": make_summary(body, title=title),
        "description": make_summary(body, 300, title=title),
        "steps": extract_steps(body),
        "schedule": extract_schedule(body),
        "rewards": rewards,
        "keywords": extract_keywords(body),
        "items": detect_items(title, rewards),
        "posted_kst": published.strftime("%Y-%m-%d %H:%M") if published else None,
        "source_host": article.host,
        "via": article.via or "blog",
        "verified": bool(deadline),
    }
    campaign["age_keys"] = [AGE_BY_LABEL[a] for a in campaign["ages"] if a in AGE_BY_LABEL]
    return Verdict(campaign)


def sort_key(campaign: dict):
    dday = campaign.get("dday")
    return (dday if dday is not None else 999, campaign.get("deadline_iso") or "")


def _title_tokens(title: str) -> set[str]:
    stop = {
        "체험단", "서포터즈", "서포터", "모집", "신청", "방법", "정리", "안내", "공고", "공유", "이벤트",
        "키즈모델", "오디션", "출시", "기념", "단독", "최저가", "특가", "사은품", "증정", "무료",
        "아기", "유아", "육아", "육아용품", "아기용품", "브랜드", "공식", "신제품", "후기", "리뷰",
    }
    tokens = re.findall(r"[가-힣A-Za-z]{2,}", re.sub(r"\d", "", title))
    return {t for t in tokens if t not in stop}


def dedupe(campaigns: list[dict]) -> list[dict]:
    """같은 브랜드 + 같은 마감일 공고는 한 건만, 브랜드당 최대 MAX_PER_BRAND 건."""
    campaigns = sorted(campaigns, key=sort_key)
    kept: list[dict] = []
    seen_keys: set[tuple[str, str]] = set()
    kept_brands: list[str] = []
    dated_brands: set[str] = set()
    kept_tokens: list[set[str]] = []
    per_brand: dict[str, int] = {}

    def brand_key(name: str) -> str:
        token = re.sub(r"[\s_]+", "", name).lower()
        for existing in kept_brands:
            if token and (token in existing or existing in token) and min(len(token), len(existing)) >= 3:
                return existing
        kept_brands.append(token)
        return token

    for campaign in campaigns:
        key_brand = brand_key(campaign["brand"])
        for existing in kept_brands:
            if key_brand != existing and (key_brand in existing or existing in key_brand) and min(len(key_brand), len(existing)) >= 3:
                key_brand = existing
                break
        deadline_key = (campaign.get("deadline_iso") or "")[:10]
        tokens = _title_tokens(campaign["title"])
        # 인스타그램 제목은 캡션 앞줄이라 흔한 낱말이 겹치기 쉬워, 세 낱말 이상 겹칠 때만 묶음으로 봅니다.
        overlap_limit = 3 if campaign.get("via") == "instagram" else 2
        if any(len(tokens & other) >= overlap_limit for other in kept_tokens):
            continue
        key = (key_brand, deadline_key or campaign["title"][:24])
        if not deadline_key:
            key = (key_brand, "undated")
            if key_brand in dated_brands:
                continue
        if key in seen_keys:
            continue
        if per_brand.get(key_brand, 0) >= MAX_PER_BRAND:
            continue
        seen_keys.add(key)
        kept_tokens.append(tokens)
        if deadline_key:
            dated_brands.add(key_brand)
        per_brand[key_brand] = per_brand.get(key_brand, 0) + 1
        kept.append(campaign)
    return kept


# --------------------------------------------------------------------------
# 6. 저장
# --------------------------------------------------------------------------

def write_outputs(payload: dict, out_dir: str) -> tuple[str, str]:
    os.makedirs(out_dir, exist_ok=True)
    json_path = os.path.join(out_dir, "campaigns.json")
    js_path = os.path.join(out_dir, "campaigns.js")

    body = json.dumps(payload, ensure_ascii=False, indent=2)
    if "umbba-radar" in body:
        raise SystemExit("결과에 umbba-radar 주소가 남아 있습니다. 저장을 중단합니다.")

    tmp = json_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fp:
        fp.write(body + "\n")
    os.replace(tmp, json_path)

    banner = (
        "/* 베베픽 · 자동 수집 데이터 (직접 수집)\n"
        f"   생성 시각: {payload['meta']['generated_at']}  |  공고 {payload['meta']['total']}건\n"
        f"   수집 경로: {payload['meta']['source']}\n"
        "   이 파일은 scripts/collect_campaigns.py가 다시 만듭니다. 직접 고치지 마세요. */\n"
    )
    with open(js_path, "w", encoding="utf-8") as fp:
        fp.write(banner)
        fp.write("window.CAMPAIGNS_DATA = ")
        fp.write(body)
        fp.write(";\n")
    return json_path, js_path


# --------------------------------------------------------------------------
# 7. 실행
# --------------------------------------------------------------------------

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="베베픽 육아 체험단 직접 수집기")
    parser.add_argument("--out", default=None, help="저장 폴더 (기본: 프로젝트의 data/)")
    parser.add_argument("--max", type=int, default=200, help="저장할 최대 공고 수")
    parser.add_argument("--max-fetch", type=int, default=140, help="확인할 원문 페이지 수 상한")
    parser.add_argument("--queries", default=None, help="쉼표로 구분한 검색어 (기본 목록 대체)")
    parser.add_argument("--engine", choices=("auto", "naver-api", "html"), default="auto",
                        help="auto: 키가 있으면 오픈 API, 없으면 검색 페이지")
    parser.add_argument("--no-daum", action="store_true", help="다음 검색 생략")
    parser.add_argument("--refresh", action="store_true", help="캐시 무시하고 새로 요청")
    parser.add_argument("--delay", type=float, default=REQUEST_DELAY, help="요청 간 최소 간격(초)")
    parser.add_argument("--cache-dir", default=None, help="캐시 폴더 (기본: .cache/collector)")
    parser.add_argument("--verbose", action="store_true", help="공고별 상세 출력")
    parser.add_argument("--force", action="store_true", help="결과가 줄어도 기존 데이터를 교체")
    parser.add_argument("--no-instagram", action="store_true", help="인스타그램 공개 게시물 수집 생략")
    parser.add_argument("--max-instagram", type=int, default=MAX_INSTAGRAM_DEFAULT,
                        help=f"확인할 인스타그램 게시물 수 상한 (기본 {MAX_INSTAGRAM_DEFAULT}, 0이면 생략)")
    parser.add_argument("--refresh-instagram", action="store_true",
                        help="인스타그램 검색·게시물만 캐시 무시하고 새로 요청")
    args = parser.parse_args(argv)

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = args.out or os.path.join(root, "data")
    cache_dir = args.cache_dir or os.path.join(root, ".cache", "collector")
    now = dt.datetime.now(KST)

    queries = [q.strip() for q in (args.queries.split(",") if args.queries else QUERIES) if q.strip()]
    fetcher = Fetcher(cache_dir, refresh=args.refresh, delay=args.delay)

    has_api_key = bool(os.environ.get("NAVER_CLIENT_ID") and os.environ.get("NAVER_CLIENT_SECRET"))
    use_api = args.engine == "naver-api" or (args.engine == "auto" and has_api_key)
    if args.engine == "naver-api" and not has_api_key:
        print("· NAVER_CLIENT_ID / NAVER_CLIENT_SECRET 이 없어 검색 페이지 방식으로 진행합니다.")
        use_api = False

    print(f"· 수집 시작 {now:%Y-%m-%d %H:%M} KST")
    print(f"  검색어 {len(queries)}개 · 검색 방식 {'네이버 오픈 API' if use_api else '검색 결과 페이지'}")

    # 1) 후보 모으기
    candidates: dict[str, Candidate] = {}
    engine_counts: dict[str, int] = {}
    for idx, query in enumerate(queries, 1):
        if use_api:
            groups = [
                ("naver-api", harvest_naver_api(fetcher, query, now), "오픈 API(블로그)"),
                ("naver-api-web", harvest_naver_api_web(fetcher, query, now), "오픈 API(웹문서)"),
            ]
        else:
            groups = [
                ("naver", harvest_naver_html(fetcher, query, now, variant), label)
                for variant, label in NAVER_VARIANTS
            ]
        for engine, found, label in groups:
            added = 0
            for cand in found:
                if cand.url not in candidates:
                    candidates[cand.url] = cand
                    added += 1
            engine_counts[engine] = engine_counts.get(engine, 0) + added
            print(f"  [{idx}/{len(queries)}] '{query}' [{label}] → {len(found)}건 (새 후보 {added})")
        if not args.no_daum and idx <= DAUM_QUERY_LIMIT:
            daum_found = harvest_daum(fetcher, query, now)
            added = 0
            for cand in daum_found:
                if cand.url not in candidates:
                    candidates[cand.url] = cand
                    added += 1
            engine_counts["daum"] = engine_counts.get("daum", 0) + added
            if daum_found:
                print(f"        · 다음 {len(daum_found)}건 (새 후보 {added})")

    # 1-b) 인스타그램 공개 게시물 후보 (직접 검색 + 공개 공지글에 걸린 링크)
    if not args.no_instagram:
        print(f"· 인스타그램 공개 웹 검색 {len(INSTAGRAM_WEB_QUERIES)}개 (site:instagram.com)")
        for idx, query in enumerate(INSTAGRAM_WEB_QUERIES, 1):
            found_web = harvest_instagram_web(fetcher, query, now, force_refresh=args.refresh_instagram)
            added = 0
            for cand in found_web:
                if cand.url not in candidates:
                    candidates[cand.url] = cand
                    added += 1
            engine_counts["instagram-web"] = engine_counts.get("instagram-web", 0) + added
            print(f"  [인스타 검색 {idx}/{len(INSTAGRAM_WEB_QUERIES)}] '{query}' → 게시물 {len(found_web)}건 (새 후보 {added})")
            if use_api:
                api_found = harvest_naver_api_web(fetcher, query, now)
                added_api = 0
                for cand in api_found:
                    if cand.url not in candidates:
                        candidates[cand.url] = cand
                        added_api += 1
                engine_counts["naver-api-web"] = engine_counts.get("naver-api-web", 0) + added_api

        print(f"· 인스타그램 공지글 검색 {len(INSTAGRAM_ANNOUNCE_QUERIES)}개 (게시물 링크가 걸린 공개 글)")
        for idx, query in enumerate(INSTAGRAM_ANNOUNCE_QUERIES, 1):
            if use_api:
                groups = [
                    ("naver-api", harvest_naver_api(fetcher, query, now), "오픈 API(블로그)"),
                    ("naver-api-web", harvest_naver_api_web(fetcher, query, now), "오픈 API(웹문서)"),
                ]
            else:
                groups = [
                    ("naver", harvest_naver_html(fetcher, query, now, variant, force_refresh=args.refresh_instagram), label)
                    for variant, label in INSTAGRAM_ANNOUNCE_VARIANTS
                ]
            for engine, found, label in groups:
                added = 0
                for cand in found:
                    if cand.url not in candidates:
                        candidates[cand.url] = cand
                        added += 1
                engine_counts[engine] = engine_counts.get(engine, 0) + added
                print(f"  [공지글 {idx}/{len(INSTAGRAM_ANNOUNCE_QUERIES)}] '{query}' [{label}] → {len(found)}건 (새 후보 {added})")

    print(f"· 후보 {len(candidates)}건 (중복 제거 후)")

    # 2) 최근 글 우선으로 정렬해 확인할 원문 수를 제한
    ordered = sorted(
        candidates.values(),
        key=lambda c: (c.age_days if c.age_days is not None else 30, 0 if c.title else 1),
    )
    to_fetch = ordered[: max(1, args.max_fetch)]
    print(f"· 원문 확인 {len(to_fetch)}건 (요청 간격 {args.delay}s)")

    campaigns: list[dict] = []
    dropped: dict[str, int] = {}
    instagram_candidates: dict[str, Candidate] = {}
    for idx, cand in enumerate(to_fetch, 1):
        article = load_article(fetcher, cand.url, now)
        if article and article.instagram_links and not args.no_instagram:
            for link in article.instagram_links:
                if link not in instagram_candidates:
                    instagram_candidates[link] = Candidate(
                        url=link, age_days=cand.age_days, query=cand.query, engine="instagram"
                    )
        if not article or not article.body:
            dropped["원문을 읽지 못함"] = dropped.get("원문을 읽지 못함", 0) + 1
            if args.verbose:
                print(f"  [{idx}/{len(to_fetch)}] ✗ 읽기 실패 {cand.url}")
            continue
        verdict = build_campaign(article, now, age_hint=cand.age_days, brand_hint=article.account)
        if verdict.campaign:
            extra = verdict.campaign["dday_label"]
            print(f"  [{idx}/{len(to_fetch)}] ✓ [{extra}] {verdict.campaign['brand']} | {verdict.campaign['title'][:52]}")
            campaigns.append(verdict.campaign)
        else:
            dropped[verdict.reason] = dropped.get(verdict.reason, 0) + 1
            if args.verbose:
                print(f"  [{idx}/{len(to_fetch)}] · {verdict.reason}: {article.title[:52]}")

    # 2-b) 인스타그램 공개 게시물 확인 (로그인 없이 공개된 og 메타만 읽는다)
    instagram_checked = 0
    if not args.no_instagram and args.max_instagram > 0 and instagram_candidates:
        ig_list = list(instagram_candidates.values())[: max(1, args.max_instagram)]
        print(f"· 인스타그램 게시물 확인 {len(ig_list)}건 (발견 {len(instagram_candidates)}건)")
        for idx, cand in enumerate(ig_list, 1):
            instagram_checked += 1
            article = load_article(fetcher, cand.url, now, force_refresh=args.refresh_instagram)
            if not article or not article.body:
                reason = "인스타그램 로그인 벽/공개 메타 없음"
                dropped[reason] = dropped.get(reason, 0) + 1
                if args.verbose:
                    print(f"  [인스타 {idx}/{len(ig_list)}] ✗ {reason}: {cand.url}")
                continue
            verdict = build_campaign(article, now, age_hint=cand.age_days, brand_hint=article.account)
            if verdict.campaign:
                extra = verdict.campaign["dday_label"]
                print(f"  [인스타 {idx}/{len(ig_list)}] ✓ [{extra}] {verdict.campaign['brand']} | {verdict.campaign['title'][:52]}")
                campaigns.append(verdict.campaign)
            else:
                dropped[verdict.reason] = dropped.get(verdict.reason, 0) + 1
                if args.verbose:
                    print(f"  [인스타 {idx}/{len(ig_list)}] · {verdict.reason}: {article.title[:52]}")
    if instagram_candidates:
        engine_counts["instagram-posts"] = len(instagram_candidates)

    campaigns = dedupe(campaigns)[: max(1, args.max)]
    campaigns.sort(key=sort_key)

    # 안전장치: 검색이 막혀 결과가 거의 비었을 때 기존 데이터를 지우지 않습니다.
    previous_total = 0
    previous_path = os.path.join(out_dir, "campaigns.json")
    if os.path.exists(previous_path):
        try:
            with open(previous_path, encoding="utf-8") as fp:
                previous_total = len(json.load(fp).get("campaigns") or [])
        except Exception:
            previous_total = 0
    if not args.force and previous_total >= 5 and len(campaigns) < previous_total * 0.3:
        print(
            f"· 저장 중단: 새 결과가 {len(campaigns)}건으로 기존 {previous_total}건에 비해 너무 적습니다.",
            file=sys.stderr,
        )
        print("  (검색이 막혔거나 네트워크 문제일 수 있습니다. 기존 데이터를 그대로 둡니다. "
              "정말 바꾸려면 --force)", file=sys.stderr)
        return 2

    payload = {
        "meta": {
            "site": "베베픽",
            "title": "베베픽 · 오늘의 육아 체험단 모음",
            "generated_at": now.strftime("%Y-%m-%d %H:%M KST"),
            "generated_date": now.strftime("%Y-%m-%d"),
            "source": "네이버 블로그 검색 + 다음 검색 + 인스타그램 공개 게시물(공개 웹 검색·공개 공지글 링크)에서 "
                      "원문 공고를 직접 확인 (외부 목록 사이트 미사용)",
            "source_engines": engine_counts,
            "source_note": "브랜드·블로거가 공개한 모집 글을 직접 확인해 제목·브랜드·마감일·요약만 정리했습니다. "
                           "인스타그램 게시물은 로그인 없이 공개된 메타만 읽었고, 마감일은 캡션에서 확인된 것만 표시합니다. "
                           "신청과 전문은 각 공고의 원문 링크에서 확인하세요.",
            "instagram": {
                "posts_found": len(instagram_candidates),
                "posts_checked": instagram_checked,
                "collected": sum(1 for c in campaigns if c.get("via") == "instagram"),
                "blog_collected": sum(1 for c in campaigns if c.get("via") != "instagram"),
            },
            "total": len(campaigns),
            "new_window_hours": NEW_WINDOW_HOURS,
            "today_count": sum(1 for c in campaigns if c["dday"] == 0),
            "soon_count": sum(1 for c in campaigns if c["dday"] is not None and c["dday"] <= 1),
            "new_count": sum(1 for c in campaigns if c["is_new"]),
            "undated_count": sum(1 for c in campaigns if c["dday"] is None),
            "verified_count": sum(1 for c in campaigns if c.get("verified")),
            "candidates_seen": len(candidates),
            "pages_checked": len(to_fetch),
            "dropped": dropped,
        },
        "campaigns": campaigns,
    }

    json_path, js_path = write_outputs(payload, out_dir)

    meta = payload["meta"]
    with_image = sum(1 for c in campaigns if c.get("image"))
    print(
        f"· 저장 완료: {len(campaigns)}건 "
        f"(오늘마감 {meta['today_count']}, D-1 이내 {meta['soon_count']}, NEW {meta['new_count']}, "
        f"기간미정 {meta['undated_count']}, 이미지 {with_image}, "
        f"인스타그램 {meta['instagram']['collected']})"
    )
    print(f"  네트워크 요청 {fetcher.network_calls}회 · 캐시 사용 {fetcher.cache_hits}회")
    if dropped:
        summary = ", ".join(f"{k} {v}" for k, v in sorted(dropped.items(), key=lambda kv: -kv[1])[:6])
        print(f"  제외 사유: {summary}")
    print(f"  {json_path}")
    print(f"  {js_path}")

    if not campaigns:
        print("· 저장된 공고가 없습니다. 검색어·엔진 상태를 확인하세요.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
