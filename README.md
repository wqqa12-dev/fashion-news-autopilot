# FASHION SIGNAL — 국내외 패션 브랜드 뉴스 카드뉴스 자동 게시

실행 가능한 **저비용 자체 카드뉴스 엔진 + GitHub Actions 예약 실행 + GitHub Pages 미리보기 + Instagram 공식 API 게시** 스타터 패키지입니다.

## 현재 동작

- 하루 **2회, 한국시간 08:30 / 18:30** 자동 실행 (`.github/workflows/fashion-news.yml`)
- 한국어·영어 패션 브랜드 관련 Google News RSS에서 **최근 52시간** 이내 기사 후보 수집
- 뉴스 제목·제한된 RSS 요약을 OpenAI로 정리. 원문에 없는 통계/날짜/인용/사실 임의 창작 금지
- 1080 × 1350 JPEG 카드뉴스 **5장**을 외부 이미지 API 없이 Pillow로 제작
- **첫 예약 실행부터 7일간 자동 게시 금지**: 이 기간에는 GitHub Pages에 검수용 초안만 게시
- 7일 경과 후 자동 게시. 첫 주에도 사용자가 승인한 게시물은 GitHub Actions에서 직접 발행 가능
- `post_id`와 사용 기사 키 및 게시 결과 저장, 중복 게시 방지용 Instagram 최신 게시물 검색
- Meta Instagram Login 공식 Graph API: 5개 이미지 → carousel 생성 → 게시
- 선택적으로 28일마다 장기 액세스 토큰 재발급 후 GitHub Secrets 갱신

**중요:** 이 패키지는 인증 정보를 포함하지 않습니다. 현재 외부 계정 인증/실제 인스타그램 게시 테스트를 완료한 것은 아닙니다. 처음에는 `python app.py demo`로 그래픽만 시험합니다.

## A. 로컬 실행 (실제 계정 없이 가능)

Python 3.11+ 및 한글폰트 (Linux: `sudo apt install fonts-noto-cjk`) 필요.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py demo
```

`site/posts/DEMO-날짜-am|pm/01.jpg` ~ `05.jpg`가 생깁니다. `site/index.html`을 브라우저로 열면 모든 카드를 볼 수 있습니다. 데모 이미지는 실재 뉴스가 아니므로 **어떤 경우에도 Instagram API에 게시되지 않게 차단**되어 있습니다.

실제 RSS + AI 로컬 시험 (API 요금 발생):

```bash
cp .env.example .env
# .env의 OPENAI_API_KEY 입력. .env는 gitignore되어 Git에 업로드되지 않음.
python app.py generate
```

## B. GitHub 저장소 만들기

1. GitHub에서 **Public** 저장소 `fashion-news-autopilot` 생성. `.zip`의 내용을 저장소 루트에 업로드. `.env` 파일 및 토큰을 업로드하지 마세요.  **이 패키지 자체에는 폰트 파일이 포함되어 있지 않습니다.**
2. `Settings → Pages → Build and deployment → Source`를 **GitHub Actions**로 선택. `Deploy from a branch`가 아님. 워크플로가 생성한 사진을 Pages Action으로 직접 배포합니다.
3. `Settings → Actions → General → Workflow permissions`에서 **Read and write permissions**를 활성화할 수 있다면 설정하고, Pages 배포 권한을 허용합니다.
4. `Settings → Secrets and variables → Actions → Secrets`에서 다음을 등록.

   - `OPENAI_API_KEY`: OpenAI API에서 발급받은 키 (ChatGPT 구독과 과금 별개)
   - `IG_USER_ID`: Meta Instagram Login으로 받은 Instagram Professional Account ID
   - `INSTAGRAM_ACCESS_TOKEN`: Instagram Login으로 발급받아 장기 토큰으로 교환한 토큰
   - `GH_SECRETS_PAT` (선택): Fine-grained GitHub Personal Access Token. **해당 저장소에 한정**하고, **Secrets write** 권한만 부여. Instagram 토큰을 28일마다 새로 발급하여 Actions Secret을 자동 갱신하려면 필요. 미등록 시 갱신되지 않아 약 60일 이내 재인증 필요.

   - `DISCORD_WEBHOOK_URL` (선택): 실행 실패 시 알림을 받을 Discord 채널 웹훅 URL. 미설정 시 GitHub Actions 로그로 확인.

5. 같은 위치 **Variables**에 다음을 등록.

   - `PUBLIC_BASE_URL` = `https://계정명.github.io/fashion-news-autopilot/` (끝의 / 포함)
   - `OPENAI_MODEL` = `gpt-4.1-mini`
   - `GRAPH_API_VERSION` = `v26.0` (Meta 앱에서 사용 가능한 버전과 일치하는지 확인)
   - `NEWS_BRAND` = `FASHION SIGNAL` (표지에 등장하는 타이틀)

