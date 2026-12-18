# Transit Delay App

[English](README.md) | 日本語

[![CI](https://github.com/TripAndCode/transit-app/actions/workflows/ci.yml/badge.svg)](https://github.com/TripAndCode/transit-app/actions/workflows/ci.yml)

日本のバスは、どれだけ時刻どおりに走っているのか。事業者は、時刻表と車両のリアルタイムの
予測を、GTFS と GTFS-Realtime という形式のオープンデータで公開しています。このアプリは
そのフィードを 24 時間取得し、各停留所の発着をその日に有効な時刻表と照らして、どこで、
いつ遅れているかを日本語と英語で示します。どの数値にも、定義、期間、データ量が付きます。

収集器、パイプライン、API、フロントエンド、デプロイまで、設計・開発・運用はすべて
1 人で行っています。

![広島の全停留所における1時間あたりの計画発車本数](docs/images/readme/supply.webp)

| 概況：期間をひと目で | 路線：系統ごとの定時率 |
| --- | --- |
| ![概況画面](docs/images/readme/pulse.webp) | ![路線画面](docs/images/readme/routes.webp) |

データ：広島県バス協会が公開している広島のフィード（CC0）。地図：地理院タイル
（© 国土地理院）。事業者名と系統名はぼかしてあります。

## 答えられる問い

- どの系統・停留所・時間帯が遅れているか。それは良くなっているか、悪くなっているか。
- 事業者どうしを比べるとどうか。順位は、データが比べられるときだけ付けます。
- 時刻表は何を約束しているか。1 時間あたりの発車本数、運行の空白、ダイヤ改正で変わった
  ことがわかります。
- 各フィードのデータは、どこまで信頼できるか。

ほかに、ライブの遅延地図、団子運転と乗継ぎのチェック、用意された分析を実行できる
調査ノートがあります。結果は、定義付きの CSV や、その数値を再現できるリンクで
持ち出せます。

## 仕組み

```mermaid
flowchart LR
  feeds["GTFS / GTFS-RT feeds"] --> poller["poller"]
  poller --> live[("ClickHouse<br/>today's polls")]
  live -- "day closes" --> updates[("ClickHouse<br/>raw history")]
  r2[("R2 archive<br/>(optional)")] -- "ingest" --> updates
  updates --> analyze["daily analyze"]
  analyze --> agg[("Postgres + PostGIS<br/>daily aggregates")]
  agg --> api["FastAPI"]
  api --> spa["React SPA"]
```

アプリは 1 台のホストで Docker Compose を使って動き、フィードを自分で取得します。生の
観測は ClickHouse に入ります。1 日が終わると、`analyze` が各観測を時刻表と照らして
日ごとの集計を Postgres に書き、FastAPI がそれを React アプリとあわせて配信します。
任意で、Oracle Cloud 上で常時動く収集器が、すべてのフィードを Cloudflare R2 に
アーカイブします。データの流れは[アーキテクチャ](docs/architecture.ja.md)で追えます。

**技術スタック：** Python、FastAPI、asyncpg、ClickHouse、Postgres（PostGIS）、
Cloudflare R2 · React 19（React Compiler）、TanStack Query、MapLibre GL、i18next ·
Docker、GitHub Actions

## 設計判断

- **2 つのデータベース。** 数億行の生データは ClickHouse に置きます。日ごとの集計、
  時刻表、アプリ自体のデータは Postgres です。画面は集計を読み、生データを走査するのは
  条件を狭く絞ったときだけです。
- **差分で動く analyze。** 日ごとの行数の台帳を見て、作り直す日を決めます。定義が
  変わった集計表は、全体を作り直します。
- **根拠のある数値。** 各日をその日の時刻表で判定し、停留所ごとの発着は 1 回だけ数え、
  ありえない遅延は除きます。各数値の定義は[算出方法](docs/methodology.md)にあります。
- **LLM が選ぶのはツールで、数値ではありません。** 調査ノートのカードは、決まった SQL を
  実行します。自由記述の質問はまず固定のルールに回り、モデルは同じツールの中から選ぶ
  だけです。キルスイッチで止められます。

各判断の理由と代償は[アーキテクチャ ▸ 設計判断](docs/architecture.ja.md#設計判断)にあります。

## 品質の確かめ方

CI は、実際の Postgres と ClickHouse を使ってバックエンドのテストを実行します。合成
フィードを最後まで流し、手計算した結果と照らすテストも含みます。フロントエンドの
カバレッジ、翻訳キーの一致、バンドルサイズも確認し、履歴のシークレットをスキャンします。

開発にはコーディングエージェントを使い、[`AGENTS.md`](AGENTS.md) のルールに従わせて
います。開発用データベースへの書き込みと `main` への push はフックが拒否し、どの
プルリクエストも、独立したレビューと CI の通過が必要です。

## ローカルで動かす

必要なのは、Python 3.11 以上、[Poetry](https://python-poetry.org/) 2.5 以上、
Node.js 22 以上、Docker です。LLM の API キーは任意です。なくても、止まるのは LLM の
段階だけです。

```bash
cp .env.example .env   # then uncomment DATABASE_URL in .env
make bootstrap         # dependencies, databases, migrations, agencies, the built frontend
make serve             # open http://localhost:8000
```

起動した直後は、データがありません。別のターミナルで次の 2 つを実行すると、各事業者の
時刻表と、ライブフィードを 1 回取得した分が読み込まれ、今日の画面に表示されます。

```bash
poetry run python gtfs_pipeline.py refresh-static
poetry run python gtfs_pipeline.py ingest_live
```

過去のデータとレポートには、さらにデータが要ります。読み込み方と開発時のチェックは
[運用](docs/operations.ja.md)にあります。

自分のフィード向けに動かすなら、Docker が動くマシン 1 台で足ります。
[自治体・研究室向けデプロイ手順](docs/deploy-standalone.md)を見てください。動作が
確認されているフィードは [`feeds/`](feeds/README.md) にあります。

## ドキュメント

| 知りたいこと | 読むもの |
| --- | --- |
| 誰のためのアプリか、各画面が何に答えるか、凍結した機能 | [利用者と役割](docs/features/audience.ja.md) |
| 各数値の算出方法と、算出しないもの | [算出方法と訂正方針](docs/methodology.md) |
| その決まりを実装するコード | [遅延分析の仕組み](docs/delay-analysis.ja.md) |
| データの流れと、この作りにした理由 | [アーキテクチャ](docs/architecture.ja.md) |
| データの読み込み、コマンド、設定 | [運用](docs/operations.ja.md) |
| 自分のホストで動かす | [自治体・研究室向けデプロイ手順](docs/deploy-standalone.md) |
| 機能ごとの詳細 | [機能ガイド](docs/features/) |
| コードの場所 | [アーキテクチャ](docs/architecture.ja.md#コードの場所) |
