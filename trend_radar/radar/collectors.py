"""데이터 수집기: 유튜브(공식 Data API v3), 구글 트렌드(공개 RSS), 인스타그램(공식 Graph API, 선택).

인스타그램은 공개 "인기 트렌드" API가 없다. 스크래핑은 약관 위반이고 금방 차단되므로 쓰지 않는다.
비즈니스/크리에이터 계정을 페이스북 앱에 연결하면 해시태그 인기 게시물을 합법적으로 볼 수 있다
(계정당 7일간 해시태그 30개 제한). 토큰이 없으면 이 수집기는 건너뛴다.
"""
from __future__ import annotations

import datetime as dt
import os
import re
import xml.etree.ElementTree as ET

import requests

YT_API = "https://www.googleapis.com/youtube/v3"
TIMEOUT = 20


def _iso_duration_to_sec(s: str) -> int:
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s or "")
    if not m:
        return 0
    d, h, mi, se = (int(x) if x else 0 for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + se


def _normalize_video(item: dict, source: str) -> dict:
    sn = item.get("snippet", {})
    st = item.get("statistics", {})
    cd = item.get("contentDetails", {})
    return {
        "platform": "youtube",
        "source": source,
        "id": item["id"] if isinstance(item["id"], str) else item["id"].get("videoId"),
        "title": sn.get("title", ""),
        "channel": sn.get("channelTitle", ""),
        "published_at": sn.get("publishedAt"),
        "category_id": sn.get("categoryId"),
        "tags": sn.get("tags", [])[:15],
        "duration_sec": _iso_duration_to_sec(cd.get("duration", "")),
        "views": int(st.get("viewCount", 0) or 0),
        "likes": int(st.get("likeCount", 0) or 0),
        "comments": int(st.get("commentCount", 0) or 0),
    }


def youtube_trending(api_key: str, region: str = "KR", category_ids: list[str] | None = None,
                     per_category: int = 50) -> list[dict]:
    """인기 급상승(mostPopular) 차트. 호출당 할당량 1 유닛이라 4시간마다 돌려도 부담 없음."""
    out: list[dict] = []
    for cat in [None] + list(category_ids or []):
        params = {"part": "snippet,statistics,contentDetails", "chart": "mostPopular",
                  "regionCode": region, "maxResults": per_category, "key": api_key}
        if cat:
            params["videoCategoryId"] = cat
        r = requests.get(f"{YT_API}/videos", params=params, timeout=TIMEOUT)
        if r.status_code == 404 or (r.status_code == 400 and cat):
            continue  # 지역에서 지원 안 되는 카테고리
        r.raise_for_status()
        src = f"trending:{cat or 'all'}"
        out += [_normalize_video(it, src) for it in r.json().get("items", [])]
    return out


def youtube_niche_search(api_key: str, keywords: list[str], hours: int = 72, region: str = "KR",
                         per_keyword: int = 15) -> list[dict]:
    """내 분야 키워드로 최근 N시간 업로드 영상 검색 → 조회수 붙여서 반환.
    search는 호출당 100 유닛. 키워드 5개 × 하루 6회 = 3,000 유닛 (무료 한도 10,000)."""
    after = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids: dict[str, str] = {}
    for kw in keywords:
        r = requests.get(f"{YT_API}/search", timeout=TIMEOUT, params={
            "part": "id", "q": kw, "type": "video", "order": "viewCount", "regionCode": region,
            "relevanceLanguage": "ko", "publishedAfter": after, "maxResults": per_keyword, "key": api_key})
        r.raise_for_status()
        for it in r.json().get("items", []):
            ids.setdefault(it["id"]["videoId"], kw)
    out: list[dict] = []
    id_list = list(ids)
    for i in range(0, len(id_list), 50):
        r = requests.get(f"{YT_API}/videos", timeout=TIMEOUT, params={
            "part": "snippet,statistics,contentDetails", "id": ",".join(id_list[i:i + 50]), "key": api_key})
        r.raise_for_status()
        for it in r.json().get("items", []):
            v = _normalize_video(it, f"niche:{ids[it['id']]}")
            out.append(v)
    return out


def google_trends_kr(geo: str = "KR") -> list[dict]:
    """구글 트렌드 '지금 뜨는 검색어' 공개 RSS. 키 불필요."""
    r = requests.get("https://trends.google.com/trending/rss", params={"geo": geo}, timeout=TIMEOUT,
                     headers={"User-Agent": "trend-radar/1.0"})
    r.raise_for_status()
    ns = {"ht": "https://trends.google.com/trending/rss"}
    root = ET.fromstring(r.content)
    out = []
    for item in root.iter("item"):
        traffic = (item.findtext("ht:approx_traffic", default="", namespaces=ns) or "").replace(",", "").rstrip("+")
        news = [n.findtext("ht:news_item_title", default="", namespaces=ns)
                for n in item.findall("ht:news_item", ns)][:2]
        out.append({"platform": "google_trends", "keyword": item.findtext("title", default=""),
                    "traffic": int(traffic) if traffic.isdigit() else 0,
                    "published_at": item.findtext("pubDate"), "news": news})
    return out


def instagram_hashtags(hashtags: list[str], token: str | None = None, ig_user_id: str | None = None,
                       per_tag: int = 20) -> list[dict]:
    """인스타그램 Graph API 해시태그 인기 게시물. INSTAGRAM_TOKEN / INSTAGRAM_USER_ID 없으면 빈 목록."""
    token = token or os.getenv("INSTAGRAM_TOKEN")
    ig_user_id = ig_user_id or os.getenv("INSTAGRAM_USER_ID")
    if not (token and ig_user_id):
        return []
    base = "https://graph.facebook.com/v21.0"
    out = []
    for tag in hashtags:
        r = requests.get(f"{base}/ig_hashtag_search", timeout=TIMEOUT,
                         params={"user_id": ig_user_id, "q": tag.lstrip("#"), "access_token": token})
        if not r.ok:
            continue
        data = r.json().get("data", [])
        if not data:
            continue
        r = requests.get(f"{base}/{data[0]['id']}/top_media", timeout=TIMEOUT, params={
            "user_id": ig_user_id, "limit": per_tag, "access_token": token,
            "fields": "caption,media_type,like_count,comments_count,timestamp,permalink"})
        if not r.ok:
            continue
        for m in r.json().get("data", []):
            out.append({"platform": "instagram", "source": f"hashtag:{tag}", "id": m.get("permalink"),
                        "title": (m.get("caption") or "")[:200], "media_type": m.get("media_type"),
                        "likes": m.get("like_count", 0), "comments": m.get("comments_count", 0),
                        "published_at": m.get("timestamp")})
    return out


def youtube_my_channel(api_key: str, channel_id: str, max_videos: int = 30) -> list[dict]:
    """내 채널 최근 업로드 (바깥 채점용). 호출 3번 ≈ 3유닛."""
    r = requests.get(f"{YT_API}/channels", timeout=TIMEOUT,
                     params={"part": "contentDetails", "id": channel_id, "key": api_key})
    r.raise_for_status()
    items = r.json().get("items", [])
    if not items:
        return []
    uploads = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    r = requests.get(f"{YT_API}/playlistItems", timeout=TIMEOUT, params={
        "part": "contentDetails", "playlistId": uploads, "maxResults": min(max_videos, 50), "key": api_key})
    r.raise_for_status()
    ids = [it["contentDetails"]["videoId"] for it in r.json().get("items", [])]
    if not ids:
        return []
    r = requests.get(f"{YT_API}/videos", timeout=TIMEOUT, params={
        "part": "snippet,statistics,contentDetails", "id": ",".join(ids), "key": api_key})
    r.raise_for_status()
    return [_normalize_video(it, "mine") for it in r.json().get("items", [])]
