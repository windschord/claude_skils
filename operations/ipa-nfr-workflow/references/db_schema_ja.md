# データ形式・制約スキーマリファレンス

`nfr_workflow.py` が管理するデータの保存形式（CUE）、2つの制約スキーマ（CUE・SQL DDL）、各サブコマンドの入出力形式を定義する。

## データ保持の仕組み（CUE単一正＋2段の検証）

requirement-management（`spec/` のCUEが正、構造は `cue vet`、参照は `reqctl.py`）と同じ分担にそろえている。

- **永続化される正データはCUEファイル（`nfr.cue`、`package nfr`）ただ1つ**。Git diffで変更をレビューできる
- **全サブコマンドが起動時に2段で検証する**（`init` は保存時のラウンドトリップ検証で同じ処理を受ける）

| 段 | 仕組み | 検証内容 | 定義 |
|----|--------|----------|------|
| 1 | `cue export <nfr.cue> scripts/nfr_schema.cue` | 型・列挙・形式（モデルシステム1〜3、顧客判定・状態の許容値、レベル L0-L5、項目ID形式、自由記述の制御文字、未定義フィールドの拒否、同一キーへの矛盾した値） | `scripts/nfr_schema.cue` |
| 2 | インメモリSQLite（`:memory:`）へ全行INSERT | 項目マスタとの照合（FK）・一意性（PK）・NOT NULL | `scripts/nfr_schema.sql` |

- **SQLiteはディスクに保存されない**。データの変更（手編集含む）は次のコマンド実行時に必ず両方の検証を受ける
- **保存はラウンドトリップ検証つき**: 「検証済みインメモリDBの直列化（CUE）→ 再ロードによる2段の再検証 → 内容一致確認 → 原子的rename」の順で行われ、制約違反の内容や壊れたファイルが残ることはない
- 手編集後の明示的な確認には `validate` サブコマンドを使う。値の手修正は可能だが、保存のたびにファイル全体を書き直すため、手で足したコメントや式は次の保存で失われる（補足は `note` に書く）
- **同時更新の検出**: 読み込み後に別プロセスがデータファイルを更新していた場合、保存を中止してエラー終了する（先の更新を上書きして消さないため）。厳密な排他制御ではないので、同じデータファイルに対するコマンドは並行実行せず順に実行すること
- `cue` コマンドが必要（例: `brew install cue-lang/tap/cue` / `go install cuelang.org/go/cmd/cue@latest`）。別の場所の `cue` を使う場合は環境変数 `CUE_BIN` で指定する

## 置き場所とスキーマの複製

- 既定の置き場所は `spec/nfr/nfr.cue`。`init` は同じフォルダにスキル同梱のスキーマを `nfr_schema.cue` として複製する
- 1フォルダに置けるデータファイルは1つ。同じフォルダの `.cue` は `cue vet` で同じパッケージとして合成されるため、複数案件は1件目から `spec/nfr/<案件名>/nfr.cue` のように兄弟のフォルダに分ける。親子のフォルダには置かない（`cue.mod` のあるリポジトリでは親フォルダの同じパッケージが子に合成される）。`init` は別の `.cue` があるフォルダ（`spec/` 直下を含む）や、親子のフォルダに別の案件があるときは作らない
- 品質ゲート段1が検査するのは型・列挙・形式まで。項目マスタとの照合は `validate` で確かめる
- requirement-management の品質ゲートを入れたリポジトリでは、段1の `cue vet -c ./spec/...` がこのフォルダも検査する（`spec/` 直下の要求 `package spec` とは別パッケージなので互いに干渉しない。`cue export ./spec` の対象にも入らない）
- スクリプト自身は常にスキル同梱のスキーマで検証する。複製が古い・ない場合は `validate` が警告するので、`sync-schema --data <path>/nfr.cue` で同梱版に合わせる

## 保存形式（nfr.cue）

```cue
package nfr

format_version: 1 // 1のみ許容（省略時は1とみなし、保存時に書き戻される）
project: {
	system_name: "B2B受発注管理SaaS"
	model_system: 2 // 1〜3のみ許容
	master_file: null // カスタム項目マスタ使用時のみ。データファイルのあるフォルダ基準の相対パス（initが変換して保存）
	created_at: "2026-07-24 11:41:00"
	updated_at: "2026-07-24 11:41:00"
}
selections: { // 項目IDをキーとするマッピング（同一キーへの矛盾した値はエラー）
	"A.2.1.1": {
		item_name: "稼働率" // 参考表示（保存のたびにマスタから自動付記。編集しても無視される）
		priority: "高" // 同上
		level: "L3" // L0〜L5・空文字・null のみ許容
		value: "99.9%"
		note: "推奨値で合意"
		customer_judgement: "未確認" // 未確認/承認/要修正/要協議のみ許容
		// judged_at: "..." 顧客判定が付くと入る。いまの判定が載っていたExcelの出力日時
		updated_at: "2026-07-24 11:41:00"
	}
}
feedback: [ // 指摘のリスト
	{
		id: 1
		kind: "item" // item / out_of_grade のみ許容。item は item_id 必須
		item_id: "A.2.1.1" // マスタに存在するIDのみ許容（段2のFK）
		item_name: "稼働率" // 参考表示
		classification: null
		feedback: "稼働率は99.95%にしてほしい"
		background: null
		requested_priority: null
		judgement: "要修正"
		response: null
		status: "open" // open/accepted/rejected/reflected のみ許容
		imported_at: "2026-07-24 11:45:00"
	},
]
```

