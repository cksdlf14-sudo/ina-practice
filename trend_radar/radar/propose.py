"""프로그램 2: 트렌드 스냅샷 + 내 프로필 → 맞춤형 영상·광고 제안 보고서.

ANTHROPIC_API_KEY(또는 `ant auth login`)가 있으면 Claude가 데이터를 근거로 제안서를 쓴다.
없으면 규칙 기반 제안서를 만든다(무료, 오프라인).
"""
from __future__ import annotations

import datetime as dt
import json
import os

from .report import kst

# 월별 한국 시즌 이슈 (업종 무관, 규칙 기반 모드에서 사용)
SEASON = {
    1: ["새해 결심", "설 연휴 준비", "한파·동파"], 2: ["설 연휴", "이사철 시작", "졸업·입학"],
    3: ["봄 이사철", "새학기", "미세먼지"], 4: ["봄맞이", "미세먼지", "벚꽃"],
    5: ["가정의 달", "어버이날", "야외활동"], 6: ["장마 대비", "여름 준비", "에어컨 청소"],
    7: ["장마·습기·곰팡이", "휴가", "폭염"], 8: ["휴가", "폭염", "개학 준비"],
    9: ["추석", "환절기", "가을 이사철"], 10: ["가을 이사철", "단풍", "환절기"],
    11: ["김장", "난방 시작", "블랙프라이데이"], 12: ["연말 정리·대청소", "크리스마스", "결로·곰팡이", "한파"],
}

SYSTEM = """너는 한국 소상공인·1인 사업자의 유튜브/인스타 콘텐츠 전략가다.
주어진 트렌드 데이터(4시간 단위 스냅샷)와 사업자 프로필만 근거로, 바로 촬영·집행 가능한 제안을 쓴다.
원칙:
- 모든 제안에 근거 데이터(키워드, 제목 공식, 시간당 조회수, 시즌)를 괄호로 인용한다. 데이터에 없는 수치는 지어내지 않는다.
- 트렌드와 사업자 분야가 억지로 엮이면 버린다. 억지 연결 3개보다 진짜 연결 1개가 낫다.
- 고객이 실제로 해결하고 싶은 문제(불안, 비용, 시간, 냄새, 이웃 눈치 등)를 먼저 잡고 그 관점에서 제목을 쓴다. 업체 자랑형 제목 금지.
- 촬영 난이도가 낮은 것(폰 1대, 혼자, 30분 내)을 우선한다.
- 한국어, 마크다운, 표는 꼭 필요한 곳만."""

PROMPT = """## 사업자 프로필
{profile}

## 이번 트렌드 스냅샷 (KST {when})
{snapshot}

## 작성할 보고서
# 맞춤 영상·광고 제안서 — {when}

## 1. 이번 4시간의 기회 3줄
(트렌드 중 내 분야와 진짜 연결되는 것만. 연결 없으면 '이번 회차는 시즌 이슈 위주'라고 쓴다)

## 2. 영상 제안 3개 (우선순위 순)
각 제안마다:
- 제목 (실제 업로드용, 2안)
- 첫 3초 훅 대사
- 구성 (쇼츠면 컷 4~6개, 롱폼이면 챕터)
- 근거: 어떤 데이터를 보고 이걸 골랐나
- 촬영 준비물 / 소요시간
- 48시간 뒤 확인할 숫자와 기준 (예: 조회수 X 이상이면 시리즈화)

## 3. 광고 제안 1~2개
- 채널(유튜브/인스타/당근/네이버 등) + 소재 형식
- 카피 3줄 (헤드라인 / 본문 / 행동유도)
- 타겟팅 (지역·연령·관심사) / 테스트 예산과 기간 / 중단 기준

## 4. 하지 말 것
(이번 트렌드 중 따라가면 손해인 것과 이유)
"""


def load_profile(path: str | None) -> dict:
    """우선순위: 환경변수 PROFILE_YAML(깃허브 시크릿) > 파일."""
    import yaml
    text = os.getenv("PROFILE_YAML")
    if not text and path and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            text = f.read()
    return yaml.safe_load(text) if text else {}


