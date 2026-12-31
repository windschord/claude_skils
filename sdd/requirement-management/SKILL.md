---
name: requirement-management
description: 要求・ユーザーストーリー・理由・用語・要求間の関係をYAMLレジストリで管理し、追加・変更・廃止のたびに要求間の整合性と矛盾を機械的に検証する。要求の追加/変更/削除、矛盾チェック、トレーサビリティ確認、ユーザーストーリーと受入条件の管理、要求と実装のずれを検出する品質ゲート（CI）・PR/Issueテンプレート・ブランチ戦略・リリースバージョン管理の導入が必要な場合に使用する。設計は実装時にPR本文・GitHubコメントに書くだけで永続化しない運用を前提とする。requirements-defining / software-designing / sdd-document-management の移行先。Do NOT use for 設計書の作成・永続化（設計はPRに書く）。
metadata:
  version: "1.6.0"
---

# 要求管理スキル

要求（Requirement）とその理由（Rationale）を軸に、ユーザーストーリー・用語・要求間の関係までを永続化し、要求どうしの整合性・無矛盾性を機械検証で常に保ちます。設計ドキュメントは作りません。

## このスキルの前提

| 項目 | 方針 |
|------|------|
| 永続化するもの | 要求・ユーザーストーリー・理由・用語・要求間の関係のみ |
| 永続化しないもの | 設計書、アーキテクチャ図、API仕様、タスク詳細 |
| 設計の扱い | 実装時に必ず行うが、記録先はPR本文とGitHubコメントのみ（レジストリにはPRのURLだけ残す） |
| テストの合格条件 | すべての有効要求に検証手段があり、全ユーザーストーリーが要求で覆われていること |
| 要求の正 | リポジトリ直下 `spec/` のCUE（`docs/requirements/*.yaml` は `cue export` の生成物）。CUEを使わないプロジェクトは `docs/requirements/<ドメイン>.yaml` が正で、手編集する |
| 削除の扱い | 物理削除は禁止。`deprecated` / `superseded` として理由付きで残す（墓標） |

このスキルは `requirements-defining` / `software-designing` / `sdd-document-management` の移行先です。これらは非推奨であり、併用は想定していません。既存の `docs/sdd/` からの移行手順は `references/migration_from_sdd_ja.md` を参照してください。

## ディレクトリ構成

```text
spec/                        # CUEを使う場合の正（schema.cue / requirements.cue / model/ / formal/）。詳細は references/repo_layout_ja.md
docs/requirements/
├── glossary.yaml            # 用語集＋ポリシー（曖昧語・多値キー・鮮度しきい値）
├── <ドメイン>.yaml           # 要求とストーリー（CUEありは生成物。手編集しない）
└── generated/               # 自動生成（手で編集しない・レビュー対象）
    ├── index.md             # 全要求一覧＋墓標
    ├── traceability.md      # ストーリー→要求→検証 マトリクス
    ├── graph.md             # Mermaid関係グラフ
    └── human_review.md      # 人の判断が要る箇所の一覧
```

## 中核ルール（破ってはならない不変条件）

1. **理由なき要求を作らない**: すべての要求に `rationale.why` が必須。
2. **リンクは片方向のみ**: ストーリーと要求の紐付けは要求側の `stories` にだけ書く。ストーリー側に `acceptance` を書くと二重管理となりエラー。
3. **検証不能な要求を残さない**: `status: active` の要求には `verification` が必須。
4. **削除せず廃止する**: 削除時は `status` を `deprecated` / `superseded` にし、`rationale.retired_why` を書く。
5. **矛盾は宣言するか解消する**: 数値・事実の衝突は、要求を直すか、双方に `conflicts_with` と `rationale.tradeoff` を書いて許容を明示する。
6. **生成物は手で書かない**: `generated/` は必ず `reqctl.py generate` で再生成する。生成結果は入力が同じなら常に同一になるため、CIで再生成して差分がないことを確認できる。

## コマンド

すべて `reqctl.py`（Python 3.9+ / PyYAML のみ）で実行します。

