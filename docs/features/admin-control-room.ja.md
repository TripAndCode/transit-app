# 管理画面

[English](admin-control-room.md) | 日本語

管理画面の各ページの役割と、その裏にあるルート、エンドポイント、テーブルをまとめます。ページや、その
`/api/admin/*` のエンドポイントを変更する前に、該当する節を読んでください。

- `/admin/*` のページは、すべて `RequireAdmin` で保護しています。
- `/api/admin/*` のルートは、それぞれ自分の `require_admin` 依存を持ちます。
  `tests/unit/test_admin_route_guard.py` が、すべてのルートにこの保護があることを確かめます。
- 管理者による書き込みは、すべて `api.admin_audit.record_admin_action` で `admin_audit` に記録します。操作名は
  各節に書いてあります。

## 管制盤

ルート：`/admin`（`AdminBoardPage`）。その日の実行タイムラインも同じページに表示します。

| エンドポイント | 内容 |
|---|---|
| `GET /api/admin/board` | 収集状況のタイル、鮮度のヒートマップ、アラート、今日の実行を 1 回で返します。 |
| `GET /api/admin/runs?date=YYYY-MM-DD` | JST の 1 日分の実行を、古い順に返します。省略すると今日です。 |
| `POST /api/admin/runs` | cron と同じ取込・集計の一巡を、全事業者か 1 事業者について始めます（`api/admin_runs.py`）。監査の操作名は `pipeline.run` です。 |
| `POST /api/admin/board/alerts/{key}/ack` | アラートを 7 日間、確認済みにします。すべての管理者、すべての端末で共有します。監査の操作名は `board_alert.ack` です。 |

テーブル：`agencies`、`agg_meta`、`agg_feed_health`、`pipeline_runs`、`users`（AI 機能の承認待ち）、
`schema_migrations`、`admin_alert_acks`。

- パネルはそれぞれ独立して縮退します。テーブルがない、または読めないときは、エラーではなく空のパネルになります。
- ヒートマップの行は、リアルタイムフィードのホスト（`api.admin_board.upstream_host`）ごとにまとめます。同じホストの
  全事業者で最新の日が欠けているときは、ホストの欠落として 1 回だけ示します。
- 遅れのアラートは `pipeline.health.aggregate_freshness` から作ります。運用状況のページと同じチェックなので、
  2 つのページは遅れている事業者として同じ事業者を挙げます。一度も分析していない事業者は、まとめて 1 つのアラートにします。
- 管制盤は、このチェックの結果をプロセスごとに 5 分間キャッシュします。遅れは日単位でしか動かず、ページは 10 秒ごとに
  ポーリングするからです。運用状況のページは毎回読みます。
- `github` のコレクター（`scripts/ops_status_page.py`）は、時間の上限つきでワーカースレッドで動きます。読むのは
  データベースではなく、`OPS_STATUS_REPO` が指す git のチェックアウトです（`docs/operations.md`）。
- 管制盤を読むと、プロセスが止まったまま残った実行を閉じます。間隔は最短で 10 分です。
- ここから始めた実行は、天気を取得しません。1 事業者に絞った実行には、事業者の実行操作と同じ 409 のガードがかかります。
- `agg_route_daily_dist` をまるごと作り直す集計の実行は、作り直す前後の事業者の見出しの数値を
  `pipeline_runs.rebuild_headline` に残し、タイムラインに表示します。どの実行が対象で、どの日付で比べるかは
  `pipeline/rebuild_headline.py` が決めます。
- **アラートセンター：** 管理画面のどのページにも、ヘッダーに同じスナップショットを読むベル（`AlertCenter`）があります。
  1 分ごとにポーリングします。ただし `/admin` では、管制盤のページがすでにポーリングしているので、ベルはポーリングしません。
- アラートの `key`（`api.admin_board.alert_key`）は、レベル、コード、パラメータ、リンクから作ります。遅れが 1 日増える
  など数値が変わったアラートは、新しい key になり、新しいアラートとして表示されます。

## 事業者管理と診断ドロワー

ルート：`/admin/agencies`（`AdminAgenciesPage` と診断ドロワー）。

