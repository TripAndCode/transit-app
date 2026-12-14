# Transit Delay App

[English](README.md) | 日本語

Transit Delay App は、日本の事業者が公開している GTFS と GTFS-Realtime のフィードから、
遅延の数値、地図、日英両対応の React ダッシュボードを作ります。

対象は、交通やデータに関心がある人（研究者、学生、記者、交通ファンなど）で、
バスがどれだけ時刻どおりに走っているかをフィードや地域をまたいで比べ、遅延がどこで
いつ起きているかを掘り下げたい人です。公開フィードだけで動き、事業者のシステムや
協力は必要ありません。個人プロジェクト兼ポートフォリオですが、実際に使えるものとして
作っています。[利用者と役割](docs/features/audience.ja.md)では、誰のためのアプリか、
各画面が何に答えるか、どの機能を凍結しているかを説明しています。
[算出方法と訂正方針](docs/methodology.md)（[English](docs/methodology.en.md)）では、
各数値をどう算出するか、何を算出しないか、数値の誤りをどう報告し訂正するかを説明しています。

![広島の全停留所における1時間あたりの計画発車本数（事業者が公開する時刻表から）](docs/images/readme/supply.webp)

| 概況：期間をひと目で | 路線：系統ごとの定時率 |
| --- | --- |
| ![概況画面](docs/images/readme/pulse.webp) | ![路線画面](docs/images/readme/routes.webp) |

スクリーンショットには、広島県バス協会が公開している広島の GTFS・GTFS-Realtime
フィード（CC0）と地理院タイル（© 国土地理院）を使っています。事業者名と路線名は
ぼかしています。

## 概要

**何に答えるか。** バスはフィードごと・地域ごとにどれだけ時刻どおりに走っているか、
そしてどこで、いつ遅れているか。すべての数値には、定義、期間、データの出どころ、
その数値を支えるデータ量が付きます。結果は、定義を記した CSV、グラフ画像、または
スナップショットリンクとして持ち出せます。スナップショットリンクを使えば、
引用した人の誰もが同じ数値を再現できます。

**何ができるか。**

- 24 時間収集しているリアルタイムフィードから、系統・停留所・時間帯・日種別ごとの
  定時率、遅延、運休。
- 時刻表から見た計画上の供給：全停留所の 1 時間あたり発車本数、運行の空白、
  ダイヤ改正ごとの変更点。
- 事業者どうしの比較表。カバー率、観測数、比較できる運行条件で裏付けられるものだけを
  順位付けし、それ以外を順位付けしない理由も示します。
- 停留所（全事業者）と路線軸（全事業者）：1 つの停留所、または連続する停留所の並びを、
  そこを走るすべての事業者について横断して読み取ります。
- 運行間隔から見た団子運転と、乗継ぎ拠点での乗継ぎの確実さ。
- フィード品質の監視と、各フィードの予測時刻を、車両位置が記録した停留所の通過と
  照合するチェック。
- ライブの遅延地図と、1 運行日を通して遅延がどう動いたかを再生する「1日の動きを再生」。
- 調査ノート：カードから実行する既製の分析を、エクスポートや停留所ごとの根拠とともに
  調査として残します。自由記述の質問はまず固定ルールで処理し、残りの質問とカードの
  結果への追加質問は、キルスイッチと管理者の承認のもとで、任意で使える LLM が受け持ちます。
- 全体を通した日英両対応と、事業者、ユーザー、機能フラグ、パイプライン実行を扱う管理画面。

