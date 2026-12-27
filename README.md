# 뻥 판독기 자동 업로드

매일 저녁 7시 17분쯤(한국 시간) 그날 폴더의 카드를 인스타그램 공식 API로 올린다. 돈은 들지 않는다.
`AUTO_PUBLISH` 변수가 `on`이 아니면 **연습만 한다**. 인스타그램에 사진을 넘겨 보기만 하고, 올리지 않는다.

## 계정 주인이 할 일

비밀번호와 토큰은 채팅에 붙이지 않는다. 아래에서 말하는 GitHub 비밀값 칸에만 넣는다.

### 1. GitHub 저장소 만들고 연결하기
1. https://github.com/new 에서 저장소를 만든다. 이름은 `bbungdetector-cards`, 공개 범위는 **Public**.
   인스타그램이 사진을 공개 주소에서 가져가기 때문에 Public이어야 한다. 대신 올리기 전의 카드와 정답도 저장소를 찾은 사람은 볼 수 있다.
2. https://claude.ai/connect-github 에서 GitHub을 연결하고, 방금 만든 저장소에 권한을 준다.

여기까지 하면 Claude가 파일을 저장소에 넣는다.

### 2. Meta 앱 만들고 토큰 받기
화면 글자는 Meta 문서에서 옮긴 것이라 실제 화면과 조금 다를 수 있다.
1. https://developers.facebook.com/apps 에 페이스북 계정으로 들어가 개발자 등록을 하고 **Create App**을 누른다.
2. 인스타그램 용도인 **Manage messaging & content on Instagram**을 고른다. 앱 이름은 자유다.
3. 앱 화면에서 그 용도의 **Customize**로 들어가 **API setup with Instagram login**을 고른다.
4. 권한 목록에 `instagram_business_basic`과 `instagram_business_content_publish`가 있는지 본다. 없으면 **Permissions and features**에서 더한다.
5. **Generate access tokens**에서 **Add account**를 누르고 `bbungdetector`를 더한다. 계정은 공개 상태여야 한다.
   테스터 초대가 뜨면 인스타그램 웹의 설정 > 웹사이트 권한 > 앱 및 웹사이트 > 테스터 초대에서 수락한다.
6. **Generate token**을 누르고 나온 값을 복사한다. 한 번만 보이니 바로 3번으로 간다.

앱 심사(App Review)와 앱 공개(Publish)는 누르지 않는다. 본인 계정에만 올릴 때는 필요 없다고 Meta 문서에 적혀 있다.

### 3. 토큰을 GitHub 비밀값에 넣기
저장소의 Settings > Secrets and variables > Actions > **New repository secret**에서 두 개를 만든다.
- `IG_TOKEN`: 2번에서 복사한 값
- `SECRETS_PAT`: https://github.com/settings/personal-access-tokens/new 에서 만든 값.
  Repository access는 이 저장소 하나만, Repository permissions는 **Secrets: Read and write**만 준다.
  인스타그램 토큰은 60일이면 끝나서, 매주 새 토큰을 받아 다시 넣는 데 쓴다. 이 값에 만료일을 정했다면 그 전에 다시 만들어야 한다.

### 4. 2주 뒤에 켜기
같은 화면의 **Variables** 탭에서 `AUTO_PUBLISH`를 만들고 값을 `on`으로 넣는다. 끄려면 지우거나 `off`로 바꾼다.

## 게시물 폴더

    posts/2027-01-20/1.jpg ... 8.jpg
    posts/2027-01-20/post.json   {"caption": "게시글", "alts": ["1번 사진 설명", ... 8개]}

- `"hold": true`를 더하면 그날은 올리지 않는다.
- `"is_ai_generated": true`를 더하면 인스타그램에 AI로 만든 콘텐츠라고 알린다.
- `python uploader.py check`가 장수, 크기, 형식, 게시글 길이를 검사한다.

## 두 번 올라가지 않게 하는 방법
올린 날은 `published.json`에 적고, 올리기 직전에 계정의 최근 글 25개와 게시글을 비교한다. 저녁 8시 47분의 두 번째 실행은 첫 실행이 빠졌을 때만 일한다.

## 시험
`pip install -r requirements.txt pytest && pytest tests`
