# ブランチ戦略とリリースバージョン管理

プロジェクトに別の方針があればそれに従う。なければ次を既定にする。

## ブランチ戦略（GitHub Flow）

### ブランチの種類

| ブランチ | 元 | 寿命 | 用途 |
|----------|----|------|------|
| `main` | - | 恒久 | 常にリリース可能。直接pushしない |
| `feat/REQ-xxxx-<要約>` | `main` | 数日以内 | 要求の実装。要求IDは1つ以上必ず含める |
| `spec/REQ-xxxx-<要約>` | `main` | 数日以内 | 要求（`spec/`）だけを変える。実装と分ける |
| `fix/<要約>` / `fix/REQ-xxxx-<要約>` | `main` | 数日以内 | 不具合修正 |
| `docs/<要約>` / `chore/<要約>` | `main` | 数日以内 | 文書・ツールの変更（要求に影響しない） |
| `hotfix/<要約>` | 直近のリリースタグ | 当日 | 緊急修正。`main` へのPRも出す |

### 運用規則

1. 1ブランチ＝1つの要求の変更。要求の追加・変更・廃止と実装を同じPRに入れるときは、`spec/` の変更をコミットで先に分ける。
2. 要求の変更・廃止・置換は、承認ゲート（SKILL.md）の承認を得てからブランチを切る。
3. `main` へ頻繁に追従する（マージ前に最新の `main` を取り込む）。長く生きるブランチは、要求を分割して短くする。
4. マージは**squash**。コミットメッセージの先頭に Conventional Commits の種別（`feat` / `fix` / `docs` / `chore`）を付け、本文に要求IDを書く。
5. マージ後はブランチを削除する。

### ブランチ保護（`main`）

- PR必須。承認は1件以上で、承認者は人（`CODEOWNERS`）。AIの承認は数えない。
- 必須ステータスチェック: `quality-gates.yml` の `stage1-spec` 〜 `stage4-acceptance`。`stage5-formal` も必須にする（状態遷移・業務ルールのCUEが変わらないPRでは、手順が省略されて成功扱いになる）。
- 最新の `main` を取り込んでいないブランチはマージ不可。
- 管理者にも適用する。force push と削除を禁止する。
- 会話の未解決コメントが残っているPRはマージ不可。

### 緊急修正

`hotfix/*` を直近のリリースタグから切り、品質ゲートを通してから `main` へマージし、PATCHを上げる。タグ起点のリリースは、`main` から行う（次節）。

## バージョニング・リリース（release-please）

バージョンは人が決めず、release-please が `main` のコミット（Conventional Commits）から決める。リリース用PRが自動で作られ、そのPRをマージするとタグとリリースが作られる。

### コミット種別と要求の対応

| 変更 | コミット | 上がる桁 |
|------|----------|----------|
| 要求の廃止・置換、互換性を壊す変更 | `feat!:` または本文に `BREAKING CHANGE:` | MAJOR（`0.x` の間は MINOR） |
| 要求の追加 | `feat:` | MINOR |
| 修正 | `fix:` | PATCH |
| 文書・内部変更 | `docs:` / `chore:` / `refactor:` / `test:` | 上がらない |

squashマージのコミットメッセージ（PRタイトル）が種別を決める。要求の廃止・置換を含むPRのタイトルには `!` を必ず付ける。

### 手順

1. 初回のみ、`assets/templates/release_please_*.json` を `release-please-config.json` と `.release-please-manifest.json` として置き、`release_template.yml` を `.github/workflows/release-please.yml` に置く。
2. `main` にマージすると、release-please がリリース用PR（ブランチ `release-please--*`）を作り、更新し続ける。変更履歴（CHANGELOG）も同PRに入る。
3. リリース用PRには、`human-review --check`（未確認・期限切れがあれば失敗）と品質ゲートが走る。両方を必須チェックにする。
4. 人がリリース用PRを承認してマージすると、タグ（`v<MAJOR>.<MINOR>.<PATCH>`）とGitHub Releaseが作られる。**マージがリリースの承認**。
5. リリース用PRの作成は、`GITHUB_TOKEN` では他のワークフローが起動しない。PATまたはGitHub Appのトークンを `RELEASE_PLEASE_TOKEN` に登録する。
6. リリースノートに、追加・廃止された要求IDを載せたいときは、コミット本文に要求IDを書く。
