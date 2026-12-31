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
- 必須ステータスチェック: `quality-gates.yml` の `stage1-spec` 〜 `stage4-acceptance`・`release-freeze`、`pr-checks.yml` の `pr-checks`、`release-please.yml` を置いた場合はその `human-review-gate`（リリース用PR以外ではスキップされ、成功扱いになる）。`release-freeze` は、止まっているリリースがなければ何もせず通るので、release-please を置かないリポジトリでも必須にしてよい。`release-please.yml` を置かないリポジトリで `human-review-gate` を必須にすると、一度も報告されずに全PRがマージできなくなるので、必須にしない。CodeRabbit を使い `review-checks.yml` を置いた場合は `review-checks` も必須にする（ジョブではなくコミットに付く印なので、一度付いてから選べる）。形式検証を使う場合は `stage5-formal` も必須にする（状態遷移・業務ルールのCUEが変わらないPRでは、手順が省略されて成功扱いになる）。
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
3. リリース用PRは `GITHUB_TOKEN` で作られ・更新されるので、品質ゲート・ビルドやテスト・`human-review-gate` の実行は承認待ちとして作られ、自動では動かない（`human-review --check` は、未確認・確認者なし・期限切れ・日付不正・要再確認・確認者不正があれば失敗する）。リリース用PRの画面で、書き込み権限のある人が「Approve workflows to run」を押すと動く。Actions 画面の「Run workflow」（`workflow_dispatch`）のチェックは必須チェックとして数えられないので、その代わりにはならない。マージする直前に、次のとおり CI を動かす。
   - 先に、`main` の先頭のコミットで release-please の実行が成功して終わっていることを確かめる（push 直後は一覧にまだ出ず、1つ前の実行を見てしまうことがあるので、実行のコミットと `main` の先頭の一致も見る。失敗した実行のあとでは、直近のコミットがリリース用PRに反映されていない）。実行中にリリース用PRを操作すると、release-please がリリース用PRを作り直したり、取り込みを上書きしたりする。PRが二重になったら、古い方は閉じたままにして、新しい方でこの手順をやり直す。
   - リリース用PRが `main` に追いついていなければ、`gh pr update-branch <番号>` で取り込む（人の操作なので、これで CI が動く）。`docs:` だけのマージでは release-please がリリース用PRを更新しないことがあるので、確認記録を直したあとはこれで取り込む。`review-checks` を置いたリポジトリでは、取り込んだあとは CodeRabbit が見るのを待つので、リリース用PRに `@coderabbitai review` とコメントする。見終わったら、印への答えを書く（`quality_gates_ja.md` の「CodeRabbit の確認」）。bot が作ったPRを CodeRabbit がコメントで見るかは、CodeRabbit の案内にあるだけで、まだ試していない。見ないときは、持ち主に進め方を聞く。
   - 追いついていて CI が動いていなければ、人がリリース用PRの画面で「Approve workflows to run」を押す（承認待ちの実行がまとめて動く）。
   - `review-checks` を必須にしている場合は、リリース用PRに何かコメントを1つ書くか、Actions の画面から番号を入れて `review-checks` を動かす（「Approve workflows to run」では動かない）。release-please がリリース用PRを更新するたびに行う。
   - 必須チェックがすべて通り、まだ `main` に追いついていることを確かめてからマージする。release-please がリリース用PRを更新したら、新しいコミットのCIはまた承認待ちになるので、もう一度「Approve workflows to run」を押す。
   - 落ちたら、承認フロー（`quality_gates_ja.md`）で再確認し、`docs/<要約>` ブランチのPRで `last_verified` を更新して `main` にマージする（承認コメントはそのPRに書く）。そのあと、この手順3の先頭（release-please の完了を待つ）からやり直す。
   - 承認で動かしたチェックが必須チェックに数えられるかは、公式文書に書かれていない。導入したら、最初のリリース用PRで、チェックが通ったあとにマージ欄が必須チェックを待ったままになっていないかを確かめる。確かめられるのは、承認だけで CI を動かした回に限る（`main` を取り込んだ回は人の操作で動いているので、確かめたことにならない）。
   - 数えられないときは、下書きから「Ready for review」を押して CI を動かす方法に切り替える。先に、必須チェックにしているワークフローがすべて `ready_for_review` でも動くようにして `main` に入れる。テンプレートはそうなっているので、配置済みのテンプレートを新しいものに合わせ、自前のビルド・テストなどの `pull_request` にも `types: [opened, synchronize, reopened, ready_for_review]` を入れる。入れないと、そのチェックが付かずマージできない。
   - 次に、`release-please-config.json` に `"draft-pull-request": true` を足して、新しく作られるリリース用PRを下書きにする。すでに開いているリリース用PRは下書きにならないので、「Convert to draft」で下書きに戻す。承認の代わりに人が「Ready for review」を押すと CI が動く。そのあと release-please がリリース用PRを更新したら、下書きに戻して（「Convert to draft」）もう一度「Ready for review」を押す。どちらも使えないときは、リリース用PRを閉じて開き直しても CI が動く（`gh pr close <番号> && gh pr reopen <番号>`）。
