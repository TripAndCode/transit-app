# Transit Delay App

[English](README.md) | 日本語

Transit Delay App は、日本のバスがどれだけ時刻どおりに走っているかを、事業者が公開する
GTFS と GTFS-Realtime のフィードから測るアプリです。収集器が 24 時間フィードを取得し、
パイプラインが数億件の観測を日ごとの集計にまとめます。日英両対応のダッシュボードでは、
どこで、いつ遅れているのかを、各数値の定義とデータ量とあわせて確認できます。

収集器、データパイプライン、API、フロントエンド、デプロイまで、設計・開発・運用を
1 人で行っています。個人プロジェクトですが、交通やデータに関心のある人が実際に
使えるものを目指しています。

![広島の全停留所における1時間あたりの計画発車本数（事業者が公開する時刻表から）](docs/images/readme/supply.webp)

| 概況：期間をひと目で | 路線：系統ごとの定時率 |
| --- | --- |
| ![概況画面](docs/images/readme/pulse.webp) | ![路線画面](docs/images/readme/routes.webp) |

スクリーンショットには、広島県バス協会が公開している広島の GTFS・GTFS-Realtime
フィード（CC0）と地理院タイル（© 国土地理院）を使っています。事業者名と系統名は
ぼかしてあります。

## できること

- 系統・停留所・時間帯・曜日区分ごとの定時率、遅延、運休を出します。
- 時刻表から計画上の運行を読みます。全停留所の 1 時間あたりの発車本数、運行の空白、
  ダイヤ改正で何が変わったかがわかります。
- 事業者どうしを比べます。順位は、公平に比べられるときだけ付けます。
- 停留所と路線軸：1 つの停留所、または連続する停留所の区間を、そこを走る全事業者に
  ついて見られます。
- 団子運転と、乗継ぎ拠点での乗継ぎの確実さを見られます。
- フィードの品質をチェックします。各フィードの予測時刻を、車両位置の記録と
  突き合わせる検証も含みます。
- ライブの遅延地図と、1 運行日の遅延の動きを再生する機能があります。
- 調査ノートでは、用意された分析をカードから実行できます。自由記述の質問には、
  任意で LLM が答えます。

結果は、定義付きの CSV、グラフ画像、スナップショットリンクで持ち出せます。
スナップショットリンクなら、引用した数値を誰でも再現できます。誰のためのアプリで、
各画面が何に答えるかは[利用者と役割](docs/features/audience.ja.md)にあります。