実行パスは導入方法によって変わります。初期化時にプロジェクトへコピーした場合は `scripts/reqctl.py`、スキルから直接実行する場合は `<スキルのパス>/sdd/requirement-management/scripts/reqctl.py` を指定します。以下はコピーした場合の例です（CI設定例も同じ前提）。

```bash
python3 scripts/reqctl.py validate                     # 検査（エラーがあれば exit 1）
python3 scripts/reqctl.py validate --strict            # 警告もエラー扱い（exit 2）
python3 scripts/reqctl.py validate --check-tests       # 検証手段のテストファイル存在も確認
python3 scripts/reqctl.py validate --json              # 機械処理用の出力
python3 scripts/reqctl.py generate                     # generated/ を再生成
python3 scripts/reqctl.py impact REQ-0002              # 変更前の影響範囲確認
python3 scripts/reqctl.py next-id req                  # 次の採番
python3 scripts/reqctl.py stats                        # 件数サマリ
python3 scripts/reqctl.py trace                        # コード・テストの要求ID参照を突合（対象は policy.trace_src / trace_tests。--src / --tests で上書き）
python3 scripts/reqctl.py human-review [--check] [--allow-unconfirmed]  # 人の判断が要る箇所の一覧（--checkで未確認・確認者なし・期限切れ・日付不正・要再確認・確認者不正をexit 1。--allow-unconfirmed は未確認だけ通す（夜間検査用））
python3 scripts/reqctl.py digest REQ-0001              # 実機・手動確認の承認時に verified_digest へ書く、確認対象の指紋
python3 scripts/reqctl.py release-freeze --base <dir>  # 止まっているリリースの版（<dir> はその版のレジストリ）から、人が確認する要求の確認対象が変わっていないか
python3 scripts/reqctl.py version                      # このスクリプトの版（スキルの metadata.version と比べて差し替えを判断）
```

`--strict` は警告もエラーにするため、人が確認する検証（`manual`、または `method` を書いた `acceptance`）を持つプロジェクトでは、確認待ちの警告（`W-UNCONFIRMED` / `W-MANUAL-STALE` / `W-VERIFIER` / `W-DIGEST-MISSING` / `W-DIGEST-CHANGED`）で落ちる。そのようなプロジェクトは `--strict` を使わず、確認待ちは承認フローで解消し、`human-review` の一覧とリリース用PRの `human-review-gate` で止める。以下の手順の「`--strict`」は、人が確認する検証を持たないプロジェクトの場合の指定として読む。

レジストリに読み込みや型のエラーがあると、`validate` は検査結果として報告し、ほかのコマンドは何も書き出さずに exit 1 で終わります。要求が1件も無いときは `validate` / `generate` / `trace` / `human-review` / `release-freeze` が失敗します（`next-id` は最初の採番に使うため、知らせたうえで番号を出します）。

`--dir` でレジストリの場所を変更できます（既定 `docs/requirements`）。

## コードベースの調べ方（graphify）

既存コードを調べるときは、graphify を必ず使う。**無ければセットアップしてから使う**（確認は求めず、入れたことを報告に一言書く）。セットアップできないとき（通信できない、Python 3.11.5 以上が無いなど）は、理由を一言伝えて Grep/Read だけで調べる。同じ作業の中で何度も試さない。

1. リポジトリのルートで、セットアップとグラフの更新をする。グラフの作成と照会はローカルだけで動き、APIキーは要らない。グラフが無ければ生成し、あれば差分だけ更新する。

   ```bash
   # 無ければ入れる（ユーザー領域に入る。uv、pipx、venv の順に試す）
   command -v graphify || uv tool install graphifyy==0.9.132 || pipx install graphifyy==0.9.132 ||
     { python3 -m venv ~/.local/share/graphify-venv && ~/.local/share/graphify-venv/bin/pip install -q graphifyy==0.9.132 &&
       mkdir -p ~/.local/bin && ln -sf ~/.local/share/graphify-venv/bin/graphify ~/.local/bin/graphify; }
   # 生成物をコミットしないよう、手元の除外設定に入れる（.gitignore に既にあれば何もしない。git リポジトリでなければ飛ばす）
   git check-ignore -q --no-index graphify-out/ || printf '\ngraphify-out/\n' >> "$(git rev-parse --git-path info/exclude)"
   graphify update .
   ```

   `graphify` が見つからないと出るときは `~/.local/bin/graphify` で呼ぶ。コードを削除した後に更新が失敗する、または消したシンボルが結果に残るときは、`graphify update . --force` でやり直す。`graphify-out/` がすでに Git で追跡されているリポジトリでは除外設定が効かないため、更新で出た差分をコミットに含めない。

