# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## プロジェクト概要

Claude Codeのスキルコレクションです。SDD（ソフトウェア設計ドキュメント）管理スキル群を中心に、分析・インタビュー・ユーティリティスキルを提供します。

## リポジトリのドキュメント構造

このリポジトリには2種類のドキュメントがあります:

| 種類 | 配置場所 | 対象読者 | 説明 |
|------|----------|----------|------|
| **ユーザー向けドキュメント** | `docs/` | 人間 | 使い方ガイド、スキルカタログ、ワークフロー解説、開発ガイド |
| **スキル内部リソース** | 各スキルディレクトリ | Claude Code | SKILL.md、references/、assets/templates/ |

```text
docs/                              # ユーザー向けドキュメント（人間が読む）
├── getting-started.md             # 導入ガイド
├── skill-catalog.md               # 全スキル一覧と使い方
├── sdd-workflow.md                # SDDワークフロー解説
└── development-guide.md           # スキル開発者向けガイド

{カテゴリ名}/{スキル名}/             # スキル内部リソース（Claude Codeが読む）
├── SKILL.md                       # スキル定義
├── references/                    # スキル実行時にClaudeが参照するリファレンス
└── assets/templates/              # ドキュメント生成用テンプレート
```

## SDDスキル構成

```text
sdd-documentation（オーケストレーター）
    ├── requirement-management   → spec/（CUEが正）→ docs/requirements/*.yaml（要求・ストーリー・理由・用語・関係。CUEなしはYAMLが正）
    │                               ＋ generated/（自動生成の一覧・追跡表・関係グラフ・人の判断が要る箇所の一覧）
    ├── task-planning            → GitHub Issue（デフォルト）/ docs/sdd/tasks/（オプション）
    ├── task-executing           → 実装コード（逆順レビュー付き）
    └── sdd-troubleshooting      → 問題分析・修正タスク（承認フロー付き）

非推奨（既存 docs/sdd/ の保守・参照のみ。新規利用は禁止）
    ├── requirements-defining    → requirement-management に統合
    ├── software-designing       → 設計はPR本文とGitHubコメントに記載（永続化しない）
    └── sdd-document-management  → 要求の整合性チェックは reqctl.py validate に統合
```

> **設計の記録先**: 設計は実装時に必ず行うが、PR本文とGitHubコメントにのみ記載し、リポジトリには永続化しない。レジストリにはPRのURLを `design_refs` として残す。
>
> **タスクの出力先**: SDDスキルはタスクを**デフォルトでGitHub Issueとして起票**する（1タスク＝1 Issue、詳細はIssue本文に集約、ラベル `sdd:task` で一覧＝目次）。ステータスはラベル `sdd:status/*`、DONEはIssueのcloseで表現。ユーザーが「ファイルで管理」を明示した場合のみ `docs/sdd/tasks/` にファイル生成する。

## スキルファイル一覧

### sdd/sdd-documentation/
- **SKILL.md** - 統合スキル定義（初期化・整合性チェック・逆順レビュー・エージェントチーム・タスク同期）
- **references/workflow_guide_ja.md** - ワークフローガイド
- **references/agent_teams_guide_ja.md** - エージェントチーム活用ガイド
- **references/task_sync_guide_ja.md** - タスク同期（TodoWrite連携）ガイド
- **references/checklist_ja.md** - チェックリスト

### sdd/requirements-defining/（非推奨 → requirement-management）
- **SKILL.md** - スキル定義ファイル
- **assets/templates/requirements_index_template_ja.md** - 要件目次テンプレート
- **assets/templates/user_story_template_ja.md** - ユーザーストーリーテンプレート
- **assets/templates/nfr_template_ja.md** - 非機能要件テンプレート
- **references/ears_notation_ja.md** - EARS記法の詳細ガイド

### sdd/software-designing/（非推奨 → 設計はPR本文へ）
- **SKILL.md** - スキル定義ファイル
- **assets/templates/design_index_template_ja.md** - 設計目次テンプレート
- **assets/templates/component_template_ja.md** - コンポーネント設計テンプレート
- **assets/templates/api_template_ja.md** - API設計テンプレート
- **assets/templates/database_template_ja.md** - データベース設計テンプレート
- **assets/templates/decision_template_ja.md** - 技術的決定テンプレート
- **references/design_patterns_ja.md** - 設計パターンリファレンス
- **references/ears_notation_ja.md** - EARS記法（要件参照用）
- **references/cicd_guide_ja.md** - CI/CDガイド

### sdd/task-planning/
- **SKILL.md** - スキル定義ファイル（デフォルト: GitHub Issue起票 / オプション: ファイル生成）
- **assets/templates/task_issue_template_ja.md** - タスクIssueテンプレート（デフォルト・Issue本文フォーマット/ラベル体系）
- **assets/templates/tasks_index_template_ja.md** - タスク目次テンプレート（ファイルモード）
- **assets/templates/task_detail_template_ja.md** - タスク詳細テンプレート（ファイルモード）
- **references/task_guidelines_ja.md** - タスク管理ガイドライン

