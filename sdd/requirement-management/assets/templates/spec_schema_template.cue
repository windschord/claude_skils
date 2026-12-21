package spec

import "strings"

// 要求レジストリのスキーマ（data_model_ja.md の主要項目。measures などの詳細は reqctl.py が検査する）。
// 要求・ストーリーは spec/requirements.cue の1ファイルに書く。docs/requirements/requirements.yaml は cue export の生成物。

#ID:      =~"^REQ-[0-9]{3,}$"
#StoryID: =~"^US-[0-9]{3,}$"
#Date:    =~"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"

#Verification: {
	kind:             "test" | "manual" | "metric" | "review" | "acceptance"
	ref:              string & !=""
	observable?:      string // acceptance の合格条件（ユーザーが観測できる結果）
	method?:          "device" | "manual"
	last_verified?:   #Date
	verified_by?:     string // 確認した人。AI・botは不可
	verified_digest?: =~"^[0-9a-f]{12}$" // 確認した対象の指紋（reqctl.py digest の値）。要求文や検証手段が変わると一致しなくなる
	// manual は種別（method）が必須
	if kind == "manual" {
		method: "device" | "manual"
	}
}

#Requirement: {
	id:              #ID
	title:           string & !=""
	statement:       string & !=""
	type:            "functional" | "quality" | "constraint"
	status:          "draft" | "active" | "deprecated" | "superseded"
	priority:        "must" | "should" | "could" | "wont"
	stories?:        [...#StoryID]
	depends_on?:     [...#ID]
	supersedes?:     [...#ID]
	conflicts_with?: [...#ID]
	design_refs?:    [...string]
	rationale: {
		why:          string & strings.MinRunes(10)
		source?:      string
		decided_at?:  #Date
		tradeoff?:    string
		retired_why?: string
		...
	}
	verification?: [...#Verification]
	// status: active なら verification 必須
	if status == "active" {
		verification: [_, ...]
	}

	// measures / asserts / forbids などは reqctl.py 側で検証する
	...
}

#Story: {
	id:         #StoryID
	as_a:       string & !=""
	i_want:     string & !=""
	so_that:    string & !=""
	status?:    "draft" | "active" | "done" | "dropped"
	rationale?: {...}
	...
}

requirements: [...#Requirement]
stories:      [...#Story]