6. GitHub `Actions → Fashion News — twice daily → Run workflow → generate` 로 초안을 만듭니다. 최초 성공 시 `data/state.json`에 `pilot_started_at`/`auto_live_at`이 기록됩니다. 생성된 사이트 URL을 열어 카드뉴스를 검수합니다.
7. **검수 단계(첫 7일)**: 승인할 카드뉴스의 `post_id`(예: `20261122-am`)를 확인하고 `Actions → Run workflow → publish`, `post_id` 지정. 실제 Instagram에 게시됩니다. 승인이 없으면 게시되지 않습니다.
8. **자동 단계(8일째부터)**: 매일 두 번 새 카드를 생성하고, 미리보기 사이트에 업로드한 뒤 Meta API가 자동 게시합니다. 뉴스가 부족하거나 이미지 URL이 공개되지 않았거나 API 인증이 실패하면 **게시는 중단**됩니다.

### GitHub Pages와 호스팅 주의

- 무료 GitHub Pages는 공개 호스팅이므로 **카드뉴스 이미지와 출처·미리보기 초안이 외부에 노출**됩니다. 비공개 검수가 필요하면 별도 유료 저장소/호스팅이 필요합니다.
- `GITHUB_TOKEN`으로 생성한 커밋은 Pages의 branch-publish를 자동 트리거하지 않으므로, 반드시 설정의 Pages 소스를 **GitHub Actions**로 해 두세요.
- GitHub scheduled workflows는 정확한 분에 시작하는 것을 보장하지 않습니다. public repo가 오래 비활성 상태일 때는 예약이 비활성화될 수 있어 주기적 운영 확인이 필요합니다.
- 호스팅 이미지 URL이 공개 접근 가능해야 Meta가 JPEG를 가져갈 수 있습니다. 첫 테스트 때 실제 게시를 승인하기 전에 카드별 URL을 확인하세요.

## C. Meta 인스타그램 API 연결

1. 게시용 Instagram을 **프로페셔널 (비즈니스 또는 크리에이터)** 계정으로 전환.
2. Meta for Developers(`https://developers.facebook.com/`)에서 Meta 앱을 만든 후, **Instagram API with Instagram Login** 제품 설정.
3. `instagram_business_basic`, `instagram_business_content_publish` 권한을 선택하고 해당 Instagram 계정으로 로그인하여 승인. 자신의 계정/앱 역할 및 앱 검수 조건에 맞는 접근 수준을 충족해야 합니다. 다른 계정의 게시 권한이 자동으로 주어지지 않습니다.
4. Meta 대시보드의 사용자 ID, 장기 Access Token을 확보. Instagram Login 방식은 **Facebook 페이지 연결 없이 동작**하지만 Meta 앱 권한, 토큰 유효기간 등 조건은 적용됩니다.
5. GitHub Secrets에 토큰과 ID를 등록. 토큰을 이 채팅에 붙여 넣지 마세요.
6. 로컬 `python app.py mock-publish --post-id YYYYMMDD-am --base-url https://.../`은 API를 호출하지 않고 이미지 URL만 확인합니다. 실제 발행 테스트는 본인이 승인한 검수용 게시물을 `workflow_dispatch → publish`로 실행하여 확인하세요.

토큰 관리: Instagram Login 장기 액세스 토큰은 보통 약 60일 유효합니다. 완전 무인 운영을 원하면 `GH_SECRETS_PAT`를 설정하고, 토큰 자동 갱신 작업이 성공하는지 정기적으로 확인하세요. PAT 권한을 넓게 설정하지 마세요. 최초 갱신은 생성일 후 약 28일에 실행됩니다.

## D. 비용·제약

- GitHub Actions/Pages: 공개 저장소 무료 사용량 범위에서 기본 비용 없음. 초과나 정책 변경 가능
- OpenAI API: 처리한 토큰만큼 별도 청구. 하루 두 번, 월 60회 편집 호출을 예상하지만 후보 데이터 길이·모델·재시도에 따라 다릅니다.
- Meta Instagram 공개 게시 API 자체의 개별 게시 요금 없음. Meta 권한 및 API 사용제한은 존재.
- 언론사 유료기사 크롤링이나 이미지 복제는 하지 않습니다. Google News RSS 링크가 있더라도 **본문 사실을 확인했다는 뜻이 아님**. 실제 운영 초반에는 반드시 편집 검수를 권장합니다.
- Instagram에서 자동 게시 대상은 사진 5장의 **캐러셀 피드**입니다. Story나 Reels가 아닙니다.
- 포스트가 전혀 생성되지 않은 날에는 정해진 두 건을 억지로 맞추지 않고 건너뜁니다.

## E. 오류 확인

- `Actions → 해당 실행 → 로그`에서 RSS, OpenAI, Pages, Meta 단계 중 어디서 실패했는지 확인
- `data/state.json`의 `seen_keys`, `published_posts`는 중복 방지 정보. 함부로 삭제하지 마세요.
- Meta API 400/401: 액세스 토큰 만료/권한 또는 이미지 URL 사양 확인
- Meta API 게시 성공 후 결과 저장 단계에서 오류 발생 시 발행 기록을 재조회하도록 되어 있지만, 외부 시스템의 **정확히 한 번 게시**는 기술적으로 100% 보장할 수 없습니다.

## F. 외부 참고 문서

- Meta API with Instagram Login: https://developers.facebook.com/docs/instagram/platform/instagram-api/changelog/
- Meta Instagram carousel publishing: https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/content-publishing
- GitHub Pages (custom workflows): https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages
- GitHub Actions schedule: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows
- OpenAI API pricing: https://developers.openai.com/api/docs/pricing