### sdd/task-executing/ + agents/task-executing.md
- **agents/task-executing.md** - エージェント定義ファイル（model: sonnet、Agent toolのsubagent_typeとして使用）
- **references/execution_guide_ja.md** - 実行ガイド
- **references/commit_templates_ja.md** - コミットテンプレート

> **注**: task-executing はSKILL.mdを持たず、エージェント定義は `agents/task-executing.md` に配置。`sdd/task-executing/references/` のリソースを参照して動作する。

### sdd/sdd-troubleshooting/
- **SKILL.md** - スキル定義ファイル（問題確認・原因分析・承認フロー）
- **assets/templates/analysis_report_template_ja.md** - 分析レポートテンプレート
- **assets/templates/bugfix_task_template_ja.md** - バグ修正タスクテンプレート
- **references/analysis_guide_ja.md** - 分析ガイドライン

### sdd/sdd-document-management/（非推奨 → reqctl.py validate）
- **SKILL.md** - スキル定義ファイル（5機能の定義・承認フロー）
- **assets/templates/consistency_report_template_ja.md** - 整合性レポートテンプレート
- **assets/templates/sync_report_template_ja.md** - 同期レポートテンプレート
- **assets/templates/archive_report_template_ja.md** - アーカイブレポートテンプレート
- **assets/templates/optimize_report_template_ja.md** - 最適化レポートテンプレート
- **references/management_guide_ja.md** - 管理ガイドライン
- **references/consistency_check_ja.md** - 整合性チェックガイド
- **references/sync_check_ja.md** - 同期チェックガイド
- **references/archive_ja.md** - アーカイブガイド
- **references/optimize_ja.md** - 最適化ガイド
- **references/claude_md_sync_ja.md** - CLAUDE.md同期ガイド

### sdd/requirement-management/
- **SKILL.md** - スキル定義ファイル（要求・ストーリー・理由・用語・関係の管理／矛盾の機械検証／承認フロー）
- **scripts/reqctl.py** - 要求レジストリの検証・生成・影響分析ツール。利用側リポジトリの `scripts/` にコピーし、プロジェクトルートから `python3 scripts/reqctl.py` で実行する（コピーしない場合はスキル内の実体パスを指定）。依存はPyYAMLのみ
  - `validate`: 構造・参照・矛盾・カバレッジ・手動検証メタ情報を検査（`--strict` で警告もエラー、`--check-tests` でテスト実在確認、`--json` で機械可読出力）
  - `generate`: index.md・traceability.md・graph.md・human_review.md を生成
  - `impact` / `next-id` / `stats`: 影響範囲・採番・件数サマリ
  - `trace`: コード・テストの要求ID参照を突合（対象フォルダは `policy.trace_src` / `trace_tests`。登録したテストファイルにIDがあるかも確認）
  - `human-review`: 人の判断が要る箇所の一覧（`--check` で未確認・確認者なし・期限切れ・日付不正・要再確認・確認者不正なら exit 1）
  - `digest` / `version`: 実機確認の対象の指紋（`verified_digest`）／スクリプトの版
