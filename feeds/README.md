# フィードディレクトリ

[English](README.en.md) | 日本語

`japan.csv` は、GTFS-RT フィードと GTFS 静的 zip の一覧です。新しくデプロイする人は、ここから事業者を選べます（[デプロイ手順](../docs/deploy-standalone.md)）。フィードを一覧に足すときにも読んでください。

この CSV が元データです。`agencies.csv` は `agency_id` を持つ行の写しで、両者が食い違うと `tests/unit/test_feeds_catalogue.py` が失敗します。`scripts/bus_kyo_association_feeds.py` は、広島県バス協会の行をここから読みます。

| 列 | 内容 |
| --- | --- |
| `name_ja` | 事業者名。 |
| `prefecture` | 事業者の本社がある県。協会の一覧には書かれていないので手で補っています。誤りがあれば直してください。 |
| `agency_id` | `agencies.csv` で使う ID。写しを持たない行は空です。 |
| `realtime_url` | TripUpdates のフィード。`https://` で始まり、ほかの行と重複できません。 |
| `static_url` | GTFS 静的 zip。`https://` で始まります。 |
| `ingest_strategy`、`static_strategy` | `seed_agencies` で読み込める行だけに書きます。`agency_id` と同じく、両方とも書くか両方とも空にします。空は「`add_agency` のプローブに任せる」という意味です。 |
| `licence` | 公開元が示すライセンス。 |
| `platform` | フィードを配信しているシステム。 |
| `source` | 行の出どころ。 |
| `verdict`、`verdict_date`、`probe_seconds`、`verdict_reason` | 最後の `add_agency --dry-run` の判定（`pipeline.feed_probe.Verdict` の値）、その日付、ポーリングした秒数、プローブが出力した理由。空は未プローブです。 |
| `coverage_refuted` | プローブで、フィードが値を入れていないと分かった任意の RT フィールド。空白区切りで書き、判定のある行にだけ書けます。 |
| `note` | 補足。 |

判定はその日の記録で、あとからフィードが変わることがあります。各判定の意味は[手順](../docs/deploy-standalone.md)にあります。

## フィードを追加する

1. 公開元から realtime と static の URL を取り、`source` に出どころを書きます。
2. 運行時間中にプローブします。空のフィードは `empty` になるためです。データベースは開発用を使わず、使い捨てのものか、デプロイ手順のスタンドアロン構成の専用データベースを使います。そのスタックを起動した状態で、次を実行します。
   `docker compose --profile standalone exec app python gtfs_pipeline.py add_agency --dry-run --feed-url '<realtime>' --static-url '<static>'`
   ポーリングの長さは既定値です。
3. 判定、日付（`YYYY-MM-DD`）、ポーリングした秒数、出力された理由を付けて行を足します。拒否された場合も、理由は出力のまま書きます。
4. `poetry run pytest tests/unit/test_feeds_catalogue.py` で、列の形式、フィード URL の重複、`agencies.csv` との一致を確かめます。

## ライセンス

- `bus-kyo.or.jp` の行は、広島県バス協会の一覧（<https://www.bus-kyo.or.jp/gtfs-open-data>）から取っています。同ページは、データをクリエイティブ・コモンズ CC0 で提供すると明記しています。フィードが予告なく中断・中止されることがあり、それについて各バス事業者とシステム会社は責任を負わない、とも書かれています。
- `licence` が空の行は、リポジトリに記録がありません。使う前に公開元の利用条件を確認してください。
- フィードに負荷をかけないでください。ポーラーの間隔は、[手順](../docs/deploy-standalone.md)の `POLL_INTERVAL_SEC` の行にあります。
