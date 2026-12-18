# 管理画面

[English](admin-control-room.md) | 日本語

管理者の仕事は、フィードを流し続け、ログインしない読者に信頼できる数値を届けることです（[audience.md](audience.md)）。
各ページについて、ルート、エンドポイント、テーブルと、間違えやすい決まりを書きます。

- `/admin/*` のページは、すべて `RequireAdmin` で保護します。`/api/admin/*` のルートは、それぞれ自分の
  `require_admin` を持ちます（`tests/unit/test_admin_route_guard.py`）。
- 管理者の書き込みは、すべて `admin_audit` に記録します（`api.admin_audit.record_admin_action`）。操作名は各
  エンドポイントの後ろに書きます。

## 管制盤

ルート：`/admin`（`AdminBoardPage`）。テーブル：`agencies`、`agg_meta`、`agg_feed_health`、`pipeline_runs`、`users`、
`schema_migrations`、`admin_alert_acks`。

- `GET /api/admin/board`：収集状況のタイル、鮮度のヒートマップ、アラート、今日の実行。
- `GET /api/admin/runs?date=`：日本時間の 1 日分の実行。
- `POST /api/admin/runs`：取り込みと analyze を、稼働中のすべての事業者か 1 つで始めます。`pipeline.run`。
- `POST /api/admin/board/alerts/{key}/ack`：アラートを 7 日間、すべての管理者について確認済みにします。`board_alert.ack`。

- 古さのアラートは、運用状況と同じ `pipeline.health.aggregate_freshness` から出し、5 分間キャッシュします。アラートの
  `key` は数値を含むので、遅れが 1 日延びると新しいアラートとして表示します。ヘッダーのベル（`AlertCenter`）も同じ
  スナップショットを読みます。
- ここで始めた実行は、気象を取得しません。事業者 1 つに絞ると、実行操作と同じ 409 の保護がかかります。テーブルが
  なければ、そのパネルは空になります。
- `agg_route_daily_dist` を全面的に作り直す実行は、前後の代表値を `pipeline_runs.rebuild_headline` に保存します。

## 事業者管理と診断ドロワー

ルート：`/admin/agencies`。テーブル：`agencies`、`agg_meta`、`pipeline_runs`、`rt_field_coverage_probes`、
`agg_feed_health`、`feed_quality_monthly`、`static_*`、`agg_static_version_summary`、`agency_weather_stations`、
`route_performance_standards`、`ridership_weights`。

- `GET /api/admin/agencies`：削除済みを含むすべての事業者。
- `POST /api/agencies`、`PATCH /api/agencies/{id}`、`DELETE /api/agencies/{id}`、`POST /api/agencies/{id}/restore`：
  追加、編集、削除（論理削除）、復元。`agency.created`、`.updated`、`.deleted`、`.restored`。
- `GET /api/admin/agencies/health`：全体の健全性、時刻表の読み込み日、実行中のジョブ、最新の操作者の実行。
- `GET /api/admin/agencies/{id}/diagnostics`：ドロワーの中身。
- `PATCH .../standards`、`PATCH .../weights`：2 つの方針テーブルを編集します。`agency.standards_updated`、`.weights_updated`。
- `POST .../probe`：RT フィールドのカバレッジを確認します。`agency.probed`。
- `POST .../reanalyze`：取り込みと analyze。`agency.reanalyze_requested`。
- `POST .../refresh-static`：時刻表を読み直します。`agency.static_refresh_requested`。
- `POST .../update`：時刻表の読み直し、取り込み、analyze の順に行い、最初に失敗した手順で止まります。`agency.update_requested`。