## 制約スキーマ定義（CUE）

型・列挙・形式の正定義は `scripts/nfr_schema.cue`。project・selections の各項目・feedback の各要素は閉じた定義（`#Project` / `#Selection` / `#Feedback`）なので未定義のフィールドは拒否され、selections は `close()` で項目ID形式でないキーを拒否する。トップレベルの未定義キーはスクリプトが拒否する。

## 制約スキーマ定義（SQL）

**マスタ照合・一意性の正定義は `scripts/nfr_schema.sql`**。全コマンドがインメモリSQLite構築時にこのSQLファイルを読み込み、データの全行が以下の制約検証を受ける。スキーマ変更はSQLファイルに対して行うこと（Pythonコード内にDDLを重複定義しない）。値の許容範囲を変える場合は `nfr_schema.cue` と両方をそろえる。

```sql
-- プロジェクト情報（1案件=1データファイル のため常に1行）
CREATE TABLE IF NOT EXISTS project (
    id           INTEGER PRIMARY KEY CHECK (id = 1),   -- 固定値1
    system_name  TEXT    NOT NULL,                     -- 対象システム名
    model_system INTEGER NOT NULL
                 CHECK (model_system IN (1, 2, 3)),    -- IPAモデルシステム分類
    master_file  TEXT,                                 -- カスタム項目マスタCSVのパス（既定時はNULL）
    created_at   TEXT    NOT NULL,                     -- 作成日時（JST）
    updated_at   TEXT    NOT NULL                      -- 更新日時（JST）
);

-- 項目マスタ（全コマンドが assets/master/ipa_nfr_items_ja.csv から毎回ロード。データファイルには保存されない）
CREATE TABLE IF NOT EXISTS nfr_items (
    item_id         TEXT PRIMARY KEY NOT NULL,         -- IPA 4階層ID（例: A.2.1.1）
    category        TEXT NOT NULL,                     -- カテゴリ記号（A〜F）
    category_name   TEXT NOT NULL,                     -- カテゴリ名（可用性 等）
    item_name       TEXT NOT NULL,                     -- 項目名
    question        TEXT,                              -- ヒアリング質問文（何を聞くか）
    metric_hint     TEXT,                              -- メトリクス・記入例
    priority        TEXT NOT NULL
                    CHECK (priority IN ('高', '中', '低')),  -- 後続作業への影響度による優先度
    priority_reason TEXT,                              -- 優先度の分類理由
    duplicate_of    TEXT                               -- 重複項目（○マーク）の代表項目ID
);

-- 対象システムの選択結果（ヒアリング結果の登録先。registerでUPSERT）
CREATE TABLE IF NOT EXISTS selections (
    item_id            TEXT PRIMARY KEY NOT NULL
                       REFERENCES nfr_items(item_id),  -- 対象項目
    level              TEXT,                           -- 選択レベル（L0-L5。無い項目は空）
    value              TEXT,                           -- 選択値・具体値
    note               TEXT,                           -- 備考・設計根拠
    customer_judgement TEXT DEFAULT '未確認'
                       CHECK (customer_judgement IN
                              ('未確認', '承認', '要修正', '要協議')),  -- 顧客判定
    judged_at          TEXT,                           -- いまの判定が載っていたExcelの出力日時（値を変えて未確認に戻した時は、その日時）
    updated_at         TEXT NOT NULL                   -- 更新日時（JST）
);

-- 顧客指摘（import-feedbackでExcelから取り込み。指摘本文の完全一致で重複排除）
CREATE TABLE IF NOT EXISTS feedback (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,  -- 指摘番号
    kind               TEXT NOT NULL
                       CHECK (kind IN ('item', 'out_of_grade')),
    item_id            TEXT REFERENCES nfr_items(item_id), -- 対象項目（out_of_gradeは原則NULL）
    classification     TEXT,                               -- 顧客記入の分類（out_of_gradeのみ）
    feedback           TEXT NOT NULL,                      -- 指摘・要求内容
    background         TEXT,                               -- 背景・理由（out_of_gradeのみ。シートの備考は「（備考）」を付けて末尾に足す）
    requested_priority TEXT,                               -- 顧客の希望優先度（out_of_gradeのみ）
    judgement          TEXT,                               -- 指摘時の顧客判定（itemのみ）
    response           TEXT,                               -- 対応方針（ユーザー承認後に記録）
    status             TEXT NOT NULL DEFAULT 'open'
                       CHECK (status IN ('open', 'accepted', 'rejected', 'reflected')),
    imported_at        TEXT NOT NULL                       -- 取り込み日時（JST）
);
```

## スキーマ設計の補足