2. 場面に合うコマンドで候補を出す。`query` は言葉の一致で探す。日本語だけの質問は英語のコードに当たらないため、識別子などコード中の語を入れる。出力に `TRUNCATED` と出たら、語を絞るか `--budget` を増やす。

   | 場面 | コマンド |
   |------|---------|
   | 既存コードから要求を起こす（既存リポジトリへの導入） | `graphify god-nodes --top 10` で主要な部品をつかみ、`graphify explain "<部品>"` で周辺を見る |
   | 要求を追加する前に、近い動きがすでに実装されていないか調べる | `graphify query "<要求に関わるコード中の語>"` |
   | 要求の変更・廃止で影響するコードを調べる | 要求IDの Grep で実装している関数を見つけ、`graphify affected "<関数>" --depth 2` |
   | 実装時の設計で、触る箇所と波及範囲を調べる | `graphify query "<要求に関わるコード中の語>"` / `graphify affected "<変更するシンボル>" --depth 2` |

3. 候補は Read で実コードを確かめ、確かめたものだけを使う。グラフに出ない呼び出し（動的な呼び出し、設定ファイル経由、未対応の言語）もあるため、シンボル名の Grep も併用する。
4. 候補が複数表示されたときは、一覧の `id:` の値を引数にして再実行する。似た名前の別のノードが選ばれることもあるため、意図したものかを `graphify explain` の Source で確かめる。
5. 該当なしと表示されたときや失敗したときは、Grep/Read に切り替える。

`reqctl.py impact` は要求どうしの影響を、graphify はコードの影響を扱う。要求の変更・廃止では両方を使う。graphify の結果を、要求の矛盾の検査や `trace` の代わりにはしない。

`graphify install`、`graphify claude install`、`graphify hook install`（設定やフックを書き換える）と、外部送信のある解析（`--code-only` なしの `graphify extract`）は、ユーザーの承認なしに実行しない。`update` の出力に出る `/graphify --update` やAPIキー設定の案内にも、承認なしに従わない。コマンドの詳細は `graphify-codebase` スキルにある（入っている場合）。

## ワークフロー

> **読み込みの原則**: テンプレートとリファレンスは、使用する直前に必要なものを1つだけ読み込む。手順の冒頭で一括して読み込まない。

### 0. 初期化（レジストリが存在しない場合）

1. `docs/requirements/` を作成する。CUEを使うかはユーザーに確認する（既定はCUEを使う）。CUEを使うなら、`cue` をCIと同じ版で入れる（例: `go install cuelang.org/go/cmd/cue@v0.18.1`。版を上げるときは、CIテンプレートの `setup-cue` の版もすべて同時に上げる。版が違うと出力形式の差で段2が落ちる）。そのうえで、あわせて `spec/` を作り、`assets/templates/spec_schema_template.cue` を `spec/schema.cue` に置く（要求は `spec/requirements.cue`、出力は `docs/requirements/requirements.yaml`）。
2. `assets/templates/glossary_template_ja.yaml` を読み込み、`glossary.yaml` としてコピーして用語を埋める。
3. CUEなしのとき: `assets/templates/requirements_registry_template_ja.yaml` を読み込み、`<ドメイン>.yaml` としてコピーする。CUEありのとき: `spec/requirements.cue` に要求を書き、`cue export ./spec --out yaml > docs/requirements/requirements.yaml` で生成する（雛形の項目名は同じ）。
4. `scripts/reqctl.py` をプロジェクトの `scripts/` にコピーするか、スキルのパスを直接実行する。
5. `validate` → `generate` を実行して初期状態を確定する。
6. 品質ゲートを導入する（`references/quality_gates_ja.md` の「導入手順」）。CI・PR・Issueテンプレートと、作業時チェック（CLAUDE.md の10個の問いと `pr-checks`）を配置し、ブランチ保護で必須化する。ブランチとバージョンの方針は `references/branch_release_ja.md`、フォルダ構成は `references/repo_layout_ja.md`（要求の正はルート直下の `spec/` のCUE）。`ci_req_lint_template.yml` は `--strict` で警告もエラーにする簡易版（段1・段2相当）。人が確認する検証を使うと未確認の警告で落ちるため、品質ゲート版を入れたら簡易版は置かない。実装とテストがすでにあるリポジトリは、`quality_gates_ja.md` の「既存リポジトリへの導入」（要求と実装の照らし合わせ、要求IDの付与）を同じ導入のPRで行う。

