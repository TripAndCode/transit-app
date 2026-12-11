# 管理コントロールルーム

[English](admin-control-room.md) | 日本語

`/admin/*` の React ルート（`RequireAdmin` で保護）と、その裏にある `/api/admin/*` のバックエンドです。このファイル自体も、アプリ内で `GET /api/admin/architecture/docs/admin-control-room` が配信し、`GET /api/admin/architecture/docs` が一覧に載せます。どちらもリクエストのたびに `docs/features/*.md` を読むので、このファイルを変更しても再起動は要りません。一覧に載るのは英語版の文書だけです。`*.ja.md` の翻訳が単独で一覧に載ることはなく、日本語でのリクエストには、翻訳があればその翻訳を返します。タイトルの下にある言語切り替えの行は、配信の前に取り除きます。

## ボード

ルート: `/admin`（`/admin` 配下のインデックスルート）。`AdminBoardPage` が担当し、実行タイムライン（`RunTimeline`）も別ページにせず、同じページに表示します。

エンドポイント: `GET /api/admin/board`。収集状況のタイルと鮮度ヒートマップのために `agencies`、`agg_meta`、`agg_feed_health` を読み、その日の実行タイムラインのために `pipeline_runs` を読みます。これらのテーブルのどれかが存在しない、または読めない場合、その部分は空になります（エラーにはせず、各パネルが個別に縮退します）。ヒートマップの行には、リアルタイムフィードの `upstream_host`（`api.admin_board.upstream_host`）が付き、それでまとまって届きます。ページはホストごとに 1 つのグループを描くので、同じベンダーのホストを共有する事業者は 1 つのブロックにまとまります。複数の事業者が使うホストで、その全事業者の最新の日が欠けている場合は、そのホストの欠落として 1 回だけ示します。

遅延の警告は `pipeline.health.aggregate_freshness` から来ます。これは `GET /api/admin/ops` が読むのと同じチェックなので、ボードと運用状況は、遅れている事業者として常に同じ事業者を挙げます。一度も分析されていない事業者は、警告を 1 つにまとめます。遅延は日単位でしか動かず、ページは数秒ごとにポーリングするため、ボードはこの結果をプロセスごとに数分間保持します。運用状況はその都度読みます。

3 つの運用コレクター（`github`、`oracle_crawler`、`r2`。`scripts/ops_status_page.py` で実行）は、リクエストの経路の外にあるワーカースレッドで、実時間の予算の範囲内で動きます。`github` はデータベースではなく、`OPS_STATUS_REPO` が示すパスの git のチェックアウトを読みます（`docs/operations.md` と `.env.example` を参照）。

`POST /api/admin/runs` は手動の実行を起動し、`pipeline_runs` に書き込みます（`api/admin_runs.py` を参照）。

見出し指標の読み元である `agg_route_daily_dist` をまるごと再構築する分析の実行は、再構築の前後で、その事業者の見出し指標を保持します。再構築が必要になるのは、その方法のバージョンやフィンガープリントが動いたとき（このテーブルの `METHOD_VERSIONS` を上げたあとの `make analyze-all`、または `FULL=1`）です。保持するのは、協議会向け報告の定時率と平均遅延で、既定の定時の定義のもと、実行の開始時にその事業者が構築済みだったサービス日を対象にします。実行の行がこれを持ち（`pipeline_runs.rebuild_headline`）、バーのツールチップに表示し、タイムラインの下の一覧が、その日の該当する実行を示します。どの実行が対象で、なぜその日付なのかは、`pipeline/rebuild_headline.py` が定めます。

アラートセンター: すべての管理ページのヘッダーにはベル（`AlertCenter`）があり、同じボードのスナップショットを読んで、未読の件数と、レベル別にまとめたアラートのポップオーバーを示します。`/admin` では専用のポーリングを追加しません（ボードのページがポーリングします）。それ以外のページでは、エンドポイントを 1 分ごとにポーリングします。アラートの確認済みは、すべての管理者とすべての端末で共有されます。`POST /api/admin/board/alerts/{key}/ack` が、それを `admin_alert_acks` に 7 日間保存して、`board_alert.ack` として監査します。ボードは、各アラートの `key`（`api.admin_board.alert_key`。レベル、コード、パラメータ、リンクから作ります）と、確認済みかどうか（`acked`）を返します。数値が変わったアラート（遅れが 1 日増えた、件数が動いたなど）は新しい key を持つので、新しいアラートとして表示されます。

## 事業者の状態と診断ドロワー

ルート: `/admin/agencies`。`AdminAgenciesPage`、`AgencyDiagnosticsDrawer`、`AgencyRuns`（段階のセル、ステップの連鎖、実行のカード）が担当します。

