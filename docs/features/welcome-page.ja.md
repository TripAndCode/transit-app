# ウェルカムページ（`/welcome`）

[English](welcome-page.md) | 日本語

アプリが何に答えるか、画面ごとに何がわかるか、数字がどうつくられるかを伝える公開のページです。`<App />` の外（`frontend/src/main.tsx`）で描画されるので、共通の公開用トップバー（`frontend/src/components/PublicTopBar.tsx`）の下に自分で列を組みます。トップバーには、ブランド、ヘルプと「このアプリについて」、言語の切り替え、そして保存された事業者を消して `/` を開く「事業者を選ぶ」があります。ログイン済みの利用者もこのページを開けます。

行動を促すボタンはヒーローに一つだけです（`frontend/src/pages/landing/CtaLink.tsx`）。行き先はダッシュボード（`/`）で、誰でも開けます。セッションによって変わるのは文言だけです。

- **ログイン済み：**「ダッシュボードを開く」（`landing.hero.open_dashboard`）。
- **それ以外の人（セッションの読み込み中を含む）：**「ダッシュボードを見る（ログイン不要）」（`landing.hero.view_dashboard`）。ページは読者にそれ以外を求めません。ログインはサイトの管理者のためのものなので、ヒーローにログインの案内はありません。

## 数字はすべて読み取った値で、サンプルはない

このページは `docs/features/audience.md` が挙げる読者に向けて書かれています。交通やデータに関心があり、全国のフィードを比べ、遅延のパターンを掘り下げる人です。数字と版の出どころは三つだけです。

- **事業者一覧**（`GET /api/agencies`、`useAgencies`）：登録している事業者の数、すべての事業者の都道府県がわかるときはその都道府県、事業者の選択画面と同じ基準（`frontend/src/components/agencyDirectory.ts` の `hasStopped`）で更新が続いている事業者の数です。まとめるのは `frontend/src/pages/landing/welcomeFacts.ts` です。その下に、一覧の時点（日本時間）、更新が止まっている事業者の数、観測日のない事業者の数をそれぞれ一文で添え、件数だけが単独で示されることはありません。
- **定時の既定値**（`frontend/src/api/onTimeDefault.json`）：既定の数値すべてが使う定時の幅です。リクエストが要らないので、事業者一覧を読めないときにも表示されます。そのとき事業者の数字は、ゼロと示さずに省きます。
- **アプリの設定**（`GET /api/config`）：現在の算出方法の版（`method_version`）。

ページにフィクスチャの値はなく、動くものもありません。

## 画面ごとに答えること

画面ごとに一行で、その画面が答える問いを示します。事業者ごとの画面は、読者が最後に選んだ事業者（`readLastAgency`）が事業者一覧にまだあるか、事業者が一つしかなければその事業者で開き、そうでなければ事業者を選ぶ `/` を開きます。停留所と路線軸はすべての事業者にまたがるので、`/places` と `/corridors` へ直接リンクします。スナップショットは名前だけを示してリンクしません。スナップショットは、保存する数値の画面から開くものだからです。

## 数字のつくり方

三つの段階（収集、照合、公開）で、観測とは何かを示します。フィードが停留所ごとに最後に配信した遅延の予測値を時刻表と突き合わせたもので、通過の観測値ではありません。その下に、既定の定時の文（`onTimeSentence`）、`GET /api/config` から読む現在の算出方法の版（`method_version`。サーバーが送らないときは省く）、読者の言語の算出方法と訂正方針へのリンクがあります。

## このページへ戻る道

- **ログアウト**（`AccountPage` と、`SidebarUserMenu.tsx` のユーザーメニュー）は `/welcome` を再読み込みして開きます。
- **レールの「その他」の節**（および、それを共有するモバイルの「その他」シート）の「このアプリについて」が `/welcome` へリンクします。
- **ログインカードのワードマーク**が `/welcome` へリンクします。

## ここへ送られる場合

訪問者をここへ送るガードはありません。ここへ来るのは、ログアウトと上記のリンクだけです。アプリのシェルは、ログイン済みかどうかにかかわらずすべての訪問者に描画され、セッションや設定を待つガードもありません。共有されたリンクは、誰にとっても同じ画面で開きます。ログインしていない訪問者が `/` で受ける着地の判断は、誰にとっても同じです（`OnboardingGate`）。事業者の選択画面は、ログインが要らないことを伝え、このページへ戻るリンクを持ちます。

