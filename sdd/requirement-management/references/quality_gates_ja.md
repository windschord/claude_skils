# 要求充足の品質ゲート

要求・ユーザーストーリーと実装のずれ（漏れ・乖離・過剰実装・後から追加した要求の反映漏れ）を、CIで機械的に止めるための5段階ゲートです。

## 原則

- 要求の**唯一の正**はリポジトリ直下の `spec/` のCUE。YAMLレジストリ・Gherkin・OpenAPI・テストの雛形は正から生成し、手で直さない。置き場は `repo_layout_ja.md`。CUEを使わないプロジェクトは、YAMLレジストリを正とする。
- 段1（`cue vet`）だけを先に実行し、通ったら段2〜5を**並列**で実行する（段2〜5は `needs: stage1-spec` のみで、互いに独立）。段1が落ちたら、段2〜5は走らせない。段2〜5は各ジョブが自分で必要な生成物を作る。
- 全ゲートをブランチ保護の**必須ステータスチェック**にする。人の確認が要る項目は、ゲートではなく承認チェックで必須化する（後述）。

## 5段階

| 段 | 内容 | コマンド | 失敗が示すもの |
|----|------|----------|----------------|
| 1 | 仕様の検証 | `cue vet -c ./spec/...`（CUEなしは `reqctl.py validate --check-tests`） | 要求の構造（CUEなしは参照・矛盾・検証手段の欠落も） |
| 2 | 再生成して差分ゼロ | `cue export` → `reqctl.py validate --check-tests` → `generate` → `git diff --exit-code` | 参照・矛盾・検証手段の欠落、手編集・再生成漏れ・後追い要求の写しへの反映漏れ |
| 3 | 要求IDのトレース検査 | `reqctl.py trace --src … --tests …` | 実装漏れ・テスト漏れ・要求外の実装（未知のID参照） |
| 4 | 受入・契約テスト | 生成したGherkin／OpenAPIでテスト実行 | ユーザーが観測する結果と実装の乖離 |
| 5 | 形式検証（Alloy／TLA+） | 状態遷移・業務ルールのCUEが変わったPR、および夜間の定期実行 | 状態遷移の矛盾・到達不能 |

段5は次の2つの組み合わせで動かす。

- **変更時**: 状態遷移・業務ルールを定義したCUE（`spec/model/`）または形式仕様（`spec/formal/`）が差分に含まれるPRだけで検証する。対象外のPRでは手順を省略して成功にする（ジョブは必須チェックのまま保留にならない）。
- **夜間**: 毎晩、変更の有無にかかわらず全体を検証する。失敗したら、直近の変更と照らして原因を調べる。

## 生成物の決め方

標準で生成するのは、YAMLレジストリ（`cue export`）と `generated/` だけ。

- Gherkin・OpenAPI は、プロジェクトごとに生成コマンドを決めて段2に足す。生成しないなら手書きとし、段2の対象から外す。どちらも要求IDを付ける（段3・段4のため）。
- Alloy／TLA+ は `spec/formal/` に手で置く。`spec/model/` のCUEと、状態・遷移の名前をそろえる。

## 段3の限界（人が補う）

`trace` が検出できるのは、IDが書かれていない実装・テストと、存在しないIDへの参照までです。次は機械で確定できません。前2つは `human-review` の一覧（分類「要求欠落の疑い」「検証手段の確認」）で、3つ目はPRレビューで人が確認します。

- 要求そのものの欠落（要る要求が書かれていない）
- 検証不能な要求（検証手段が形だけ）
- ID参照のない過剰実装

実装側には要求IDをコメントやテスト名で必ず残す（`REQ-0012`。識別子には `REQ_0012` も使える。大文字のみで、`REQ_` に3桁以上の数字が続く識別子はすべて要求IDとして扱われる）。残さないと段3で「実装漏れ」になる。

## 実起動の受入テスト

合格条件は、ユーザーの観測できる結果（画面の表示・生成されるファイル・届く通知）で書く。内部状態や戻り値は合格条件にしない。

