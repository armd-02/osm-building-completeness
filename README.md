# OpenStreetMap 建物マッピング率集計

日本国内の市区町村（および政令指定都市の区）ごとに、OpenStreetMap に登録されている建物の棟数と面積を集計し、自治体コード単位の JSON として公開するプロジェクトです。

## 仕組み

- 集計は個人宅の PC で実行しています。自前の Overpass API（日本国内データ）から建物の形状を取得し、建物の重心が属する自治体に振り分けて数えます。
- 対象は全国 1,892 件程度（市区町村から政令指定都市の市を除き、代わりに区を対象に含む）。5 分に 1 件ずつ順に更新するローテーション方式で、約 1 週間で全国を一周します。
- 自治体の境界ポリゴンは初回だけ生成してキャッシュし、毎回の集計では再利用します。
- 結果は毎日 1 回、このリポジトリへ commit / push されます。さくらのレンタルサーバー等は使っていません。

## データ

- `index.json` — 全自治体の一覧（コード、名称、棟数、面積、更新日）。各要素の項目は次のとおりです。
  - `code` / `name` — 自治体コードと名称
  - `osm_count` / `osm_area_m2` — OpenStreetMap の建物棟数と面積合計（㎡）
  - `gsi_count` / `gsi_area_m2` — 基盤地図情報「建築物」の棟数と面積合計（㎡）
  - `rate_count` / `rate_area` — カバー率（%）。棟数ベースと面積ベース
  - `updated` — OpenStreetMap 側データの取得日
  - ファイル全体に `generated`（一覧生成日）と `count`（件数）を含みます
- `by-code/<自治体コード>.json` — 自治体ごとの集計値と2kmメッシュ別内訳。項目は `code`、`name`、`osm_count`、`osm_area_m2`、`updated` と、2kmメッシュコードをキーに棟数・面積を格納した `mesh` です。
- `codes.json` — ローテーション対象のコード一覧
- `coverage-municipality.geojson` / `coverage-mesh.geojson` — カバー率マップ用の GeoJSON（自治体別／2kmメッシュ別）。各フィーチャに棟数・面積・カバー率と、OpenStreetMap データ取得日・基盤地図情報のデータ日付範囲を含みます。境界フィーチャには都道府県コード・種別・OpenStreetMap リレーション ID・Wikidata ID のメタ情報も付いています（出典: OpenStreetMap、ODbL）。
- `coverage-dashboard.json` — トップページの日本地図用に、自治体ごとの SVG パス（本土・沖縄・小笠原の3ウィンドウに投影済み）とカバー率（棟数）を収めた軽量データ。`make_dashboard_geojson.py` が `coverage-municipality.geojson` から生成します（`make_coverage.py` の実行時に自動で再生成されます）。

GitHub Pages でも同じファイルを取得できます（例: `https://armd-02.github.io/osm-building-completeness/by-code/27207.json`）。

## マッピング率について

カバー率は、分子を OpenStreetMap の建物、分母を国土地理院 基盤地図情報「建築物」（外周線ポリゴン）の棟数・面積として計算しています。分母は4桁メッシュ（第1次地域区画）単位でダウンロードし、建物の重心が属する自治体・2kmメッシュに振り分けて集計しています（データの無いメッシュは分母から除外）。

重心で振り分ける方式のため、市境をまたぐ大きな建物（工場・倉庫など）は隣の自治体に数えられる場合があります。

## 手動実行

```sh
python3 make_codes.py            # codes.json の生成（初回のみ）
python3 building_completeness.py --code 27207   # 1 件だけ集計
python3 runner.py                # ローテーションを 1 件進める
python3 publish.py               # index.json を作り直して commit / push
```

## ライセンスと出典

集計元の地図データは OpenStreetMap です。© OpenStreetMap contributors（ODbL）。自治体コードの対応付けには Wikidata も利用しています。