| エンドポイント | 内容 |
|---|---|
| `GET /api/admin/agencies` | 論理削除したものも含め、すべての事業者を返します。 |
| `POST /api/agencies`、`PATCH /api/agencies/{agency_id}` | 事業者の追加と編集です。CSRF を検査します。監査の操作名は `agency.created` と `agency.updated` です。 |
| `DELETE /api/agencies/{agency_id}`、`POST /api/agencies/{agency_id}/restore` | 論理削除（`deleted_at`）と復元です。どちらも冪等です。監査の操作名は `agency.deleted` と `agency.restored` です。 |
| `GET /api/admin/agencies/health` | 全事業者の状態の列、時刻表を読み込んだ日、ジョブが動いているか、運用者が最後に起動した実行の各ステップを返します。 |
| `GET /api/admin/agencies/{agency_id}/diagnostics` | ドロワーの中身です。鮮度、RT フィールドのカバレッジ、フィード品質のスコアカード、時刻表のバージョン、異常値の推移、気象観測所、2 つの方針テーブルを返します。 |
| `PATCH /api/admin/agencies/{agency_id}/standards` | `route_performance_standards` を編集します（`agency.standards_updated`）。 |
| `PATCH /api/admin/agencies/{agency_id}/weights` | `ridership_weights` を編集します（`agency.weights_updated`）。 |
| `POST /api/admin/agencies/{agency_id}/probe` | RT フィールドのカバレッジをすぐに確認します（`agency.probed`）。 |
| `POST /api/admin/agencies/{agency_id}/reanalyze` | 1 事業者の取込と集計をやり直します（`agency.reanalyze_requested`）。 |
| `POST /api/admin/agencies/{agency_id}/refresh-static` | `refresh_static` で時刻表を読み込み直します。`gtfs_pipeline.py refresh-static` と同じ関数です（`agency.static_refresh_requested`）。 |
| `POST /api/admin/agencies/{agency_id}/update` | 時刻表の読み込み、取込、集計を 1 つのジョブで順に行い、最初に失敗したステップで止まります（`agency.update_requested`）。追加フォームの「保存してセットアップ」は、保存のあとにこれを始めます。 |

テーブル：`agencies`、`agg_meta`、`agg_route_daily`、`pipeline_runs`、`rt_field_coverage_probes`、
`agg_feed_health`、`feed_quality_monthly`、`static_trips`、`static_calendar`、`static_calendar_dates`、
`agg_static_version_summary`、`agency_weather_stations`、`route_performance_standards`、`ridership_weights`。