系統ごとの成績表、Excel・PowerPoint 付きの協議会向け報告、実証運行の評価、
乗降データの取り込み、遅延予測は[凍結](docs/features/audience.ja.md#凍結された機能)
しています。コードには残しますが、これ以上の開発はしません。

## 仕組み

```mermaid
flowchart LR
  feeds["GTFS / GTFS-RT feeds"] --> collector["Oracle collector"]
  collector -- "daily archives" --> r2[("Cloudflare R2")]
  collector -- "polls, via the API" --> live[("ClickHouse<br/>updates_live")]
  live -- "closed days" --> updates[("ClickHouse<br/>updates")]
  r2 -- "archive ingest" --> updates
  updates --> analyze["analyze"]
  analyze --> agg[("Postgres + PostGIS<br/>agg_* tables")]
  agg --> api["FastAPI"]
  updates -. "narrow filters" .-> api
  api --> spa["React SPA<br/>(ja / en)"]
```

Oracle Cloud の VM で常時動く収集器が、すべてのフィードを取得します。取得した内容は
アプリへ送り、日ごとのアーカイブを Cloudflare R2 に保存します。生の観測は ClickHouse に
入り、毎日の `analyze` が Postgres の集計にまとめます。FastAPI が、その集計とビルド済みの
React アプリを同じオリジンから配信します。データの流れの詳細は
[アーキテクチャ](docs/architecture.ja.md)にあります。

**技術スタック：** Python、FastAPI、asyncpg、ClickHouse、Postgres（PostGIS・pgvector）、
Cloudflare R2 · React 19（React Compiler）、TanStack Query、React Router、
MapLibre GL、i18next · Docker、GitHub Actions

## 設計と品質のポイント

- **2 つのデータベースを得意な役割で使い分けています。** 数億行の生データは ClickHouse に
  置きます。日ごとの集計、PostGIS の時刻表、アプリ自体のデータは Postgres です。
  レポートは集計を読み、生データを走査するのは条件を狭く絞ったときだけです。
- **パイプラインは差分で動きます。** 日ごとの行数の台帳を見て、`analyze` が作り直す日を
  決めます。定義が変わった集計表は、次の実行で全体を作り直します。読み取りだけの
  チェックで、事業者ごとに最新の日の集計を元データと照らします。
- **数値には必ず根拠を付けます。** 各観測は、その運行日に有効だった時刻表と照らして
  判定します。停留所ごとの通過は最新の取得 1 件にまとめ、止まったフィードのような、
  ありえない大きさの遅延は除きます。どの数値にも、定義、期間、データ量が付きます。各ルールと、算出しないものは
  [算出方法](docs/methodology.md)にまとめています。
- **LLM は最後の手段です。** 調査ノートのカードは、決まった SQL ツールを実行します。
  自由記述の質問には、まず固定のルールで答えます。答えられなかったものだけが LLM に
  届き、キルスイッチと管理者の承認で止められます。
- **1 人で運用できる作りです。** データベースで上書きできる機能フラグ、すべての管理操作の
  監査ログ、パイプライン実行の記録があり、管理画面でまとめて確認できます。本番は
  Compose のプロファイル 1 つで、1 台のホストで動いています。
- **本物のデータベースでテストします。** CI は、実際の Postgres と ClickHouse を使って
  バックエンドのテストを並列に実行します。合成フィードを最後まで流し、手計算した結果と
  照らすテストもあります。フロントエンドのカバレッジ、翻訳キーの一致、エントリー
  チャンクのサイズ、React Compiler の適用範囲も確認し、シークレットのスキャンは
  全履歴が対象です。
- **コーディングエージェントと、守らせるルールのもとで作っています。**
  ルールは [`AGENTS.md`](AGENTS.md) にあります。Claude Code のセッションでは、開発用
  データベースへの書き込みと `main` への push をフックが拒否します。どのプルリクエストも、
  独立したレビューと CI の通過を経てからマージする決まりです。

## ローカルで試す

必要なのは、Python 3.11 以上、[Poetry](https://python-poetry.org/) 2.5 以上
（古い場合は `poetry self update` で更新）、Docker Desktop です。LLM の API キーは
任意です。既定のプロバイダーは Gemini です（`CHAT_PROVIDERS` を参照）。キーがなくても、
LLM を使う部分以外はすべて動きます。

```bash
cp .env.example .env
# In .env, uncomment DATABASE_URL, which points at the local Postgres.
# Optionally set GEMINI_API_KEY there for LLM-backed Ask.
make bootstrap
make doctor
make serve
```

<http://localhost:8000> を開きます。`make bootstrap` は、依存関係のインストール、
データベースの起動、マイグレーション、事業者の初期登録、フロントエンドのビルド
（`api/static/` へ）までをまとめて行います。何度実行しても大丈夫です。

## データを読み込む

作ったばかりのデータベースは空です。過去のデータは、収集器が R2 に保存した
アーカイブから読み込みます。`.env` には、そのバケットの `OBJECT_STORE_*` 変数 4 つが
必要です。ライブのデータは、各事業者の公開フィードから直接取得します。

```bash
make catch-up-from-r2 SEED_DAYS=3 APPLY=1 ANALYZE=1   # history: the archive's last 3 days
poetry run python gtfs_pipeline.py refresh-static     # live: each agency's timetable first,
poetry run python gtfs_pipeline.py ingest_live        # then a sample of its feed into updates_live
```

その後の追いつき処理、各コマンドの動作と拒否する条件、事業者の追加、保存済みの
データの修復は、[運用 ▸ データの読み込み](docs/operations.ja.md#データの読み込み)に
あります。

## デプロイ

本番は、1 台のホストで Compose の `standalone` プロファイルを使って動かしています。
ほかの人がデプロイするときも同じ手順です。Oracle の収集器、R2、VPS、LLM キーは
どれも要りません。Docker が動くマシンが 1 台あれば、自分のフィード向けにアプリ全体を
動かせます。マイグレーションと ClickHouse のスキーマは起動のたびに適用されるので、
スキーマを手で操作する必要はありません。

```bash
GIT_SHA=$(git rev-parse HEAD) docker compose --profile standalone up -d --build app poller
```

残りの手順は[自治体・研究室向けデプロイ手順](docs/deploy-standalone.md)
（[English](docs/deploy-standalone.en.md)）の 1 ページにまとめています。事業者の追加、
管理者としてのログイン、バックアップ、アップグレード、R2 アーカイブからの開始などです。
動作が確認されているフィードは [`feeds/`](feeds/README.md) にあります。公開 URL が
必要なのにホストを用意できないときは、[Railway](docs/deploy-railway.ja.md) も使えます。

## 開発する

```bash
make check                  # fmt-check, lint, typecheck, then test on a throwaway database pair
scripts/run_integration_tests.sh tests/query/test_tool_queries.py -v
scripts/run_full_ci.sh      # CI's backend job, on its own Postgres/ClickHouse pair
```

フロントエンドをホットリロードで開発するときは、`make serve` と並べて
`make frontend-dev` を動かします（`:5173` の Vite で、API へのリクエストは
プロキシされます）。Vite 経由でログインするには、`.env` に
`FRONTEND_BASE_URL=http://localhost:5173` を設定します。OAuth のコールバックは
これまでどおり `:8000`（`PUBLIC_BASE_URL`）に届き、ログイン後に `:5173` へ戻ります。

チェック項目の一覧と、人もコーディングエージェントも従うルールは
[`AGENTS.md`](AGENTS.md)（英語）にあります。テストが触ってよいデータベース、変更が
`main` に入るまでの流れ、マージ前に CI で通すべきものなどです。

## ドキュメント

以下のドキュメントは、どれも日本語版と英語版があり、各ページの先頭の行で切り替えられます。
`AGENTS.md` などのエージェント向けの指示は英語だけです。

| 知りたいこと | 読むもの |
| --- | --- |
| 誰のためのアプリか、各画面が何に答えるか、凍結した機能 | [利用者と役割](docs/features/audience.ja.md) |
| 各数値の算出方法と、算出しないもの | [算出方法と訂正方針](docs/methodology.md)（[English](docs/methodology.en.md)） |
| データの流れ、時刻表の照合、調査ノートと API の仕組み | [アーキテクチャ](docs/architecture.ja.md) |
| データの読み込み、make ターゲット、設定とキルスイッチ | [運用](docs/operations.ja.md) |
| 自分のホストで動かす | [自治体・研究室向けデプロイ手順](docs/deploy-standalone.md)（[English](docs/deploy-standalone.en.md)） |
| 機能ごとの詳細 | [機能ガイド](docs/features/) |
| 動作が確認されている公開フィード | [フィード一覧](feeds/README.md) |

## リポジトリ構成

```text
api/                    FastAPI app, auth, routers, middleware
pipeline/               ingest, static loading, aggregation, reports, Ask
db/                     Postgres/PostGIS and ClickHouse schemas
deploy/                 standalone delivery crontab and the VPS ML replica's compose stack
frontend/               React SPA and translations
oracle_cloud/           Oracle VM collector agent (v3): archive fetch, R2 sync, health checks, alerting
scripts/                operational tools and review helpers
tests/                  pytest suites (api, pipeline, query, db, frontend, unit) and fixtures
tools/                  optional local dev tools (GeoSQL/Dekart)
docs/                   methodology, architecture, operations, deployment
docs/features/          feature-specific behavior guides
.claude/                Claude Code workflows and shared skill instructions
.agents/                Codex skills, including links to shared skill instructions
.codex/                 local Codex hook configuration
AGENTS.md               shared coding-agent rules (CLAUDE.md imports them)
```
