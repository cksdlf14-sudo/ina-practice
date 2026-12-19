"""네트워크 없이 도는 테스트: python -m pytest tests  (또는 python tests/test_pipeline.py)"""
import json
import os
import sys
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from radar import collectors  # noqa: E402
from radar.analyze import build_snapshot, tokenize  # noqa: E402
from radar.propose import make_proposal, rule_proposal  # noqa: E402
from radar.report import trend_report  # noqa: E402

RSS = b"""<?xml version="1.0"?><rss xmlns:ht="https://trends.google.com/trending/rss" version="2.0"><channel>
<item><title>\xea\xb3\xa0\xec\x96\x91\xec\x9d\xb4</title><ht:approx_traffic>2,000+</ht:approx_traffic>
<pubDate>Sat, 19 Dec 2026 10:00:00 +0900</pubDate><ht:news_item><ht:news_item_title>news</ht:news_item_title></ht:news_item></item>
</channel></rss>"""


class Resp:
    def __init__(self, data=None, content=b"", status=200):
        self._d, self.content, self.status_code, self.ok = data, content, status, status < 400

    def json(self):
        return self._d

    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError(self.status_code)


def test_google_trends_parse():
    with mock.patch.object(collectors.requests, "get", return_value=Resp(content=RSS)):
        rows = collectors.google_trends_kr()
    assert rows[0]["keyword"] == "고양이" and rows[0]["traffic"] == 2000 and rows[0]["news"] == ["news"]


def test_youtube_trending_parse():
    item = {"id": "abc", "snippet": {"title": "테스트 영상", "channelTitle": "ch", "publishedAt": "2026-12-19T00:00:00Z",
                                    "categoryId": "26"},
            "statistics": {"viewCount": "1000", "likeCount": "10", "commentCount": "2"},
            "contentDetails": {"duration": "PT45S"}}
    with mock.patch.object(collectors.requests, "get", return_value=Resp({"items": [item]})):
        rows = collectors.youtube_trending("k", category_ids=[])
    assert rows[0]["views"] == 1000 and rows[0]["duration_sec"] == 45


def test_instagram_skips_without_token():
    with mock.patch.dict(os.environ, {}, clear=True):
        assert collectors.instagram_hashtags(["청소"]) == []


def test_tokenize_keeps_names():
    assert "둠스데이" in tokenize("어벤져스: 둠스데이 리뷰")


def test_full_pipeline_on_real_fixture():
    raw = json.load(open(os.path.join(HERE, "fixtures", "kr_trending_20261219.json"), encoding="utf-8"))
    snap = build_snapshot(raw)
    assert snap["counts"]["youtube_trending"] == 50
    assert snap["top_videos"][0]["views_per_hour"] >= snap["top_videos"][-1]["views_per_hour"]
    assert "## 4. 지금 먹히는 제목 공식" in trend_report(snap)
    md = rule_proposal(snap, {"field": "입주청소", "region": "청주", "customer_problems": ["곰팡이"]})
    assert "제안 3" in md and "입주청소" in md
    # 두 번째 회차: 이전 스냅샷 대비 비교가 동작
    snap2 = build_snapshot(raw, previous=snap)
    assert "new" in snap2["keyword_diff"]


def test_claude_failure_falls_back_to_rules():
    raw = json.load(open(os.path.join(HERE, "fixtures", "kr_trending_20261219.json"), encoding="utf-8"))
    snap = build_snapshot(raw)
    with mock.patch("radar.propose.claude_proposal", side_effect=RuntimeError("no key")):
        md, engine = make_proposal(snap, {"field": "청소"}, use_claude=True)
    assert engine == "rule" and "규칙 기반 대체" in md


def test_my_channel_scorecard_outside_grading():
    raw = {"youtube": [], "my_channel": [
        {"platform": "youtube", "source": "mine", "id": str(i), "title": t, "channel": "me", "views": v,
         "likes": 0, "comments": 0, "duration_sec": 50, "published_at": "2026-12-01T00:00:00Z", "category_id": "26"}
        for i, (t, v) in enumerate([("곰팡이 3가지 확인법", 3000), ("\"냄새 안 빠져요\" 현장", 900),
                                    ("청소 브이로그", 1000), ("평수별 5만원 차이", 2500), ("그냥 현장", 800)])]}
    sc = build_snapshot(raw)["my_channel"]
    assert sc["median_views"] == 1000
    top = sc["hooks"][0]
    assert top["hook"] == "숫자 구체화" and top["n"] == 2 and top["vs_median"] >= 2.5
    md = rule_proposal(build_snapshot(raw), {"field": "청소", "goal": "문의 월 10건"})
    assert "우리 채널 성적표" in md and "숫자 구체화" in md and "문의 월 10건" in md


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