系統ごとの成績表、Excel と PowerPoint のファイルを含む協議会向け報告、実証運行の評価、
乗降データの取り込み、遅延予測は[凍結](docs/features/audience.ja.md#凍結された機能)
しています。コードには残しますが、新しい開発は行いません。

**どう作られているか。**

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

- 常時稼働の小さな収集器（Oracle Cloud の VM）がすべてのフィードをポーリングし、
  取得結果をアプリへ送り、日ごとのアーカイブを Cloudflare R2 に保存します。
- 生のリアルタイム観測（数億行）は ClickHouse にあります。毎日の `analyze` ステップが
  それを日別の集計に変換するため、既定のレポートは生の履歴を走査せず、集計を読みます。
- 各観測は、その運行日に有効だった時刻表（時刻表アーカイブに保存）と照らして判定します。
  そのため新しい時刻表を読み込んでも、過去の日がその時刻表で判定し直されることはありません。
- Postgres には、集計、静的 GTFS（PostGIS）、アプリケーションのデータを置きます。
  FastAPI が、API とビルド済みの SPA を同じオリジンから配信します。

[アーキテクチャ](docs/architecture.ja.md)では、データの流れを詳しく追っています。

**技術スタック。** Python、FastAPI、asyncpg、ClickHouse、PostGIS と pgvector を
入れた Postgres、Cloudflare R2 · React 19（React Compiler 使用）、TanStack Query、
React Router、MapLibre GL、i18next · Docker、GitHub Actions。

**開発の進め方。** バックエンドとフロントエンドのテストファイルは数百あります。CI は
バックエンドのテストを実際の Postgres と ClickHouse に対して並列のシャードで実行し、
フロントエンドのカバレッジ、i18n キーの一致、エントリーチャンクのサイズ、React Compiler
の適用範囲をゲートしています。機能ごとのキルスイッチ、すべての管理操作の監査ログ、
すべてのパイプライン実行の記録、そしてすべてのプルリクエストと全履歴に対する
シークレットスキャンを備えています。

## ローカルで試す

必要なのは Python 3.11 以上（CI と本番イメージは同じマイナーバージョンを使います。
`Dockerfile` を参照）、[Poetry](https://python-poetry.org/) 2.5 以上（`pyproject.toml`
の `requires-poetry`。古い場合は `poetry self update` で更新できます）、Docker Desktop
です。LLM プロバイダーの API キーは任意です（既定は Gemini。`CHAT_PROVIDERS` を参照）。
キーがなくても調査ノートのカードは動き、LLM を使う段階だけがオフになります。

```bash
cp .env.example .env
# Optionally set GEMINI_API_KEY in .env for LLM-backed Ask. Other settings have local defaults.
make bootstrap
make doctor
make serve
```

<http://localhost:8000> を開きます。`make bootstrap` は、依存関係のインストール、
データベースの起動、マイグレーションの適用、事業者の初期登録、フロントエンドの
`api/static/` への組み込みを行います。何度実行しても問題ありません。

## データを読み込む

bootstrap 直後のデータベースは空です。過去のデータは R2 にある収集器のアーカイブから
読み込み、`.env` にそのバケットの `OBJECT_STORE_*` 変数 4 つが必要です。ライブデータは
各事業者の公開フィードから直接取得します。

```bash
make catch-up-from-r2 SEED_DAYS=3 APPLY=1 ANALYZE=1   # history: the archive's last 3 days
poetry run python gtfs_pipeline.py refresh-static     # live: each agency's timetable first,
poetry run python gtfs_pipeline.py ingest_live        # then a sample of its feed into updates_live
```

[運用 ▸ データの読み込み](docs/operations.ja.md#データの読み込み)では、その後の追いつき処理、
各コマンドが行うことと拒否すること、事業者の追加、保存済みの行の修復を説明しています。

## デプロイ

本番は、1 台のホスト上で Compose の `standalone` プロファイルから動いています。ほかの
誰かがデプロイするときと同じ手順です。この手順には Oracle の収集器も R2 も VPS も
LLM キーも要りません。Docker が動く 1 台のマシンで、自分のフィード向けにアプリ全体が
動きます。起動のたびにマイグレーションと ClickHouse のスキーマが適用されるので、
デプロイで手作業のスキーマ操作は要りません。

```bash
GIT_SHA=$(git rev-parse HEAD) docker compose --profile standalone up -d --build app poller
```

[自治体・研究室向けデプロイ手順](docs/deploy-standalone.md)
（[English](docs/deploy-standalone.en.md)）に、必要なことを 1 ページでまとめています。
クローンと `.env`、`add_agency` による事業者の追加とその判定の読み方、管理者としての
ログイン、バックアップ、アップグレードとその頻度、R2 アーカイブからの開始、自動化
されていない作業です。[`feeds/`](feeds/README.md) は、既知のフィードの一覧です。
[Railway](docs/deploy-railway.ja.md) は、公開 URL が必要でホストを用意できない
ときの代替手段です。

## 開発する

```bash
make check                  # fmt-check, lint, typecheck, then test on a throwaway database pair
scripts/run_integration_tests.sh tests/query/test_tool_queries.py -v
scripts/run_full_ci.sh      # CI's backend job, on its own Postgres/ClickHouse pair
```

フロントエンドをホットリロードで開発するときは、`make serve` と並べて
`make frontend-dev`（`:5173` の Vite。API リクエストをプロキシします）を実行します。
Vite 経由でログインするには、`.env` に `FRONTEND_BASE_URL=http://localhost:5173` を
設定します。OAuth のコールバックは引き続き `:8000`（`PUBLIC_BASE_URL`）に届き、
ログイン後のリダイレクトが `:5173` に戻ります。

[`AGENTS.md`](AGENTS.md)（英語）には、フロントエンドを含むチェック項目の一覧と、
すべての貢献者とコーディングエージェントが従うルールをまとめています。テストが
触れてよいデータベース、変更が `main` に届くまでの流れ、マージ前に CI が通すべき
ものです。

## ドキュメント

以下のドキュメントは、どれも日本語と英語の両方で書いています。各ページの冒頭の行で、
もう一方の言語に切り替えられます。`AGENTS.md` などのエージェント向けの指示は英語だけです。

| 知りたいこと | 読むもの |
| --- | --- |
| 誰のためのアプリか、各画面が何に答えるか、どの機能を凍結しているか | [利用者と役割](docs/features/audience.ja.md) |
| 各数値をどう算出するか、何を算出しないか | [算出方法と訂正方針](docs/methodology.md)（[English](docs/methodology.en.md)） |
| データの流れ、時刻表の照合、調査ノートと API の仕組み | [アーキテクチャ](docs/architecture.ja.md) |
| データの読み込み、make ターゲット、設定とキルスイッチ | [運用](docs/operations.ja.md) |
| 自分のホストで動かす | [自治体・研究室向けデプロイ手順](docs/deploy-standalone.md)（[English](docs/deploy-standalone.en.md)） |
| 各機能の詳細 | [機能ガイド](docs/features/) |
| 動作が確認されている公開フィード | [フィードディレクトリ](feeds/README.md) |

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
