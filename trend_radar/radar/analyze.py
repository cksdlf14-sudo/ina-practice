"""수집 데이터 → 트렌드 지표.

- 시간당 조회수(velocity): 업로드 후 경과시간 대비 조회수. 오래 쌓인 영상보다 '지금 뜨는' 영상을 위로.
- 키워드 빈도: 제목·태그에서 2글자 이상 한글/영문 단어, 여러 채널에 동시에 나오는 것만 트렌드로 인정.
- 제목 훅(hook) 패턴: 지금 인기 영상들이 쓰는 제목 공식을 셈 → 내 영상 제목에 그대로 응용.
- 이전 스냅샷 대비 신규 진입/상승 키워드.
"""
from __future__ import annotations

import datetime as dt
import re
from collections import Counter, defaultdict

CATEGORY_KO = {"1": "영화/애니", "2": "자동차", "10": "음악", "15": "동물", "17": "스포츠", "19": "여행",
               "20": "게임", "22": "인물/블로그", "23": "코미디", "24": "엔터테인먼트", "25": "뉴스/정치",
               "26": "노하우/스타일", "27": "교육", "28": "과학기술"}

STOPWORDS = set("""
the and for with feat official video mv live lyrics topic ver version cover ep full eng sub
day you love can see night good under your this that from prod trailer special
영상 오늘 진짜 그냥 정말 이번 우리 모든 하는 하고 있는 없는 이런 저런 그리고 근데 ㅋㅋ ㅋㅋㅋ ㄷㄷ ㄷㄷㄷ
공식 하이라이트 리뷰 예고편 티저 라이브 다시보기 풀버전 shorts short 쇼츠
""".split())

# 제목 공식(훅) 라이브러리: 이름, 정규식, 응용 예시 틀
HOOKS = [
    ("숫자 구체화", r"\d+\s*(만|천|억|가지|개|살|시간|분|원|%|위|명|일|배|회|강|kg)", "{n}가지 / {n}만원 / {n}시간 — 숫자로 결과를 박는다"),
    ("인용구 따옴표", r"[\"“”'‘’].+?[\"“”'‘’]", "\"현장에서 들은 한마디\" 를 제목 맨 앞에"),
    ("~하면 벌어지는 일", r"(하면|되면|나오면).{0,6}(벌어지는|생기는) 일", "OO 하면 벌어지는 일"),
    ("감탄/반응 ㄷㄷ", r"ㄷㄷ|ㅋㅋ|미쳤|레전드|역대급", "결과 + 반응어(ㄷㄷ/역대급)로 마무리"),
    ("끝판/결말 선언", r"끝났다|결말|총정리|정리", "OO 총정리 / 진짜 끝났다"),
    ("첫 경험·도전기", r"처음|첫 |도전|시작", "나이 OO살 OO 첫 도전"),
    ("비교/대결", r"\bvs\b|VS|대결|비교", "A vs B 직접 비교"),
    ("방법 발견", r"방법|하는 법|되는 법|발견", "OO 되는 법 발견"),
    ("시즌/연말", r"크리스마스|연말|겨울|윈터|새해|설날", "연말·겨울 시즌 키워드 결합"),
]


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _parse_time(s: str | None) -> dt.datetime | None:
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def tokenize(text: str) -> list[str]:
    text = re.sub(r"https?://\S+", " ", text)
    toks = re.findall(r"[가-힣]{2,}|[A-Za-z][A-Za-z0-9]{2,}", text)
    out = []
    for t in toks:
        t = t.lower() if t.isascii() else t
        # 한국어 조사 간단 제거
        t = re.sub(r"(에서|으로|에게|까지|부터|이랑|은|는|을|를|의)$", "", t) if not t.isascii() else t
        if len(t) >= 2 and t not in STOPWORDS:
            out.append(t)
    return out


def enrich(videos: list[dict], now: dt.datetime | None = None) -> list[dict]:
    now = now or _now()
    for v in videos:
        pub = _parse_time(v.get("published_at"))
        hours = max((now - pub).total_seconds() / 3600, 1.0) if pub else None
        v["hours_since"] = round(hours, 1) if hours else None
        v["views_per_hour"] = int(v.get("views", 0) / hours) if hours else 0
        views = v.get("views", 0) or 0
        v["engagement"] = round((v.get("likes", 0) + 3 * v.get("comments", 0)) / views, 4) if views else 0
        v["is_short"] = 0 < v.get("duration_sec", 0) <= 60
        v["category"] = CATEGORY_KO.get(str(v.get("category_id")), str(v.get("category_id") or "-"))
    return videos


def keyword_trends(items: list[dict], min_channels: int = 2) -> list[dict]:
    score: Counter = Counter()
    channels: dict[str, set] = defaultdict(set)
    examples: dict[str, str] = {}
    for v in items:
        words = set(tokenize(v.get("title", "")) + [t for tag in v.get("tags", []) for t in tokenize(tag)])
        for w in words:
            score[w] += max(v.get("views_per_hour", 0), 1)
            channels[w].add(v.get("channel") or v.get("id"))
            examples.setdefault(w, v.get("title", ""))
    rows = [{"keyword": w, "score": s, "channels": len(channels[w]), "example": examples[w]}
            for w, s in score.items() if len(channels[w]) >= min_channels]
    return sorted(rows, key=lambda r: (r["channels"], r["score"]), reverse=True)


