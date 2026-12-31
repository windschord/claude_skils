# リポジトリのフォルダ構成規約

品質ゲート・トレース検査・生成物の置き場を固定するための規約です。新規にスキルを導入するリポジトリの規約です。既存のリポジトリの構成は変更しない。別の構成があるときは、その構成を優先し、下の表のパスだけを読み替える（`reqctl.py` は `--dir` / `--src` / `--tests` で変更できる）。

```text
<リポジトリのルート>/
├── spec/                      # 要求の正（CUE）。人が編集するのはここだけ
│   ├── schema.cue             #   スキーマ（assets/templates/spec_schema_template.cue）
│   ├── requirements.cue       #   要求・ストーリー（1ファイル。リストが重複定義にならないため）
│   ├── model/                 #   状態遷移・業務ルールのCUE（変更で段5が動く）
│   ├── nfr/                   #   任意。ipa-nfr-workflow の非機能要件データ（nfr.cue は nfr_workflow.py 経由で更新）
│   └── formal/                #   Alloy / TLA+
├── src/                       # 実装。要求IDをコメント・識別子（`REQ-0012` または `REQ_0012`）で残す（空のうちは .gitkeep を置く）
├── tests/                     # 空のうちは .gitkeep を置く（git は空フォルダを記録しないため）
│   ├── unit/                  #   単体テスト
│   ├── acceptance/            #   実起動の受入テスト（features/ は生成物）
│   └── contract/              #   契約テスト（OpenAPI から生成）
├── docs/
│   ├── requirements/          #   requirements.yaml（spec/ から生成）＋ glossary.yaml（手編集は glossary のみ）
│   │   └── generated/         #   reqctl.py generate の出力（手編集しない）
│   └── …                      #   ユーザー向け文書
├── scripts/
│   ├── reqctl.py              # スキルからコピーしたもの
│   ├── pr_checks.py           # 同上（作業時チェックの検査）
│   └── review_checks.py       # 同上（CodeRabbit の確認の検査。CodeRabbit を使うときだけ）
└── .github/
    ├── workflows/             #   quality-gates.yml / pr-checks.yml / review-checks.yml / release-please.yml
    ├── ISSUE_TEMPLATE/
    ├── PULL_REQUEST_TEMPLATE.md
    └── CODEOWNERS             #   任意。複数人で運用するときの承認者
```

## 規則

- 要求の編集は `spec/` のみ。`docs/requirements/*.yaml`（`glossary.yaml` を除く）と `generated/`、`tests/acceptance/features/`、`tests/contract/` の生成物は手で直さない。生成し直して差分ゼロであることをCIが確認する。
- `spec/nfr/` は ipa-nfr-workflow が管理する別パッケージ（`package nfr`）。段1の `cue vet -c ./spec/...` で型・列挙が検査されるが、`cue export ./spec` の対象には入らない。更新は `nfr_workflow.py` 経由で行い、項目マスタとの照合は `nfr_workflow.py validate` で確かめる。
- CUEを使わないプロジェクトは要求のための `spec/` を作らず（`spec/nfr/` だけは置いてよい。段2の正本チェックは `spec/` 直下の `.cue` があるときだけ動く）、`docs/requirements/<ドメイン>.yaml` を正として手編集する（段1が `reqctl.py validate --check-tests` になる）。