- `alerts_url` は、任意の GTFS-RT サービスアラートのフィードです（[annotations.md](annotations.ja.md#サービスアラート)）。
  `feed_url` と同じ SSRF の保護を通らなければ 422 で、返すのは管理者向けの形だけです。
- 実行操作は、親の `pipeline_runs` の行を作り、その下に各手順の行を置きます。事業者に対して何かのジョブが動いている間、
  または事業者が無効のときは、どれも 409 です。時刻表の操作は、静的 URL か戦略がないときも 409 です。
- 時刻表の手順の結果は、`ok`（zip を読み込んだ）、`unchanged`（変更マニフェストより新しいものがない）、`error` です。
  読み込み日が進むのは `ok` のときだけです。時刻表が未読み込みなら、マニフェストは無視します。
- `update` は時刻表を先に読み込みます。`static_join` の事業者は、時刻表がないと取り込みが失敗するからです。
- **落とし穴：** ローダーが導く列は、変わっていない時刻表には `gtfs_pipeline.py refresh-static --force`
  （1 つなら `--agency-id <id>`）でしか届きません。ページにそのボタンはありません。

### フィード品質のスコアカード

ドロワーの 月次フィード品質 の節は `feed_quality_monthly`（`pipeline/feed_quality.py`）を読みます。最新の月を詳しく、
続けて 6 か月の推移を示します。各数値の定義は `docs/delay-analysis.md` にあり、等級のしきい値と欠測の数値は
`docs/methodology.md` にあります。

- 欠けた数値は、0 ではなく、理由つきのダッシュで示します。
- 最新の月には A〜F の等級を付けます。等級は読むときに計算します（`pipeline/feed_quality_grade.py`）。
  **等級を返すのは診断のエンドポイントだけです**（`tests/unit/test_agency_feed_quality.py`）。
- バリデーターの件数（`rt_validation_daily`）、ポーリングの成功率、停止時間（`pipeline/poll_outages.py`）は、
  等級に含めません。検証した日がない月は「未検証」と表示します。収集側の停止時間は「当方の停止」と表示します。

### RT フィールドのカバレッジ判定

稼働の提供量、滞留と走行の時間、余裕時間、間隔の質は、RT の任意のフィールドを、`rt_field_coverage_probes` に
完全で、期限内で、確定した判定がある事業者についてだけ読みます。書き込みはすべて `record_field_coverage_probe`
を通ります。ドロワーの確認ボタン、`scripts/probe_rt_field_coverage.py --record`、`pipeline/rt_coverage_reprobe.py`
の更新です。

更新は、範囲を絞らない `POST /internal/cron/ingest` の後、単独ポーラーの毎時のスレッド、`make reprobe-rt-coverage`
で動きます。

- 稼働中の `static_join` の事業者のうち、判定がない、一部だけ、期限切れ、期限まで 14 日以内、または 20 時間以上前の確認で
  反証された事業者を確認します。直近 3 時間以内に確認した事業者は飛ばします。
- 確認は、現地時間の 07:00〜20:00 だけです。**デプロイ先には、サービス時間内の起動の仕組みが少なくとも 1 つ必要です。**
- stop_time_updates が 20 件未満のポーリングは使いません。判定は 180 日間有効です。
- 確認ごとに `probe` の実行行ができ、管制盤に出ます。ある事業者の失敗が、残りの事業者を止めることはありません。

## ユーザー管理

ルート：`/admin/users`。`/admin/users/:uid` は、一覧の上に重ねるドロワーです。テーブル：`users`、`sessions`、
`oauth_identities`、`ask_conversations`、`user_activity_daily`。

- `GET /api/admin/users`、`GET /api/admin/users/{uid}`：一覧と、1 人分。
- `PATCH /api/admin/users/bulk`：複数人の権限、停止、承認。`user.bulk_patched`。
- `PATCH /api/admin/users/{uid}`、`DELETE /api/admin/users/{uid}`：編集と削除（論理削除）。`user.updated`、`.deleted`。
- `GET /api/admin/users/{uid}/sessions`、`DELETE .../sessions/{sid_prefix}`：ハッシュの接頭辞で示すセッションの一覧と、
  取り消し。`user.session_revoked`。
- `GET /api/admin/users/{uid}/activity?days=30`：ルートのテンプレートと事業者ごとのリクエストとエラー（1〜365 日）。

- **ログインできるのは管理者だけです。** `ADMIN_EMAILS` のアドレスは初回の OAuth ログインで作られ、非常用のアカウント
  （`DEFAULT_ADMIN_USERNAME` / `DEFAULT_ADMIN_PASSWORD`）もあります。それ以外の OAuth アカウントは、何も書き込む前に
  `not_admin` で断ります。
- 停止と削除はセッションを取り消します。削除は行を匿名化し、`ask_conversations` を消します。
- **削除したユーザーは元に戻せません。** 削除済みのユーザーを含む PATCH や、2 回目の DELETE は 409 です。
- ログイン中の利用は、ルートのテンプレートと日だけを残します（`api/activity.py`）。

## 運用状況

ルート：`/admin/ops`（`AdminOpsPage`）。テーブル：`schema_migrations`、`agg_meta`、`agg_route_daily`、`agg_feed_health`、
`deploys`。

- `GET /api/admin/ops`：3 つの確認の、読み取り専用のスナップショット。

失敗した確認は、正常ではなく「不明」と表示します。

- **マイグレーション**（`pipeline.health.migration_status`）：適用済みの版と、未適用の数。
- **集計の鮮度**（`pipeline.health.aggregate_freshness`、その場で計算）：稼働中の事業者ごとに、最後の analyze、
  `agg_route_daily` が `updates` の最新の完了日からどれだけ遅れているか、最近の異常値の補正率。
- **最後のデプロイ**（`pipeline.deploys.latest_deploy`）：`make migrate` ではなく `gtfs_pipeline.py schema-up` が書きます。
  コミットと、適用したマイグレーションを記録します。何も適用しない再実行では行を増やしません。`deploys_ok` は、
  「まだ記録がない」（null、true）と「検索の失敗」（null、false）を区別します。

## アーキテクチャ

ルート：`/admin/architecture`（`AdminArchitecturePage`）。テーブルはなく、これらのガイドを表示します。

- `GET /api/admin/architecture/docs`、`GET /api/admin/architecture/docs/{slug}`：`docs/features/*.md` ごとのスラッグと
  `# Title`、そして 1 つの文書の Markdown。

- ファイルはリクエストのたびに読みます。一覧は英語版で、日本語のリクエストには `*.ja.md` を返し、言語の切り替え行は
  取り除きます。コメントだけのファイルは一覧に出ません。不正なスラッグ、存在しないファイル、コメントだけのファイルは 404 です。
- Mermaid の図は `AGENTS.md` の「Architecture pointers」に沿っています。手で更新してください。

## 監査ログ

ルート：`/admin/audit`（`AdminAuditPage`）。テーブル：`admin_audit`、`login_events`。

- `GET /api/admin/audit`：カーソルで分けて返す、絞り込みできる一覧。

`admin_audit` に、ログインとログインの失敗（`login.ok`、`login.fail`）を合わせて表示します。`login_events` のほかの種類は含めません。

## 機能フラグ

ルート：`/admin/flags`（`AdminFlagsPage`）。テーブル：`feature_flags`。

- `GET /api/admin/flags`：登録済みのすべてのフラグと、決まった値。
- `PATCH /api/admin/flags/{key}`：データベースの上書きを設定します。`reason` が必須です。`flag.set`。
- `DELETE /api/admin/flags/{key}`：上書きを消します（何度実行しても同じ結果）。行を消したときだけ `flag.cleared`。

- 未登録のキーは 404 です。登録、優先順位、キャッシュは `pipeline/flags.py` が持ち、キーの一覧は `docs/operations.md`
  にあります。読者のページを止めるフラグはありません。

## 乗継ぎペア

ルート：`/admin/transfers`。テーブル：`transfer_pairs`。

- `/api/admin/transfer-pairs` の `GET`、`POST`（`MAX_TRANSFER_PAIRS` を超えると 409）、`PATCH /{id}`（定義をまるごと置き換え）、
  `DELETE /{id}`。`transfer_pair.create`、`.update`、`.delete`。

- 各側は、事業者、路線コード、任意の方向、その事業者自身の停留所 ID を持ちます。書き込みは、両方の事業者が稼働中で、
  どちらも系統と停留所を持っていなければ 422 です。
- ペア、路線軸、実証運行、注記の書き込みは、それぞれ自分のトランザクションで、変更前と変更後の行を監査に残します。

## 路線軸

ルート：`/admin/corridors`。テーブル：`corridors`、`corridor_points`。

- `/api/admin/corridors` の `GET`、`POST`（`MAX_CORRIDORS` を超えると 409）、`PATCH /{id}`（定義をまるごと置き換え）、
  `DELETE /{id}`。`corridor.create`、`.update`、`.delete`。

路線軸は、2〜30 の重複しない場所を順に並べます。いま停留所がない場所があると、書き込みは 422 です
（[corridors.md](corridors.ja.md)）。

## 実証運行の評価

ルート：`/admin/experiments`。テーブル：`experiments`、`experiment_routes`、`experiment_hub_stops`。

- `/api/admin/experiments` の `GET`、`POST`（`MAX_EXPERIMENTS` を超えると 409）、`PATCH /{id}`（定義をまるごと置き換え）、
  `DELETE /{id}`。`experiment.create`、`.update`、`.delete`。

期間は `api.range.MAX_RANGE_DAYS` 日以内で、事前の期間は 7〜366 日、事後の期間は任意、系統は 1〜20 本で処理対象を 1 本以上
含み、拠点の場所は任意です。不明な事業者や、停留所のない拠点は 422 です（[experiments.md](experiments.ja.md)）。
削除済みの事業者の系統を指す書き込みは断ります。

## 乗降データ

ルート：`/admin/ridership`。テーブル：`ridership_imports`、`ridership_observations`。

- `POST /api/admin/ridership/preview`：アップロードを解析するだけで、何も書き込みません。
- `POST /api/admin/ridership/imports`：行を 1 回の取り込みとして保存します。`ridership.import`。
- `GET /api/admin/ridership/imports`：すべての取り込み。
- `DELETE /api/admin/ridership/imports/{id}`：取り込みとその行を消します。`ridership.delete`。
- `GET /api/admin/ridership/imports/{id}/coverage`：系統ごとのカバレッジ。

2 つの POST は、CSV を本文としてそのまま受け取り、読む前に大きさを制限します。出どころ（`agency_id`、`source_kind`、
`label`、`period_start`、`period_end`）はクエリパラメーターで渡します。不正なファイル、逆向きか 366 日を超える期間、
不明な事業者は、機械向けの `code` つきの 422 です。大きすぎる本文は 413 です。監査には出どころだけを残します。
形式と k ≥ 10 の規則は [ridership.md](ridership.ja.md) にあります。

## 注記

専用のページはありません。管理者は、Time の推移グラフで日をクリックします（[annotations.md](annotations.ja.md)）。
テーブル：`annotations`。

- `/api/admin/annotations` の `POST`、`PATCH /{id}`（内容を置き換え、事業者は変わらない）、`DELETE /{id}`。
  `annotation.create`、`.update`、`.delete`。

事業者が稼働中で、日付の順序が正しくなければ、書き込みは 422 です。系統のメモの系統は、事業者の時刻表にあるか、
直近 `ROUTE_OBSERVED_DAYS` 日の `agg_route_daily` にある必要があります。系統を変えない PATCH では確かめ直しません。

## スナップショット

専用のページはありません。スナップショットは、各画面の書き出しメニューから作ります（[snapshots.md](snapshots.ja.md)）。
テーブル：`snapshots`。

- `POST /api/admin/snapshots`（ID と `/s/{id}` を返す）、`GET /api/admin/snapshots`（本体は含まない）、
  `DELETE /api/admin/snapshots/{id}`。`snapshot.create`、`snapshot.delete`。

監査には、画面、事業者、範囲、算出方法の版を残し、数値は残しません。

## 成績表の発行

専用のページはありません。管理者は **Routes** →「成績表」から、月ごとの成績表を発行または取り下げます
（[route-report-card.md](route-report-card.ja.md)）。テーブル：`report_card_issues`、`route_report_cards`。

- `POST /api/admin/agencies/{id}/report-card-issues`：終わった月の成績表を保存します（`month`、任意の `note`）。`report_card.issue`。
- `POST .../report-card-issues/{issue_id}/withdraw`：取り下げます（`reason` が必須）。その月は再発行できます。`report_card.withdraw`。

終わっていない月は 422、その月の最終日まで集計ができていないときは 409 `aggregates_behind`、すでに発行した月は 409
`already_issued` です。発行した成績表は更新も削除もしません。

## Ask 運用

ルート：`/admin/ask`（`AdminAskOpsPage`）。テーブル：`ask_query_log`。90 日間保存します（`pipeline/retention.py`）。

- `GET /api/admin/ask/queries`：ページ分けしたログ。カードとフォローアップの行は、`route` の絞り込みが `card_signed_in`、`card_signed_out`、`followup` のときだけ出ます。
- `GET /api/admin/ask/funnel`：自由入力のルーターの段階ごとの件数。カードとフォローアップは含みません。
- `GET /api/admin/ask/tools`：直近 `DEFAULT_RANGE_DAYS` 日（日本時間）の、ツールごとのノートブックの利用。

**ノートブックの行には、ユーザー ID、会話 ID、引数、本文がありません。** 呼び出し元について残すのは、カードがログイン中に
動いたかどうかだけです。フォローアップの行は、文脈のツール、所要時間、数値ガードの判定だけを残します。

## 利用状況

ルート：`/admin/usage`（`AdminUsagePage`）。テーブル：`anonymous_activity_daily`、`user_activity_daily`。

- `GET /api/admin/usage`：ログインなしとログイン中の、ルートのテンプレートごと、日ごとのリクエスト数。直近 `days` 日（日本時間、1〜400、既定 30）。`agency_id` で絞れます。

- `anonymous_activity_daily` は、アプリがどれだけ読まれているかを示すサーバー側の唯一の数で、呼び出し元の情報は持ちません
  （[audience.md](audience.ja.md)）。
- ログインなしの呼び出し元はパスに任意の事業者 ID を入れられるので、失敗したログインなしのリクエストは、どの事業者にも
  数えません。そのため `agency_id` で絞ると、それらは除かれます。

## モデル評価

ルート：`/model`（`ModelPage`）。`RequireAdmin` の内側にあります。テーブル：`ml_evaluations`、`ml_live_evaluations`。

- `GET /api/ml/evaluations`：評価した週、最新の週の詳細、最新のライブのスコアカード。

[ml-forecast.md](ml-forecast.ja.md) を参照してください。
