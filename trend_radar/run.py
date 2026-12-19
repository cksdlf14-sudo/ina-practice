"""트렌드 레이더 실행기 (프로그램 1 + 프로그램 2 연동).

  python run.py all                 # 수집 → 트렌드 보고서 → 맞춤 제안서 (한 번)
  python run.py all --every 4       # 4시간마다 반복 (내 PC/서버에서 켜두기)
  python run.py collect             # 프로그램 1만: 수집 + 트렌드 보고서
  python run.py propose             # 프로그램 2만: 가장 최근 스냅샷으로 제안서
  python run.py all --import f.json # API 대신 저장된 원본 데이터로 실행(테스트용)

필요 환경변수: YOUTUBE_API_KEY (필수), ANTHROPIC_API_KEY (선택: 있으면 Claude 제안서),
INSTAGRAM_TOKEN·INSTAGRAM_USER_ID (선택), TELEGRAM_BOT_TOKEN·TELEGRAM_CHAT_ID (선택: 폰 알림),
PROFILE_YAML (선택: profile.yaml 대신 시크릿으로 프로필 전달).
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import sys
import time

import requests
import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from radar import collectors  # noqa: E402
from radar.analyze import build_snapshot  # noqa: E402
from radar.propose import load_profile, make_proposal  # noqa: E402
from radar.report import trend_report  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def out_dir() -> str:
    d = os.getenv("RADAR_OUTPUT", os.path.join(HERE, "output"))
    for sub in ("snapshots", "reports"):
        os.makedirs(os.path.join(d, sub), exist_ok=True)
    return d


def latest_snapshot(d: str) -> dict | None:
    files = sorted(glob.glob(os.path.join(d, "snapshots", "*.json")))
    if not files:
        return None
    with open(files[-1], encoding="utf-8") as f:
        return json.load(f)


def collect_raw(cfg: dict, profile: dict, import_path: str | None) -> dict:
    if import_path:
        with open(import_path, encoding="utf-8") as f:
            return json.load(f)
    raw: dict = {"youtube": [], "google_trends": [], "instagram": [], "notes": []}
    key = os.getenv("YOUTUBE_API_KEY")
    niche_kw = profile.get("niche_keywords") or cfg.get("niche_keywords", [])
    if key:
        try:
            raw["youtube"] += collectors.youtube_trending(key, cfg.get("region", "KR"), cfg.get("categories", []))
        except Exception as e:
            raw["notes"].append(f"유튜브 인기차트 수집 실패: {e}")
        if niche_kw:
            try:
                raw["youtube"] += collectors.youtube_niche_search(key, niche_kw[:5], cfg.get("niche_hours", 72))
            except Exception as e:
                raw["notes"].append(f"내 분야 검색 실패(할당량 초과일 수 있음): {e}")
        if profile.get("channel_id"):
            try:
                raw["my_channel"] = collectors.youtube_my_channel(key, profile["channel_id"])
            except Exception as e:
                raw["notes"].append(f"우리 채널 성적표 수집 실패: {e}")
    else:
        raw["notes"].append("YOUTUBE_API_KEY 없음 → 유튜브 수집 생략")
    try:
        raw["google_trends"] = collectors.google_trends_kr(cfg.get("region", "KR"))
    except Exception as e:
        raw["notes"].append(f"구글 트렌드 수집 실패: {e}")
    tags = profile.get("instagram_hashtags") or cfg.get("instagram_hashtags", [])
    try:
        raw["instagram"] = collectors.instagram_hashtags(tags)
        if not raw["instagram"] and not os.getenv("INSTAGRAM_TOKEN"):
            raw["notes"].append("인스타그램: 토큰 미설정 → 생략 (README의 '인스타 연결' 참고)")
    except Exception as e:
        raw["notes"].append(f"인스타그램 수집 실패: {e}")
    return raw


def notify(text: str) -> None:
    tok, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not (tok and chat):
        return
    for i in range(0, len(text), 3800):  # 텔레그램 메시지 길이 제한
        requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", timeout=20,
                      data={"chat_id": chat, "text": text[i:i + 3800], "disable_web_page_preview": "true"})


def run_once(mode: str, import_path: str | None, cfg: dict, profile: dict) -> list[str]:
    d = out_dir()
    written = []
    snap = latest_snapshot(d)
    if mode in ("collect", "all"):
        raw = collect_raw(cfg, profile, import_path)
        snap = build_snapshot(raw, previous=snap)
        stamp = dt.datetime.fromisoformat(snap["generated_at"]).astimezone(
            dt.timezone(dt.timedelta(hours=9))).strftime("%Y%m%d_%H%M")
        with open(os.path.join(d, "snapshots", f"{stamp}.json"), "w", encoding="utf-8") as f:
            json.dump(snap, f, ensure_ascii=False, indent=1)
        md = trend_report(snap)
        for p in (os.path.join(d, "reports", f"{stamp}_trend.md"), os.path.join(d, "latest_trend.md")):
            with open(p, "w", encoding="utf-8") as f:
                f.write(md)
        written.append(os.path.join(d, "reports", f"{stamp}_trend.md"))
    if mode in ("propose", "all"):
        if not snap:
            sys.exit("스냅샷이 없습니다. 먼저 collect를 실행하세요.")
        stamp = dt.datetime.fromisoformat(snap["generated_at"]).astimezone(
            dt.timezone(dt.timedelta(hours=9))).strftime("%Y%m%d_%H%M")
        md, engine = make_proposal(snap, profile)
        for p in (os.path.join(d, "reports", f"{stamp}_proposal.md"), os.path.join(d, "latest_proposal.md")):
            with open(p, "w", encoding="utf-8") as f:
                f.write(md)
        written.append(os.path.join(d, "reports", f"{stamp}_proposal.md") + f" ({engine})")
        notify(md)
    return written


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["collect", "propose", "all"], nargs="?", default="all")
    ap.add_argument("--import", dest="import_path")
    ap.add_argument("--every", type=float, help="N시간마다 반복")
    ap.add_argument("--config", default=os.path.join(HERE, "config.yaml"))
    ap.add_argument("--profile", default=os.path.join(HERE, "profile.yaml"))
    a = ap.parse_args()
    with open(a.config, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    profile = load_profile(a.profile if os.path.exists(a.profile) else os.path.join(HERE, "profile.example.yaml"))
    while True:
        for w in run_once(a.mode, a.import_path, cfg, profile):
            print("작성:", w)
        if not a.every:
            break
        time.sleep(a.every * 3600)


if __name__ == "__main__":
    main()
