---
name: graphify-codebase
description: Graphify（コードベースをナレッジグラフ化するCLI）を導入・更新・照会し、SDDの要求管理・タスク計画・設計・実装・レビュー・トラブルシューティングで影響範囲や依存関係の調査に使う。既存コードの構造把握、変更の波及範囲の特定、2要素間の経路追跡が必要な場合に使用する。Graphifyが無ければセットアップして使い、セットアップできない環境では従来の調査手順（Grep/Read）で進める。Do NOT use for 要求の整合性検証（requirement-managementのreqctl.pyを使用すること）。
metadata:
  version: "1.1.0"
---

# Graphify コードベース調査スキル

[Graphify](https://github.com/Graphify-Labs/graphify) でコードベースをナレッジグラフ化し、SDDの各フェーズ（要求管理・タスク計画・設計・実装・レビュー・トラブルシューティング）で「どこを読むべきか」「何に波及するか」を、ファイルを総当たりで読まずに特定するためのスキルです。

## 重要な原則

1. **必ず使い、無ければセットアップする**: 既存コードの調査では、無ければステップ1の手順で入れてから使う。確認は求めず、入れたことを報告に一言書く。セットアップや生成・更新に失敗したときは、理由を一言伝えて Grep/Glob/Read で調査し、Graphifyが無いことで作業を止めない
2. **グラフは仮説、コードが正**: `INFERRED`（推論）エッジは裏付けではなく調査の手がかり。設計判断・指摘・修正の根拠にする前に、必ず該当コードを読んで確認する
3. **設定やフックの書き換えは承認を得てから行う**: 自動で行ってよいのは、CLI本体をユーザー領域に入れることだけ。`graphify install`（スキルの配置）、`graphify claude install`（CLAUDE.md の書き換えとフックの追加）、`graphify hook install`（gitフックの書き換え）は、承認なしに実行しない
4. **生成物はコミットしない**: `graphify-out/` は派生物。調査のついでに `.gitignore` を書き換えると作業中のPRに無関係な差分が混ざるため、手元の除外設定（`.git/info/exclude`）に入れる。`.gitignore` と `.claudeignore` への追加（後者は書き込みでプロンプトキャッシュが無効化されるのを防ぐ）は、ユーザーが望んだときに行う
5. **外部送信の範囲を意識する**: コード（AST解析）はローカルで処理されるが、ドキュメント・画像等の意味的解析は設定したモデル／APIキー経由で外部に送られる。機密リポジトリでは `--code-only` を既定にする

## このスキルを使用する場面

| SDDフェーズ | 使いどころ | 主なコマンド |
|------------|-----------|-------------|
| 要求管理（requirement-management） | 既存コードからの要求の洗い出し、要求の変更・廃止で影響するコードの確認 | `god-nodes` / `explain` / `query` / `affected` |
| 設計（PR本文の設計ノート） | 既存構造の把握、変更の影響範囲の洗い出し | `query` / `explain` / `god-nodes` / `affected` |
| 逆順レビュー・コードレビュー | 変更シンボルの呼び出し元・依存先の確認、見落とし検出 | `affected` / `path` / `explain` |
| 実装（task-executing） | 触るべきファイルの絞り込み、テスト範囲の漏れの確認 | `query` / `explain` / `affected` |
| トラブルシューティング | エラー箇所とエントリポイントの経路特定、波及範囲の確認 | `path` / `affected` / `explain` |
| タスク計画 | Issue本文の「変更対象ファイル候補」の根拠 | `query` / `affected` |

フェーズごとの具体的な手順は `references/sdd_integration_ja.md` を参照。

## ワークフロー

### ステップ1: セットアップ

```bash
# 無ければ入れる（ユーザー領域に入る。uv、pipx、venv の順に試す）
command -v graphify || uv tool install graphifyy==0.9.132 || pipx install graphifyy==0.9.132 ||
  { python3 -m venv ~/.local/share/graphify-venv && ~/.local/share/graphify-venv/bin/pip install -q graphifyy==0.9.132 &&
    mkdir -p ~/.local/bin && ln -sf ~/.local/share/graphify-venv/bin/graphify ~/.local/bin/graphify; }
```

- 前提は Python 3.11.5 以上。`uv` があれば、足りない Python も `uv` が用意する。パッケージ名は `graphifyy`（末尾の `y` が2つ）。通信先は pypi.org と files.pythonhosted.org（`uv` が Python を取得するときは、その配布元も）
- 版は、このスキルで動作を確かめたものに固定している。すでに入っている場合は、その版をそのまま使う。版を上げるときは、`references/cli_reference_ja.md` のコマンドを動かして確かめてから、各スキルの版番号を同時に直す
- `graphify` が見つからないと出るときは、`~/.local/bin/graphify` で呼ぶ
- セットアップできないとき（通信できない、使える Python が無いなど）は、理由を一言伝えて従来の調査にフォールバックする。同じ作業の中で何度も試さない
- クラウド環境では、セッションの中で入れたものは次の新しいセッションに残らない。毎回数秒で入るため、そのまま使ってよい。残したい場合は、ユーザーが環境のセットアップスクリプトに `uv tool install graphifyy==0.9.132` を書く

### ステップ2: グラフの生成（初回のみ）

```bash
# 初回生成（APIキー不要・ローカル完結）。ステップ3の更新コマンドと同じ
graphify update .
```

- `graphify update .` は `extract` を先に実行しなくても動く。tree-sitter によるコード解析に加えて、Markdown の見出し構造とリンク参照もローカルで取り込む。`graph.json` / `GRAPH_REPORT.md` / `graph.html` が `graphify-out/` に出力される
- コードだけを対象にしたい場合は `graphify extract . --code-only` を使う。Markdown などは対象外になり、`graph.json` だけが出力される。レポートと HTML が必要なら続けて `graphify cluster-only . --no-label` を実行する
- 文書の意味的な関係（概念間のつながり）まで抽出する場合は、`--code-only` なしの `graphify extract .` が必要になる。APIキーが要り、文書の内容が外部に送られるため、承認を得てから実行する。`update` の出力に出る `/graphify --update` やAPIキー設定の案内にも、承認なしに従わない
- 生成の前に、`graphify-out/` を手元の除外設定に入れる（`.gitignore` に既にあれば何もしない）

  ```bash
  git check-ignore -q --no-index graphify-out/ || printf '\ngraphify-out/\n' >> "$(git rev-parse --git-path info/exclude)"
  ```

- `graphify-out/` がすでに Git で追跡されているリポジトリでは除外設定が効かないため、更新で出た差分をコミットに含めない
- チームで使い続けるなら、ユーザーの了承を得て `.gitignore` と `.claudeignore` にも `graphify-out/` を追記する
- 大規模リポジトリで時間がかかる場合は対象ディレクトリを絞る（`graphify update <サブディレクトリ>`。出力先は `<サブディレクトリ>/graphify-out/` になるため、照会で `--graph <サブディレクトリ>/graphify-out/graph.json` を指定する）

### ステップ3: グラフの更新

調査の前に、Gitの作業ツリーの状態にかかわらず、LLM不要の差分更新を実行する。

```bash
graphify update .
```

`graphify-out/` はコミットしない派生物のため、Gitの状態（`git diff` / `git status`）からグラフの古さは判定できない。グラフ生成後にソースの変更をコミットすると、作業ツリーはcleanでもグラフは古いままになる。判定を試みず、毎回更新する。

リファクタリングでコードを削除した後は、ノード数が減るため `--force` が必要になる場合がある（`graphify update . --force`）。

### ステップ4: 照会

```bash
graphify query "token validate session"                # 語に関連する部分グラフ
graphify explain "TokenValidator"                      # ノードと隣接ノードの説明
graphify path "LoginController" "UserRepository"       # 2ノード間の最短経路
graphify affected "UserRepository" --depth 2           # 逆方向探索: 変更の波及先
graphify god-nodes --top 10                            # 最も接続数の多いハブ
```

終了コード: `0`=回答あり / `3`=同じ名前が複数のファイルに存在し曖昧（候補が列挙される。一覧の `id:` の値を引数にして再実行する）/ `4`=該当ノードなし（Grep にフォールバック）。

実行して分かった注意点（graphify 0.9.92 と 0.9.132 で確認）:

- `query` は言葉の一致で探す。日本語だけの質問は、英語のコードでは終了コード `4` になる。識別子などコード中の語を入れる。日本語の Markdown が多いリポジトリでは、関係の薄い見出しも混ざる
- 関数のノード名は `finding()` のように末尾に `()` を含む。部分一致でも当たるものの、曖昧な場合は別のノードが選ばれることもある
- 曖昧でも同一ファイル内の一致や近い一致の場合は、終了コード `0` のまま最上位の候補を選ぶ。`path` では標準エラーに `ambiguous` と警告することもある。終了コードだけで判断せず、`graphify explain` の Source で意図したノードかどうかを確かめる
- `query` の予算は既定で約2000トークン。ノードが収まらないと切り詰められ、`TRUNCATED` と、全件に必要な `--budget` の値が出る。ノードがすべて収まるときはエッジを削らないため、予算を超えて出ることもある（実測で約5800トークン）。どちらの場合も、まず語を絞る
- グラフに入らないファイルがある。`.cue`・`.csv`・`.yaml` のキーなどは対象外で、`.sql` は追加パッケージが要る。これらは Grep で調べる
- `path` は同じファイル内の関数同士だと、ファイルノードを経由する `contains` の経路を返すことがある。`calls` / `imports` / `references` の経路だけを意味のある依存として読む

全コマンドの詳細は `references/cli_reference_ja.md` を参照。

### ステップ5: 結果の検証と記録

1. 照会結果で挙がったファイル・シンボルを **Read で実コードと突き合わせる**（特に `INFERRED` エッジ）
2. 検証できた内容だけを、設計ノート／レビュー指摘／Issue本文に転記する。エッジの種別や調査条件まで残すときは、`assets/templates/impact_analysis_note_template_ja.md` の形で添える
3. 結果と実態が食い違った場合は記録する（任意）

```bash
graphify save-result --question "..." --answer "..." --nodes A B --outcome corrected --correction "実際は..."
```

- `graphify-out/memory/` に Markdown（質問・回答・結果・関連ノード）として保存される。`--outcome` は `useful` / `dead_end` / `corrected`（graphify 0.9.92 で実行して確認済み）
- 質問と回答がそのままファイルに残る。機密情報や認証情報を含めない
- 蓄積したメモは `graphify reflect` で集約でき、`graphify-out/reflections/LESSONS.md` が生成される。どちらも `graphify-out/` 配下のためコミットしない

## 禁止事項

- グラフの結果だけを根拠にした設計判断・レビュー指摘・修正（必ず実コードで確認する）
- `INFERRED` エッジを `EXTRACTED`（ソースに明示された関係）と同等に扱うこと
- 承認なしの `graphify install` / `graphify claude install` / `graphify hook install`（スキルの配置、CLAUDE.md・フック・gitフックの書き換え）
- 機密リポジトリで、意味的解析（`--code-only` なし）を承認なしに実行すること
- `graphify-out/` のコミット、およびグラフが古いまま結果を鵜呑みにすること

## プライバシーに関する注意

- `update` と照会は通信しない（0.9.132 で、ネットワークを切った状態での動作と、接続が0件であることを確認）
- クエリログは 0.9.132 では既定で無効。環境変数 `GRAPHIFY_QUERY_LOG_ENABLE=1` などで有効にすると `~/.cache/graphify-queries.log` に質問文が残る。古い版では既定で記録されるため、質問文に機密情報を含めない
- 有料のホスト版（Graphify Cloud）はこのスキルの対象外。ローカルCLIのみを前提とする

## フォールバック

Graphifyを使えない場合、同じ目的を次の手段で代替する。

| Graphifyの用途 | 代替手段 |
|---------------|---------|
| `query` / `explain` | Grep（シンボル・キーワード検索）→ Read |
| `affected` | シンボル名のGrep（呼び出し元の洗い出し）＋テストファイルの確認 |
| `path` | エントリポイントから呼び出しを手で追跡 |
| `god-nodes` | import／参照数の多いファイルをGrepで集計 |

## 進捗の可視化

```text
[graphify-codebase] ステップ 1/5: セットアップを確認中...
[graphify-codebase] ステップ 3/5: グラフを差分更新中...
[graphify-codebase] ステップ 4/5: query を実行中...
[graphify-codebase] 完了: 候補ファイル N 件を特定（実コードで確認済み M 件）
```

## リソース

- `references/cli_reference_ja.md` - コマンドリファレンス（用途・終了コード・注意点）
- `references/sdd_integration_ja.md` - SDDフェーズ別の使い方
- `assets/templates/impact_analysis_note_template_ja.md` - 影響範囲調査ノート（PR設計ノート／Issue本文に貼る）