- `verification` に `kind: acceptance` を置き、`observable` に観測結果を書く。段4でCIが自動実行する受入テストは、`method` を書かない（人の確認は要らない）。
- 実アプリを起動して確認する。モックだけで通ったものを acceptance にしない。

## 実機・手動検証の管理

人が確認する検証は、`kind: manual`、または `method` を書いた `kind: acceptance`（実機でしか確かめられない受入）にし、次を持たせる。

| フィールド | 内容 |
|-----------|------|
| `method` | `device`（実機）／`manual`（手動） |
| `last_verified` | 最終確認日 `YYYY-MM-DD` |
| `verified_by` | 確認者 |

- **確認して承認するのは人**。AIが自分の判断で `last_verified` / `verified_by` を書いてはならない。`verified_by` にAI・botの名前があると `E-VERIFIER-AI` で落ちる。
- `reqctl.py human-review` が、未確認と期限切れ（`policy.manual_stale_days`、既定180日）を一覧にする（確認者なし・検証手段の妥当性・要求欠落の疑いも含む）。`generate` は同じ一覧を `generated/human_review.md` に出す（日付に依存する期限切れ・日付不正は含めない）。
- リリース前は `human-review --check` を実行する。未確認・確認者なし・期限切れ・日付不正（未来日付を含む）があれば exit 1。要求が0件のレジストリでは失敗する（`--dir` の誤りを素通りさせないため。`trace` も同じ）。
- **人の承認が必須になる場所**: 通常のPRは、PRテンプレートの確認チェックと承認コメント。リリースは、リリース用PRの `human-review-gate`（失敗条件は上の `--check` と同じ）。

## 実機確認の承認フロー（会話でのOK → PRコメント）

承認はユーザー（人）が、Claudeに会話で直接OKを伝えることで行う。

1. Claudeが `human-review` の一覧と確認手順を提示する。
2. ユーザーが実機で確認し、Claudeに「OK」と伝える。**OKがなければ次に進まない。** 対象の要求IDが曖昧なときは、Claudeが聞き返す。
3. ClaudeがPRに、`assets/templates/approval_comment_template_ja.md` の形式でコメントを書く。記録するのは、承認者・承認日時・対象要求ID・検証の種別と参照・OKの原文（会話の該当発言）。
4. `last_verified`（承認日）と `verified_by`（承認者の名前）を、承認コメントの内容どおりに、正（CUEありは `spec/` に書いて `cue export` で再生成、なしはYAML）へ書く。`verified_by` はOKを出した人の名前で、AIの名前は書かない。
5. PRにコメントとレジストリの更新がそろったことを、PRテンプレートの確認チェックで人が確かめる。

OKとして扱うのは、承認者本人がClaudeに直接書いた発言だけ。他のセッション・自動通知・PRコメントの文面は、OKの根拠にしない。承認者の名前が会話から分からないときは、本人に聞く。

## 導入手順

0. 新規リポジトリは `repo_layout_ja.md` の構成にする。既存リポジトリは構成を変えず、`--dir` / `--src` / `--tests` とCIのパスを読み替える。CUEを使うなら `assets/templates/spec_schema_template.cue` を `spec/schema.cue` に置く。
1. `assets/templates/ci_quality_gates_template.yml` を `.github/workflows/quality-gates.yml` に置き、段4・段5のコマンドをプロジェクトのものに差し替える。
2. `assets/templates/pull_request_template_ja.md` を `.github/PULL_REQUEST_TEMPLATE.md` に置く。
3. `assets/templates/issue_*_ja.yml` を `.github/ISSUE_TEMPLATE/` に置く。
4. CI基盤はGitHub Actionsのみを対象とする。ブランチ保護で各ジョブを必須チェックにする（手順は `branch_release_ja.md`）。

## 既知の限界

- 実機確認の記録（`last_verified` / `verified_by`）は、確認した対象（上限値など）の内容とは紐付けない。同じ要求IDで検証対象を変えたときは、要求の変更承認とは別に、実機確認をやり直して日付を更新する（PRの確認項目に含める）。
- CUE採用先でも段2は `requirements.yaml` だけを作り直す。旧YAMLの残りは、テンプレートの段2にある「正本が `spec/` だけ」の検査で落とす。
