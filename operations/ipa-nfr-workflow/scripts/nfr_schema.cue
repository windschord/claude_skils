package nfr

// =============================================================
// IPA非機能要求グレード ワークフロー データスキーマ（CUE）
//
// 正データは nfr.cue（package nfr）ただ1つ。本スキーマは
//   - nfr_workflow.py の全コマンドが読み込み時に `cue export` で適用する
//   - init がデータファイルと同じフォルダへ複製する（spec/nfr/ に置けば
//     requirement-management の品質ゲート段1 `cue vet -c ./spec/...` でも検査される）
// 1フォルダに置けるデータファイルは1つ（同じフォルダの .cue は同じパッケージとして合成されるため）。
// 役割分担: 値の型・列挙・形式は本スキーマ（cue vet）、項目マスタとの照合・
// 一意性・業務ルールは nfr_workflow.py（nfr_schema.sql のインメモリSQLiteと check）。
// =============================================================

#DateTime: =~"^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}$" // JST
#ItemID:   =~"^[A-F]\\.[0-9]+\\.[0-9]+\\.[0-9]+$"                     // IPA 4階層ID（例: A.2.1.1）
#Priority: "高" | "中" | "低"
// 自由記述の文字列。Excel・Wordに出力できない制御文字（タブ・改行・復帰を除く）を拒否する
#Text: string & !~"[\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f]"

#Project: {
	system_name:  #Text & !=""
	model_system: 1 | 2 | 3 // IPAモデルシステム分類
	master_file?: string | null // カスタム項目マスタCSVのパス（既定マスタ使用時は null）
	created_at?:  #DateTime
	updated_at?:  #DateTime
}

#Selection: {
	item_name?: string | null   // 参考表示（保存のたびにマスタから自動付記。編集しても無視される）
	priority?:  #Priority | null // 同上
	level?:     "" | =~"^L[0-5]$" | null
	value?:     #Text | null
	note?:      #Text | null
	customer_judgement?: "未確認" | "承認" | "要修正" | "要協議"
	judged_at?:          #DateTime // いまの判定が載っていたExcelの出力日時（値を変えて「未確認」に戻した時は、その日時）
	updated_at?:         #DateTime
}

#Feedback: {
	id:                  int & >=1
	kind:                "item" | "out_of_grade"
	item_id?:            #ItemID | null
	item_name?:          string | null // 参考表示
	classification?:     #Text | null
	feedback:            #Text & !=""
	background?:         #Text | null
	requested_priority?: #Text | null
	judgement?:          #Text | null
	response?:           #Text | null
	status?:             "open" | "accepted" | "rejected" | "reflected"
	imported_at?:        #DateTime
	// グレード項目への指摘は対象項目が必須
	if kind == "item" {
		item_id: #ItemID
	}
}

// データ全体。#141 の spec_schema_template.cue と同じく、フィールドごとに定義を当てる。
// 定義（#Project 等）は閉じた構造なので未定義のフィールドは拒否される。selections は
// close() で項目ID形式でないキーを拒否する（cue.mod の language.version に依存しない書き方）。
// トップレベルの未定義キーは nfr_workflow.py が拒否する。
format_version: 1
project:        #Project
selections:     close({[#ItemID]: #Selection})
feedback: [...#Feedback]