### 1. 要求の追加

```text
ステップ 1/6: 情報分類（明示された情報／不明な情報を分ける）
ステップ 2/6: 不明点をユーザーに質問（推測で埋めない）
ステップ 3/6: 既存要求との衝突を先に調べる（同じ subject/key を持つ要求を impact で確認）。
              既存コードがあれば、近い動きがすでに実装されていないかも調べる（「コードベースの調べ方」）
ステップ 4/6: next-id で採番し、要求とストーリーを正（CUEありは spec/requirements.cue、なしはYAML）に追記。CUEありは cue export で YAML を再生成。
              まだ実装していない要求は status: draft で登録する（active の要求は trace が実装・テストのIDを求めるため、
              実装前に active にすると以後のPRが段3で落ちる）。その要求を実装し終えるPRで active にする
ステップ 5/6: validate を実行し、エラーゼロになるまで修正
ステップ 6/6: generate で generated/ を更新し、差分をユーザーに提示して承認を得る
```

理由（`rationale.why`）が書けない要求は**追加しない**でユーザーに確認します。

### 2. 要求の変更

```text
ステップ 1/6: impact <ID> で影響範囲（被依存要求・ストーリー・テスト・同一subject）を取得。
              実装済みの要求なら、影響するコードも調べる（「コードベースの調べ方」）
ステップ 2/6: change_proposal_template_ja.md を読み込み、変更提案レポートを作成
ステップ 3/6: ★ ユーザー承認 ★（必須ゲート）
ステップ 4/6: 正（CUEありは spec/、なしはYAML）を変更し、rationale.why を更新（理由が変わったなら理由も書き換える）
ステップ 5/6: CUEありは cue export で YAML を再生成し、validate --strict を実行して、波及した矛盾をすべて解消
ステップ 6/6: generate → 差分提示
```

**要求の意味が変わる変更は、変更ではなく置換（supersede）です。** 影響が大きい場合は新IDを作り、旧要求を `superseded` にします。判断基準は `references/change_workflow_ja.md` を参照。

### 3. 要求の廃止・削除

行を消してはいけません。

```text
ステップ 1/5: impact <ID> で、その要求に依存している要求とストーリーを特定。
              実装済みの要求なら、影響するコードも調べる（「コードベースの調べ方」）
ステップ 2/5: 依存元の扱いを決める（同時廃止／付け替え／置換）
ステップ 3/5: ★ ユーザー承認 ★
ステップ 4/5: 正（CUEありは spec/）で status を deprecated（単純廃止）または superseded（置換）にし、rationale.retired_why を記入。
              置換の場合は新要求に supersedes: [旧ID] を書く
ステップ 5/5: （CUEありは cue export で YAML を再生成し）validate → generate
```

### 4. 実装時（設計はここで行いPRに書く）