- **scripts/pr_checks.py** - プルリク本文の「作業時チェック」の答えがそろっているかを確かめる（`answers`）／CLAUDE.md とPRテンプレートの見出しがそろっているかを確かめる（`labels`）。利用側の `scripts/` にコピーする。依存は標準ライブラリのみ
- **scripts/review_checks.py** - CodeRabbit の指摘と印が、全部確かめられているかを調べる（行の指摘、レビュー本文、まとめ欄、最新のコミットを見たか）。利用側の `scripts/` に `pr_checks.py` と一緒にコピーする。依存は標準ライブラリのみ
- **assets/templates/requirements_registry_template_ja.yaml** - 要求レジストリ雛形
- **assets/templates/glossary_template_ja.yaml** - 用語集・検査ポリシー雛形
- **assets/templates/change_proposal_template_ja.md** - 変更提案レポート（承認ゲート用）
- **assets/templates/pr_design_note_template_ja.md** - PR設計ノート（設計の唯一の記録先）
- **assets/templates/ci_req_lint_template.yml** - CI設定例（`--strict` の簡易版。品質ゲート版を入れたら不要）
- **assets/templates/ci_quality_gates_template.yml** - 要求充足の5段階品質ゲート（CI）
- **assets/templates/work_checks_template_ja.md** - 作業時チェックの10個の問い（利用側の CLAUDE.md に入れる節）
- **assets/templates/ci_pr_checks_template.yml** - プルリク本文に問いへの答えがそろっているかを見るCI（`pr-checks`）
- **assets/templates/ci_review_checks_template.yml** - CodeRabbit の確認が残っている間は止めるCI（`review-checks`）
- **assets/templates/release_template.yml** - release-please のワークフロー（人の確認ゲート付き）
- **assets/templates/release_please_config.json** / **release_please_manifest.json** - release-please の設定
- **assets/templates/approval_comment_template_ja.md** - 実機・手動検証の承認記録（PRコメント）
- **assets/templates/spec_schema_template.cue** - `spec/` のCUEスキーマ
- **assets/templates/pull_request_template_ja.md** - PRテンプレート
- **assets/templates/issue_requirement_ja.yml** / **issue_manual_verification_ja.yml** - Issueテンプレート（要求・実機手動検証）
- **references/data_model_ja.md** - YAMLスキーマ全仕様
- **references/consistency_rules_ja.md** - 検査コード一覧と対処法
- **references/change_workflow_ja.md** - 追加・変更・廃止の判断基準と承認ゲート
- **references/design_in_pr_ja.md** - 設計をPRに閉じる運用
- **references/quality_gates_ja.md** - 5段階ゲート・実起動受入・手動検証管理・導入手順
- **references/branch_release_ja.md** - ブランチ戦略（詳細）・保護設定・release-please によるバージョニングとリリース
- **references/repo_layout_ja.md** - リポジトリのフォルダ構成規約
- **references/management_options_ja.md** - 管理方式の比較検討と採用理由
- **references/migration_from_sdd_ja.md** - 既存 docs/sdd/ からの移行手順

> **注**: このスキルは `requirements-defining` / `software-designing` / `sdd-document-management` の移行先であり、これらとの併用はしない。永続化するのは要求・ユーザーストーリー・理由・用語・要求間の関係で、設計書は作らない（設計はPR本文・GitHubコメントに記載）。要求の追加・変更・廃止のたびに `reqctl.py validate` で矛盾・欠落を機械検出する。

### code-quality/pr-comment-fixer/
- **SKILL.md** - スキル定義ファイル（PRレビューコメント自動修正）
- **references/github_review_api_ja.md** - GitHub Review API構造の解説
- **references/bot_comment_patterns_ja.md** - 各botのコメントパターン一覧
- **references/comment_collector_ja.md** - コメント収集ロジック詳細
- **references/fix_applicator_ja.md** - 修正適用ロジック詳細
- **references/loop_controller_ja.md** - ループ制御ロジック詳細
- **assets/templates/fix_report_template_ja.md** - 修正結果レポートテンプレート

### code-quality/ai-code-review/
- **SKILL.md** - スキル定義ファイル（6観点からの体系的PRレビュー）
- **assets/templates/review_comment_template_ja.md** - レビューコメントテンプレート
- **references/review_guide_ja.md** - レビューガイド
- **references/rereview_guide_ja.md** - 再レビューガイド

### agents/reviewer.md（レビュー役）
- **agents/reviewer.md** - 差分を読むだけでレビューするエージェント（model: opus、`ai-code-review:reviewer` として Agent tool の subagent_type に指定）。道具を絞り、CLAUDE.md を自動で読み込まないので、呼び出しが軽い。どのプラグインからも使えるよう `agents/` に置く。最終確認などで別のモデルを使うときは、呼び出し時の `model` で切り替える

### code-quality/self-review/
- **SKILL.md** - スキル定義ファイル（サブエージェント並列によるローカル変更の6観点セルフレビュー）
- **assets/templates/self_review_report_template_ja.md** - セルフレビューレポートテンプレート
- **references/self_review_guide_ja.md** - セルフレビューガイド（差分取得・修正適用・SDD連携）

### operations/health-check/
- **SKILL.md** - スキル定義ファイル（インフラメトリクス定期調査・健全性評価）
- **assets/templates/health_check_report_template_ja.md** - ヘルスチェックレポートテンプレート
- **assets/templates/knowledge_base_template_ja.md** - ナレッジベーステンプレート
- **references/metrics_guide_ja.md** - メトリクスガイド
- **references/analysis_principles_ja.md** - 分析原則ガイド
- **references/browser_automation_guide_ja.md** - ブラウザ自動化ガイド