エンドポイント:
- `GET /api/admin/agencies` — 論理削除済みも含め、すべての事業者を返します（一覧用）。
- `POST /api/agencies` と `PATCH /api/agencies/{agency_id}` — 追加と編集のフォームです（管理者のみ、CSRF 検査あり、`agency.created` と `agency.updated` として監査）。`alerts_url` は、事業者の任意の GTFS-RT サービスアラートのフィードで、サーバーが取得するため、`feed_url` と同じ SSRF のガード（`pipeline.url_guard.validate_feed_url`）を通ります。通らないリクエストは 422 です。空にすると消えます。これを持つのはこの管理者向けの形だけで、公開の事業者一覧には含まれません。そこから何を読むかは [annotations.ja.md](annotations.ja.md#サービスアラート)にあります。
- `DELETE /api/agencies/{agency_id}` と `POST /api/agencies/{agency_id}/restore` — 無効化と復元です（管理者のみ、CSRF 検査あり、`agency.deleted` と `agency.restored` として監査）。無効化は `deleted_at` を設定する論理削除で、どちらも冪等です。
- `GET /api/admin/agencies/health` — 全事業者の状態の列に加えて、各事業者の時刻表の読み込み日、実行中のジョブの有無、運用者の最新の実行をステップごとに示したもの（`latest_run`）を返します。ページは、運用者の実行が進行中の間は 3 秒ごと、別のジョブ（多くは cron の巡回）だけが事業者を占有している間は 30 秒ごとにポーリングし、それ以外ではまったくポーリングしません。
- `GET /api/admin/agencies/{agency_id}/diagnostics` — ドロワーのすべての内容をまとめて返します。鮮度、RT フィールドのカバレッジ、月次フィード品質のスコアカード、静的データのバージョンのタイムライン、クランプの履歴、気象観測所、運用者が編集する 2 つの方針テーブルです。
- `PATCH /api/admin/agencies/{agency_id}/standards` と `PATCH /api/admin/agencies/{agency_id}/weights` — 方針テーブルを編集します。基準の指標は `ewt_sec`、`vehicle_km_delivered_pct`、`on_time_pct`、`service_delivered_pct` のいずれかで、後ろの 2 つは 0〜100 のパーセンテージを取ります。
- `POST /api/admin/agencies/{agency_id}/probe` — オンデマンドの RT カバレッジの調査です。
- `POST /api/admin/agencies/{agency_id}/reanalyze` — 1 事業者の ingest と分析の再実行です。
- `POST /api/admin/agencies/{agency_id}/refresh-static` — `gtfs_pipeline.py refresh-static` の裏にある関数 `refresh_static` を通じて、事業者の時刻表（静的 GTFS）を読み込み直します。
- `POST /api/admin/agencies/{agency_id}/update` — 時刻表の読み込み直しに続けて ingest と分析を行う、1 つのバックグラウンドジョブです。最初に失敗したステップで止まります。追加フォームの「保存してセットアップ」は、保存したあとにこのジョブを起動します。

3 つの実行の操作は、それぞれ上位の `pipeline_runs` の行（`ingest`、`static`、`update`）を開き、各ステップの行をその下に登録します（`parent_run_id`）。時刻表のステップは、zip を読み込んだときは `ok`、取得元に新しいものがなかったときは `unchanged`、取得元から取得できなかったとき（HTTP エラー、ネットワークエラー、有効な http(s) の URL でない、またはガードが拒否した URL、時刻表へのリンクがない索引ページ、zip でないダウンロード）は `error` で閉じ、その理由を実行のカードに示します。読み込み日を動かすのは `ok` だけです。いずれかのジョブがその事業者に取り組んでいる間、無効な事業者に対して、そして（2 つの時刻表の操作では）静的 URL や静的の戦略がない事業者に対して、各操作は 409 を返します。ボードの `POST /api/admin/runs` も、1 事業者に絞ったときは同じガードを通ります。

「新しいものがない」とは、その戦略の変更マニフェスト（`raw_archives_static/<agency_id>/_manifest.json`。最後に読み込んだ zip の sha256 と、`direct_url` の場合は条件付き GET が送る ETag と Last-Modified）に記録された、最後に読み込んだ zip より新しいものがない、という意味です。このファイルは、データベースの復元の後や、事業者の静的データの行を消去したあとに、時刻表のテーブルより長く残ることがあります。そのため、時刻表が読み込まれていない事業者の読み込み直しでは、マニフェストを脇へ退けて、取得元が提供するものを読み込みます。それでも何も読み込まれなかった場合、つまり取得元が zip を送らなかった、または操作のあとで事業者の静的 URL や戦略が消された場合、ステップは `unchanged` ではなく `error` で閉じ、連鎖した更新はそこで止まります。更新が時刻表のステップを最初に実行するのは、`static_join` の事業者の ingest ステップが、時刻表が読み込まれていない間は、実行すべきステップとして時刻表を挙げて `error` で閉じるからです。再分析の操作と、ボードからの ingest の実行には、時刻表のステップがないので、そのような事業者ではこのエラーを記録します。時刻表がある事業者については、`gtfs_pipeline.py refresh-static --force`（1 事業者なら `--agency-id <id>`、付けなければ設定済みのすべて）が、同じやり方で読み込み直します。マイグレーションが静的テーブルに加えた列のように、ローダーが導出する列を、取得元が変わっていない時刻表に反映させるには、この方法を使います。ページのボタンには、そのようなオプションはありません。

読むテーブル: `agencies`、`agg_meta`、`agg_route_daily`、`pipeline_runs`、`rt_field_coverage_probes`、`agg_feed_health`、`feed_quality_monthly`、`static_trips`、`static_calendar`、`static_calendar_dates`、`agg_static_version_summary`、`agency_weather_stations`、`route_performance_standards`、`ridership_weights`。2 つのエディターは `route_performance_standards` と `ridership_weights` に書き込みます。書き込みはすべて、加えて `admin_audit` にも記録されます。

### フィード品質のスコアカード

ドロワーの月次フィード品質の節は、事業者と月ごとに分析が更新する `feed_quality_monthly` を読みます（`pipeline/feed_quality.py`。各数値の定義は `DELAY_ANALYSIS.md`）。最新の月は全体を示し、その日数と、運行回と停留所のイベントを数えた最後の日を併記します。続いて直近 6 か月について、報告された運行回、停留所のイベント、メッセージの経過時間の中央値、あり得ない値の割合、等級を、新しい月から順に示します。欠けた数値は、0 ではなく、理由を添えたダッシュで表示します。報告された運行回とあり得ない値の割合は、同じ日々についての、事業者ボード自身の数値です。

最新の月の数値には、取得した時点でメッセージが 65 秒より古かったポーリングの割合が含まれます。その上には月の A〜F の等級があり、満たさなかった各基準と、その基準で判定に使った数値（フィールドのカバレッジでは、不足した各フィールド。`grade_failing_fields` から）を示します。等級のない月については、数値が欠けている各基準と、その理由を示します。診断のエンドポイントは、保存された数値を読む際に等級を計算します（`pipeline/feed_quality_grade.py`）。閾値は `docs/methodology.md` にあります。等級を返す他のエンドポイントはありません。他のルートの宣言された `response_model` のスキーマに等級があるか、そのルートが管理者を必須としなくなると、`tests/unit/test_agency_feed_quality.py` が失敗します。

他の数値の下で、最新の月は、毎日の GTFS-RT バリデータの件数を示します。月の期間のうち検証した日数、バリデータが実行できなかった日数、そして発生した各ルールとその件数、ポーリング数、日数です。検証した日が 1 日もない月は、「所見なし」ではなく「未検証」と表示します。これらの件数は記録するだけで、等級付けはしません。出どころは `rt_validation_daily` で、ML ストアの取り込みが埋めます（`docs/features/ml-forecast.md`）。

その後に、ポーリングの成功率、フィードの停止時間（分）とそのうち最長のもの、そしてコレクターの停止時間（分）が続きます。コレクターの停止時間には「こちら側」の表示を付けて、運用者が当方の停止に責任を負うと読まれないようにしています。6 か月の推移は、この 3 つすべてを含みます。いずれも等級付けはしません。定義は `docs/methodology.md` にあります（`pipeline/poll_outages.py`）。

### RT フィールドのカバレッジの判定

ドロワーの RT フィールドの診断は、`rt_field_coverage_probes` にある事業者の判定を示します。運行率、滞留と走行、ダイヤ適合、運行間隔の質は、RT 任意のフィールドを、完全で、期限が切れておらず、確認済みの判定がある事業者についてだけ読みます。期限切れの判定は、判定がないものとして扱います。判定を書き込む経路は 3 つで、いずれも同じ閾値で `record_field_coverage_probe` を通ります。

- ドロワーの調査ボタン（`POST .../probe`）
- 手で実行する `scripts/probe_rt_field_coverage.py --record`
- `pipeline/rt_coverage_reprobe.py` の毎日の更新

更新の対象は、有効な `static_join` の事業者のうち、判定がない、一部だけある、期限が切れている、期限まで 14 日以内である、または 20 時間以上前の調査で否定されたものです。範囲を絞らない `POST /internal/cron/ingest` の巡回の最後の処理として（天気の処理と同様に、ロックを解放した後に）、また `gtfs_pipeline.py reprobe_rt_coverage`（`make reprobe-rt-coverage`）として実行します。調査するのは、各事業者の現地のサービス時間帯（07:00〜20:00）の中だけで、stop_time_updates が 20 件に満たないポーリングからは何も記録しません。それほど小さなポーリングでは、更新の半分に到着が載ることがあり、`arr_delay` を否定するように読めてしまうからです。書き込まれた判定は 180 日間信頼されます。調査の対象がない場合や、時間帯が閉じている場合は何もせず、実行の行も書き込まないので、サービス時間中に 1 回のトリガーが必要です。午前の遅めの時刻が、すべての事業者のフィードに合います。

調査した各事業者には、`pipeline_runs` に `probe` の行が付き、ボードでは専用のレーンとして描かれます。その行数は、そのポーリングの stop_time_updates です。その行がどう閉じるかの正式な一覧は、`pipeline/rt_coverage_reprobe.py` のモジュールの docstring にあります。判定を書き込んだときは `ok`、ポーリングが薄すぎた、または調査の途中でフィードの向き先が変わったときは `skipped`、フィードを取得できなかった、GTFS-RT のフィードでなかった、または判定を書き込めなかったときは `error` です。エラーページや、空または途切れた本文は、フィードではないものとして扱います（`pipeline/strategies/_pb.py` の `is_feed_message` が、何も走っていないフィードとの違いを判断します）。ある事業者の失敗が、次の事業者や巡回全体を止めることはありません。

否定された判定は、トリガーが何度起動しても 1 日 1 回だけ再確認します。何も書き込まなかったそれ以外の試行（薄いポーリング、壊れたフィード）は、間隔をあけて再試行します。最新の `probe` の行が 3 時間以内に始まっている事業者は、その行の status にかかわらず飛ばします。そのため、1 日中起動するトリガーなら、苦戦しているフィードを、サービス時間帯の中で数回再試行し、07:00 に薄すぎたフィードも、同じ日の後で再び試します。1 日 1 回のトリガーでは、この間隔に当たりません。マイグレーション 0082 がまだ適用されていないデータベースには `probe` の行がないので、間隔もありません。実行の行は、マイグレーションを適用するまで失われますが、判定は書き込まれます。

## ユーザー管理（一括操作とドロワー）

ルート: `/admin/users`（一覧）と `/admin/users/:uid`（ネストしたルートで重ねて表示するドロワー。単独のページではありません）。`AdminUsersPage` と `AdminUserDetailPage` が担当します。

エンドポイント:
- `GET /api/admin/users` — 絞り込み、ページ分けした一覧です。
- `GET /api/admin/users/{uid}` — 1 人のユーザーの詳細です（ドロワー用）。
- `PATCH /api/admin/users/bulk` — 複数のユーザーの役割、停止、承認を一度に行います。
- `PATCH /api/admin/users/{uid}` と `DELETE /api/admin/users/{uid}` — 1 人のユーザーの編集と削除です。
- `GET /api/admin/users/{uid}/sessions` と `DELETE /api/admin/users/{uid}/sessions/{sid_prefix}` — 有効なセッションの一覧と取り消しです。セッションは、表示しても安全なハッシュの接頭辞で識別します。

読み書きするテーブル: `users`、`sessions`（停止と削除のとき、および 1 件ずつ取り消されます）、`oauth_identities`、`ask_conversations`（削除のときに消えます）。変更はすべて `admin_audit` に記録します。

ログインできるのは管理者だけで、招待はありません。管理者とは、`ADMIN_EMAILS` に挙げたアドレスで、最初の OAuth ログインのときに作成または昇格されるもの、または緊急用のローカルアカウント（`DEFAULT_ADMIN_USERNAME` / `DEFAULT_ADMIN_PASSWORD`）です。ここで管理者にした既存のアカウントも、ログインできます。それ以外の OAuth の識別情報は、何も書き込む前に `not_admin` で拒否します。

`DELETE /api/admin/users/{uid}` は論理削除です。行を匿名化し、`users.deleted_at` を設定し、そのユーザーの `ask_conversations`（調査ノートの調査）を削除します。削除は `ask_conversation_messages` にも連鎖します。削除済みのユーザーは終端の状態です。それを含む単独または一括の PATCH、または 2 回目の DELETE は、いずれも 409 を返します。一覧とドロワーは、その行に「削除済」と表示し、再開の操作は出しません。

ドロワーの「利用状況（直近30日）」の節は、`GET /api/admin/users/{uid}/activity?days=30`（`days` は 1〜365）を読みます。ルートのテンプレートと事業者ごとの、リクエスト数とエラー数を、`user_activity_daily` から合計したものです。`UsageCountMiddleware`（`api/middleware/usage.py`）は、ルートに一致して終了した `/api/` のリクエストをすべて数えます。ただし、ログインの流れ、`/api/config`、自分が誰かを問い合わせる読み取り（`GET`/`HEAD` の `/api/me`）、一致したルートが扱わないメソッド（405）は除きます。セッションのあるユーザーはここに入ります（`api/activity.py`、30 秒ごとにフラッシュ）。保存するのはルートのテンプレートと日だけで、生のパス、クエリの文字列、それより細かい時刻は保存しません。

## 運用状況

ルート: `/admin/ops`。`AdminOpsPage` が担当します。

エンドポイント: `GET /api/admin/ops` — 読み取り専用の健全性のスナップショットで、3 つのサブチェックがあり、それぞれ個別に縮退します（レスポンスは 200 のままで、ページはそのチェックを正常ではなく「不明」と示します）。
- マイグレーションの状態（`pipeline.health.migration_status`）: ディスク上のマイグレーションのファイルを `schema_migrations` と照らし、最新の適用済みバージョンと、未適用の件数を示します。
- 集計の鮮度（`pipeline.health.aggregate_freshness`。その都度読み、ボードの遅延の警告も同じチェックから来ます）: 有効な事業者ごとに、最後の分析の時刻（`agg_meta`）、ClickHouse の `updates` で完了した最新の日、`agg_route_daily` の最新の日付がその日からどれだけ遅れているかと、それで遅延と判定されるか、直近のクランプ率（`agg_feed_health`）です。
- 最後のデプロイ（`pipeline.deploys.latest_deploy`）: `deploys` の最新の行で、`gtfs_pipeline.py schema-up` が、リリースのスキーマを上げたあとに書き込みます。行には、イメージを作ったコミット（`GIT_SHA`、なければ `RAILWAY_GIT_COMMIT_SHA`。どちらもコミットのハッシュを持たないときは NULL）と、その実行が適用したマイグレーションが入ります。同じコミットで何も適用しない再実行は行を追加しないので、再起動がリリースとして数えられることはありません。`deploys_ok` は、「まだ記録がない」（null、true）と、検索の失敗（null、false）を区別します。`scripts/dev_upgrade.py` が実行する `make migrate` は何も記録せず、記録するのは `schema-up` だけです。

ページは、マイグレーションと鮮度のチェックの状態の帯を示し、その下に最後のデプロイの行（スキーマのステップを実行した時刻、GitHub の `main` との比較ビューへのリンクが付いたコミット — そこにはその後にマージされたものが並びます — 、適用したマイグレーションの数）を置きます。続いて、事業者ごとの表（事業者、最終分析、鮮度、データの最新日、あり得ない値の割合）を示します。

## アーキテクチャ

ルート: `/admin/architecture`。`AdminArchitecturePage` が担当します。

ページは、`AGENTS.md` の「Architecture pointers」の Mermaid のデータフロー図（その節に手作業で合わせており、そこから導出されるものはありません）と、`docs/features/*.md` の索引、およびその横に描画した選択中の文書を示します。

エンドポイント:
- `GET /api/admin/architecture/docs` — `docs/features/*.md` の各ファイルのスラッグと `# Title` を、ファイル名順で返します。HTML コメントや空白だけのファイルは除きます。
- `GET /api/admin/architecture/docs/{slug}` — 1 つの文書の生の Markdown を返します。形式が不正なスラッグ、そのディレクトリの外へ解決されるスラッグ、存在しないファイル、コメントだけのファイルは、いずれも 404 です。

どちらもリクエストのたびにファイルシステムを読み、データベースには触れません。

## 監査ログ

ルート: `/admin/audit`。`AdminAuditPage` が担当します。

エンドポイント: `GET /api/admin/audit` — カーソルでページ分けする、絞り込める 1 本のタイムラインで、`admin_audit`（この画面全体にわたる管理者の変更すべて。`api.admin_audit.record_admin_action` で書き込む）と、`login_events` のログインとログイン失敗の行（`login.ok` と `login.fail` に対応づけ）を統合します。管理者の変更は `admin_audit` に直接記録します。`login_events` のほかの種類（ユーザー自身のログアウト、アカウントの作成、シードや `ADMIN_EMAILS` による役割の付与）は、このタイムラインに含めません。

## 機能フラグ

ルート: `/admin/flags`。`AdminFlagsPage` が担当します。

エンドポイント:
- `GET /api/admin/flags` — 登録済みのすべてのフラグを、解決した形（値、ソース、環境変数の既定値、上書きの出どころ）で返します。
- `PATCH /api/admin/flags/{key}` — このフラグの DB の上書きを設定または置き換えます。`reason` は必須です。
- `DELETE /api/admin/flags/{key}` — このフラグの DB の上書きを消して、環境変数による解決に戻します（デプロイ自身の設定に戻す、ページ上の方法）。冪等で、上書きの行がないフラグでも、何も変えずに成功します。登録されていないキーは、どちらの書き込みでも 404 です。

テーブル: `feature_flags` を読み書きします（上書きしたキーごとに 1 行。PATCH で upsert し、解除で削除します。履歴はなく、キーごとに最新の理由、実行者、時刻だけを持ちます）。PATCH はすべて `admin_audit` に記録し（`flag.set`）、行を取り除いた解除は `flag.cleared` を記録します。どちらもフラグのキャッシュをすぐに無効にします。登録の一覧、優先順位、キャッシュの TTL は `pipeline/flags.py` を、キーの全一覧は `docs/operations.md` のキルスイッチの節を参照してください。

閲覧者向けのページを閉じるフラグはありません。それらはログインしなくても使えます。各管理ルートは自前の `require_admin` の依存関係を持ち、`tests/unit/test_admin_route_guard.py` が、`/api/admin/*` のすべてのルートがそれの背後にあることを保ちます。

## 乗継ぎペア

ルート: `/admin/transfers`。`AdminTransfersPage` が担当します。

エンドポイント:
- `GET /api/admin/transfer-pairs` — 無効なものも含め、すべてのペアを返します。
- `POST /api/admin/transfer-pairs` — ペアを作成します。`MAX_TRANSFER_PAIRS` を超えると 409 で拒否します。
- `PATCH /api/admin/transfer-pairs/{id}` — ペアの定義全体を置き換えます。
- `DELETE /api/admin/transfer-pairs/{id}` — ペアを削除します。

ペアは、両側それぞれについて、事業者、路線コード、任意の方向、その運行事業者自身の停留所の id を持ち、さらに両者の間の徒歩と、読み取る日種別を持ちます。両方の事業者が有効で、読み込み済みの時刻表に両方の路線とすべての停留所の id がなければ、書き込みは 422 で拒否します。事業者をまたいで場所を突き合わせることはしません。

テーブル: `transfer_pairs` を読み書きします。書き込みはすべて、独自のトランザクションで `admin_audit` に記録します（`transfer_pair.create`、`.update`、`.delete`。変更の前後の行つき）。「日種別・事業者の比較」の「乗継ぎ」のボードは、有効なペアを `/api/{agency_id}/transfer-pairs` から読みます（`api/routers/transfers.py`、`pipeline/reports/transfers.py`）。

## 路線軸

ルート: `/admin/corridors`。`AdminCorridorsPage` が担当します。

エンドポイント:
- `GET /api/admin/corridors` — 無効なものも含め、すべての路線軸を、いま読んだ地点つきで返します。
- `POST /api/admin/corridors` — 新しい路線軸を作成します。`MAX_CORRIDORS` を超えると 409 で拒否します。
- `PATCH /api/admin/corridors/{id}` — 既存の路線軸の定義全体を置き換えます。
- `DELETE /api/admin/corridors/{id}` — 指定した路線軸を削除します。

路線軸は、ページの場所検索で見つけた、2〜30 の重複しない場所を、順番どおりに持ちます。場所にいま停留所がない場合、書き込みはその場所を名指しして 422 で拒否します。フォームは、路線軸の場所を、いま読める形で編集します。そのため、再構築で動いた場所は、新しい id で保存されます（[corridors.ja.md](corridors.ja.md)）。

テーブル: `corridors` と `corridor_points` を読み書きします。書き込みはすべて、独自のトランザクションで `admin_audit` に記録します（`corridor.create`、`.update`、`.delete`。変更の前後の行つき）。路線軸（全事業者）の画面は、有効な路線軸を `/api/corridors` から読みます（`api/routers/corridors.py`、`pipeline/reports/corridors.py`）。

## 実証運行の評価

ルート: `/admin/experiments`。`AdminExperimentsPage` が担当します。

エンドポイント:
- `GET /api/admin/experiments` — 無効なものも含め、すべての実験を、その系統つきで返します。
- `POST /api/admin/experiments` — 実験を作成します。`MAX_EXPERIMENTS` を超えると 409 で拒否します。
- `PATCH /api/admin/experiments/{id}` — 実験の定義全体を置き換えます。
- `DELETE /api/admin/experiments/{id}` — 実験を削除します。

実験は、最長 365 日の期間（`api.range.MAX_RANGE_DAYS`）、7〜366 日の事前期間、任意の事後期間、少なくとも 1 つは対象にした 1〜20 の系統、そして任意の拠点の場所を持ちます。不明な運行事業者や、停留所のない拠点の場所は、それを名指しして 422 で書き込みを拒否します（[experiments.ja.md](experiments.ja.md)）。拠点を最後に書き込まれたとおりに指定する編集は、そのときに保持した停留所を保ちます。場所の再構築で場所の id が動いたあとも、それが有効に残ります。フォームが検索から拠点を選んだときに送る `refresh_hub` は、それらをもう一度読み直します。一覧と、すべての書き込みのレスポンスは、いまそれらの停留所を持つ場所を示し、フォームは、どの停留所もどの場所にも属さない拠点に印を付けます。

テーブル: `experiments`、`experiment_routes`、`experiment_hub_stops` を読み書きします。書き込みはすべて、独自のトランザクションで `admin_audit` に記録します（`experiment.create`、`.update`、`.delete`。その行と系統の、変更の前後つき）。論理削除された運行事業者の系統は、管理者が取り除けるように一覧に残りますが、それを名指す書き込みは拒否します。

## 乗降データ

ルート: `/admin/ridership`。`AdminRidershipPage` が担当します。

エンドポイント:
- `POST /api/admin/ridership/preview` — アップロードを解析し、取り込むと何が保存されるかを報告します。何も書き込みません。
- `POST /api/admin/ridership/imports` — 同じアップロードをもう一度解析し、その行を 1 件の取り込みとして保存します。
- `GET /api/admin/ridership/imports` — すべての取り込みを、新しい順に返します。
- `DELETE /api/admin/ridership/imports/{id}` — 取り込みと、その行を削除します。
- `GET /api/admin/ridership/imports/{id}/coverage` — ある取り込みによる、各系統のカバレッジです。

どちらの POST も、CSV を生の `text/csv` の本文として受け取り（読む前に大きさを制限します）、出どころ（`agency_id`、`source_kind`、`label`、`period_start`、`period_end`）をクエリパラメーターで受け取ります。ファイル全体の拒否、逆向きまたは 366 日を超える期間、不明な運行事業者は 422（大きさは 413）で、機械可読な `code` と、該当する `columns` を返し、ページがそれを閲覧者の言語で表示します。CSV の形式、保存される内容、k ≥ 10 の規則は [ridership.ja.md](ridership.ja.md)にあります。

テーブル: `ridership_imports` と `ridership_observations` を読み書きします。取り込みと削除は、それぞれ独自のトランザクションで `admin_audit` に記録します（`ridership.import`、`ridership.delete`。取り込みの出どころの行だけで、観測の行は含めません）。

## 注釈

専用のページはありません。管理者は、「時間」の推移グラフで日をクリックするか、そこで Enter または Space を押して、その日のメモ（`AnnotationNotePanel`）を開き、そこでメモを追加、編集、削除します（[annotations.ja.md](annotations.ja.md)）。

エンドポイント:
- `POST /api/admin/annotations` — `agency_id` のメモを作成します。
- `PATCH /api/admin/annotations/{id}` — メモの内容全体を置き換えます。事業者はそのままです。
- `DELETE /api/admin/annotations/{id}` — メモを削除します。

メモは、範囲（`agency`、または `route` で、系統のコードを `scope_id` に入れる）、最初と最後のサービス日、120 文字までのタイトルと 2,000 文字までの本文を持ちます。事業者が有効であること、日付が順序どおりであること、そして系統のメモでは、その系統がその事業者のものであることを満たさなければ、書き込みは 422 で拒否します。系統が事業者のものとは、読み込み済みの時刻表にあるか、直近 `ROUTE_OBSERVED_DAYS`（400）日の観測（`agg_route_daily`）にあることで、廃止された系統にもメモを付けられます。系統を保ったままの置き換えは、再検査しません。閲覧者は、すべてのメモを `GET /api/{agency_id}/annotations` から匿名で見られるので、メモに内部限定の内容を入れてはいけません。

テーブル: `annotations` を読み書きします。書き込みはすべて、独自のトランザクションで `admin_audit` に記録します（`annotation.create`、`.update`、`.delete`。変更の前後の行つき）。

## スナップショット

専用のページはありません。管理者は、協議会向け報告、路線一覧、または路線のページにある「書き出し」メニューから、または協議会向け報告を印刷することでスナップショットを取り、API で一覧と削除を行います（[snapshots.ja.md](snapshots.ja.md)）。

エンドポイント:
- `POST /api/admin/snapshots` — 指定した画面のレスポンスを、与えられた範囲について計算して保存し、id と、その `/s/{id}` のページを返します。
- `GET /api/admin/snapshots` — 新しい順に、ペイロードなしで返します。
- `DELETE /api/admin/snapshots/{id}` — 1 件を完全に削除します。

テーブル: `snapshots` を読み書きします。作成は `snapshot.create`、削除は `snapshot.delete` として `admin_audit` に記録し、どちらも画面、事業者、範囲、方法のバージョンを持ちますが、保存した数値は含めません。

## 成績表の発行

専用のページはありません。管理者は、「路線」の「成績表」から、その月の系統の成績表を発行または取り下げします（[route-report-card.ja.md](route-report-card.ja.md)）。

エンドポイント（`/api/admin/agencies/{agency_id}/report-card-issues` の下）:
- `POST` に `month` と任意の `note` — 終了した月の成績表と、定義と等級付けの規則を、その時点のまま保存します。まだ終わっていない月は拒否し（422）、月の最後の日まで集計がまだ構築されていない場合も拒否し（409 `aggregates_behind`）、発行済みの月も拒否します（409 `already_issued`）。
- `POST /{issue_id}/withdraw` に必須の `reason` — 発行を取り下げ済みにします。その月は、そのあと再び発行できます。

テーブル: `report_card_issues` と `route_report_cards` に書き込みます。発行済みの成績表を更新することも、行を削除することもありません。発行は `report_card.issue` として、月、系統の数、等級の件数とともに `admin_audit` に記録し、取り下げは `report_card.withdraw` として、その理由とともに記録します。

## Ask 運用

ルート: `/admin/ask`。`AdminAskOpsPage` が担当します。

エンドポイント:
- `GET /api/admin/ask/queries` — ページ分けしたクエリのログです。調査ノートのカードとフォローアップの行は、`route` の絞り込みが `card_signed_in`、`card_signed_out`、`followup` を求めない限り除きます。ファネルもそれらを除いています。
- `GET /api/admin/ask/funnel` — ルーターの段階と成功の件数です。調査ノートのカードの呼び出しとフォローアップは含みません。
- `GET /api/admin/ask/tools` — 調査ノートの利用の信号です。ツールごとに、ログイン済みとログインなしのカードの呼び出し、その結果をコンテキストにしたフォローアップ、そのうちの失敗、カードの呼び出しの平均レイテンシ、フォローアップの平均レイテンシを、直近 `DEFAULT_RANGE_DAYS` 日分の JST の日について示します（`from`/`to`/`agency_id` で絞れます）。ページは、レスポンスが報告する期間を表のタイトルにして、クエリのログの上に表示します。NULL のツールは、どのハンドラーも応じないカード名と、どのツールからも出なかった回答へのフォローアップをまとめたものです。

テーブル: `ask_query_log` を読みます。調査ノートの行には、ユーザー id、会話 id、引数、本文を持たせません。カードがログイン済みで動いたかどうかが、その呼び出し元について保持する唯一の事実で、フォローアップの行が持つのは、そのコンテキストのツール、レイテンシ、数値ガードの判定だけです。これらはテーブルの 90 日の保持期間（`pipeline/retention.py`）に従います。

## 利用状況

ルート: `/admin/usage`。`AdminUsagePage` が担当します。

エンドポイント: `GET /api/admin/usage`（`days` は 1〜400 で既定は 30、任意の `agency_id` は 1 から int4 の最大値まで）— 今日で終わる直近 `days` 日分の JST の日について、ルートのテンプレートごと、日ごとのリクエスト数を、呼び出し元がログインなしか、ログイン済みかで分けて返します。レスポンスは、期間（`from`/`to`）、ルートごとの合計（`route`、`method`、`signed_out`、`signed_in`、`errors`。リクエストの合計の多い順）、そして日ごとの合計（期間のすべての日について 0 を埋めたもの）を返します。どちらかの元のテーブルがない場合（マイグレーションが遅れているデプロイ）は、500 にせず、その分を空として扱います。

テーブル: `signed_out` は `anonymous_activity_daily` を、`signed_in` は `user_activity_daily` を、すべてのユーザーにわたって合計して読みます。これは `docs/features/audience.md` の閲覧者の信号です。閲覧者はログインしないので、`anonymous_activity_daily` が、調査ノート自体がどれだけ使われているかの、サーバー側の唯一の集計で、呼び出し元の識別情報はまったく持たず、ルートのテンプレートと件数だけを持ちます。ログインなしの呼び出し元は、パスに任意の事業者 id を入れられるので、失敗したログインなしのリクエストは、どの事業者にも数えません。そのため、`agency_id` の絞り込みは、ログインなしのエラーを除きます。