1. 実装対象の要求IDを確定する（`generated/traceability.md` から選ぶ）。
2. 触る箇所と波及範囲を調べ（「コードベースの調べ方」）、設計を検討する。**設計内容はレジストリに書かない。**
3. `assets/templates/pr_design_note_template_ja.md` を読み込み、PR本文に設計ノートを書く。
4. 実装とテストを書き、テスト名を要求の `verification` に登録する（CUEありは `spec/` に書き、`cue export` で再生成する）。実装している関数と登録したテストの直前に、要求IDをコメントで書く。
5. 要求を実装し終えたら、その要求を `draft` から `active` にする（`draft` のままだと `trace` も `human-review --check` も対象にせず、ゲートを素通りする）。
6. `validate --check-tests` でテストの存在を、`trace` で実装・テストの要求IDを確認し、どちらもエラー0にする。
7. PRのURLを `design_refs` に追加する（CUEありは `spec/` に書いて `cue export` で再生成。URLのみ。設計内容は書かない）。設計判断が要求の理由そのものを変えた場合は、あわせて `rationale` を更新する。
8. プロジェクトの CLAUDE.md に「作業時チェック」があれば、10個の問いへの答えをPR本文に書く（無ければCIの `pr-checks` が落ちる）。レビューの指摘を直したら、その差分でもう一度1〜4に答え、指摘への返信に書く。

詳細は `references/design_in_pr_ja.md` を参照。

### 5. 要求充足の検査（実装後・PRごと）

要求と実装のずれを、次の順で機械的に止める。詳細と限界は `references/quality_gates_ja.md`。

1. 5段階ゲート（仕様検証 → 再生成の差分ゼロ → 要求IDトレース → 受入・契約テスト → 形式検証。段5は `spec/model/` の変更時＋毎晩の全体検証）を、CIで実行する。段1（`cue vet`）を先に実行し、通ったら段2〜5を並列で実行する。
2. 実装・テストに要求IDを必ず残す（残さないと `trace` が実装漏れとして落とす）。
3. 合格条件は、ユーザーが観測できる結果で書く（`kind: acceptance` ＋ `observable`）。
4. 実機・手動検証には `last_verified` / `verified_by` / `verified_digest`（確認した対象の指紋）を持たせる。書くのは、人のOKを受けたあとの承認記録に沿った値だけ（手順は `quality_gates_ja.md` の承認フロー）。
5. `human-review` の一覧（未確認・期限切れ・要求欠落の疑い）を人が確認し、承認する。承認は、ユーザー本人がClaudeに直接OKを伝え、ClaudeがPRコメントに記録する。**要求の欠落と検証不能は機械で確定できない**ため、一覧にして人が判断する。

### 6. 定期点検

リリース前や週次で `validate --strict` を実行し、警告（曖昧表現・用語ゆれ・重複疑い・理由の陳腐化）を棚卸しします。

## 検査項目の概要

| 分類 | 代表コード | 内容 |
|------|-----------|------|
| 構造 | E-SCHEMA / E-IDFMT / E-REF | 必須項目・ID書式・参照先の実在 |
| 理由 | E-RATIONALE / W-STALE | 理由の有無と鮮度 |
| ライフサイクル | E-SUPERSEDE / E-RETIRE / E-DEAD-REF | 廃止の整合、廃止済みへの参照禁止 |
| 矛盾 | E-CONFLICT-NUM / E-CONFLICT-FACT | 数値制約・事実主張の充足不能（1つの要求の中も含む） |
| 循環 | E-CYCLE | 依存関係の循環 |
| カバレッジ | E-NOVERIFY / E-ORPHAN-US / W-ORPHAN-REQ | 検証手段とストーリー被覆 |
| 実機・受入 | E-METHOD / E-VERIFIER-AI / W-UNCONFIRMED / W-MANUAL-STALE / W-VERIFIER / W-DIGEST-MISSING / W-DIGEST-CHANGED / W-ACCEPT-OBSERVABLE | 種別なし・確認者がAI・未確認・期限切れ・確認者なし・確認対象の記録なし・確認後に対象が変わった・観測条件なし |
| トレース（`trace`） | E-TRACE-NOIMPL / E-TRACE-NOTEST / E-TRACE-REFNOID / E-TRACE-REFMISSING / E-TRACE-UNKNOWN / E-TRACE-RETIRED | 実装漏れ・テスト漏れ・登録したテストにIDなし・登録したテストが見つからない・要求外の参照・廃止済みの参照 |
| 正本の境界 | E-NONCANONICAL | `policy.canonical_files` 以外のファイルにある要求・ストーリー |
| 品質 | W-AMBIGUOUS / W-EARS / W-TERM-ALIAS / W-DUP | 曖昧表現・記法・用語ゆれ・重複疑い |