4. リリース用PRのマージは人が行う（Claudeが行うのは、ユーザーが会話で明示的に指示したときだけ。一人運用ではPRレビューの Approve は不要。手順3の「Approve workflows to run」とは別）。マージすると、タグ（`v<MAJOR>.<MINOR>.<PATCH>`）とGitHub Releaseが作られる。**マージがリリースの承認**。タグを作る直前に `human-review --check` をもう一度実行し、マージを待つあいだに確認記録が期限切れになっていたら、タグ・リリースを作らずに止まる。マージ済みで未リリースのリリース用PR（ラベル `autorelease: pending`）があるあいだは、`main` への push のたびに判定し直すので、確認をやり直して確認記録を `main` に入れると、その push で通ればタグ・リリースが作られる。`main` で `release-please.yml` を手動実行して判定し直してもよい（手動実行は `main` からだけ）。タグはリリース用PRのマージコミットを指すので、あとから直した確認記録はタグの中に入らず、次のリリースに入る。止まっているあいだは、止まった版で人の確認が要る要求の確認対象を変えられない（品質ゲートの `release-freeze` とタグ直前の検査が落とす。`quality_gates_ja.md`）。
5. トークンは `GITHUB_TOKEN` を使う（PAT や GitHub App の鍵を保管・更新しない）。初回だけ、リポジトリの Settings > Actions > General > Workflow permissions で「Allow GitHub Actions to create and approve pull requests」を有効にする（無効だとリリース用PRを作れない）。`GITHUB_TOKEN` で作ったPRでは他のワークフローが承認待ちになるため、手順3の操作が要る。タグと GitHub Release も `GITHUB_TOKEN` で作られるので、タグの push や Release の公開をきっかけにするワークフロー（成果物のビルド・添付など）も自動では動かない。必要なら、`release-please.yml` に後続のジョブとして入れるか、そのワークフローに `workflow_dispatch` を付けて手で実行する。どちらでも、ビルドはタグのコミットから行う（手順4のとおり、リリースを作る実行のコミットはタグより先に進んでいることがある）。後続ジョブなら、`needs: release-please` と `if: needs.release-please.outputs.release_created == 'true'` を付ける（出力は文字列なので `'true'` と比べる）。そのうえで `needs.release-please.outputs.tag_name` を `actions/checkout` の `ref` に渡す（テンプレートのジョブ出力。`steps.release` は判定ステップなので使わない）。添付するジョブには `permissions: contents: write` を付ける。手で実行する場合は、対象のタグを入力で受け取って `ref` に渡し、そのタグの Release への添付まで行うようにワークフローを直す（タグの push を前提にした条件や `github.ref` のままでは添付されない）。イミュータブルリリースを有効にしたリポジトリでは、公開後に成果物を添付できない。後続ジョブでも手での実行でも、成果物を添付するなら `release-please-config.json` に `"draft": true` を入れて下書きとして作り、添付がそろったことを確かめてから公開する。`"draft": true` を使うときは `"force-tag-creation": true` も必ず一緒に入れる（下書きのあいだはタグが作られず、入れないと次のリリース用PRが前回のリリースを見つけられず、変更履歴が崩れる）。手順3の操作をなくしたい場合は、`GITHUB_TOKEN` の代わりに PAT か GitHub App を使う（鍵の期限と保管の管理が要る）。PAT なら Secrets に登録し、`release_template.yml` の `token` をそれに替える。GitHub App なら App ID と秘密鍵を Secrets に登録し、`release-please-action` の前に `actions/create-github-app-token` のステップ（`id: app`）を置いて、`token` を `steps.app.outputs.token` にする（App のトークンは1時間で切れるので、Secrets には登録できない）。
6. リリースノートに、追加・廃止された要求IDを載せたいときは、squashコミットの**件名**に書く（例: `feat: REQ-0001 ログインを追加`）。release-pleaseは本文をリリースノートに出さない。
