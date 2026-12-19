# 트렌드 레이더

4시간마다 한국 유튜브·구글 트렌드(·인스타그램)를 수집해서 **트렌드 보고서**(프로그램 1)를 만들고,
그 데이터를 그대로 받아 **내 사업 맞춤 영상·광고 제안서**(프로그램 2)를 만든다.

```
[수집] 유튜브 인기차트(KR, 카테고리별) + 내 분야 키워드 검색 + 구글 실시간 검색어 + 인스타 해시태그(선택)
   ↓  output/snapshots/YYYYMMDD_HHMM.json   ← 프로그램 1·2를 잇는 연결 지점
[프로그램 1] 트렌드 보고서  output/reports/*_trend.md
   - 시간당 조회수 순위 / 여러 채널이 동시에 쓰는 키워드 / 지금 먹히는 제목 공식 / 지난 회차 대비 신규·상승 키워드
[프로그램 2] 맞춤 제안서    output/reports/*_proposal.md  (+ 텔레그램 알림)
   - 영상 3개(제목 2안·첫 3초 훅·컷 구성·근거·48시간 판단 기준) / 광고 1~2개(카피·타겟·예산·중단 기준)
   - Claude API 키 있으면 Claude가 작성, 없으면 규칙 기반으로 작성
```

## 설치 (깃허브가 4시간마다 자동 실행 — PC 안 켜놔도 됨)

1. **유튜브 API 키** (무료): Google Cloud Console → 새 프로젝트 → "YouTube Data API v3" 사용 설정 → 사용자 인증 정보 → API 키.
2. 이 저장소 → Settings → Secrets and variables → Actions → **New repository secret**:
   | 이름 | 내용 | 필수 |
   |---|---|---|
   | `YOUTUBE_API_KEY` | 1번 키 | 필수 |
   | `PROFILE_YAML` | `profile.example.yaml`을 채운 내용 전체 | 권장 |
   | `ANTHROPIC_API_KEY` | Claude Console(platform.claude.com)에서 발급 | 선택 |
   | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | 폰으로 제안서 받기 | 선택 |
   | `INSTAGRAM_TOKEN`, `INSTAGRAM_USER_ID` | 아래 '인스타 연결' | 선택 |
3. `.github/workflows/trend-radar.yml`이 **기본 브랜치(main)** 에 있어야 스케줄이 돈다.
4. Actions 탭 → trend-radar → Run workflow 로 첫 실행 → 결과는 실행 화면 하단 Artifacts(7일 보관) 또는 텔레그램.

> ⚠️ 이 저장소가 공개(public)면 Artifacts도 다른 깃허브 사용자가 받을 수 있다. 제안서에 사업 정보가 들어가므로
> 저장소를 비공개로 돌리거나, 텔레그램으로만 받고 Artifacts 업로드 단계를 지울 것.

## 내 PC에서 돌리기

```bash
cd trend_radar
pip install -r requirements.txt
cp profile.example.yaml profile.yaml      # 채우기
export YOUTUBE_API_KEY=...                # (선택) export ANTHROPIC_API_KEY=...
python run.py all                         # 한 번
python run.py all --every 4               # 4시간마다 반복
python run.py propose                     # 제안서만 다시 (최근 스냅샷 사용)
python tests/test_pipeline.py             # 네트워크 없이 테스트
```

## 비용·한도

- 유튜브: 무료 한도 하루 10,000 유닛. 인기차트 6회 호출 ≈ 6유닛, 내 분야 키워드 검색 1개 = 100유닛.
  키워드 5개 × 하루 6회 = 약 3,000유닛 → 한도 안.
- 구글 트렌드 RSS: 무료, 키 없음.
- Claude: 1회 제안서 대략 입력 1만 + 출력 수천 토큰. 하루 6회 기준 하루 수백 원~천 원대(모델·길이에 따라 다름).
  비용 줄이려면 `CLAUDE_MODEL=claude-sonnet-5-5` 환경변수.

## 인스타 연결 (선택, 왜 기본이 꺼져 있나)

인스타그램은 "지금 뜨는 트렌드"를 주는 공개 API가 없고, 스크래핑은 약관 위반이라 계정 정지·차단 위험이 있다.
공식 방법은 **비즈니스/크리에이터 계정 + 페이스북 페이지 + Meta 개발자 앱**으로 Graph API 토큰을 받아
해시태그 인기 게시물을 보는 것뿐이다(계정당 7일 동안 해시태그 30개). 토큰과 IG 사용자 ID를 시크릿에 넣고
`PROFILE_YAML`의 `instagram_hashtags`에 추적할 태그를 적으면 보고서 7번 섹션이 채워진다.

## 한계 (알고 쓰기)

- 유튜브 인기차트는 쇼츠를 거의 포함하지 않는다. 쇼츠 판단은 '내 분야 검색' 데이터를 볼 것.
- 인기차트는 음악·게임이 대부분이다. 내 사업과 무관한 키워드를 제목에 억지로 넣으면 클릭은 와도 고객은 안 온다.
  제안서가 '제목 공식'(형식)만 빌려오고 내용은 내 분야 고민에서 출발하도록 설계한 이유.
- 키워드 추출은 형태소 분석기 없이 정규식이라 가끔 어색한 단어가 섞인다.
