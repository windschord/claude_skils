# ブランチ戦略とリリースバージョン管理

プロジェクトに別の方針があればそれに従う。なければ次を既定にする。

## ブランチ戦略（GitHub Flow）

### ブランチの種類

| ブランチ | 元 | 寿命 | 用途 |
|----------|----|------|------|
| `main` | - | 恒久 | 常にリリース可能。直接pushしない |
| `feat/REQ-xxxx-<要約>` | `main` | 数日以内 | 要求の実装。`draft` の要求を `active` にするのもこのPR |
| `spec/REQ-xxxx-<要約>` | `main` | 数日以内 | 要求（`spec/`）だけを変える。追加する要求は `draft` にする（実装のないままでは `trace` を通らない） |
| `fix/<要約>` / `fix/REQ-xxxx-<要約>` | `main` | 数日以内 | 不具合修正 |
| `docs/<要約>` / `chore/<要約>` | `main` | 数日以内 | 文書・ツールの変更（要求に影響しない）。確認記録（`last_verified` / `verified_by` / `verified_digest`）の更新も含む |

### 運用規則

1. 要求の廃止・置換は、コード・テストに残る旧IDの参照を除く・付け替える変更を同じPR（`feat/`）に入れる（そうしないと段3の `E-TRACE-RETIRED` で落ちる）。
2. 1ブランチ＝1つの要求（のまとまり）の変更。ブランチ名の要求IDは、主となる1つを書く。要求の追加・変更・廃止と実装を同じPRに入れるときは、`spec/` の変更をコミットで先に分ける。
3. 要求の変更・廃止・置換は、承認ゲート（SKILL.md）の承認を得てからブランチを切る。
4. `main` へ頻繁に追従する（マージ前に最新の `main` を取り込む）。長く生きるブランチは、要求を分割して短くする。
5. マージは**squash**。コミットメッセージの先頭に Conventional Commits の種別を付け、本文に要求IDを書く。種別と要求の対応は「バージョニング・リリース」の表に従う。
6. マージ後はブランチを削除する。

### ブランチ保護（`main`）

- PR必須。レビュー承認は、複数人で運用するときだけ必須にする（一人運用では自分のPRを承認できない）。AIの承認は数えない。
- 必須ステータスチェック: `quality-gates.yml` の `stage1-spec` 〜 `stage4-acceptance`と、`release-please.yml` を置いた場合はその `human-review-gate`（リリース用PR以外ではスキップされ、成功扱いになる）。`release-please.yml` を置かないリポジトリで `human-review-gate` を必須にすると、一度も報告されずに全PRがマージできなくなるので、必須にしない。形式検証を使う場合は `stage5-formal` も必須にする（状態遷移・業務ルールのCUEが変わらないPRでは、手順が省略されて成功扱いになる）。
- 最新の `main` を取り込んでいないブランチはマージ不可。
- force push と削除を禁止する。
- 会話の未解決コメントが残っているPRはマージ不可。

### 緊急修正

`fix/` で通常の経路を通し、マージ後にリリース用PRをすぐマージする（専用のブランチは設けない）。

## バージョニング・リリース（release-please）

バージョンは人が決めず、release-please が `main` のコミット（Conventional Commits）から決める。リリース用PRが自動で作られ、そのPRをマージするとタグとリリースが作られる。

### コミット種別と要求の対応

| 変更 | コミット | 上がる桁 |
|------|----------|----------|
| 要求の廃止・置換、互換性を壊す変更 | `feat!:` または本文に `BREAKING CHANGE:` | MAJOR（`0.x` の間は MINOR） |
| 実装を伴う要求の追加（`active` にするPR） | `feat:` | MINOR |
| 要求だけの追加（`draft`）・文書 | `docs:` | 上がらない |
| 既存の有効要求の変更（廃止・置換でないもの） | 挙動が変わるなら `feat:`、互換性を壊すなら `feat!:`、文言・検証手段・確認記録（`last_verified` など）のみなら `docs:` | MINOR / MAJOR / 上がらない |
| 修正 | `fix:` | PATCH |

squashマージのコミットメッセージ（PRタイトル）が種別を決める。要求の廃止・置換を含むPRのタイトルには `!` を必ず付ける。

### 手順

1. 初回のみ、`assets/templates/release_please_*.json` を `release-please-config.json` と `.release-please-manifest.json` として置き、`release_template.yml` を `.github/workflows/release-please.yml` に置く。
   - `release-type` をリポジトリの言語に合わせる（`rust`・`python`・`go`・`node` など。版を持つファイル（`Cargo.toml`・`pyproject.toml` など）も更新される）。`simple` のままなら更新されるのは `CHANGELOG.md` と `version.txt` だけで、`version.txt` は無いと作られないので、先に置く（ESP-IDF などはこれでよい）。ほかに版を持つファイルがあれば `extra-files` で指定する。
   - すでにタグ・リリースがあるリポジトリは、`.release-please-manifest.json` の `"0.0.0"` を最新のリリース版に書き換える（そのままだと既存のタグより低い版のリリース用PRが作られる）。古いコミットまで遡らせたくないときは、設定に `bootstrap-sha` を足す。
