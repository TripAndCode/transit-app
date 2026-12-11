# ウェルカムページ（`/welcome`）

[English](welcome-page.md) | 日本語

公開のランディングページです。`<App />` の外（`frontend/src/main.tsx`）で描画されるので、ビューポート全体を自分で使います。CTA の判断は一か所（`frontend/src/pages/landing/useCtaKind.ts`）にあり、ヘッダーのボタンとヒーローの主要 CTA の両方を決めます。どちらも行き先はダッシュボード（`/`）で、誰でも開けます。セッションによって変わるのは文言だけです。

- **ログイン済み：**「ダッシュボードを開く」（`landing.hero.open_dashboard`）。
- **それ以外の人（セッションの読み込み中を含む）：**「ダッシュボードを見る（ログイン不要）」（`landing.hero.view_dashboard`）。ページは読者にそれ以外を求めません。ログインはサイトの管理者のためのものなので、ヒーローにログインの案内はありません。

幅 720px 未満では、ヒーローの CTA が最初の画面に入るため、ヘッダーはその CTA の複製を隠します。

ログイン済みの利用者もこのページを開けます。

## 数値はすべてラベル付きのサンプルで、ライブの値ではない

このページは `docs/features/audience.md` が挙げる読者に向けて書かれています。交通やデータに関心があり、全国のフィードを比べ、遅延のパターンを掘り下げる人です。製品が見せるものを順に案内します。全国のリアルタイム観測所、並べて比べるフィード、概況から路線、時間、要因へたどる一つの数値、停留所ごとに再生するバスタウンの一日、そしてすべての数値の裏にある計算方法です。描くのは `frontend/src/pages/landing/welcomeSample.ts` の静的なフィクスチャのデータだけです。`/welcome` は数値のために API を呼びません。そのためログインしていない訪問者に、実在する事業者の数値が見えることはありません。数値、表、グラフ、地図のすべてに「サンプルデータ」のラベル（`SampleTag`）が見える形で付き、ライブではなく例示として読めます。大きな二つの数値であるステータスバーと掘り下げの例には、より強い文言の `landing.sample_label`、サンプル（架空の値）を使います。

遅延とは何かも、アプリと同じ言い方で示します。フィードが各停留所について最後に報告した遅延で、実測の出発ではなく予測です。掘り下げの例は、実際の数値がすべて添える根拠の行（定義、期間、観測数）で締めくくり、フィードの表は、定時の定義の上に期間と観測数を示します。表はフィードを順位付けせずに比べ、ページに評価のアルファベットはありません。評価は管理者ページにだけあります。

ページから実在の行き先へ出るリンクは一つだけで、バスタウンの節の CTA（`BusTownTeaser.tsx`）です。ログインしているかどうかにかかわらず、訪問者が最後に選んだ事業者（`readLastAgency`）のバスタウンへ直接移動し、まだ保存されていなければ選ぶために `/` へ移動します（`busTownLink.ts`）。このページのそれ以外のリンク（ヘッダーのナビ、三枚の「誰のためか」カード、各節のページ内リンク）は、同じページのアンカー（`#observatory`、`#explore`、`#bus-town`、`#method`）を指し、製品にない行き先を指すことはありません。

## 動きは一つの操作で止まる

