# 実証運行の評価

[English](experiments.md) | 日本語

**凍結中。** 実証運行の評価はコードに残り、今も動きます。ただし新しい開発はしません。理由は[利用者と役割](audience.ja.md#凍結された機能)にあります。

実験は、管理者が定義する実証運行です。期間、対象系統、対照系統、実証前の日数を持ち、実証後の期間と結節点の場所は任意です。実験の画面は、各系統を実証の前・中・後で比べます。事業者をまたいで比べられます。数値の定義は手法の「実証運行の評価」（[日本語](../methodology.md#実証運行の評価)、[英語](../methodology.en.md#pilot-evaluations)）にあります。

## 場所

- 画面は `/experiments` と `/experiments/:experimentId` です。管理者は `/admin/experiments` で実験を定義します（[admin-control-room.ja.md](admin-control-room.ja.md#実証運行の評価)）。
- コードは `pipeline/reports/experiments.py`（`compare`）、`api/routers/experiments.py`、`api/routers/admin_experiments.py` です。
- テーブルは `experiments`、`experiment_routes`、`experiment_hub_stops` です。`format=xlsx` でワークブックに書き出せます（[office-exports.ja.md](office-exports.ja.md)）。

## 知っておくこと

- 管理者が書いた行が唯一の写しです。どこも作り直さないので、ダウン方向のマイグレーションはデータを失います。
- メンバーは路線コードで、外部キーは張りません。そのため、廃止された系統も履歴が残ります。結節点は、analyze が場所の番号を振り直すので、その停留所の集まりとして保存します。
- フィードに基づく数値は、事業者をまたいで差を取りません。差は、どれか 1 つのセルに区間がないと非公開になります。
- 1 つの路線コードの中の行先や経路の違いは区別しません。路線の集計がそれを持たないためです。