2. `main` にマージすると、release-please がリリース用PR（ブランチ `release-please--*`）を作り、更新し続ける。
3. リリース用PRは `GITHUB_TOKEN` で作られるので、品質ゲート・ビルドやテスト・`human-review-gate` は自動では動かない（`human-review --check` は、未確認・確認者なし・期限切れ・日付不正・要再確認・確認者不正があれば失敗する）。リリース用PRをマージする直前に、そのブランチで、必須チェックを出すワークフローと `release-please.yml` を手動実行する（`gh workflow run <ファイル名> --ref release-please--branches--main`、または Actions 画面の「Run workflow」）。チェックは実行したコミットに同じ名前で付き、必須チェックを満たす。そのため、必須チェックを出すワークフローには `workflow_dispatch` を付け、ジョブ名を変えない。手動実行のチェックがPRに付いても、マージが必須チェック待ちのままなら、リリース用PRを閉じて開き直す（人の操作なので pull_request のCIが動く）。手動実行のあとに release-please がリリース用PRを更新したら（`main` へのマージのたびに更新される）、新しいコミットにはチェックが無いので、もう一度実行する。落ちたら、承認フロー（`quality_gates_ja.md`）で再確認し、`docs/<要約>` ブランチのPRで `last_verified` を更新して `main` にマージする（承認コメントはそのPRに書く）。`docs:` だけのマージでは release-please がリリース用PRを更新しないので、リリース用PRで `gh pr update-branch <番号>` を実行して `main` を取り込む（人のトークンでの更新なので、CI は自動で動く。動かなければ手動実行する）。導入時にすでにあるリリース用PRで、ブランチ側のワークフローにまだ `workflow_dispatch` が無いときも、`update-branch` で取り込む。
4. リリース用PRのマージは人が行う（Claudeが行うのは、ユーザーが会話で明示的に指示したときだけ。一人運用ではApproveは不要）。マージすると、タグ（`v<MAJOR>.<MINOR>.<PATCH>`）とGitHub Releaseが作られる。**マージがリリースの承認**。タグを作る直前に `human-review --check` をもう一度実行し、マージを待つあいだに確認記録が期限切れになっていたら、タグ・リリースを作らずに止まる。マージ済みで未リリースのリリース用PR（ラベル `autorelease: pending`）があるあいだは、`main` への push のたびに判定し直すので、確認をやり直して確認記録を `main` に入れると、その push で通ればタグ・リリースが作られる。`main` で `release-please.yml` を手動実行して判定し直してもよい（リリース用PRのブランチでの手動実行は、手順3のチェックを出すだけで、タグ・リリースは作らない）。タグはリリース用PRのマージコミットを指すので、あとから直した確認記録はタグの中に入らず、次のリリースに入る。
5. トークンは `GITHUB_TOKEN` を使う（PAT や GitHub App の鍵を保管・更新しない）。初回だけ、リポジトリの Settings > Actions > General > Workflow permissions で「Allow GitHub Actions to create and approve pull requests」を有効にする（無効だとリリース用PRを作れない）。`GITHUB_TOKEN` で作ったPRでは他のワークフローが動かないため、手順3の手動実行が要る。タグと GitHub Release も `GITHUB_TOKEN` で作られるので、タグの push や Release の公開をきっかけにするワークフロー（成果物のビルド・添付など）も自動では動かない。必要なら、`release-please.yml` に後続のジョブとして入れる（`release-please-action` の出力 `release_created` で分岐する）か、そのワークフローに `workflow_dispatch` を付けて手で実行する。イミュータブルリリースを有効にしたリポジトリでは、公開後に成果物を添付できない。後続ジョブで成果物を添付するなら、`release-please-config.json` に `"draft": true` を入れて下書きとして作り、添付してから公開する。`"draft": true` を使うときは `"force-tag-creation": true` も必ず一緒に入れる（下書きのあいだはタグが作られず、入れないと次のリリース用PRが前回のリリースを見つけられず、変更履歴が崩れる）。手動実行をなくしたい場合は、PAT か GitHub App のトークンを Secrets に登録し、`release_template.yml` の `token` をそれに替える（鍵の期限と保管の管理が要る）。
6. リリースノートに、追加・廃止された要求IDを載せたいときは、squashコミットの**件名**に書く（例: `feat: REQ-0001 ログインを追加`）。release-pleaseは本文をリリースノートに出さない。
