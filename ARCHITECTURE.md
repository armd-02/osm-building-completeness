# システム構成図

OpenStreetMap 建物マッピング率集計の全体構成です。

```mermaid
flowchart TD
    subgraph SRC["データソース"]
        OSM["OpenStreetMap<br/>（自前の Overpass API・日本国内データ）"]
        FGD["基盤地図情報「建築物」<br/>（国土地理院・利用者登録制）"]
        WD["Wikidata<br/>（自治体コードと名称の対応付け）"]
    end

    subgraph PC["集計（個人宅の PC）"]
        DL["手動ダウンロード<br/>第1次メッシュ単位で fgd/ へ配置"]
        EXT["fgd_buildings.py<br/>建築物ポリゴンの抽出 → buildings.csv.gz"]
        DIST["fgd_by_code_stream.py<br/>重心判定で自治体・メッシュへ振り分け"]
        FGDOUT["fgd-by-code/*.json<br/>fgd-mesh-counts.json"]
        CODES["make_codes.py → codes.json<br/>（対象 1,892 件）"]
        AGG["building_completeness.py<br/>自治体ごとに建物を取得し重心で集計"]
        RUN["runner.py（ローテーション）<br/>5分に1件ずつ実行"]
        BYCODE["by-code/*.json<br/>＋ history/*.csv へ追記"]
        PUB["publish.py<br/>index.json 再生成＋都道府県履歴の追記"]
        COV["make_coverage.py（手動実行）<br/>地図用 GeoJSON の再生成"]
        GEOJ["coverage-municipality.geojson<br/>coverage-mesh.geojson（＋概要版）<br/>coverage-dashboard.json"]
    end

    subgraph WEB["公開（GitHub Pages）"]
        REPO["GitHub リポジトリ<br/>armd-02/osm-building-completeness"]
        PAGES["トップ／自治体マップ／メッシュマップ<br/>変遷／リスト／ダウンロード状況"]
    end

    FGD --> DL --> EXT --> DIST --> FGDOUT
    WD --> CODES
    OSM -->|"境界と建物"| AGG
    CODES --> RUN --> AGG
    FGDOUT -->|"分母"| AGG
    AGG --> BYCODE
    BYCODE --> PUB
    BYCODE --> COV --> GEOJ
    PUB -->|"毎日 commit / push"| REPO
    GEOJ --> REPO
    REPO --> PAGES
```

## 処理の流れ

1. **分母（基盤地図情報）**: 第1次メッシュ単位で手動ダウンロードし、`fgd/` に置く。建築物ポリゴンを抽出して建物の重心で自治体と2kmメッシュに振り分け、`fgd-by-code/` にキャッシュする（再ダウンロード時にだけやり直す）。
2. **分子（OpenStreetMap）**: `runner.py` が対象リスト（`codes.json`）を5分に1件ずつ回し、自前の Overpass API からその自治体の建物を取得して集計する。約1週間で全国を一周する。集計のたびに `by-code/<コード>.json` を更新し、`history/<コード>.csv` に1行追記する。
3. **公開**: `publish.py` が毎日1回、`index.json` を作り直し、都道府県別の履歴（`history/pref-*.csv`）に合計を追記して、リポジトリへ commit / push する。GitHub Pages がそのままサイトになる。
4. **地図データ**: `coverage-*.geojson` は毎日の公開には含まれない。自治体の合併・分離を知ったときなどに `make_coverage.py` を手動で実行して再生成する。2kmメッシュでは北方領土を対象外にしている（`nt_cells.txt`）。

## 定期実行と手動作業

| 区分 | 内容 |
|---|---|
| 5分ごと（自動） | ローテーション集計を1件（`runner.py`） |
| 毎日04:30（自動） | `publish.py`（index.json 再生成、都道府県履歴の追記、commit / push） |
| 手動 | 基盤地図情報のダウンロードと `fgd/` への配置 |
| 手動 | `make_coverage.py`（境界・地図データの再生成） |
| 初回のみ | `make_codes.py`（対象リスト生成）、`seed_history.py`（履歴CSVの初期データ） |

## 主なファイル

| ファイル | 役割 |
|---|---|
| `codes.json` | 集計対象の自治体コード一覧 |
| `by-code/<コード>.json` | 自治体ごとの集計値と2kmメッシュ別内訳 |
| `index.json` | 全自治体の一覧（サイトとデータ利用の入口） |
| `history/<コード>.csv` | 自治体ごとの集計履歴 |
| `history/pref-<都道府県コード>.csv` | 都道府県ごとの集計履歴（全国は `pref-00.csv`） |
| `coverage-*.geojson` | 地図表示用データ（自治体別／2kmメッシュ別／ダッシュボード用） |
| `fgd-by-code/<コード>.json` | 基盤地図情報の自治体別集計（キャッシュ） |
| `mesh.html` 用データ | 基盤地図情報のダウンロード状況（陸地2次メッシュ 4,750件の内訳） |
