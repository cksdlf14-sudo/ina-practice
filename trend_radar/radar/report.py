"""스냅샷 → 4시간 트렌드 보고서(마크다운)."""
from __future__ import annotations

import datetime as dt

KST = dt.timezone(dt.timedelta(hours=9))


def kst(iso: str) -> str:
    return dt.datetime.fromisoformat(iso).astimezone(KST).strftime("%Y-%m-%d %H:%M KST")


def _fmt(n: int) -> str:
    return f"{n/10000:.1f}만" if n >= 10000 else f"{n:,}"


def trend_report(s: dict) -> str:
    L = [f"# 한국 트렌드 레이더 — {kst(s['generated_at'])}", ""]
    c = s["counts"]
    L += [f"수집: 유튜브 인기 {c['youtube_trending']} · 내 분야 {c['youtube_niche']} · "
          f"구글 트렌드 {c['google_trends']} · 인스타 {c['instagram']}", ""]
    for n in s.get("notes", []):
        L.append(f"> {n}")
    if s.get("notes"):
        L.append("")

    L += ["## 1. 한 줄 요약", ""]
    cats = s["categories"][:3]
    top_kw = ", ".join(k["keyword"] for k in s["keywords"][:5]) or "-"
    L += [f"- 인기 차트 주도 카테고리: " + ", ".join(f"{x['category']}({x['count']})" for x in cats),
          f"- 여러 채널이 동시에 쓰는 키워드: {top_kw}",
          f"- 인기 차트 중 쇼츠 비율: {int(s['shorts_ratio']*100)}% (유튜브 인기 차트는 쇼츠를 거의 안 넣음 → 쇼츠 판단은 6번 내 분야 데이터로)", ""]
    d = s["keyword_diff"]
    if d["new"] or d["rising"]:
        L += [f"- 지난 보고 대비 새로 뜬 키워드: {', '.join(d['new']) or '-'}",
              f"- 지난 보고 대비 30%+ 상승: {', '.join(d['rising']) or '-'}", ""]

    L += ["## 2. 지금 가장 빠르게 크는 영상 (시간당 조회수 순)", "",
          "| # | 제목 | 채널 | 분류 | 시간당 | 총조회 | 참여율 |", "|---|---|---|---|---|---|---|"]
    for i, v in enumerate(s["top_videos"][:12], 1):
        t = v["title"].replace("|", "/")[:48]
        L.append(f"| {i} | [{t}](https://youtu.be/{v['id']}) | {v['channel'][:14]} | {v['category']} | "
                 f"{_fmt(v['views_per_hour'])} | {_fmt(v['views'])} | {v['engagement']*100:.1f}% |")
    L.append("")

    L += ["## 3. 트렌드 키워드 (2개 이상 채널 동시 등장)", "", "| 키워드 | 채널 수 | 예시 제목 |", "|---|---|---|"]
    for k in s["keywords"][:15]:
        L.append(f"| {k['keyword']} | {k['channels']} | {k['example'][:50].replace('|','/')} |")
    L.append("")

    L += ["## 4. 지금 먹히는 제목 공식", "", "| 공식 | 사용 비율(영상 수) | 시간당 조회 중앙값 | 대표 예시 |", "|---|---|---|---|"]
    for h in s["hooks"]:
        L.append(f"| {h['hook']} | {int(h['share']*100)}% ({h.get('n','-')}) | {_fmt(h['avg_views_per_hour'])} | {h['example'][:45].replace('|','/')} |")
    L.append("")

    if s["google_trends"]:
        L += ["## 5. 구글 실시간 검색어 (한국)", ""]
        for g in s["google_trends"][:15]:
            news = f" — {g['news'][0]}" if g.get("news") and g["news"][0] else ""
            L.append(f"- **{g['keyword']}** ({_fmt(g['traffic'])}+ 검색){news}")
        L.append("")

    if s["niche_videos"]:
        L += ["## 6. 내 분야 최근 72시간 잘 된 영상", "", "| 제목 | 채널 | 시간당 | 길이 |", "|---|---|---|---|"]
        for v in s["niche_videos"][:10]:
            L.append(f"| [{v['title'][:45].replace('|','/')}](https://youtu.be/{v['id']}) | {v['channel'][:14]} | "
                     f"{_fmt(v['views_per_hour'])} | {'쇼츠' if v['is_short'] else str(v['duration_sec']//60)+'분'} |")
        L.append("")

    sc = s.get("my_channel")
    if sc:
        L += [f"## 8. 우리 채널 성적표 (바깥 채점: 업로드 48시간 지난 영상 {sc['n_videos']}개, 조회수 중앙값 {_fmt(sc['median_views'])})", "",
              "| 제목 공식 | 영상 수 | 평소 대비 |", "|---|---|---|"]
        for h in sc["hooks"]:
            L.append(f"| {h['hook']} | {h['n']} | {h['vs_median']}배 |")
        L += ["", "잘 된 영상: " + " / ".join(f"{b['title'][:30]}({b['vs_median']}배)" for b in sc["best"]),
              "안 된 영상: " + " / ".join(f"{b['title'][:30]}({b['vs_median']}배)" for b in sc["worst"]), ""]

    if s["instagram_top"]:
        L += ["## 7. 인스타그램 해시태그 인기 게시물", ""]
        for m in s["instagram_top"][:10]:
            L.append(f"- [{m['source']}] ♥{m['likes']} 💬{m['comments']} {m['media_type']} — {m['title'][:60]}")
        L.append("")
    return "\n".join(L)
