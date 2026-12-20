# リポジトリのフォルダ構成規約

品質ゲート・トレース検査・生成物の置き場を固定するための規約です。新規にスキルを導入するリポジトリの規約です。既存のリポジトリの構成は変更しない。別の構成があるときは、その構成を優先し、下の表のパスだけを読み替える（`reqctl.py` は `--dir` / `--src` / `--tests` で変更できる）。

```text
<リポジトリのルート>/
├── spec/                      # 要求の正（CUE）。人が編集するのはここだけ
│   ├── schema.cue             #   スキーマ（assets/templates/spec_schema_template.cue）
│   ├── <ドメイン>.cue         #   要求・ストーリー
│   ├── model/                 #   状態遷移・業務ルールのCUE（変更で段5が動く）
│   └── formal/                #   Alloy / TLA+
├── src/                       # 実装。要求IDをコメント・識別子で残す
├── tests/
│   ├── unit/                  #   単体テスト
│   ├── acceptance/            #   実起動の受入テスト（features/ は生成物）
│   └── contract/              #   契約テスト（OpenAPI から生成）
├── docs/
│   ├── requirements/          #   spec/ から生成した YAML ＋ glossary.yaml（手編集しない）
│   │   └── generated/         #   reqctl.py generate の出力（手編集しない）
│   └── …                      #   ユーザー向け文書
├── scripts/
│   └── reqctl.py              # スキルからコピーしたもの
└── .github/
    ├── workflows/             #   quality-gates.yml / release.yml
    ├── ISSUE_TEMPLATE/
    ├── PULL_REQUEST_TEMPLATE.md
    └── CODEOWNERS             #   spec/ と実機検証の承認者（人）
```

## 規則

- 要求の編集は `spec/` のみ。`docs/requirements/*.yaml`（`glossary.yaml` を除く）と `generated/`、`tests/acceptance/features/`、`tests/contract/` の生成物は手で直さない。生成し直して差分ゼロであることをCIが確認する。
- CUEを使わないプロジェクトは `spec/` を作らず、`docs/requirements/<ドメイン>.yaml` を正として手編集する（段1が `reqctl.py validate` だけになる）。
- `CODEOWNERS` で `spec/` と `docs/requirements/` の承認者を人に固定する。
- 言語固有の構成（`package.json`、`pyproject.toml`、`go.mod` など）は、各言語の一般的な置き場に従う。