全コードと対処法は `references/consistency_rules_ja.md` を参照。

## ユーザー承認が必須の操作

- 要求の変更・廃止・置換
- 既存要求との衝突を `conflicts_with` で許容する判断
- 要求の優先度（`priority`）の変更
- 品質ゲートの必須化・緩和、ブランチ保護の変更、リリース用PRのマージ（＝リリースの承認）
- `human-review` の一覧への最終承認
- レジストリの分割・移動などの構成変更

追加のみ・警告解消のみの場合は、差分提示で足ります。

## リソース

### スクリプト
- `scripts/reqctl.py`: 検証・生成・影響分析ツール
- `scripts/pr_checks.py`: プルリク本文の「作業時チェック」の答えがそろっているかを確かめるツール
- `scripts/review_checks.py`: CodeRabbit の指摘と印が全部確かめられているかを調べるツール（`pr_checks.py` と同じフォルダに置く）

### テンプレート
- `assets/templates/requirements_registry_template_ja.yaml`: 要求レジストリ雛形
- `assets/templates/glossary_template_ja.yaml`: 用語集・ポリシー雛形
- `assets/templates/change_proposal_template_ja.md`: 変更提案レポート
- `assets/templates/pr_design_note_template_ja.md`: PR設計ノート
- `assets/templates/ci_req_lint_template.yml`: CI設定例（`--strict` の簡易版。品質ゲート版を入れたら不要）
- `assets/templates/ci_quality_gates_template.yml`: 5段階の品質ゲート
- `assets/templates/work_checks_template_ja.md`: 作業時チェックの10個の問い（CLAUDE.md に入れる節）
- `assets/templates/ci_pr_checks_template.yml`: 作業時チェックの答えを確かめるCI
- `assets/templates/ci_review_checks_template.yml`: CodeRabbit の確認が残っている間は止めるCI（CodeRabbit を使うリポジトリだけ）
- `assets/templates/release_template.yml`: release-please のワークフロー（リリース用PRに人の確認ゲート付き）
- `assets/templates/release_please_config.json` / `release_please_manifest.json`: release-please の設定
- `assets/templates/approval_comment_template_ja.md`: 実機・手動検証の承認記録（PRコメント）
- `assets/templates/spec_schema_template.cue`: `spec/` のCUEスキーマ
- `assets/templates/pull_request_template_ja.md`: PRテンプレート（要求ID・受入結果・確認チェック・作業時チェック）
- `assets/templates/issue_requirement_ja.yml`: 要求・ストーリーのIssueテンプレート
- `assets/templates/issue_manual_verification_ja.yml`: 実機・手動検証のIssueテンプレート

### リファレンス
- `references/data_model_ja.md`: YAMLスキーマ全仕様
- `references/consistency_rules_ja.md`: 検査コード一覧と対処法
- `references/change_workflow_ja.md`: 追加・変更・廃止の判断基準
- `references/design_in_pr_ja.md`: 設計をPRに閉じる運用
- `references/quality_gates_ja.md`: 5段階ゲート・実起動受入・手動検証の管理・導入手順・既存リポジトリへの導入
- `references/branch_release_ja.md`: ブランチ戦略（詳細）・保護設定・release-please によるバージョニングとリリース
- `references/repo_layout_ja.md`: リポジトリのフォルダ構成規約（`spec/`・`src/`・`tests/`・`docs/`）
- `references/management_options_ja.md`: 管理方式の比較検討と採用理由
- `references/migration_from_sdd_ja.md`: 既存 docs/sdd/ からの移行手順