- **project**: 1案件=1データファイルの設計のため `CHECK (id = 1)` で1行に制限している
- **nfr_items.question**: ヒアリングで「何を聞くか」の正定義。`hearing-sheet` サブコマンドがこの列から質問一覧を機械生成する
- **nfr_items.duplicate_of**: IPAの重複項目（○マーク）の代表項目ID（例: C.1.1.1 → A.1.1.1）。`check` が両者の値一致を検証する
- **selections.note**: 推奨値の仮設定時は「推奨値（要確認）」と明記するルール
- **selections.customer_judgement**: Excel取込（import-feedback）で更新。CHECK制約の許容値外はスクリプトが取込時に警告してスキップする。一度付いた判定は、`judged_at` より前に出力したExcelでは変えない。出力した時に入っていた判定のままの行（隠し列「出力時の判定」と同じ）では、判定も `judged_at` も変えない（「要修正」「要協議」のままコメントを書いた行を除く。隠し列が無いときはどの行も、並べ替えで隠し列だけがずれたときは項目IDの合わない行を、回答として扱う）。同じ日時（同じExcelを分けて返した場合）は後から取り込んだほうを採って警告を出すが、「要修正」「要協議」から「承認」には戻さない
- **project.created_at**: `system_name` と合わせて案件の識別に使う（Excelの3行目と、運用設計書Markdownの最後の行の目印）。手で変えると、出力済みのExcelが別の案件のものとして扱われる。データを写して別の案件を始めるときは、写した側を始めた日時に変える
- **selections.judged_at**: 1.1.0 で足した任意の項目。1.0.0 のデータはそのまま読めるが、`judged_at` の入ったデータは 1.0.0 のスキルでは読めない。案件フォルダのスキーマは `sync-schema` で合わせる。1.0.0 に戻すときは、先にデータを控え（Git のコミットなど）、`judged_at` の行を全部消して `nfr_schema.cue` も 1.0.0 のものに戻す。判定と指摘は残るが、古いExcelを見分ける日時は失われるので、戻した後は出力し直したExcelだけを取り込む。設計書も `generate-design` で作り直す（1.1.0 の本文の最後の目印が、Wordにそのまま出る）
- **feedback.kind**: `item`（グレード項目への指摘）/ `out_of_grade`（グレードでは表現できない要求）。out_of_gradeは `update-feedback --item-id` で後から項目へ紐付け可能
- **feedback.status**: `open`（未対応）→ `accepted`（受入・設計書へ反映予定）→ `reflected`（反映済み）、または `rejected`（見送り。理由をresponseに記録）

## register用JSON形式

```json
{
  "selections": [
    {
      "item_id": "A.2.1.1",
      "level": "L3",
      "value": "99.9%",
      "note": "モデルシステム2の推奨値"
    },
    {
      "item_id": "C.1.2.5",
      "level": "",
      "value": "1時間毎の増分＋日次フル",
      "note": "RPO 1時間以内に対応"
    }
  ]
}
```

- `item_id`: 必須。マスタに存在しないIDはスキップされ、警告が表示される
- `level`: L0-L5のレベル値がある項目のみ。ない場合は空文字またはnull
- `value`: 具体値。未定の場合でも登録する場合は「[要確認]」等を記載
- `level` と `value` がどちらも空（空白のみを含む）の要素はエラーになる（手編集でそうした場合もロード時にエラー。未登録に戻すなら selections から項目ごと削除する）。`value` と `note` にタブ・改行以外の制御文字は使えない（Excel・Wordに出力できないため）
- `note`: 設計根拠・補足。省略可
- トップレベルが配列のJSON（`[{...}, ...]`）も受け付ける
- 同一item_idを再登録すると上書き（UPSERT）される。顧客判定（customer_judgement）は、`level` と `value` が変わらない限り保持される。**`level` または `value` が変わった項目は「未確認」へ戻る**（顧客が承認したのは変更前の値であるため。`note` のみの変更では戻らない）

## statusのライフサイクル

```text
selections.customer_judgement:
  未確認 → （import-feedback）→ 承認 / 要修正 / 要協議

feedback.status:
  open（取り込み直後）
    → accepted（ユーザー承認済み・設計書へ反映予定）→ reflected（設計書へ反映済み）
    → rejected（見送り。responseに理由を記録）
```

## データの確認方法

正データはCUEのテキストなのでエディタ・Git diffでそのまま確認できる。集計・横断確認にはサブコマンドを使う:

```bash
# 登録状況・指摘対応状況のサマリー
python3 <スキルディレクトリ>/scripts/nfr_workflow.py status --data nfr.cue

# 全項目の現在値一覧（未登録含む）
python3 <スキルディレクトリ>/scripts/nfr_workflow.py hearing-sheet --data nfr.cue --all

# 未対応の指摘一覧（JSON）
python3 <スキルディレクトリ>/scripts/nfr_workflow.py list-feedback --data nfr.cue --status open

# 手編集後の制約検証（スキーマ複製が古い・ない場合は警告）
python3 <スキルディレクトリ>/scripts/nfr_workflow.py validate --data nfr.cue
```