ヒーローの観測所のステージ、バスタウンのミニ地図、方法の節のフロー表示は、それぞれ小さな CSS アニメーション（呼吸する都市の点、動線に沿って走るバス、三つのパイプラインの段階を進むパルス）を繰り返します。アニメーションは `@media (prefers-reduced-motion: no-preference)` の中でだけ宣言するので、動きを減らすよう求めた訪問者には届きません。ヘッダーに見える形である一つの切り替え（`PauseToggle.tsx`）が、それらすべてを一度に止めます。`.landing-shell.is-paused *, ::before, ::after { animation-play-state: paused }` によるもので、動きの軽減がすでに有効かどうかにかかわらず適用される唯一の上書きです。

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
| `frontend/src/pages/LandingPage.tsx` | ページのシェル：ヘッダー、節の順序、フッター |
| `frontend/src/pages/LandingPage.css` | ページ固有のスタイルのすべて。`global.css` のトークンを再利用 |
| `frontend/src/pages/landing/useCtaKind.ts` | 一つの CTA の判断。ヘッダーとヒーローで共有 |
| `frontend/src/pages/landing/CtaLink.tsx` | その CTA を描画する。両方の場所で使用 |
| `frontend/src/pages/landing/WelcomeHero.tsx` | 見出し、リード文、CTA、観測所のステージ |
| `frontend/src/pages/landing/ObservatoryStage.tsx` | ヒーローの、暗い点描の日本地図 |
| `frontend/src/pages/landing/StatusBar.tsx` | ヒーロー下のフィクスチャの数値（監視中のフィード、今日観測した便、応答しているフィード） |
| `frontend/src/pages/landing/AudienceCards.tsx` | 「誰のためか」：下の節への三つのページ内リンク |
| `frontend/src/pages/landing/FeedTable.tsx` | フィード比較のサンプル表：鮮度、観測カバレッジ、定時率 |
| `frontend/src/pages/landing/ExploreSection.tsx` | 一つのサンプルの数値を概況、路線、時間、要因へとたどり、根拠の行を添える |
| `frontend/src/pages/landing/MethodSteps.tsx` | 収集・照合・公開のパイプラインと、「隠さないこと」の一覧 |
| `frontend/src/pages/landing/BusTownTeaser.tsx` | バスタウンのミニ地図と、実在の行き先への唯一の CTA（`busTownLink.ts`） |
| `frontend/src/pages/landing/PauseToggle.tsx` | ページ唯一の動きの操作 |
| `frontend/src/pages/landing/welcomeSample.ts` | ページが描く静的なフィクスチャの値のすべて |
| `frontend/src/pages/landing/severityStyle.ts` | フィクスチャの区分を、アプリ共通の遅延の重さの階調に対応付ける |
| `frontend/src/api/authExpiry.ts` | 認証が必要という 401 でセッションを再取得する |

## i18n

ページの表示文字列はすべて `landing.*`（`frontend/src/i18n/locales/{ja,en}.json`）にあり、節ごとに一つの下位キーがあります（`landing.hero.*`、`landing.stage.*`、`landing.status.*`、`landing.doors.*`、`landing.observatory.*`、`landing.explore.*`、`landing.method.*`、`landing.bustown.*`、`landing.pause_toggle.*`、`landing.footer.*`、`landing.chips.*`）。ほかに、ヘッダーのページ内リンクのための `landing.nav.*` と、共通の「サンプルデータ」ラベルのための `landing.sample_tag` があります。アプリのほかの部分にすでにある三つの文字列は、複製せず再利用します。ブランドの `header.app_title` と `header.app_tagline`、バスタウンのナビリンクと CTA の `nav.bus-town` です。

## 手動での確認方法

1. SSO を設定した状態でログアウトし、`/welcome` を開きます。ヘッダーとヒーローに「ダッシュボードを見る（ログイン不要）」が表示され、ヒーローにログインの案内もリンクもないことを確認します。
2. ログアウトした状態で、`/agencies/1/routes?routes=12&sort=on_time` のようなディープリンクを開きます。`/login` や `/welcome` を経由せず、その URL のまま、その画面が開くことを確認します。
3. 管理者としてログインし、レールの「このアプリについて」を選びます。「ダッシュボードを開く」が表示された `/welcome` が開くことを確認します。
4. アカウントページからログアウトします。`/welcome` が開くことを確認します。
5. ヘッダーの一時停止の切り替えを押します。ページ上のすべての繰り返しアニメーション（ステージの点、バスタウンのマーカー、方法のフローのパルス）がその場で止まり、もう一度押すと切り替えが再生に戻ることを確認します。
6. 幅 360px のビューポートで、両方の言語について確認します。横スクロールがなく、一時停止の切り替えがブランドの横にアイコンで表示され、CTA がヒーローにだけあることを確認します。
7. バスタウンの節のボタンを押します。最後に選んだ事業者が保存されていればその事業者のバスタウンのタブへ、なければ選ぶために `/` へ移動します。ログインしているかどうかは関係ありません。
8. 自動テストでの確認：`frontend/src/pages/LandingPage.test.tsx`、`frontend/src/pages/LandingPage.css.test.ts`、`frontend/src/pages/landing/busTownLink.test.ts`、`frontend/src/pages/landing/severityStyle.test.ts`、`frontend/src/pages/AccountPage.test.tsx`、`frontend/src/pages/LoginPage.test.tsx`、`frontend/src/components/Sidebar.test.tsx`、`frontend/src/components/OnboardingGate.test.tsx`、`frontend/src/main.readerAccess.test.tsx`、`frontend/src/api/authExpiry.test.ts`。