### operations/incident-rca/
- **SKILL.md** - なぜなぜ分析スキル
- **assets/templates/log_template_ja.md** - 分析ログテンプレート
- **assets/templates/result_template_ja.md** - 分析結果テンプレート
- **sessions/** - セッションデータ

### operations/ipa-nfr-workflow/
- **SKILL.md** - ヒアリング→IPAマッピング→データ登録→顧客レビュー用Excel出力→顧客指摘取込→運用設計書（Word）生成の一貫ワークフロースキル（旧operations-design・旧ipa-nfr-operations-designを置き換える後継）。役割分担: AI=ヒアリング・対応方針の判断、スクリプト=ドキュメント生成・整合性チェック（機械処理でコスト削減と矛盾・記載漏れ排除）。正データはCUE（nfr.cue、既定の置き場所は spec/nfr/）ただ1つで、全コマンドが実行時に `cue export`（型・列挙・形式）とインメモリSQLite（マスタ照合・一意性）の2段で検証する（requirement-management の「CUEが正」と同じ分担）
- **scripts/nfr_workflow.py** - ワークフロー管理CLI（要 `cue` コマンドと `pip install openpyxl python-docx`）。登録系サブコマンド: `init`（データファイル初期化・スキーマ複製の配置）/ `sync-schema`（データファイル横のスキーマ複製を同梱版に合わせる）/ `validate`（手編集後の全制約検証）/ `hearing-sheet`（未登録項目のヒアリング質問一覧を優先度順にMarkdown出力）/ `register`（ヒアリング結果JSON登録）/ `status`（登録・指摘対応状況サマリー）。Excel系サブコマンド: `export-excel`（優先度3段階色分け・顧客記入欄付きレビューシート）/ `import-feedback`（顧客記入済みExcelの指摘取込・重複排除）/ `list-feedback` / `update-feedback`。検証・出力系サブコマンド: `check`（重複項目一致・バックアップ間隔とRPO等の整合性を機械検証）/ `generate-design`（テンプレート代入による設計書Markdownの機械生成・全項目カバレッジ検証）/ `dump`（JSON/Markdown）/ `export-word`（Markdown設計書のWord変換＋要件一覧・指摘対応表の付録追加）
- **scripts/nfr_schema.cue** - データの型・列挙・形式の正定義（CUE・全コマンドが `cue export` で適用。`init` がデータファイル横へ複製し、品質ゲート段1の `cue vet` でも検査される）
- **scripts/nfr_schema.sql** - 項目マスタとの照合・一意性の正定義（SQL DDL・全コマンドがインメモリSQLite構築時に読み込みデータ全行を検証）
- **assets/master/ipa_nfr_items_ja.csv** - IPA非機能要求グレード項目マスタ（88項目・後続作業への影響度による優先度 高/中/低 事前分類済み・全項目のヒアリング質問文つき）
- **assets/templates/design_template_ja.md** - 運用設計書の機械生成用テンプレート（`{{value:A.2.1.1}}` 形式プレースホルダ・全88項目カバー）
- **references/db_schema_ja.md** - データ形式（CUE）・2つの制約スキーマ（CUE・SQL）・置き場所・register用JSON形式の定義
- **references/priority_classification_ja.md** - 優先度分類の基準と調整方法
- **references/hearing_guide_ja.md** - 優先度順ヒアリングガイド（IPA 4階層IDマッピング対応の質問セット）
- **references/ipa_levels_ja.md** - IPAモデルシステム分類・稼働率レベル・RTO/RPO推奨値の定義
- **references/ipa_nfr_mapping_ja.md** - IPA非機能要求グレード6カテゴリ→運用設計項目 詳細マッピング表

### knowledge/report-summarizing/
- **SKILL.md** - レポート要約スキル
- **assets/templates/executive_summary_template_ja.md** - エグゼクティブサマリーテンプレート

### interview/depth-interviewing-career/
- **SKILL.md** - キャリアインタビュースキル
- **assets/templates/interview_log_template_ja.md** - インタビューログテンプレート

### interview/depth-interviewing-product/
- **SKILL.md** - 製品インタビュースキル
- **assets/templates/interview_log_template_ja.md** - インタビューログテンプレート

### interview/key-needs-interview/
- **SKILL.md** - キーニーズ法（梅澤理論）ヒアリング＆分析スキル定義ファイル（Q1/Q2/Butの3段階深掘り、会話ログ保存、強さ×未充足度分析。質問時にこちらの予想・想定をユーザーの回答前に述べないことを厳守）

### knowledge/knowledge-base/
- **SKILL.md** - ナレッジベース管理スキル

### utility/things-url/
- **SKILL.md** - Things URLタスク共有スキル
- **references/applescript_reference_ja.md** - Things 3 AppleScriptリファレンス
- **references/url_scheme_reference_ja.md** - Things URLスキームリファレンス

### orchestration/orchestrating-agents/ + agents/orchestrator.md + agents/manager.md
- **agents/orchestrator.md** - 親（Director）セッション用エージェント定義
- **agents/manager.md** - 子（Manager）セッション用エージェント定義
- **SKILL.md** - 3階層エージェント構造（Director/Manager/Worker）による自律的タスク完遂基盤
- **references/hierarchy_protocol_ja.md** - 3階層プロトコル（通信フォーマット）
- **references/queue_management_ja.md** - キュー管理仕様
- **references/escalation_policy_ja.md** - エスカレーション方針
- **references/course_correction_ja.md** - 軌道変更メカニズム
- **references/context_persistence_ja.md** - コンテキスト永続化（ミッション/台帳/ワークオーダー）
- **references/session_resume_ja.md** - セッションレジューム手順
- **references/reflection_guide_ja.md** - タスク振り返りガイド
- **assets/templates/parent_prompt_template_ja.md** - 親→子 指示テンプレート
- **assets/templates/child_prompt_template_ja.md** - 子→孫 指示テンプレート
- **assets/templates/report_template_ja.md** - 報告フォーマットテンプレート
- **assets/templates/mission_template_ja.md** - ミッションファイルテンプレート
- **assets/templates/task_ledger_template_ja.md** - タスク台帳テンプレート
- **assets/templates/workorder_template_ja.md** - ワークオーダーテンプレート
- **assets/templates/session_state_template_ja.md** - セッション状態テンプレート
- **assets/templates/reflection_template_ja.md** - タスク振り返りテンプレート

### utility/graphify-codebase/
- **SKILL.md** - Graphifyコードベース調査スキル（導入・更新・照会。要求管理・タスク計画・設計・実装・レビュー・トラブルシューティングでの影響範囲／依存関係調査用。無ければセットアップして使い、できない環境では Grep/Read にフォールバック。グラフの結果は仮説であり実コードで確認する）
- **references/cli_reference_ja.md** - Graphify CLIリファレンス（query/explain/path/affected/god-nodes/update、終了コード、EXTRACTED/INFERRED）
- **references/sdd_integration_ja.md** - SDDフェーズ別活用ガイド（要求管理／タスク計画／設計／実装／レビュー／トラブルシューティング）
- **assets/templates/impact_analysis_note_template_ja.md** - 影響範囲調査ノート（PR設計ノート・Issue本文に貼る）

> **注**: コードベースを調べるスキル（requirement-management / task-planning / sdd-documentation / sdd-troubleshooting / ai-code-review / self-review）は、graphify の使い方をそれぞれの中に書く。`agents/task-executing.md` と、サブエージェントへのプロンプト例（`agent_teams_guide_ja.md`）も同じ。例外は `agents/reviewer.md` で、読むだけの役なので graphify を動かさず、影響先は呼び出し元が調べて渡すか検索でたどる。graphify-codebase を含まないプラグインだけを追加した環境でも手順が通じるようにするためで、graphify-codebase へのリンクは張らず、スキル名で案内する。共通の手順（固定した版 `graphifyy==0.9.132` でのセットアップ・手元の除外設定・`graphify update .`・実コードでの確認・Grep/Read への切り替え）を変えるときは、全部を同時に直す。

### saas/saas-spec-document/
- **SKILL.md** - SaaSサービス仕様書作成スキル（経済産業省ガイドライン準拠）
- **assets/templates/service_specification_template_ja.md** - サービス仕様書テンプレート

### project-management/project-phase-risk-audit/
- **SKILL.md** - スキル定義ファイル（マルチベンダー管理・リスクマネジメントに長けたPMO視点での移行リスク監査、4視点フレームワーク×フェーズ特化切り替え）
- **references/framework_general_ja.md** - 汎用フレームワーク（データライフサイクルと異常系／周辺アクター／時間軸の境界／マルチベンダー責任分界点）
- **references/framework_requirements_phase_ja.md** - 要件定義フェーズ特化フレームワーク（現行仕様のブラックボックス化と非互換性／非機能要件／データ移行要件／セキュリティと監査要件）
- **references/framework_operations_phase_ja.md** - 運用設計フェーズ特化フレームワーク（障害時の責任分界点／日常運用のプロセスと権限／計画停止とパッチ適用／BCPとバックアップ復旧）
- **references/framework_load_test_phase_ja.md** - 負荷試験フェーズ特化フレームワーク（シナリオの現実性と突発的スパイク／マルチベンダー連携と境界ボトルネック／本番同等のデータ状態とキャッシュ／限界突破時の挙動と縮退運転）
- **assets/templates/risk_audit_report_template_ja.md** - リスク監査レポートテンプレート（フレームワーク別リスク表＋キラークエスチョン）

### .github/workflows/pr-checks.yml + scripts/test_pr_checks.py（作業時チェック）
- **.github/workflows/pr-checks.yml** - このリポジトリのプルリクで、本文の「作業時チェック」を確かめる（requirement-management の `scripts/pr_checks.py` を直接使う）
- **scripts/test_pr_checks.py** - `pr_checks.py` の回帰テスト。下の「作業時チェック」の節が `work_checks_template_ja.md` と同じ文であることも確かめるので、問いを変えるときは両方を同時に直す

### .github/workflows/review-checks.yml + scripts/test_review_checks.py（CodeRabbit の確認）
- **.github/workflows/review-checks.yml** - このリポジトリのプルリクで、CodeRabbit の確認が残っていないかを調べ、先頭のコミットに `review-checks` の印を付ける（requirement-management の `scripts/review_checks.py` を直接使う）
- **scripts/test_review_checks.py** - `review_checks.py` の回帰テスト（`pr-checks.yml` の `pr-checks-test` で動く）。ワークフローがひな形と同じ内容であることも確かめるので、変えるときは両方を同時に直す

### .github/workflows/reqctl-test.yml + scripts/test_reqctl.py（要求の検査ツールのテスト）
- **.github/workflows/reqctl-test.yml** - プルリクで `test_reqctl.py` を動かす
- **scripts/test_reqctl.py** - requirement-management の `reqctl.py` の回帰テスト（要 PyYAML）。`REQCTL=<パス>` で別の版を指せる。`reqctl.py` を直すときは、直しを戻すと落ちるテストをここに足す

> **注**: スキルの配布は、このリポジトリをマーケットプレイスとして追加してもらう形だけにする（zipの生成やReleaseでの配布はしない）。claude.ai で追加したプラグインは、同じアカウントの Cowork と Claude Code にも届く。claude.ai での追加手順は `docs/getting-started.md` に書く。

## 作業時チェック

コードか文書かを問わず、プルリクを作るときとレビューを頼む前に、次の問いへ答える。答えはプルリク本文の「作業時チェック」に、番号と見出しをそろえて1つずつ書く。空欄があると CI（`pr-checks`）が落ちる。

毎回（1と2は必ず確かめる。3と4は、文書だけの変更のように動きが変わらないときだけ「該当なし: 理由」）:

1. **同じ場所:** 入れた決まりや直した不具合と同じことが要る場所を、差分の外まで検索して当たったか（別の入口、別のプロトコル、起動時と再起動後、元に戻す側、ひな形）。
2. **書いてあること:** 変えた動き・やめた言葉・足した名前で全文検索し、要求文・README・コメント・画面の文言を今の動きに合わせたか。実装が守っていないことを「守る」と書いていないか。
3. **失敗したとき:** 途中の失敗・期限切れ・2回目の実行・再起動で何が残るか。「読めない」「つながらない」を「無い」「壊れた」「成功」として扱っていないか。待つ・見送る・印を残すなら、いつ終わるか。
4. **壊して落ちるか:** この変更で足した動きを1つわざと壊し、テストか検査が落ちるのを見たか。

当てはまるときだけ（当てはまらなければ「該当なし: 理由」）:

5. **外の部品:** 既定値・上限・動きを、使う版の公式資料か実物で確かめたか。選んだ版より後に、関わる修正が出ていないか。
6. **値の端:** 空・0・最大・型違い・制御文字・変換した後の値を試したか。
7. **待つ・ためる:** 段階ごとと合計の両方に期限と上限があり、1つの相手が全体を使い切れないか。遅いだけの正常な相手まで切らないか。
8. **認証・秘密・入力:** 足した機能を呼べる入口を全部挙げ、それぞれに認証があるか。漏れたとき、古い物に差し替えられたとき、相手が送信元を替えたときにも守れるか。
9. **同時に触るデータ:** 確かめてから使うまでの間にほかの処理が変えられる値を挙げ、守り方を書いたか。
10. **手順・規則・CI・要求文:** 書いた順に最初から最後まで実行したか（導入直後、旧版からの移行、再実行も）。取り消せない操作は検査の後か。今ある決まりと矛盾しないか。合否を決める数値があるか。

答え方:

- 「はい」「確認済み」ではなく、確かめたことを書く（検索した語と件数、壊した箇所と落ちたテスト名など）。答えの中で番号を使うときは、字下げするか「-」にする。依存の定義を変えたら5、ワークフロー・手順書・要求文を変えたら10は「該当なし」にできない。
- レビューの指摘を直したら、その差分でもう一度1〜4に答え、指摘への返信に書く（CI では確かめられない）。
- レビューを頼むときは、答えのうち1つを選んで実際に確かめてもらう。
- 直していない弱点は、公開リポジトリの本文に書かず、持ち主に直接伝える。
- API やコマンドでプルリクを作るとひな形が入らないので、本文に自分で「## 作業時チェック」の欄を入れる。

## レビューの進め方

プルリク、要求、設計の案のレビューは、Opus で繰り返し、Fable は最後の確認に使う。書いた本人とは別のサブエージェントに頼む。

1. **先に片付ける:** CI、作業時チェックの答え、届いている自動レビュー（CodeRabbit など）の指摘を済ませる。CodeRabbit は、次の「CodeRabbit の確認」のとおり、書かれた場所を全部見る。
2. **Opus で繰り返す:** 必須の指摘がなくなるまで、レビューと直しを繰り返す。1回目は変更の全体、2回目からは前回の後の差分と前回の指摘を見る。推奨と任意はまとめて直すか記録し、それだけのためにレビューをやり直さない。
3. **Fable は最後に1回:** 必須がなくなったら、変更の全体を1回見る。頼むのは、CI が通ってマージの確認を待つだけになった時（要求や設計の案では、持ち主に承認を求める直前）。続けてマージするプルリクは、まとめて1回で頼んでよい。
4. **Fable が必須を出したら:** 直して、手順2と同じく Opus で必須がなくなった後、Fable は直した所だけをもう1回見る。それでも必須が残るか新しく出たら、Fable を続けずに、持ち主に報告して進め方を決める。推奨と任意を直しただけなら、Fable へ戻さない。
5. **最後の確認の後に動きが変わったら:** Opus で差分を見る。設計やデータの扱いまで変わった時は、Fable をもう1回通すかを持ち主に聞く。文だけの直しや、この変更が使う所に触れていない main の取り込みは、CI が通ればよい。

- **CodeRabbit の確認:** マージを頼む前に、次の3つを全部済ませる。残っている間と、最新のコミットを CodeRabbit が見ていない間（無料枠の上限など）は、マージせずに持ち主へ知らせる。上限で見ない時は、空くまで待ってから `@coderabbitai review` とコメントして頼み直す。枠を何度も使わないように、頼むのは、Opus で必須がなくなった後、マージ前の1回にする（その後にコミットを足したら、もう一度頼む）。それまでは、見ていないことだけが理由で `review-checks` が落ちていても、手順2へ進んでよい。
  - **見る場所:** 次の5つを、マージの前に全部見る（まとめ欄は、マージすると書き換わる）。
    - 行の指摘
    - レビュー本文だけにある指摘（Architecture Findings、Outside diff、Nitpick、Additional comments）
    - まとめ欄の、落ちた Pre-merge checks と、Merge Risk・Security / Architecture risk の印
    - 印のリンク先の画面。「Merge risk」と「Security architecture review」の「See details」を押し、理由を全部読む。GitHub に出ない指摘がある。まとめ欄に Security の印が無い時も、画面で確かめる
    - 最新のコミットを見たか。Dependabot など自動のプルリクは、人や AI がコミットを足していなければ待たない（CodeRabbit が見ないため）
  - **残す記録:** 行の指摘は、直すか理由を返信し、CodeRabbit の返事を読んでから解決済みにする（直してあり、もう「✅」が付いていて返事が無ければ、返信は要らない）。「✅」が同時に付かなかった返事、1つのスレッドに2つ以上ある指摘、ほかの場所の指摘と印は、プルリクのコメント「## CodeRabbit の確認」に、番号ごとに、直したコミットか直さない理由を書く。印には、リンク先で読んだ理由の件数と、1つずつの扱いを書く（「理由2件: 1つ目は直した（コミット …）、2つ目は…」）。番号とひな形は、CI（`review-checks`）の印の「Details」から開いた記録にある。
  - **直していない弱点:** 記録には書かず、「持ち主に直接伝えた」とだけ書く。印の答えでも同じ（「理由2件: 1つ目は直した（コミット …）、2つ目は持ち主に直接伝えた」）。
- **呼び方:** `subagent_type` は名前が `:reviewer` で終わる役（`ai-code-review:reviewer` など）、`model` は `opus`、最後の確認だけ `fable`。一覧に無ければ、依頼文に「読むだけ」と書いて別の役に頼む。`fable` が使えない時は、Opus で済ませたことにせず、最後の確認が残っていると持ち主に知らせる。
- **依頼文に書くこと:** 種類（1回目は「通常」、Opus の2回目からと Fable の2回目は「直しの確認」、Fable の1回目は「最終確認」＝変更の全体を見て、前の回の結論はうのみにしない）、差分の範囲、持ち主の決定、前回の指摘。前の回のレビュー役には続けて頼まず、毎回新しく呼ぶ。
- **必須の基準:** そのままマージすると起きると、筋道を示せるもの（不具合、データ損失、漏えい、要求や持ち主の決定との食い違い）。要求・設計の案・決まりの文書では、事実の誤り、互いの矛盾、書いた順に実行できない手順も含む。
- **終わらない時:** Opus の4回目でも必須が残るか新しく出るなら、直しを足すのをやめて持ち主に知らせ、設計から見直す。見直した後は、変更の全体を見る1回目から数え直す。
- **報告:** Opus と Fable の回数、それぞれが出した必須の件数と、CodeRabbit の指摘と印の「見つかった数・対応した数・残った数」を、作業の報告に書く。最後の確認で出た推奨のうち、直さなかったものも書く。
- **承認との関係:** レビューの指摘を直すことは、頼まれた変更を仕上げる作業に含め、1件ずつの承認は待たない。下の「デバッグ・エラー修正」の承認は、変更の外にある前からの不具合に使う。

## デバッグ・エラー修正の必須プロセス

**エラーやバグに遭遇した場合は、必ず`sdd-troubleshooting`スキルを使用してください。**

### 禁止事項

- 推測に基づく修正（「たぶんこれが原因」で修正）
- エラーメッセージだけを見て修正
- 原因不明のまま「とりあえず動くように」修正
- 検索で見つけた解決策をそのまま適用
- ユーザー承認なしで修正を実装

### 正しいプロセス

```text
エラー発生 → sdd-troubleshootingスキルを使用
1. 問題事象を確認（エラーメッセージ、スタックトレース、再現手順）
2. 根本原因を分析（コードを追跡して原因を特定）
3. 仕様との照合（要件定義・設計との乖離を確認）
4. 修正方針を策定（どう直すか、影響範囲は）
5. ユーザー承認を得る（必須ゲート）
6. タスク分割して実装
```

## ドキュメント作成時の重要原則

### 情報の明確性（最重要）

1. **情報の分類**: 「明示された情報」と「不明な情報」を分けてリストアップ。推測は「不明」として扱う
2. **不明な情報の確認**: 不明な情報が1つでもあれば実装前に必ず質問。推測で進めない
3. **サブエージェント向け完全性**: サブエージェントが質問なしに実装できるレベルの情報を記載

### タスク同期（TodoWrite連携）

SDDタスク（デフォルト: GitHub Issue `label:sdd:task` / オプション: docs/sdd/tasks/）とTodoWriteを同期する:

| SDD | Issueモード（デフォルト） | TodoWrite |
|-----|--------------------------|-----------|
| TODO | open + `sdd:status/todo` | pending |
| IN_PROGRESS | open + `sdd:status/in-progress` | in_progress |
| DONE | Issueをclose（completed） | completed |
| BLOCKED | open + `sdd:status/blocked` | pending（[BLOCKED]付記） |
| REVIEW | open + `sdd:status/review` | in_progress（[REVIEW]付記） |

- **SDDが正**: 詳細仕様はIssue本文（Issueモード）／docs/sdd/tasks/（ファイルモード）に記載
- **タスクIDを含める**: `[Phase-N/TASK-XXX](#Issue番号)`形式でcontentに記載（ファイルモードは `(#Issue番号)` 省略）
- **非SDDタスクの保持**: TodoWrite更新時、contentが`[Phase-`または`[BLOCKED] [Phase-`で始まらないtodoはそのまま保持する（SDDスキル外で作成されたタスクを上書きしない）

## スキル実行のタイムアウト防止

### 1フェーズ1応答の原則

- **1つのサブスキル工程が完了したら、必ずユーザーに結果を報告して応答を返す**
- 複数のサブスキルを連続実行しない
- 各フェーズの所要時間目安は3-10分。10分を超える場合はスコープを見直す

### テンプレート・リファレンスの遅延読み込み

- テンプレートやリファレンスは**使用する直前に1つずつ**読み込む
- 事前に全ファイルを一括読み込みしない

### 進捗の可視化

各サブスキル実行中は処理ステップをユーザーに出力すること:

```text
[skill-name] ステップ N/M: 処理内容...
[skill-name] 完了: N ファイル作成
```

### フォールバック戦略

スキルが正常に動作しない場合は、テンプレートを直接参照して手動作成に切り替えること:

1. スキル実行を中断
2. テンプレートファイルを直接参照（各サブスキルの`assets/templates/`配下）
3. Writeツールでドキュメントを手動作成
4. 作成後にチェックリストで品質確認

## README.mdの最新化ルール

スキルの追加・削除・名称変更・カテゴリ変更を行った場合、**README.mdも必ず同時に更新すること**。

### 更新対象箇所

1. **「利用可能なスキル」テーブル** - スキル名・カテゴリ・説明を追加/削除/修正
2. **「ディレクトリ構造」セクション** - ディレクトリツリーにスキルディレクトリを追加/削除

### 更新タイミング

- 新しいスキルディレクトリを作成したとき
- 既存スキルを削除・リネームしたとき
- スキルのカテゴリや説明を変更したとき
- `agents/`や`scripts/`等の共通ディレクトリに変更があったとき

### チェックリスト

スキル変更時のコミット前に以下を確認:

- [ ] README.mdの「利用可能なスキル」テーブルが実際のスキルディレクトリと一致している
- [ ] README.mdの「ディレクトリ構造」が実際のディレクトリ構成と一致している
- [ ] CLAUDE.mdの「スキルファイル一覧」セクションが最新である