def _compact(snap: dict) -> dict:
    keep = lambda v: {k: v.get(k) for k in ("title", "channel", "category", "views_per_hour", "views",
                                             "engagement", "is_short", "duration_sec", "source")}
    return {"keywords": snap["keywords"][:20], "keyword_diff": snap["keyword_diff"],
            "hooks": snap["hooks"], "niche_hooks": snap.get("niche_hooks", []),
            "categories": snap["categories"], "shorts_ratio": snap["shorts_ratio"],
            "top_videos": [keep(v) for v in snap["top_videos"][:15]],
            "niche_videos": [keep(v) for v in snap["niche_videos"][:15]],
            "google_trends": [{"keyword": g["keyword"], "traffic": g["traffic"], "news": g.get("news", [])[:1]}
                              for g in snap["google_trends"][:15]],
            "instagram_top": [{k: m.get(k) for k in ("source", "title", "likes", "comments", "media_type")}
                              for m in snap.get("instagram_top", [])[:10]],
            "season": SEASON[dt.datetime.fromisoformat(snap["generated_at"]).astimezone().month]}


def claude_proposal(snap: dict, profile: dict, model: str = "claude-opus-5-5") -> str:
    import anthropic
    client = anthropic.Anthropic()
    when = kst(snap["generated_at"])
    prompt = PROMPT.format(profile=json.dumps(profile, ensure_ascii=False, indent=1), when=when,
                           snapshot=json.dumps(_compact(snap), ensure_ascii=False))
    with client.beta.messages.stream(
        model=model, max_tokens=64000, system=SYSTEM,
        thinking={"type": "adaptive"}, output_config={"effort": "high"},
        betas=["server-side-fallback-2026-07-01"], fallbacks="default",  # 거절 시 서버가 대체 모델로 재시도
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        msg = stream.get_final_message()
    if msg.stop_reason == "refusal":
        raise RuntimeError("Claude가 요청을 거절했습니다: " + str(getattr(msg, "stop_details", "")))
    return "".join(b.text for b in msg.content if b.type == "text")


# 제목 공식별 실제 제목 틀: (분야, 지역, 고객 고민, 시즌)
TITLE_BY_HOOK = {
    "숫자 구체화": lambda f, r, p, s: [f"{s} {f} 전 꼭 확인할 3가지", f"{r} {f} 실제 비용, 평수별로 다 공개"],
    "인용구 따옴표": lambda f, r, p, s: [f"\"{p}\" 현장에서 제일 많이 듣는 말", f"\"이 정도는 괜찮겠지\" 했다가 {f} 부른 집"],
    "~하면 벌어지는 일": lambda f, r, p, s: [f"{s}에 이거 방치하면 벌어지는 일", f"{f} 미루면 벌어지는 일 (실제 현장)"],
    "감탄/반응 ㄷㄷ": lambda f, r, p, s: [f"{f} 전후 비교 ㄷㄷ", f"이 집 {f} 결과 역대급"],
    "끝판/결말 선언": lambda f, r, p, s: [f"{s} {f} 총정리 (비용·시간·주의점)", f"{p}, 이 영상으로 끝냅니다"],
    "첫 경험·도전기": lambda f, r, p, s: [f"{f} 처음 맡겨보는 분이 꼭 봐야 할 영상", f"{f} 현장 첫날, 솔직 후기"],
    "비교/대결": lambda f, r, p, s: [f"셀프 vs 업체 {f}, 직접 비교", f"싼 업체 vs 제값 업체, 결과 차이"],
    "방법 발견": lambda f, r, p, s: [f"{p} 해결하는 법 (현장 방식)", f"{s} 대비, 집에서 바로 하는 법"],
    "시즌/연말": lambda f, r, p, s: [f"{s} 전에 {f} 해야 하는 이유", f"올해 가기 전 {f} 체크리스트"],
}


def rule_proposal(snap: dict, profile: dict) -> str:
    when = kst(snap["generated_at"])
    month = dt.datetime.fromisoformat(snap["generated_at"]).astimezone().month
    field = profile.get("field", "내 분야")
    region = profile.get("region", "")
    problems = profile.get("customer_problems") or [f"{field} 맡기기 전 불안한 점"]
    hooks = (snap.get("niche_hooks") or []) + snap["hooks"]
    hooks = [h for h in hooks if h.get("n", 2) >= 2]  # 영상 1개짜리 공식은 근거 부족
    hooks = list({h["hook"]: h for h in hooks}.values())[:3] or [
        {"hook": "숫자 구체화", "template": "{n}가지 / {n}만원", "avg_views_per_hour": 0, "example": "-"}]
    season = SEASON[month]
    kws = [k["keyword"] for k in snap["keywords"][:8]]
    fmt = "쇼츠(60초 이하)" if snap["shorts_ratio"] >= 0.2 or profile.get("prefer_shorts", True) else "8~12분 롱폼"

    L = [f"# 맞춤 영상·광고 제안서 — {when}", "",
         f"> 규칙 기반 모드(Claude API 키 없음). 키를 넣으면 같은 데이터로 더 깊은 제안서가 나옵니다.", "",
         "## 1. 이번 회차 기회", "",
         f"- 시즌 이슈({month}월): {', '.join(season)} → {field}와 가장 직접 연결되는 소재부터",
         f"- 지금 먹히는 제목 공식: " + ", ".join(f"{h['hook']}(시간당 조회 중앙값 {h['avg_views_per_hour']:,}, 영상 {h.get('n','-')}개)" for h in hooks),
         f"- 전체 트렌드 키워드(참고만, 억지 연결 금지): {', '.join(kws) or '-'}", ""]

    L += ["## 2. 영상 제안 3개", ""]
    for i in range(3):
        h = hooks[i % len(hooks)]
        p = problems[i % len(problems)]
        s = season[i % len(season)]
        L += [f"### 제안 {i+1}. [{h['hook']}] × {s} × 고객 고민: {p}",
              "- 제목안: " + " / ".join(f"「{t.strip()}」" for t in TITLE_BY_HOOK.get(
                  h["hook"], TITLE_BY_HOOK["숫자 구체화"])(field, region, p, s)),
              f"- 공식 근거: '{h['hook']}' — 예시 「{h['example'][:40]}」, 틀: {h['template']}",
              f"- 첫 3초 훅: \"{p}, 현장에서 직접 보여드릴게요.\"",
              f"- 형식: {fmt} / 컷: ①문제 장면 ②고객이 걱정하는 포인트 ③작업 과정 빨리감기 ④전후 비교 ⑤가격·연락 안내",
              "- 48시간 기준: 같은 채널 최근 평균 조회수 대비 1.5배 넘으면 같은 공식으로 2편 더", ""]

    budget = profile.get("ad_budget_monthly", 0)
    L += ["## 3. 광고 제안", "",
          f"- 소재: 위 제안 중 48시간 성과 1위 영상을 그대로 광고 소재로 (새로 찍지 않는다)",
          f"- 채널: 지역 서비스면 당근 비즈프로필·네이버 플레이스, 영상은 유튜브 인스트림/인스타 릴스 지역 타겟",
          f"- 카피: 「{problems[0]}?」 / 「{region} 현장 {field}, 작업 전후 그대로 보여드립니다」 / 「사진 보내주시면 견적 바로」",
          f"- 테스트: 월 예산 {budget:,}원 중 30%로 7일 테스트 → 문의 1건당 비용이 객단가의 10% 넘으면 중단"
          if budget else "- 테스트: 하루 1만원 × 7일 → 문의 1건당 비용이 객단가의 10% 넘으면 중단", ""]
    L += ["## 4. 하지 말 것", "",
          "- 게임·아이돌 등 내 분야와 무관한 인기 키워드를 제목에 억지로 넣기 (클릭은 와도 고객은 안 옴)", ""]
    return "\n".join(L)


def make_proposal(snap: dict, profile: dict, use_claude: bool | None = None) -> tuple[str, str]:
    if use_claude is None:
        use_claude = bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))
    if use_claude:
        try:
            return claude_proposal(snap, profile, os.getenv("CLAUDE_MODEL", "claude-opus-5-5")), "claude"
        except Exception as e:  # 네트워크·키 문제 시 규칙 기반으로라도 보고서는 낸다
            return rule_proposal(snap, profile) + f"\n\n> Claude 호출 실패로 규칙 기반 대체: {e}", "rule"
    return rule_proposal(snap, profile), "rule"