- `alerts_url` は、事業者の GTFS-RT サービスアラートのフィードで、任意です。サーバーが取得するので、`feed_url` と同じ
  SSRF のガード（`pipeline.url_guard.validate_feed_url`）を通します。通らなければ 422 です。空にすると消えます。
  返すのは管理者向けの形だけで、公開の事業者一覧には含めません。何を読むかは
  [annotations.ja.md](annotations.ja.md#サービスアラート)にあります。
- 基準の指標は `ewt_sec`、`vehicle_km_delivered_pct`、`on_time_pct`、`service_delivered_pct` のどれかです。後の 2 つは
  0〜100 の割合で指定します。
- ページは、運用者が起動した実行が動いている間は、状態のエンドポイントを 3 秒ごとにポーリングします。cron の一巡など、
  ほかのジョブだけが事業者を使っている間は 30 秒ごとです。それ以外はポーリングしません。

実行の操作（`reanalyze`、`refresh-static`、`update`）：

- どれも親になる `pipeline_runs` の行（`ingest`、`static`、`update`）を作り、各ステップの行をその下に置きます
  （`parent_run_id`）。
- 事業者でジョブが動いている間と、事業者が無効のときは 409 を返します。時刻表を扱う 2 つの操作は、時刻表の URL か
  取得方式がない事業者にも 409 を返します。
- 時刻表のステップは、zip を読み込んだら `ok`、新しいものがなければ `unchanged`、取得できないか zip がなければ
  `error` で閉じます。理由は実行のカードに出ます。読み込んだ日を進めるのは `ok` だけです。
- 「新しいものがない」は、取得方式の変更記録（`raw_archives_static/<agency_id>/_manifest.json`）と比べて判断します。
  記録には読み込んだ zip の sha256 と、`direct_url` なら条件付き GET に使う ETag と Last-Modified が入ります。
- この記録は、データベースを復元したときや、時刻表の行を消したときに、時刻表のテーブルより長く残ることがあります。
  そこで、時刻表が読み込まれていない事業者では、記録を無視して、取得元が返すものを読み込みます。それでも何も読み込めな
  ければ、ステップは `unchanged` ではなく `error` で閉じ、`update` はそこで止まります。
- `update` が時刻表のステップを先に行うのは、`static_join` の事業者では、時刻表がないと取込のステップが失敗するから
  です。`reanalyze` と管制盤からの取込には時刻表のステップがないので、そうした事業者ではこのエラーを記録します。
- **注意：** マイグレーションが時刻表のテーブルに足した列など、ローダーが作る列を、変わっていない時刻表に反映するには、
  `gtfs_pipeline.py refresh-static --force` を使うしかありません。1 事業者だけなら `--agency-id <id>` を付けます。
  ページにはこのボタンはありません。

### フィード品質のスコアカード

ドロワーの「月次フィード品質」は `feed_quality_monthly` を読みます。このテーブルは、集計が事業者と月ごとに作ります
（`pipeline/feed_quality.py`）。各数値の定義は `docs/delay-analysis.md` にあり、等級のしきい値と欠測の数値は
`docs/methodology.md` にあります。

- 最新の月をすべて表示し、その後に 6 か月の推移を新しい順に表示します。
- 欠けている数値は、理由を添えてダッシュで表示します。0 とは表示しません。
- 報告された便と、異常値の割合は、事業者の一覧と同じ日の同じ数値です。
- 最新の月には A〜F の等級と、満たさない基準、判定に使った数値を表示します。等級のない月には、欠けている数値と
  その理由を表示します。等級は、診断のエンドポイントが読むたびに計算します（`pipeline/feed_quality_grade.py`）。
- **等級を返すのはこのエンドポイントだけです。** ほかのルートの `response_model` に等級が入ったり、このルートが管理者を
  求めなくなったりすると、`tests/unit/test_agency_feed_quality.py` が失敗します。
- 毎日の GTFS-RT バリデーターの件数は `rt_validation_daily` から読みます。このテーブルは ML ストアの取込が書きます
  （`docs/features/ml-forecast.md`）。件数は記録するだけで、等級には使いません。検証した日が 1 日もない月は
  「検証なし」と表示し、「指摘なし」とは表示しません。
- ポーリングの成功率、フィードの欠測時間、収集側の欠測時間（`pipeline/poll_outages.py`）も等級には使いません。収集側の
  欠測は「こちら側」と明示し、事業者の責任と読まれないようにします。

### RT フィールドのカバレッジ判定

ドロワーは、`rt_field_coverage_probes` にある事業者の判定を表示します。運行率、停車時間と走行時間、時刻表の余裕、
運行間隔の品質は、完全で期限内の、確認済みの判定がある事業者でだけ、RT の任意フィールドを読みます。期限切れの判定は、
判定がないのと同じに扱います。

判定は、どの経路でも `record_field_coverage_probe` が同じしきい値で書きます。

- ドロワーの確認ボタン（`POST .../probe`）
- 手で実行する `scripts/probe_rt_field_coverage.py --record`
- `pipeline/rt_coverage_reprobe.py` の更新処理

更新処理は次のように動きます。

- 範囲を絞らない `POST /internal/cron/ingest` の最後に、ロックを外してから実行します。単体のポーラーの 1 時間ごとの
  スレッドと、`gtfs_pipeline.py reprobe_rt_coverage`（`make reprobe-rt-coverage`）でも実行します。
- 対象は、稼働中の `static_join` の事業者のうち、判定がない、一部だけ、期限切れ、期限まで 14 日以内、のどれかに当たる
  ものと、20 時間以上前の確認で否定されたものです。
- 確認するのは、各事業者の現地時間の 07:00〜20:00 の間だけです。対象がないときや時間外のときは何もせず、実行の行も
  書きません。**そのため、運行時間内に少なくとも 1 回は起動する仕組みが必要です。** 昼前ならどのフィードにも合います。
- stop_time_updates が 20 件未満のポーリングからは何も記録しません。そのくらい小さいポーリングでは、半分の更新に到着が
  入っていることがよくあり、`arr_delay` を否定したように読めてしまうからです。
- 書いた判定は 180 日間有効です。
- 最後の `probe` の行が 3 時間以内に始まった事業者は、その状態にかかわらず飛ばします。否定の判定は、起動の頻度に
  かかわらず 1 日 1 回確かめ直します。小さすぎるポーリングや壊れたフィードは、運行時間内に何回か試し直します。

確認した事業者ごとに、`pipeline_runs` に `probe` の行を 1 つ作り、管制盤では専用のレーンに描きます。行の件数は、
そのポーリングの stop_time_updates の数です。行がどう閉じるか（`ok`、`skipped`、`error`）の正式な一覧は、
`pipeline/rt_coverage_reprobe.py` のモジュールの docstring にあります。エラーページや、空または途中で切れた本文は
フィードとみなしません（`pipeline/strategies/_pb.py` の `is_feed_message`）。1 事業者の失敗が、次の事業者や一巡全体を
止めることはありません。

## ユーザー管理

ルート：`/admin/users`（`AdminUsersPage`）。`/admin/users/:uid`（`AdminUserDetailPage`）は、入れ子のルートで一覧の上に
重ねるドロワーです。

| エンドポイント | 内容 |
|---|---|
| `GET /api/admin/users` | 絞り込みとページ送りのある一覧です。 |
| `GET /api/admin/users/{uid}` | ドロワー用の 1 ユーザーの詳細です。 |
| `PATCH /api/admin/users/bulk` | 複数のユーザーの役割の変更、停止、承認をまとめて行います（`user.bulk_patched`）。 |
| `PATCH /api/admin/users/{uid}` | 1 ユーザーを編集します（`user.updated`）。 |
| `DELETE /api/admin/users/{uid}` | 1 ユーザーを論理削除します（`user.deleted`）。 |
| `GET /api/admin/users/{uid}/sessions` | 有効なセッションの一覧です。各セッションは、表示しても安全なハッシュの先頭部分で示します。 |
| `DELETE /api/admin/users/{uid}/sessions/{sid_prefix}` | セッションを 1 つ取り消します（`user.session_revoked`）。 |
| `GET /api/admin/users/{uid}/activity?days=30` | ドロワーの利用状況です。ルートのテンプレートと事業者ごとのリクエスト数とエラー数を返します（`days` は 1〜365）。 |

テーブル：`users`、`sessions`、`oauth_identities`、`ask_conversations`、`user_activity_daily`。

- **ログインできるのは管理者だけで、招待の仕組みはありません。** 管理者とは、`ADMIN_EMAILS` にあるアドレス
  （最初の OAuth ログインで作成または昇格）か、非常用のローカルアカウント（`DEFAULT_ADMIN_USERNAME` /
  `DEFAULT_ADMIN_PASSWORD`）です。ここで管理者にした既存のアカウントもログインできます。それ以外の OAuth の
  アカウントは、何も書き込む前に `not_admin` で拒否します。
- 停止と削除は、そのユーザーのセッションを取り消します。
- 削除は、行を匿名化して `users.deleted_at` を設定し、そのユーザーの `ask_conversations` を消します。
  `ask_conversation_messages` も連鎖して消えます。
- **削除したユーザーは元に戻せません。** 削除済みのユーザーを含む PATCH（単体も一括も）と、2 回目の DELETE は 409 です。
  一覧はその行を「削除済み」と表示し、再開の操作を出しません。
- `UsageCountMiddleware`（`api/middleware/usage.py`）は、ルートに一致して終わった `/api/` のリクエストをすべて
  数えます。ログインの処理、`/api/config`、自分が誰かを読む `GET`/`HEAD` `/api/me`、405 は数えません。
- ログインしたユーザーのリクエストは `user_activity_daily` に入ります（`api/activity.py`。30 秒ごとに書き出し）。
  保存するのはルートのテンプレートと日付だけで、生のパス、クエリの文字列、より細かい時刻は保存しません。

## 運用状況

ルート：`/admin/ops`（`AdminOpsPage`）。

| エンドポイント | 内容 |
|---|---|
| `GET /api/admin/ops` | 3 つのチェックからなる、読み取り専用の状態のスナップショットです。 |

3 つのチェックは、それぞれ独立して縮退します。レスポンスは 200 のままで、ページは失敗したチェックを、正常ではなく
不明として表示します。

- **マイグレーション**（`pipeline.health.migration_status`）：ディスク上のマイグレーションのファイルを
  `schema_migrations` と比べ、適用済みの最新のバージョンと、未適用の数を返します。
- **集計の鮮度**（`pipeline.health.aggregate_freshness`。毎回読みます）：稼働中の事業者ごとに、最後の集計
  （`agg_meta`）、ClickHouse の `updates` で完了している最新の日、`agg_route_daily` の最新の日がそれより何日遅れて
  いるか、最近の異常値の割合（`agg_feed_health`）を返します。
- **最後のデプロイ**（`pipeline.deploys.latest_deploy`）：`deploys` の最新の行です。
  - この行は、`gtfs_pipeline.py schema-up` がリリースのスキーマを上げたあとに書きます。`scripts/dev_upgrade.py` が
    実行する `make migrate` は何も記録しません。
  - 行には、イメージを作ったコミット（`GIT_SHA`、なければ `RAILWAY_GIT_COMMIT_SHA`、どちらもなければ NULL）と、
    適用したマイグレーションが入ります。
  - 同じコミットで何も適用しなかった再実行は行を足さないので、再起動はリリースとして数えません。
  - `deploys_ok` は、「まだ記録がない」（null、true）と、読み取りの失敗（null、false）を区別します。

ページは、デプロイのコミットを GitHub の `main` との比較画面にリンクします。そこで、その後にマージされたものがわかります。

## アーキテクチャ

ルート：`/admin/architecture`（`AdminArchitecturePage`）。

| エンドポイント | 内容 |
|---|---|
| `GET /api/admin/architecture/docs` | `docs/features/*.md` の各ファイルのスラッグと `# Title` を、ファイル名の順に返します。 |
| `GET /api/admin/architecture/docs/{slug}` | 1 つの文書の Markdown を返します。 |

テーブル：なし。どちらもリクエストのたびにファイルを読むので、文書を直せば再起動なしで反映されます。

- 一覧に載るのは英語の文書だけです。日本語のリクエストには、`*.ja.md` の翻訳があればそれを返します。言語切り替えの行は、
  返す前に取り除きます。
- HTML のコメントか空白しかないファイルは一覧から外します。形の正しくないスラッグ、ディレクトリの外を指すスラッグ、
  存在しないファイル、コメントしかないファイルには、どれも 404 を返します。
- ページの Mermaid のデータフロー図は、`AGENTS.md` の「Architecture pointers」に合わせて手で書いています。自動では
  作らないので、その節が変わったら図も直してください。

## 監査ログ

ルート：`/admin/audit`（`AdminAuditPage`）。

| エンドポイント | 内容 |
|---|---|
| `GET /api/admin/audit` | カーソルでページを送る、絞り込みのできる 1 本のタイムラインです。 |

テーブル：`admin_audit`、`login_events`。

タイムラインは、`admin_audit` のすべての記録に、`login_events` のログインとログイン失敗の行を `login.ok` と
`login.fail` として混ぜたものです。ユーザー自身のログアウトなど、`login_events` のほかの種類は含めません。

## 機能フラグ

ルート：`/admin/flags`（`AdminFlagsPage`）。

| エンドポイント | 内容 |
|---|---|
| `GET /api/admin/flags` | 登録されたすべてのフラグを、値、出どころ、環境変数の既定値、上書きの記録とともに返します。 |
| `PATCH /api/admin/flags/{key}` | フラグのデータベースでの上書きを設定します。`reason` は必須です。監査の操作名は `flag.set` です。 |
| `DELETE /api/admin/flags/{key}` | 上書きを消し、デプロイ自身の設定に戻します。冪等です。行を消したときだけ `flag.cleared` として監査します。 |

テーブル：`feature_flags`。上書きしたキーごとに 1 行で、最新の理由、操作者、時刻だけを持ちます。

- 登録されていないキーへの書き込みは、どちらも 404 です。
- どちらの書き込みも、フラグのキャッシュをすぐに消します。登録、優先順位、キャッシュの TTL は `pipeline/flags.py` が
  決めます。キーの一覧は `docs/operations.md` にあります。
- 読者向けのページを閉じるフラグはありません。読者向けのページはログインなしで使えます。

## 乗継ぎペア

ルート：`/admin/transfers`（`AdminTransfersPage`）。

| エンドポイント | 内容 |
|---|---|
| `GET /api/admin/transfer-pairs` | 無効なものも含め、すべてのペアを返します。 |
| `POST /api/admin/transfer-pairs` | ペアを作ります。`MAX_TRANSFER_PAIRS` を超えると 409 です。 |
| `PATCH /api/admin/transfer-pairs/{id}` | ペアの定義をまるごと置き換えます。 |
| `DELETE /api/admin/transfer-pairs/{id}` | ペアを消します。 |

テーブル：`transfer_pairs`。書き込みはそれぞれ専用のトランザクションで、変更前後の行とともに `transfer_pair.create`、
`.update`、`.delete` として監査します。

- 両側はそれぞれ、事業者、系統コード、任意の方向、その事業者自身の停留所 ID を持ちます。ペアは、その間の徒歩と、
  読む日種別も持ちます。
- 両方の事業者が稼働中で、読み込んだ時刻表に両方の系統とすべての停留所 ID があるときだけ書き込めます。そうでなければ
  422 です。事業者をまたいで場所を突き合わせることはしません。
- 「比較」の乗継ぎの一覧は、有効なペアを `/api/{agency_id}/transfer-pairs`（`api/routers/transfers.py`）で読みます。

## 路線軸

ルート：`/admin/corridors`（`AdminCorridorsPage`）。

| エンドポイント | 内容 |
|---|---|
| `GET /api/admin/corridors` | 無効なものも含め、すべての路線軸を、いまの場所とともに返します。 |
| `POST /api/admin/corridors` | 路線軸を作ります。`MAX_CORRIDORS` を超えると 409 です。 |
| `PATCH /api/admin/corridors/{id}` | 路線軸の定義をまるごと置き換えます。 |
| `DELETE /api/admin/corridors/{id}` | 路線軸を消します。 |

テーブル：`corridors`、`corridor_points`。書き込みはそれぞれ専用のトランザクションで、変更前後の行とともに
`corridor.create`、`.update`、`.delete` として監査します。

- 路線軸は、重複のない 2〜30 の場所を順に並べたものです。場所はページの場所検索で選びます。
- いま停留所のない場所があると、その場所を示して 422 を返します。
- フォームはいまの場所を編集するので、作り直しで ID が変わった場所は新しい ID で保存されます
  （[corridors.ja.md](corridors.ja.md)）。

## 実証運行の評価

ルート：`/admin/experiments`（`AdminExperimentsPage`）。

| エンドポイント | 内容 |
|---|---|
| `GET /api/admin/experiments` | 無効なものも含め、すべての実験を系統とともに返します。 |
| `POST /api/admin/experiments` | 実験を作ります。`MAX_EXPERIMENTS` を超えると 409 です。 |
| `PATCH /api/admin/experiments/{id}` | 実験の定義をまるごと置き換えます。 |
| `DELETE /api/admin/experiments/{id}` | 実験を消します。 |

テーブル：`experiments`、`experiment_routes`、`experiment_hub_stops`。書き込みはそれぞれ専用のトランザクションで、
変更前後の行と系統とともに `experiment.create`、`.update`、`.delete` として監査します。

- 実験は、最長 `api.range.MAX_RANGE_DAYS` 日の期間、7〜366 日の実証前の期間、任意の実証後の期間、1〜20 の系統
  （少なくとも 1 つは対象系統）、任意の結節点の場所を持ちます。
- 知らない事業者や、停留所のない結節点の場所があると、それを示して 422 を返します
  （[experiments.ja.md](experiments.ja.md)）。
- 結節点は、保存したときの停留所を持ち続けるので、場所の作り直しで ID が変わっても残ります。検索から結節点を選んだときに
  フォームが送る `refresh_hub` は、停留所を読み直します。
- 論理削除した事業者の系統は、管理者が外せるように一覧に残します。ただし、それを含む書き込みは拒否します。

## 乗降データ

ルート：`/admin/ridership`（`AdminRidershipPage`）。

| エンドポイント | 内容 |
|---|---|
| `POST /api/admin/ridership/preview` | アップロードを読み、取り込んだら何が保存されるかを返します。何も書き込みません。 |
| `POST /api/admin/ridership/imports` | 同じアップロードを読み直し、その行を 1 回の取り込みとして保存します（`ridership.import`）。 |
| `GET /api/admin/ridership/imports` | すべての取り込みを、新しい順に返します。 |
| `DELETE /api/admin/ridership/imports/{id}` | 取り込みとその行を消します（`ridership.delete`）。 |
| `GET /api/admin/ridership/imports/{id}/coverage` | 1 回の取り込みについて、系統ごとのカバー率を返します。 |

テーブル：`ridership_imports`、`ridership_observations`。監査の記録には取り込みの出どころの行だけを入れ、観測の行は
入れません。

- 2 つの POST は、CSV をリクエストの本文としてそのまま受け取り、読む前に大きさを制限します。出どころ（`agency_id`、
  `source_kind`、`label`、`period_start`、`period_end`）はクエリパラメータで受け取ります。
- ファイル全体を拒否するとき、期間が逆向きか 366 日を超えるとき、知らない事業者のときは 422、本文が大きすぎるときは
  413 です。どれも機械向けの `code` と、該当する `columns` を返し、ページは読者の言語で表示します。
- CSV の形式、保存するもの、k ≥ 10 のルールは [ridership.ja.md](ridership.ja.md) にあります。

## 注記

専用のページはありません。管理者は「時間」の推移グラフで日をクリックするか、日にフォーカスして Enter か Space を押すと、
その日の注記を開けます。そこで追加、編集、削除をします（[annotations.ja.md](annotations.ja.md)）。

| エンドポイント | 内容 |
|---|---|
| `POST /api/admin/annotations` | `agency_id` の注記を作ります。 |
| `PATCH /api/admin/annotations/{id}` | 注記の内容をまるごと置き換えます。事業者は変わりません。 |
| `DELETE /api/admin/annotations/{id}` | 注記を消します。 |

注記の範囲は `agency` か `route` で、`route` のときは `scope_id` に系統コードが入ります。各項目の長さの上限は
[annotations.ja.md](annotations.ja.md) にあります。

テーブル：`annotations`。書き込みはそれぞれ専用のトランザクションで、変更前後の行とともに `annotation.create`、
`.update`、`.delete` として監査します。

- 事業者が稼働中で、日付の順が正しいときだけ書き込めます。そうでなければ 422 です。
- 系統の注記では、その系統が事業者のものである必要があります。読み込んだ時刻表にあるか、直近 `ROUTE_OBSERVED_DAYS` 日の
  `agg_route_daily` にあれば認めます。そのため、廃止された系統にも注記を付けられます。系統を変えない PATCH は、
  確かめ直しません。
- 読者はログインなしで `GET /api/{agency_id}/annotations` からすべての注記を読めます。注記に内部向けの内容は
  書かないでください。

## スナップショット

専用のページはありません。管理者は、協議会レポート、「路線」の表、系統のページのエクスポートのメニューから、または
協議会レポートを印刷して、スナップショットを作ります（[snapshots.ja.md](snapshots.ja.md)）。

| エンドポイント | 内容 |
|---|---|
| `POST /api/admin/snapshots` | 指定した画面のレスポンスをスコープについて計算し、保存します。ID と、その `/s/{id}` のページを返します。 |
| `GET /api/admin/snapshots` | 新しい順に、中身を除いて返します。 |
| `DELETE /api/admin/snapshots/{id}` | 1 つを完全に消します。 |

テーブル：`snapshots`。作成は `snapshot.create`、削除は `snapshot.delete` として監査します。どちらも画面、事業者、
スコープ、算出方法のバージョンを記録し、保存した数値は記録しません。

## 成績表の発行

専用のページはありません。管理者は「路線」の「成績表」から、ある月の系統の成績表を発行、または取り下げます
（[route-report-card.ja.md](route-report-card.ja.md)）。

| エンドポイント | 内容 |
|---|---|
| `POST /api/admin/agencies/{agency_id}/report-card-issues` | 締まった月の成績表、定義、評価のルールを、その時点のまま保存します。`month` と任意の `note` を受け取ります。監査の操作名は `report_card.issue` で、月、系統の数、評価ごとの数を記録します。 |
| `POST /api/admin/agencies/{agency_id}/report-card-issues/{issue_id}/withdraw` | 発行を取り下げます。`reason` は必須です。取り下げた月は、もう一度発行できます。監査の操作名は `report_card.withdraw` で、理由を記録します。 |

テーブル：`report_card_issues`、`route_report_cards`。発行した成績表を書き換えることも、行を消すこともありません。

- まだ締まっていない月は 422 です。
- その月の最終日まで集計ができていなければ、409 の `aggregates_behind` です。
- すでに発行した月は、409 の `already_issued` です。

## Ask 運用

ルート：`/admin/ask`（`AdminAskOpsPage`）。

| エンドポイント | 内容 |
|---|---|
| `GET /api/admin/ask/queries` | ページ送りのある質問のログです。調査ノートのカードと追加の質問の行は、`route` の絞り込みで `card_signed_in`、`card_signed_out`、`followup` を指定したときだけ出ます。 |
| `GET /api/admin/ask/funnel` | 自由記述の振り分けの段階ごとの件数と成功数です。カードの実行と追加の質問は含めません。 |
| `GET /api/admin/ask/tools` | 調査ノートのツールごとの使われ方を、直近 `DEFAULT_RANGE_DAYS` 日（JST）について返します。`from`、`to`、`agency_id` で絞れます。 |

テーブル：`ask_query_log`。保存期間は 90 日です（`pipeline/retention.py`）。

- ツールごとに、ログインあり・なしのカードの実行数、その結果を使った追加の質問の数、失敗の数、それぞれの平均の
  応答時間を数えます。ツールが NULL の行は、どのハンドラーも答えないカード名と、ツールを使わなかった答えへの追加の
  質問です。
- **調査ノートの行には、ユーザー ID、会話 ID、引数、文章を入れません。** 呼び出した人について残すのは、カードを
  ログインして実行したかどうかだけです。追加の質問の行に残すのは、文脈にしたツール、応答時間、数値ガードの判定だけです。

## 利用状況

ルート：`/admin/usage`（`AdminUsagePage`）。

| エンドポイント | 内容 |
|---|---|
| `GET /api/admin/usage` | ルートのテンプレートごと、日ごとのリクエスト数を、ログインなしとありに分けて返します。期間は直近 `days` 日（JST。1〜400、既定は 30）です。任意の `agency_id` で絞れます。 |

テーブル：`anonymous_activity_daily`（ログインなし）、`user_activity_daily`（ログインあり。全ユーザーの合計）。

- レスポンスは、期間、ルートごとの合計（合計の多い順）、日ごとの合計（期間のすべての日を 0 で埋めたもの）を返します。
- マイグレーションが遅れていて元のテーブルがないときは、500 ではなく、その分を空として扱います。
- 読者はログインしないので、`anonymous_activity_daily` は、アプリがどれだけ読まれているかをサーバー側で数える唯一の
  記録です（`docs/features/audience.md`）。持つのはルートのテンプレートと件数だけで、呼び出した人を示す情報は持ちません。
- ログインしていない呼び出しは、パスにどの事業者 ID でも入れられます。そのため、失敗したログインなしのリクエストは、
  どの事業者にも数えません。`agency_id` で絞ると、ログインなしのエラーは含まれません。

## モデル評価

ルート：`/model`（`ModelPage`）。`/admin` の外にありますが、同じ `RequireAdmin` で保護し、管理画面のナビゲーションから
開けます。

| エンドポイント | 内容 |
|---|---|
| `GET /api/ml/evaluations` | ML の作業環境が評価したすべての週を新しい順に返し、最新の週の詳細と、最新のライブの成績も返します。 |

テーブル：`ml_evaluations`、`ml_live_evaluations`、`agencies`。予測を使っているかどうかは、`ml_forecast` フラグで
わかります。作業環境と成績の詳細は [ml-forecast.ja.md](ml-forecast.ja.md) にあります。