ガードは二つ残っており、どちらもログインしていない訪問者を `/login?next=<path+query+fragment>` へ送るので、ログインすれば求めたページに戻れます。

- `/admin/*` の `RequireAdmin`（`frontend/src/components/RequireAdmin.tsx`）。ログイン済みで管理者でない人は `/` へ移動します。
- アカウントページ `/me`。

API が `401 {"detail": "auth required"}` で拒否したリクエスト（開いたままのタブで期限が切れたセッション）は、セッションを再取得し（`frontend/src/api/authExpiry.ts`）、これらのガードが新しい値で改めて判断します。

セッションの確認そのもの、`GET /api/me` は、ログインしていない呼び出し元に `200` と `null` の本文を返すので、拒否されたリクエストをログに残すページはありません。`fetchMe`（`frontend/src/api/auth.ts`）は `null`（または `401`）をログインしていない状態として読みます。それ以外の `/api/me/*` のルートは、ログインしていない呼び出し元を拒否します。

## 主なファイル

| ファイル | 役割 |
|---|---|
| `frontend/src/pages/LandingPage.tsx` | ページのシェル：数字と CTA のあるヒーロー、画面の一覧、数字のつくり方、フッター |
| `frontend/src/pages/LandingPage.css` | ページ固有のスタイルのすべて。`global.css` のトークンを再利用 |
| `frontend/src/components/PublicTopBar.tsx` | ウェルカムページの上に置くトップバー |
| `frontend/src/pages/landing/welcomeFacts.ts` | 事業者一覧をページの数字にまとめ、定時の幅を文にする |
| `frontend/src/pages/landing/CtaLink.tsx` | CTA のリンクと、セッションに応じた文言 |
| `frontend/src/api/authExpiry.ts` | 認証が必要という 401 でセッションを再取得する |

## i18n

ページ固有の文字列は `landing.*`（`frontend/src/i18n/locales/{ja,en}.json`）にあります。`landing.subtitle`、`landing.lead`、`landing.facts.*`、`landing.screens.*`、`landing.method.*`、CTA の `landing.hero.*`、そして `landing.footer.*` です。トップバーの二つの文字列は `public_bar.*` です。アプリのほかの部分にすでにある文字列は、複製せず再利用します。見出しの `nav.about`、画面名の `nav.*`、定時の区分の `definitionMeta.preset.*`、ブランドの `header.app_title` です。

## 手動での確認方法

1. SSO を設定した状態でログアウトし、`/welcome` を開きます。「ダッシュボードを見る（ログイン不要）」がヒーローにだけ表示され、ヒーローにログインの案内もリンクもないことを確認します。
2. ログアウトした状態で、`/agencies/1/routes?routes=12&sort=on_time` のようなディープリンクを開きます。`/login` や `/welcome` を経由せず、その URL のまま、その画面が開くことを確認します。
3. 管理者としてログインし、レールの「このアプリについて」を選びます。「ダッシュボードを開く」が表示された `/welcome` が開くことを確認します。
4. アカウントページからログアウトします。`/welcome` が開くことを確認します。
5. 事業者が保存された状態で `/welcome` を開き、画面の一覧の「路線」を選びます。その事業者の路線タブが開くことを確認します。トップバーの「事業者を選ぶ」を選んでから戻り、もう一度「路線」を選びます。`/` が開くことを確認します。
6. 幅 360px のビューポートで、両方の言語について確認します。横スクロールがなく、トップバーのどの操作も高さが 44px 以上あることを確認します。
7. 自動テストでの確認：`frontend/src/pages/LandingPage.test.tsx`、`frontend/src/pages/LandingPage.css.test.ts`、`frontend/src/pages/landing/welcomeFacts.test.ts`、`frontend/src/components/PublicTopBar.test.tsx`、`frontend/src/components/PublicTopBar.css.test.ts`、`frontend/src/pages/AccountPage.test.tsx`、`frontend/src/pages/LoginPage.test.tsx`、`frontend/src/components/Sidebar.test.tsx`、`frontend/src/components/OnboardingGate.test.tsx`、`frontend/src/main.readerAccess.test.tsx`、`frontend/src/api/authExpiry.test.ts`、`tests/api/test_app_meta.py`。