def hook_patterns(items: list[dict]) -> list[dict]:
    rows = []
    total = len(items) or 1
    for name, rx, template in HOOKS:
        hits = [v for v in items if re.search(rx, v.get("title", ""), re.I)]
        if hits:
            vals = sorted(v.get("views_per_hour", 0) for v in hits)
            med = vals[len(vals) // 2]  # 평균 대신 중앙값: 대형 라이브 1개가 결과를 왜곡하지 않게
            rows.append({"hook": name, "share": round(len(hits) / total, 2), "avg_views_per_hour": med, "n": len(hits),
                         "template": template, "example": max(hits, key=lambda v: v.get("views_per_hour", 0))["title"]})
    return sorted(rows, key=lambda r: r["avg_views_per_hour"], reverse=True)


def category_mix(items: list[dict]) -> list[dict]:
    c = Counter(v["category"] for v in items if v.get("platform") == "youtube")
    vph = defaultdict(int)
    for v in items:
        vph[v.get("category")] += v.get("views_per_hour", 0)
    return [{"category": k, "count": n, "views_per_hour": vph[k]} for k, n in c.most_common()]


def diff_keywords(current: list[dict], previous: list[dict] | None) -> dict:
    if not previous:
        return {"new": [], "rising": []}
    prev = {r["keyword"]: r for r in previous}
    new = [r["keyword"] for r in current[:40] if r["keyword"] not in prev]
    rising = [r["keyword"] for r in current[:40]
              if r["keyword"] in prev and r["score"] > prev[r["keyword"]]["score"] * 1.3]
    return {"new": new[:15], "rising": rising[:15]}


def my_channel_scorecard(videos: list[dict], min_age_hours: float = 48) -> dict | None:
    """바깥 채점: 우리 채널 영상(업로드 48시간 지난 것)의 실제 조회수로 제목 공식별 성적을 매긴다.
    기준 = 채널 조회수 중앙값. vs_median 1.5 = 우리 채널 평소보다 1.5배 잘 됨."""
    vids = [v for v in videos if (v.get("hours_since") or 0) >= min_age_hours]
    if len(vids) < 3:
        return None
    views = sorted(v["views"] for v in vids)
    med = max(views[len(views) // 2], 1)
    rows = []
    for name, rx, _ in HOOKS:
        hits = [v for v in vids if re.search(rx, v.get("title", ""), re.I)]
        if hits:
            hv = sorted(v["views"] for v in hits)
            rows.append({"hook": name, "n": len(hits), "vs_median": round(hv[len(hv) // 2] / med, 2),
                         "example": max(hits, key=lambda v: v["views"])["title"]})
    ranked = sorted(vids, key=lambda v: v["views"], reverse=True)
    pick = lambda v: {"title": v["title"], "views": v["views"], "vs_median": round(v["views"] / med, 2),
                      "is_short": v["is_short"]}
    return {"n_videos": len(vids), "median_views": med,
            "hooks": sorted(rows, key=lambda r: r["vs_median"], reverse=True),
            "best": [pick(v) for v in ranked[:3]], "worst": [pick(v) for v in ranked[-3:]]}


def build_snapshot(raw: dict, previous: dict | None = None) -> dict:
    now = _now()
    yt = enrich([v for v in raw.get("youtube", [])], now)
    # 같은 영상이 여러 카테고리 차트에 중복될 수 있으니 id로 합친다
    seen, uniq = set(), []
    for v in sorted(yt, key=lambda v: v["views_per_hour"], reverse=True):
        if v["id"] not in seen:
            seen.add(v["id"])
            uniq.append(v)
    trending = [v for v in uniq if v["source"].startswith("trending")]
    niche = [v for v in uniq if v["source"].startswith("niche")]
    mine = enrich(raw.get("my_channel", []), now)
    ig = raw.get("instagram", [])
    kws = keyword_trends(trending + ig)
    return {
        "generated_at": now.isoformat(timespec="minutes"),
        "counts": {"youtube_trending": len(trending), "youtube_niche": len(niche),
                   "google_trends": len(raw.get("google_trends", [])), "instagram": len(ig)},
        "top_videos": trending[:20],
        "shorts_ratio": round(sum(v["is_short"] for v in trending) / (len(trending) or 1), 2),
        "categories": category_mix(trending),
        "keywords": kws[:40],
        "keyword_diff": diff_keywords(kws, (previous or {}).get("keywords")),
        "hooks": hook_patterns(trending + niche),
        "google_trends": raw.get("google_trends", [])[:20],
        "niche_videos": niche[:20],
        "niche_hooks": hook_patterns(niche),
        "instagram_top": sorted(ig, key=lambda m: m.get("likes", 0), reverse=True)[:15],
        "my_channel": my_channel_scorecard(mine),
        "notes": raw.get("notes", []),
    }
