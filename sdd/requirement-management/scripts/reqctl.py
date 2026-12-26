#!/usr/bin/env python3
"""reqctl.py - 要求レジストリ（YAML）の検証・生成・影響分析ツール.

サブコマンド:
  validate  レジストリの構造・参照・矛盾を検査する
  generate  index.md / traceability.md / graph.md / human_review.md を生成する
  impact    指定IDの影響範囲（依存・被依存・ストーリー・検証）を出力する
  next-id   次に採番すべきIDを出力する
  stats     要求・ストーリーの件数サマリを出力する
  trace     コード・テスト内の要求ID参照を突合する（未実装の要求／存在しない要求への参照）
  human-review  人の判断が要る箇所（未確認の手動検証・期限切れ・要求欠落の疑い）を一覧化する
  digest    人が確認する検証手段ごとの確認対象の指紋（verified_digest に書く値）を出力する
  release-freeze  止まっているリリースの版から、人が確認する要求の確認対象が変わっていないかを検査する
  version   このスクリプトの版を出力する（スキル側との版ずれの確認用）

依存: PyYAML のみ（それ以外は標準ライブラリ）
"""

from __future__ import annotations

import argparse
import datetime
import difflib
import hashlib
import json
import math
import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.stderr.write("PyYAML が必要です: pip install pyyaml\n")
    sys.exit(3)

# --------------------------------------------------------------------------
# 定数
# --------------------------------------------------------------------------

REQCTL_VERSION = "1.5.0"  # スキルの requirement-management の版と揃える

REQ_ID_RE = re.compile(r"^REQ-\d{3,}$")
US_ID_RE = re.compile(r"^US-\d{3,}$")

REQ_TYPES = {"functional", "quality", "constraint"}
REQ_STATUS = {"draft", "active", "deprecated", "superseded"}
REQ_PRIORITY = {"must", "should", "could", "wont"}
STORY_STATUS = {"draft", "active", "done", "dropped"}
VERIFY_KINDS = {"test", "manual", "review", "metric", "acceptance"}
VERIFY_METHODS = {"device", "manual"}
MANUAL_KINDS = {"manual", "acceptance"}  # 手動・実起動の検証手段


def needs_human(v: dict) -> bool:
    """人の確認（最終確認日・確認者）が要る検証手段か.

    manual は常に人の確認が要る。acceptance は method（device / manual）を書いたときだけ人の確認が要り、
    書いていなければCIで自動実行する受入テストとして扱う。
    """
    return v.get("kind") == "manual" or (v.get("kind") == "acceptance" and v.get("method") is not None)
DEFAULT_MANUAL_STALE_DAYS = 180
FUTURE_GRACE_DAYS = 1  # CI（UTC）と承認者のタイムゾーンのずれを許す日数
AI_VERIFIER_RE = re.compile(
    r"claude|anthropic|fable|opus|sonnet|haiku|copilot|gpt|openai|codex|gemini|cursor|devin|jules|"
    r"assistant|ai[-_ ]?agent|\[bot\]|dependabot|(^|[-_ ])bot($|[-_ ])",
    re.IGNORECASE)
OPS = {"<", "<=", ">", ">=", "==", "!="}

LIVE_STATUS = {"draft", "active"}  # 生きている要求
RETIRED_STATUS = {"deprecated", "superseded"}

DEFAULT_AMBIGUOUS = [
    "適切に", "適宜", "必要に応じて", "など", "なるべく", "可能な限り",
    "高速", "十分", "柔軟", "簡単に", "素早く", "使いやすい",
    "ユーザーフレンドリー", "基本的に", "原則として", "極力",
]

DEFAULT_STALE_DAYS = 365
SIMILARITY_THRESHOLD = 0.90

LEVEL_ERROR = "ERROR"
LEVEL_WARN = "WARN"
LEVEL_INFO = "INFO"


# --------------------------------------------------------------------------
# 読み込み
# --------------------------------------------------------------------------

REQ_LIST_FIELDS = (
    "stories", "depends_on", "refines", "supersedes", "conflicts_with",
    "verification", "measures", "asserts", "forbids", "terms", "tags", "design_refs",
)
# 要素がマッピングでなければならないフィールド（.get() で参照するため）
MAP_ELEMENT_FIELDS = ("verification", "measures", "asserts", "forbids")
# 要素が文字列でなければならないフィールド（辞書・集合の検索キーに使うため）
STR_ELEMENT_FIELDS = (
    "stories", "depends_on", "refines", "supersedes", "conflicts_with",
    "terms", "tags", "design_refs", "aliases",
)
REQ_MAP_FIELDS = ("rationale",)
REQ_STR_FIELDS = ("id", "title", "statement", "type", "status", "priority")
STORY_LIST_FIELDS = ("acceptance",)
STORY_STR_FIELDS = ("id", "as_a", "i_want", "so_that", "status")


class Registry:
    """レジストリ全体（要求・ストーリー・用語・ポリシー）を保持する."""

    def __init__(self):
        """レジストリを空の状態で初期化する."""
        self.requirements: dict[str, dict] = {}
        self.stories: dict[str, dict] = {}
        self.terms: dict[str, dict] = {}
        self.policy: dict = {}
        self.sources: dict[str, str] = {}  # ID -> 定義元ファイル
        self.load_errors: list[tuple[str, str]] = []
        self.type_errors: list[dict] = []  # 型不正（正規化時に検出）
        self.root: Path = Path(".")

    def story_reqs(self, sid: str, live_only: bool = True) -> list[str]:
        """ストーリーに紐付く要求IDを要求側の stories から導出する（唯一の正）."""
        return sorted(
            rid for rid, r in self.requirements.items()
            if sid in (r.get("stories") or [])
            and (not live_only or r.get("status") in LIVE_STATUS)
        )

    @property
    def ambiguous_words(self) -> list[str]:
        """要求文に含めてはならない曖昧語のリストを返す."""
        return self.policy.get("ambiguous_words", DEFAULT_AMBIGUOUS)

    @property
    def multi_value_keys(self) -> set[str]:
        """複数値を許す asserts のキー集合を返す."""
        return set(self.policy.get("multi_value_keys", []))

    @property
    def stale_days(self) -> int:
        """理由の鮮度警告を出すまでの日数を返す."""
        return int(self.policy.get("stale_days", DEFAULT_STALE_DAYS))


def load_registry(root: Path) -> Registry:
    """root 配下の YAML を再帰的に読み込んでマージする（generated/ は除外）."""
    reg = Registry()
    reg.root = root
    if not root.exists():
        reg.load_errors.append((str(root), "ディレクトリが存在しません"))
        return reg

    files = sorted(
        p for p in root.rglob("*.y*ml")
        if "generated" not in p.relative_to(root).parts
    )
    for path in files:
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (yaml.YAMLError, ValueError) as exc:
            reg.load_errors.append((str(path), f"YAMLパースエラー: {exc}"))
            continue
        if data is None:
            continue
        if not isinstance(data, dict):
            reg.load_errors.append((str(path), "トップレベルはマッピングである必要があります"))
            continue

        rel = str(path)
        for key in ("requirements", "stories", "terms"):
            if key in data and data[key] is not None and not isinstance(data[key], list):
                reg.load_errors.append((rel, f"{key} はリストである必要があります（実際: {type(data[key]).__name__}）"))
                data[key] = []

        for item in data.get("requirements") or []:
            if not isinstance(item, dict):
                reg.load_errors.append((rel, "requirements の要素がマッピングではありません"))
                continue
            rid = item.get("id")
            if not isinstance(rid, str) or not rid:
                reg.load_errors.append((rel, f"要求の id が文字列ではありません: {rid!r}"))
                continue
            if rid in reg.requirements:
                reg.load_errors.append((rel, f"要求IDが重複しています: {rid} (既出: {reg.sources.get(rid)})"))
                continue
            reg.requirements[rid] = item
            reg.sources[rid] = rel

        for item in data.get("stories") or []:
            if not isinstance(item, dict):
                reg.load_errors.append((rel, "stories の要素がマッピングではありません"))
                continue
            sid = item.get("id")
            if not isinstance(sid, str) or not sid:
                reg.load_errors.append((rel, f"ストーリーの id が文字列ではありません: {sid!r}"))
                continue
            if sid in reg.stories:
                reg.load_errors.append((rel, f"ストーリーIDが重複しています: {sid} (既出: {reg.sources.get(sid)})"))
                continue
            reg.stories[sid] = item
            reg.sources[sid] = rel

        for item in data.get("terms") or []:
            if not isinstance(item, dict):
                reg.load_errors.append((rel, "terms の要素がマッピングではありません"))
                continue
            name = item.get("name")
            if not isinstance(name, str) or not name:
                reg.load_errors.append((rel, f"用語の name が文字列ではありません: {name!r}"))
                continue
            reg.terms[name] = item

        if "policy" in data and data["policy"] is not None:
            if isinstance(data["policy"], dict):
                reg.policy.update(data["policy"])
            else:
                reg.load_errors.append(
                    (rel, f"policy はマッピングである必要があります（実際: {type(data['policy']).__name__}）"))

    normalize_policy(reg)
    normalize_registry(reg)
    return reg


# --------------------------------------------------------------------------
# 検査結果
# --------------------------------------------------------------------------

def finding(level: str, code: str, target: str, message: str, hint: str = "") -> dict:
    """検査結果1件を表す辞書を組み立てる."""
    return {"level": level, "code": code, "target": target, "message": message, "hint": hint}


def _normalize(item: dict, target: str, list_fields, map_fields, str_fields) -> list[dict]:
    """型が不正なフィールドを安全な既定値へ落とし、エラーを返す.

    以降の検査・生成処理が例外で止まらないようにするための前処理。
    利用者の入力ミス（リストであるべき箇所に文字列を書く等）は、
    クラッシュではなく E-SCHEMA として報告する。
    """
    out = []
    for field in list_fields:
        value = item.get(field)
        if value is not None and not isinstance(value, list):
            out.append(finding(LEVEL_ERROR, "E-SCHEMA", target,
                               f"{field} はリストである必要があります（実際: {type(value).__name__}）"))
            item[field] = []
    for field in map_fields:
        value = item.get(field)
        if value is not None and not isinstance(value, dict):
            out.append(finding(LEVEL_ERROR, "E-SCHEMA", target,
                               f"{field} はマッピングである必要があります（実際: {type(value).__name__}）"))
            item[field] = {}
    for field in str_fields:
        value = item.get(field)
        if value is not None and not isinstance(value, str):
            out.append(finding(LEVEL_ERROR, "E-SCHEMA", target,
                               f"{field} は文字列である必要があります（実際: {type(value).__name__}）"))
            item[field] = ""
    for field in list_fields:
        values = item.get(field) or []
        if field in STR_ELEMENT_FIELDS:
            kept = [v for v in values if isinstance(v, str)]
            if len(kept) != len(values):
                out.append(finding(LEVEL_ERROR, "E-SCHEMA", target,
                                   f"{field} の要素は文字列である必要があります",
                                   "ID・用語・タグ・URLはすべて文字列で記述してください"))
                item[field] = kept
        elif field in MAP_ELEMENT_FIELDS:
            kept = [v for v in values if isinstance(v, dict)]
            if len(kept) != len(values):
                out.append(finding(LEVEL_ERROR, "E-SCHEMA", target,
                                   f"{field} の要素はマッピングである必要があります"))
                item[field] = kept
    return out


def normalize_policy(reg: "Registry") -> None:
    """policy の各フィールドの型を検証し、不正な値を既定値へ落とす.

    `stale_days` の int() 変換や `multi_value_keys` の set() 化で
    例外を出さないようにする。不正な値は E-SCHEMA として報告する。
    """
    policy = reg.policy

    for key in ("stale_days", "manual_stale_days"):
        value = policy.get(key)
        if key in policy and (value is None or not isinstance(value, int) or isinstance(value, bool)):
            reg.type_errors.append(finding(
                LEVEL_ERROR, "E-SCHEMA", "policy",
                f"{key} は整数である必要があります（実際: {type(value).__name__}）"))
            policy.pop(key)

    if "trace_inline_tests" in policy and not isinstance(policy["trace_inline_tests"], bool):
        reg.type_errors.append(finding(
            LEVEL_ERROR, "E-SCHEMA", "policy",
            f"trace_inline_tests は true / false である必要があります（実際: {type(policy['trace_inline_tests']).__name__}）"))
        policy.pop("trace_inline_tests")

    for field in ("multi_value_keys", "ambiguous_words", "human_verifiers",
                  "canonical_files", "trace_src", "trace_tests", "trace_exclude"):
        if field not in policy:
            continue
        value = policy[field]
        if not isinstance(value, list):
            reg.type_errors.append(finding(
                LEVEL_ERROR, "E-SCHEMA", "policy",
                f"{field} はリストである必要があります（実際: {type(value).__name__}）"))
            policy.pop(field)
            continue
        kept = [v for v in value if isinstance(v, str)]
        if len(kept) != len(value):
            reg.type_errors.append(finding(
                LEVEL_ERROR, "E-SCHEMA", "policy",
                f"{field} の要素は文字列である必要があります"))
            policy[field] = kept


def normalize_registry(reg: "Registry") -> None:
    """読み込み直後に全項目の型を正規化し、`reg.type_errors` に記録する."""
    for rid, r in reg.requirements.items():
        reg.type_errors += _normalize(r, rid, REQ_LIST_FIELDS, REQ_MAP_FIELDS, REQ_STR_FIELDS)
        rat = r.get("rationale")
        if isinstance(rat, dict) and rat.get("why") is not None and not isinstance(rat["why"], str):
            reg.type_errors.append(finding(LEVEL_ERROR, "E-SCHEMA", rid,
                                           f"rationale.why は文字列である必要があります（実際: {type(rat['why']).__name__}）"))
            rat["why"] = ""
    for sid, story in reg.stories.items():
        reg.type_errors += _normalize(story, sid, STORY_LIST_FIELDS, (), STORY_STR_FIELDS)
    for name, term in reg.terms.items():
        reg.type_errors += _normalize(term, name, ("aliases",), (), ("name", "definition"))


def check_canonical(reg: Registry) -> list[dict]:
    """policy.canonical_files 以外のファイルにある要求・ストーリーを検出する（正本の境界）.

    CUEを正にするプロジェクトでは、`cue export` が作る requirements.yaml だけを要求の置き場にする。
    旧YAMLなどに要求が残ると、正本から消した要求を下流（trace・リリースゲート）が使い続けるため、エラーにする。
    """
    allowed = reg.policy.get("canonical_files")
    if not allowed:
        return []
    allowed = set(allowed)
    out = []
    for item_id, src in sorted(reg.sources.items()):
        if item_id not in reg.requirements and item_id not in reg.stories:
            continue
        try:
            rel = Path(src).relative_to(reg.root).as_posix()
        except ValueError:
            rel = src
        if rel not in allowed:
            out.append(finding(LEVEL_ERROR, "E-NONCANONICAL", item_id,
                               f"正本（policy.canonical_files: {sorted(allowed)}）以外のファイルにあります: {rel}",
                               "正本（CUEありは spec/）へ移すか、廃止するなら正本で deprecated にしてから旧ファイルを削除する"))
    return out


def verification_digest(r: dict, v: dict) -> str:
    """人が確認する検証手段の確認対象の指紋を返す.

    要求文・数値制約・事実主張・禁止事項と、検証手段の種別・参照・方法・観測結果から作る。
    どれかが変わると値が変わり、以前の確認記録はその対象を確かめたものではなくなる。
    """
    target = {
        "statement": r.get("statement"),
        "measures": r.get("measures"),
        "asserts": r.get("asserts"),
        "forbids": r.get("forbids"),
        "kind": v.get("kind"),
        "ref": v.get("ref"),
        "method": v.get("method"),
        "observable": v.get("observable"),
    }
    raw = json.dumps(_digest_normalize(target), ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def _digest_normalize(x):
    """指紋用に値を決定的な形へそろえる.

    YAML のマップは文字列以外のキー（数・真偽値など）を持てる。文字列と混ざると json.dumps の
    sort_keys が比較できずに止まるため、文字列以外のキーだけ型名付きの文字列にする
    （文字列キーだけのマップは元の形のままなので、既存の指紋は変わらない）。
    """
    if isinstance(x, dict):
        return {
            (k if isinstance(k, str) else f"<{type(k).__name__}>{k!r}"): _digest_normalize(v)
            for k, v in x.items()
        }
    if isinstance(x, (list, tuple)):
        return [_digest_normalize(v) for v in x]
    return x


def digest_state(r: dict, v: dict) -> str:
    """確認記録と確認対象の対応を返す: ok / missing（verified_digest なし）/ changed（対象が変わった）."""
    recorded = v.get("verified_digest")
    if recorded is None or recorded == "":
        return "missing"
    # 文字列以外（引用符なしの数字が数として読まれたもの）は一致させない。validate は E-SCHEMA を出す
    return "ok" if isinstance(recorded, str) and recorded == verification_digest(r, v) else "changed"


# --------------------------------------------------------------------------
# 検査: 構造
# --------------------------------------------------------------------------

def check_schema(reg: Registry) -> list[dict]:
    """必須フィールド・enum値・ID書式を検査する."""
    out = []
    for rid, r in reg.requirements.items():
        if not REQ_ID_RE.match(rid):
            out.append(finding(LEVEL_ERROR, "E-IDFMT", rid, "要求IDの書式が不正です（REQ- と3桁以上の数字の形式）"))

        for field in ("title", "statement", "type", "status", "priority"):
            if not r.get(field):
                out.append(finding(LEVEL_ERROR, "E-SCHEMA", rid, f"必須フィールドがありません: {field}"))

        if r.get("type") and r["type"] not in REQ_TYPES:
            out.append(finding(LEVEL_ERROR, "E-SCHEMA", rid, f"type が不正です: {r['type']}（許容: {sorted(REQ_TYPES)}）"))
        if r.get("status") and r["status"] not in REQ_STATUS:
            out.append(finding(LEVEL_ERROR, "E-SCHEMA", rid, f"status が不正です: {r['status']}（許容: {sorted(REQ_STATUS)}）"))
        if r.get("priority") and r["priority"] not in REQ_PRIORITY:
            out.append(finding(LEVEL_ERROR, "E-SCHEMA", rid, f"priority が不正です: {r['priority']}（許容: {sorted(REQ_PRIORITY)}）"))

        for v in r.get("verification") or []:
            if not isinstance(v.get("kind"), str) or not v.get("ref"):
                out.append(finding(LEVEL_ERROR, "E-SCHEMA", rid,
                                   "verification の要素には kind（文字列）と ref が必要です"))
            elif v["kind"] not in VERIFY_KINDS:
                out.append(finding(LEVEL_ERROR, "E-SCHEMA", rid, f"verification.kind が不正です: {v['kind']!r}"))

        for m in r.get("measures") or []:
            if (not isinstance(m.get("subject"), str) or not m["subject"]
                    or not isinstance(m.get("op"), str) or m["op"] not in OPS
                    or not isinstance(m.get("value"), (int, float))
                    or isinstance(m.get("value"), bool)):
                out.append(finding(
                    LEVEL_ERROR, "E-SCHEMA", rid,
                    "measures には subject（文字列）/ op（比較演算子）/ value（数値）が必要です"))

        for key in ("asserts", "forbids"):
            for a in r.get(key) or []:
                if not isinstance(a.get("key"), str) or not a["key"] or "value" not in a:
                    out.append(finding(LEVEL_ERROR, "E-SCHEMA", rid,
                                       f"{key} の要素には key（文字列）と value が必要です"))

    for sid, s in reg.stories.items():
        if not US_ID_RE.match(sid):
            out.append(finding(LEVEL_ERROR, "E-IDFMT", sid, "ストーリーIDの書式が不正です（US-001 形式）"))
        for field in ("as_a", "i_want", "so_that"):
            if not s.get(field):
                out.append(finding(LEVEL_ERROR, "E-SCHEMA", sid, f"必須フィールドがありません: {field}"))
        if s.get("acceptance"):
            out.append(finding(
                LEVEL_ERROR, "E-DUPLINK", sid,
                "ストーリー側に acceptance は書きません（リンクの二重管理は禁止）",
                "要求側の stories フィールドで紐付けてください。受入要求一覧は generated/ に自動生成されます"))
        if s.get("status") and s["status"] not in STORY_STATUS:
            out.append(finding(LEVEL_ERROR, "E-SCHEMA", sid, f"status が不正です: {s['status']}（許容: {sorted(STORY_STATUS)}）"))
    return out


def check_rationale(reg: Registry) -> list[dict]:
    """理由なき要求を許さない（このスキルの中核ルール）."""
    out = []
    for rid, r in reg.requirements.items():
        rat = r.get("rationale")
        if not isinstance(rat, dict):
            out.append(finding(LEVEL_ERROR, "E-RATIONALE", rid,
                               "rationale がありません。要求には必ず理由を紐付けてください"))
            continue
        why = (rat.get("why") or "").strip()
        if len(why) < 10:
            out.append(finding(LEVEL_ERROR, "E-RATIONALE", rid,
                               "rationale.why が空または短すぎます（10文字以上で「なぜこの要求が必要か」を記述）"))
        if not rat.get("source"):
            out.append(finding(LEVEL_WARN, "W-RATIONALE-SRC", rid,
                               "rationale.source（誰の要望/どの決定に由来するか）が未記入です"))
        decided = rat.get("decided_at")
        if decided:
            try:
                d = _parse_date(decided)
                age = (datetime.date.today() - d).days
                if age > reg.stale_days and r.get("status") == "active":
                    out.append(finding(LEVEL_WARN, "W-STALE", rid,
                                       f"rationale.decided_at から {age} 日経過しています。理由がまだ有効か再確認してください"))
            except ValueError:
                out.append(finding(LEVEL_ERROR, "E-SCHEMA", rid,
                                   f"rationale.decided_at の日付書式が不正です: {decided}（YYYY-MM-DD）"))
        else:
            out.append(finding(LEVEL_WARN, "W-RATIONALE-DATE", rid, "rationale.decided_at が未記入です"))
    return out


def _parse_date(value) -> datetime.date:
    """YAMLの日付値を date に変換する（不正なら ValueError）."""
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    return datetime.datetime.strptime(str(value), "%Y-%m-%d").date()


def check_references(reg: Registry) -> list[dict]:
    """要求・ストーリー・用語への参照が実在するか検査する."""
    out = []
    for rid, r in reg.requirements.items():
        for field in ("depends_on", "conflicts_with", "supersedes", "refines"):
            for ref in r.get(field) or []:
                if ref not in reg.requirements:
                    out.append(finding(LEVEL_ERROR, "E-REF", rid, f"{field} の参照先が存在しません: {ref}"))
        for ref in r.get("stories") or []:
            if ref not in reg.stories:
                out.append(finding(LEVEL_ERROR, "E-REF", rid, f"stories の参照先が存在しません: {ref}"))
        for term in r.get("terms") or []:
            if reg.terms and isinstance(term, str) and term not in reg.terms:
                out.append(finding(LEVEL_WARN, "W-TERM-UNDEF", rid, f"用語集に未定義の用語です: {term}"))

    return out


def check_cycles(reg: Registry) -> list[dict]:
    """depends_on / refines の循環を検出する."""
    out = []
    graph = {
        rid: [x for x in (r.get("depends_on") or []) + (r.get("refines") or []) if x in reg.requirements]
        for rid, r in reg.requirements.items()
    }
    state: dict[str, int] = {}
    stack: list[str] = []
    reported: set[tuple[str, ...]] = set()

    def dfs(node: str):
        """深さ優先探索で後退辺（＝循環）を検出する."""
        state[node] = 1
        stack.append(node)
        for nxt in graph.get(node, []):
            if state.get(nxt, 0) == 0:
                dfs(nxt)
            elif state.get(nxt) == 1:
                cycle = stack[stack.index(nxt):] + [nxt]
                key = tuple(sorted(set(cycle)))
                if key not in reported:
                    reported.add(key)
                    out.append(finding(LEVEL_ERROR, "E-CYCLE", nxt,
                                       "依存関係が循環しています: " + " -> ".join(cycle)))
        stack.pop()
        state[node] = 2

    for rid in graph:
        if state.get(rid, 0) == 0:
            dfs(rid)
    return out


def check_lifecycle(reg: Registry) -> list[dict]:
    """削除の代わりに廃止（tombstone）を強制し、廃止済みへの参照を禁ずる."""
    out = []
    superseded_by: dict[str, list[str]] = {}
    for rid, r in reg.requirements.items():
        for old in r.get("supersedes") or []:
            superseded_by.setdefault(old, []).append(rid)

    for rid, r in reg.requirements.items():
        status = r.get("status")
        if status == "superseded":
            if rid not in superseded_by:
                out.append(finding(LEVEL_ERROR, "E-SUPERSEDE", rid,
                                   "status が superseded ですが、これを supersedes する要求がありません"))
        elif rid in superseded_by:
            out.append(finding(LEVEL_ERROR, "E-SUPERSEDE", rid,
                               f"{', '.join(superseded_by[rid])} に supersedes されていますが status が {status} です"))

        if status in RETIRED_STATUS and not (r.get("rationale") or {}).get("retired_why"):
            out.append(finding(LEVEL_ERROR, "E-RETIRE", rid,
                               f"status が {status} の要求には rationale.retired_why（廃止理由）が必要です"))

        if status in LIVE_STATUS:
            for field in ("depends_on", "refines"):
                for ref in r.get(field) or []:
                    tgt = reg.requirements.get(ref)
                    if tgt and tgt.get("status") in RETIRED_STATUS:
                        out.append(finding(LEVEL_ERROR, "E-DEAD-REF", rid,
                                           f"生きている要求が廃止済み要求を {field} で参照しています: {ref}（status={tgt.get('status')}）"))

    for sid, s in reg.stories.items():
        if s.get("status") not in {"draft", "active"}:
            continue
        linked = [rid for rid, r in reg.requirements.items() if sid in (r.get("stories") or [])]
        if linked and not reg.story_reqs(sid):
            out.append(finding(LEVEL_ERROR, "E-DEAD-STORY", sid,
                               f"紐付く要求がすべて廃止済みです（{', '.join(sorted(linked))}）",
                               "ストーリーを dropped/done にするか、置換後の要求を紐付けてください"))
    return out


# --------------------------------------------------------------------------
# 検査: 矛盾
# --------------------------------------------------------------------------

def _accepted_conflicts(reg: Registry) -> set[frozenset[str]]:
    """conflicts_with で相互宣言されたペア＝許容済みの緊張関係."""
    pairs = set()
    for rid, r in reg.requirements.items():
        for other in r.get("conflicts_with") or []:
            # 自分自身への宣言は許容にしない（同じ要求の中の矛盾は、要求を直すしかない）
            if other != rid and other in reg.requirements and rid in (reg.requirements[other].get("conflicts_with") or []):
                pairs.add(frozenset((rid, other)))
    return pairs


def check_declared_conflicts(reg: Registry) -> list[dict]:
    """conflicts_with の相互宣言と許容理由の有無を検査する."""
    out = []
    for rid, r in reg.requirements.items():
        for other in r.get("conflicts_with") or []:
            if other not in reg.requirements:
                continue
            back = reg.requirements[other].get("conflicts_with") or []
            if rid not in back:
                out.append(finding(LEVEL_ERROR, "E-CONFLICT-ONEWAY", rid,
                                   f"conflicts_with が片方向です: {other} 側にも {rid} を宣言してください"))
            if not (r.get("rationale") or {}).get("tradeoff"):
                out.append(finding(LEVEL_ERROR, "E-CONFLICT-NOTRADEOFF", rid,
                                   f"{other} との衝突を宣言していますが rationale.tradeoff（許容理由）がありません"))
    return out


def _pair_label(rid_a: str, rid_b: str) -> str:
    """矛盾の対象の表示名を返す（同じ要求の中の矛盾なら要求IDを1つだけ書く）."""
    return rid_a if rid_a == rid_b else f"{rid_a} x {rid_b}"


def _interval(op: str, value: float):
    """単一制約を (lo, lo_strict, hi, hi_strict) に変換する."""
    if op == "<":
        return (-math.inf, False, value, True)
    if op == "<=":
        return (-math.inf, False, value, False)
    if op == ">":
        return (value, True, math.inf, False)
    if op == ">=":
        return (value, False, math.inf, False)
    if op == "==":
        return (value, False, value, False)
    return None  # != は区間で表せないので個別処理


def _intersect(a, b):
    """2つの区間の積集合を返す."""
    lo, lo_s, hi, hi_s = a
    lo2, lo_s2, hi2, hi_s2 = b
    if lo2 > lo or (lo2 == lo and lo_s2):
        lo, lo_s = lo2, lo_s2
    if hi2 < hi or (hi2 == hi and hi_s2):
        hi, hi_s = hi2, hi_s2
    return (lo, lo_s, hi, hi_s)


def _empty(iv) -> bool:
    """区間が空（充足不能）かどうかを判定する."""
    lo, lo_s, hi, hi_s = iv
    if lo > hi:
        return True
    return lo == hi and (lo_s or hi_s)


def check_numeric_conflicts(reg: Registry) -> list[dict]:
    """同一 subject の数値制約が同時に成立しないケースを検出する."""
    out = []
    accepted = _accepted_conflicts(reg)
    by_subject: dict[str, list[tuple[str, dict]]] = {}
    for rid, r in reg.requirements.items():
        if r.get("status") not in LIVE_STATUS:
            continue
        for m in r.get("measures") or []:
            if not isinstance(m.get("op"), str) or m["op"] not in OPS:
                continue
            if not isinstance(m.get("value"), (int, float)) or isinstance(m.get("value"), bool):
                continue
            # subject が欠落・非文字列の場合は check_schema が E-SCHEMA を出すため、
            # ここでは意味検査の対象から外す（辞書キーにできない値で落とさない）。
            if not isinstance(m.get("subject"), str) or not m["subject"]:
                continue
            by_subject.setdefault(m["subject"], []).append((rid, m))

    for subject, entries in sorted(by_subject.items()):
        units = {str(m.get("unit") or "") for _, m in entries}
        if len(units) > 1:
            out.append(finding(LEVEL_WARN, "W-UNIT", subject,
                               f"subject '{subject}' で単位が混在しています: {sorted(units)}。数値矛盾の判定をスキップしました",
                               "単位を統一するか subject を分けてください"))
            continue

        ranged = [(rid, m) for rid, m in entries if m["op"] != "!="]
        # ペア単位の矛盾（報告しやすい形）
        pair_reported: set[frozenset[str]] = set()
        for i in range(len(ranged)):
            for j in range(i + 1, len(ranged)):
                rid_a, ma = ranged[i]
                rid_b, mb = ranged[j]
                key = frozenset((rid_a, rid_b))  # 同じ要求の中の組は要素が1つになり、accepted には入らない
                if key in accepted or key in pair_reported:
                    continue
                iv = _intersect(_interval(ma["op"], ma["value"]), _interval(mb["op"], mb["value"]))
                if _empty(iv):
                    pair_reported.add(key)
                    unit = ma.get("unit") or ""
                    out.append(finding(
                        LEVEL_ERROR, "E-CONFLICT-NUM", _pair_label(rid_a, rid_b),
                        f"'{subject}' に対して同時に満たせない制約です: "
                        f"{rid_a}({ma['op']}{ma['value']}{unit}) と {rid_b}({mb['op']}{mb['value']}{unit})",
                        "同じ要求の中の矛盾です。measures を直してください" if rid_a == rid_b else
                        "いずれかを変更するか、両者に conflicts_with と rationale.tradeoff を宣言してください"))

        # 区間制約の充足不能は必ず「下限 > 上限」を作るペアが存在するため、
        # 上のペア判定で網羅できる。許容済みペアを二重に報告しないよう、
        # 全体判定は行わない。

        # != と 1点確定の衝突。
        # 値を1点に確定させるのは、その値を下限にする要求（>= か ==）と上限にする要求（<= か ==）がそろったとき。
        # != の値ごとに調べる。全体の区間から1点を求めると、別の値の == があるだけで区間が空になり、
        # 衝突を見逃す。
        # != 側が、確定させている要求のすべてと許容済み衝突を宣言している場合にのみ報告を省く。
        # 要求単位で除外したり、確定元を1件しか見なかったりすると、残りの要求との未宣言の矛盾が
        # 隠れてしまう。!= を書いた要求が自分だけで値を確定させているなら、宣言では省けない。
        reported: set[tuple[str, float]] = set()
        for rid, m in entries:
            point = m["value"]
            if m["op"] != "!=" or (rid, point) in reported:
                continue
            lows = {src for src, x in ranged if x["value"] == point and x["op"] in (">=", "==")}
            highs = {src for src, x in ranged if x["value"] == point and x["op"] in ("<=", "==")}
            if not lows or not highs:
                continue
            sources = lows | highs
            alone = rid in lows and rid in highs
            if not alone and all(frozenset((rid, src)) in accepted for src in sources - {rid}):
                continue  # 確定させている要求すべてと衝突を宣言済み
            reported.add((rid, point))
            out.append(finding(
                LEVEL_ERROR, "E-CONFLICT-NUM", rid,
                f"'{subject}' は {', '.join(sorted(sources))} により {point} に確定しますが、"
                f"{rid} が != {point} を要求しています"))
    return out


def _comparable(value):
    """事実の主張の値を、型の違いを残したまま比べられる形にする.

    リストやマッピングは種類の印を付けた組にして、書き方が似ているだけの文字列
    （`[1]` と `"[1]"`）と区別する。真偽値も印を付ける（Python では True == 1 のため）。
    YAMLのマッピングは記述順に意味がないので、順序は比べない。
    """
    if isinstance(value, bool):
        return ("bool", value)
    if isinstance(value, (str, int, float)) or value is None:
        return value
    if isinstance(value, dict):
        return ("map", frozenset((_comparable(k), _comparable(v)) for k, v in value.items()))
    if isinstance(value, (list, tuple)):
        return ("list", tuple(_comparable(v) for v in value))
    return (type(value).__name__, repr(value))


def check_fact_conflicts(reg: Registry) -> list[dict]:
    """asserts（こうであること）/ forbids（こうでないこと）の衝突を検出する."""
    out = []
    accepted = _accepted_conflicts(reg)
    multi = reg.multi_value_keys
    # key -> [(要求ID, 比較用の値, 表示用の元の値)]
    asserts: dict[str, list[tuple[str, object, object]]] = {}
    forbids: dict[str, list[tuple[str, object, object]]] = {}

    for rid, r in reg.requirements.items():
        if r.get("status") not in LIVE_STATUS:
            continue
        for a in r.get("asserts") or []:
            if isinstance(a.get("key"), str) and a["key"]:
                asserts.setdefault(a["key"], []).append((rid, _comparable(a.get("value")), a.get("value")))
        for a in r.get("forbids") or []:
            if isinstance(a.get("key"), str) and a["key"]:
                forbids.setdefault(a["key"], []).append((rid, _comparable(a.get("value")), a.get("value")))

    for key, entries in sorted(asserts.items()):
        if key in multi:
            continue
        for i in range(len(entries)):
            for j in range(i + 1, len(entries)):
                (rid_a, va, raw_a), (rid_b, vb, raw_b) = entries[i], entries[j]
                if va == vb:
                    continue
                if frozenset((rid_a, rid_b)) in accepted:
                    continue
                out.append(finding(
                    LEVEL_ERROR, "E-CONFLICT-FACT", _pair_label(rid_a, rid_b),
                    f"'{key}' に異なる値を要求しています: {rid_a}={raw_a!r} / {rid_b}={raw_b!r}",
                    "同じ要求の中の矛盾です。値を1つにするか、key を multi_value_keys に登録してください" if rid_a == rid_b else
                    "値を揃えるか、key を multi_value_keys に登録するか、conflicts_with を宣言してください"))

    for key, entries in sorted(forbids.items()):
        for rid_f, vf, _ in entries:
            for rid_a, va, raw_a in asserts.get(key, []):
                if va != vf:
                    continue
                if frozenset((rid_a, rid_f)) in accepted:
                    continue
                out.append(finding(
                    LEVEL_ERROR, "E-CONFLICT-FACT", _pair_label(rid_a, rid_f),
                    f"'{key}={raw_a!r}' を {rid_a} が要求し {rid_f} が禁止しています"))
    return out


# --------------------------------------------------------------------------
# 検査: 品質・カバレッジ
# --------------------------------------------------------------------------

def check_quality(reg: Registry) -> list[dict]:
    """曖昧語・EARS記法・用語ゆれを検査する."""
    out = []
    for rid, r in reg.requirements.items():
        stmt = r.get("statement") or ""
        if r.get("status") not in LIVE_STATUS:
            continue
        for word in reg.ambiguous_words:
            if word in stmt:
                out.append(finding(LEVEL_WARN, "W-AMBIGUOUS", rid,
                                   f"曖昧な表現が含まれています: 「{word}」",
                                   "測定可能な条件・数値に置き換えてください"))
        if "システムは" not in stmt or not re.search(r"(なければならない|てはならない|ないものとする)", stmt):
            out.append(finding(LEVEL_WARN, "W-EARS", rid,
                               "EARS記法に沿っていない可能性があります（「システムは〜しなければならない」を含む形へ）"))
        for name, term in reg.terms.items():
            for alias in term.get("aliases") or []:
                if alias and alias in stmt:
                    out.append(finding(LEVEL_WARN, "W-TERM-ALIAS", rid,
                                       f"用語ゆれです: 「{alias}」ではなく正規語「{name}」を使用してください"))
    return out


def check_duplicates(reg: Registry) -> list[dict]:
    """要求文の類似度から重複の疑いを検出する."""
    out = []
    live = [(rid, re.sub(r"[\s、。,.「」（）()]", "", r.get("statement") or ""))
            for rid, r in reg.requirements.items() if r.get("status") in LIVE_STATUS]
    for i in range(len(live)):
        for j in range(i + 1, len(live)):
            (rid_a, sa), (rid_b, sb) = live[i], live[j]
            if not sa or not sb:
                continue
            ratio = difflib.SequenceMatcher(None, sa, sb).ratio()
            if ratio >= SIMILARITY_THRESHOLD:
                out.append(finding(LEVEL_WARN, "W-DUP", f"{rid_a} x {rid_b}",
                                   f"要求文が酷似しています（類似度 {ratio:.0%}）。重複の可能性があります"))
    return out


def check_coverage(reg: Registry, check_tests: bool, repo_root: Path) -> list[dict]:
    """テスト条件＝要求とユーザーストーリーが満たされること、を担保する検査."""
    out = []
    story_of_req = {rid: list(r.get("stories") or []) for rid, r in reg.requirements.items()}

    for rid, r in reg.requirements.items():
        if r.get("status") != "active":
            continue
        if not r.get("verification"):
            out.append(finding(LEVEL_ERROR, "E-NOVERIFY", rid,
                               "active な要求に verification がありません（検証不能な要求は認めません）"))
        if r.get("type") == "functional" and not story_of_req.get(rid):
            out.append(finding(LEVEL_WARN, "W-ORPHAN-REQ", rid,
                               "どのユーザーストーリーにも紐付いていない機能要求です"))
        if check_tests:
            for v in r.get("verification") or []:
                if not isinstance(v, dict) or not (
                        v.get("kind") == "test" or (v.get("kind") == "acceptance" and not needs_human(v))):
                    continue
                ref = str(v.get("ref") or "")
                path = repo_root / ref.split("::", 1)[0].strip()
                if not path.is_file():
                    out.append(finding(LEVEL_ERROR, "E-TESTMISS", rid,
                                       f"verification が指すテストファイルが存在しません（フォルダは不可）: {ref}"))

    for sid, s in reg.stories.items():
        if s.get("status") in {"dropped"}:
            continue
        if not reg.story_reqs(sid):
            out.append(finding(LEVEL_ERROR, "E-ORPHAN-US", sid,
                               "受入条件となる有効な要求が1件もありません",
                               "このストーリーを満たす要求に stories: [<このID>] を追加してください"))
    return out


def check_verification_meta(reg: Registry) -> list[dict]:
    """実起動受入・手動検証のメタ情報（観測結果・種別・最終確認日・確認者）を検査する."""
    out = []
    stale = int(reg.policy.get("manual_stale_days", DEFAULT_MANUAL_STALE_DAYS))
    human_ok = set(reg.policy.get("human_verifiers") or [])
    for rid, r in reg.requirements.items():
        if r.get("status") != "active":
            continue
        for v in r.get("verification") or []:
            if not isinstance(v, dict) or not isinstance(v.get("kind"), str) or v.get("kind") not in MANUAL_KINDS:
                continue
            ref, kind = v.get("ref"), v["kind"]
            if kind == "acceptance" and not v.get("observable"):
                out.append(finding(LEVEL_WARN, "W-ACCEPT-OBSERVABLE", rid,
                                   f"acceptance({ref}) に observable（ユーザーが観測できる合格条件）がありません"))
            method = v.get("method")
            if method is not None and (not isinstance(method, str) or method not in VERIFY_METHODS):
                out.append(finding(LEVEL_ERROR, "E-SCHEMA", rid, f"method が不正です: {method!r}（許容: {sorted(VERIFY_METHODS)}）"))
                continue
            who = v.get("verified_by")
            if who and str(who) not in human_ok and AI_VERIFIER_RE.search(str(who)):
                out.append(finding(LEVEL_ERROR, "E-VERIFIER-AI", rid,
                                   f"verified_by が人ではありません: {who}",
                                   "実機・手動の確認は人が行う。人名が誤判定されたときは policy.human_verifiers に登録する"))
            if not needs_human(v):
                if kind == "acceptance" and (v.get("last_verified") or who):
                    out.append(finding(LEVEL_WARN, "W-METHOD", rid,
                                       f"acceptance({ref}) に確認情報があるが method がない（人の確認対象にするなら method を書く）"))
                continue
            if method is None:
                out.append(finding(LEVEL_ERROR, "E-METHOD", rid, f"{kind}({ref}) に method（device / manual）がありません（manual は必須）"))
            last = v.get("last_verified")
            if not last:
                out.append(finding(LEVEL_WARN, "W-UNCONFIRMED", rid,
                                   f"{kind}({ref}) は一度も確認されていません（last_verified 未記入）"))
                continue
            try:
                age = (datetime.date.today() - _parse_date(last)).days
            except ValueError:
                out.append(finding(LEVEL_ERROR, "E-SCHEMA", rid,
                                   f"last_verified の日付書式が不正です: {last}（YYYY-MM-DD）"))
                continue
            if age < -FUTURE_GRACE_DAYS:
                out.append(finding(LEVEL_ERROR, "E-SCHEMA", rid, f"last_verified が未来の日付です: {last}"))
                continue
            if not who:
                out.append(finding(LEVEL_WARN, "W-VERIFIER", rid, f"{kind}({ref}) に verified_by（確認者）がありません"))
            if "verified_digest" in v and v["verified_digest"] is not None and not isinstance(v["verified_digest"], str):
                out.append(finding(LEVEL_ERROR, "E-SCHEMA", rid,
                                   f"verified_digest は文字列である必要があります（実際: {type(v['verified_digest']).__name__}）",
                                   "YAMLでは引用符で囲む（例: verified_digest: \"012345670123\"）。数字だけの値は数として読まれる"))
                continue
            state = digest_state(r, v)
            if state == "missing":
                out.append(finding(LEVEL_WARN, "W-DIGEST-MISSING", rid,
                                   f"{kind}({ref}) の確認記録に verified_digest がなく、何を確認したかが分かりません",
                                   "承認時に `reqctl.py digest <ID>` の値を verified_digest に書く"))
            elif state == "changed":
                out.append(finding(LEVEL_WARN, "W-DIGEST-CHANGED", rid,
                                   f"{kind}({ref}) は確認したあとで要求文・制約・検証手段が変わっています（要再確認）",
                                   "実機・手動の確認をやり直し、承認記録とあわせて last_verified / verified_by / verified_digest を更新する"))
            if age > stale:
                out.append(finding(LEVEL_WARN, "W-MANUAL-STALE", rid,
                                   f"{kind}({ref}) の最終確認から {age} 日経過しています（しきい値 {stale} 日）"))
    return out


# --------------------------------------------------------------------------
# validate
# --------------------------------------------------------------------------

def run_validate(reg: Registry, check_tests: bool, repo_root: Path) -> list[dict]:
    """全検査を実行し、重大度順に並べた結果を返す."""
    findings = [finding(LEVEL_ERROR, "E-LOAD", src, msg) for src, msg in reg.load_errors]
    findings += reg.type_errors
    findings += check_schema(reg)
    findings += check_rationale(reg)
    findings += check_references(reg)
    findings += check_cycles(reg)
    findings += check_lifecycle(reg)
    findings += check_declared_conflicts(reg)
    findings += check_numeric_conflicts(reg)
    findings += check_fact_conflicts(reg)
    findings += check_quality(reg)
    findings += check_duplicates(reg)
    findings += check_coverage(reg, check_tests, repo_root)
    findings += check_verification_meta(reg)
    findings += check_canonical(reg)
    order = {LEVEL_ERROR: 0, LEVEL_WARN: 1, LEVEL_INFO: 2}
    findings.sort(key=lambda f: (order.get(f["level"], 9), f["code"], f["target"]))
    return findings


def print_findings(findings: list[dict], reg: Registry) -> None:
    """検査結果を人間向けのテキストとして出力する."""
    errors = [f for f in findings if f["level"] == LEVEL_ERROR]
    warns = [f for f in findings if f["level"] == LEVEL_WARN]
    if not findings:
        print("[OK] 検査対象に問題は見つかりませんでした")
    for f in findings:
        mark = "[ERR] " if f["level"] == LEVEL_ERROR else "[WARN]"
        print(f"{mark} {f['code']:<22} {f['target']}: {f['message']}")
        if f["hint"]:
            print(f"        ヒント: {f['hint']}")
    print()
    print(f"要求 {len(reg.requirements)} 件 / ストーリー {len(reg.stories)} 件 / "
          f"エラー {len(errors)} 件 / 警告 {len(warns)} 件")


# --------------------------------------------------------------------------
# generate
# --------------------------------------------------------------------------

STATUS_LABEL = {
    "draft": "起案中", "active": "有効", "deprecated": "廃止", "superseded": "置換済",
    "done": "完了", "dropped": "取下げ",
}


def _link_list(ids) -> str:
    """ID列をカンマ区切りにする（空なら '-'）."""
    return ", ".join(ids) if ids else "-"


CODE_SPAN_RE = re.compile(r"(?<![\\`])(`+)(?!`).*?(?<!`)\1(?!`)", re.DOTALL)  # Markdown のコード（`...`）


def _inline(value, cell: bool = False) -> str:
    """Markdown の1行に収まる文字列にする（前後の改行は落とす）. cell=True なら表のセル用に `|` も変換する.

    地の文: 改行は `<br>` にする。`|` は列の区切りと読まれないよう `\\|` にし、直前の `\\` は倍にして元の値を保つ。
    改行の直前の `\\` は、`<br>` の `<` を打ち消さないよう間に空白を入れる。
    コードの中: `<br>` はそのまま表示されるので、改行は空白にする。`|` の直前に `\\` があるコードは、
    `\\\\|` を区切りと読む表示ソフトと読まないものがあるため、どちらでも列が割れない `<code>` と文字参照で書く。
    """
    text = ("" if value is None else str(value)).strip("\r\n")

    def plain(part: str) -> str:
        if cell:
            part = re.sub(r"(\\*)\|", lambda m: m[1] * 2 + r"\|", part)
        return re.sub(r"(\\?)(?:\r\n|\r|\n)", lambda m: "\\ <br>" if m[1] else "<br>", part)

    def code(part: str) -> str:
        part = re.sub(r"\r\n|\r|\n", " ", part)
        if cell and r"\|" in part:
            body = part.strip("`")
            if body.startswith(" ") and body.endswith(" ") and body.strip():
                body = body[1:-1]  # Markdown と同じく、両端の空白を1つずつ落とす
            return "<code>" + re.sub(r"[!-/:-@\[-`{-~]", lambda m: f"&#{ord(m[0])};", body) + "</code>"
        return part.replace("|", r"\|") if cell else part

    out, pos = [], 0
    for m in CODE_SPAN_RE.finditer(text):
        out += [plain(text[pos:m.start()]), code(m[0])]
        pos = m.end()
    return "".join(out) + plain(text[pos:])


def _row(*cells) -> str:
    """Markdown の表の1行を作る（セルの中の `|` と改行は `_inline` で変換する）."""
    return "| " + " | ".join(_inline(c, cell=True) for c in cells) + " |"


def gen_index(reg: Registry) -> str:
    """全要求・ストーリー・墓標の一覧をMarkdownで生成する."""
    lines = ["# 要求一覧（自動生成 / 手で編集しないこと）", "",
             "## ユーザーストーリー", "",
             "| ID | として | したい | なぜなら | 状態 | 受入要求 |",
             "|----|--------|--------|----------|------|----------|"]
    for sid in sorted(reg.stories):
        s = reg.stories[sid]
        lines.append(_row(
            sid, s.get("as_a"), s.get("i_want"), s.get("so_that"),
            STATUS_LABEL.get(s.get("status"), s.get("status")), _link_list(reg.story_reqs(sid))))

    lines += ["", "## 要求", "",
              "| ID | 種別 | 優先度 | 状態 | 要求文 | 理由 | ストーリー | 検証 |",
              "|----|------|--------|------|--------|------|------------|------|"]
    for rid in sorted(reg.requirements):
        r = reg.requirements[rid]
        rat = (r.get("rationale") or {}).get("why", "")
        ver = ", ".join(f"{v.get('kind')}:{v.get('ref')}" for v in r.get("verification") or []) or "-"
        lines.append(_row(
            rid, r.get("type"), r.get("priority"),
            STATUS_LABEL.get(r.get("status"), r.get("status")), r.get("statement"),
            rat, _link_list(r.get("stories")), ver))

    retired = [rid for rid in sorted(reg.requirements)
               if reg.requirements[rid].get("status") in RETIRED_STATUS]
    if retired:
        lines += ["", "## 廃止・置換された要求（墓標）", "",
                  "| ID | 要求文 | 状態 | 廃止理由 | 置換先 |",
                  "|----|--------|------|----------|--------|"]
        sup_by = {}
        for rid, r in reg.requirements.items():
            for old in r.get("supersedes") or []:
                sup_by.setdefault(old, []).append(rid)
        for rid in retired:
            r = reg.requirements[rid]
            lines.append(_row(
                rid, r.get("statement"), STATUS_LABEL.get(r.get("status")),
                (r.get("rationale") or {}).get("retired_why"), _link_list(sup_by.get(rid))))
    return "\n".join(lines) + "\n"


def gen_traceability(reg: Registry) -> str:
    """ストーリー→要求→検証手段のトレーサビリティ表を生成する."""
    lines = ["# トレーサビリティマトリクス（自動生成 / 手で編集しないこと）", "",
             "ユーザーストーリー → 要求 → 検証手段。テストの合格条件はこの表がすべて埋まっていること。",
             "取下げ（dropped）のストーリーは達成対象外のため掲載しない。", "",
             "| ストーリー | 要求 | 要求文 | 検証手段 |",
             "|------------|------|--------|----------|"]
    covered: set[str] = set()
    for sid in sorted(reg.stories):
        # dropped は達成対象から外れているため、合格条件の表に載せない
        if reg.stories[sid].get("status") == "dropped":
            continue
        acc = reg.story_reqs(sid)
        if not acc:
            lines.append(_row(sid, "(なし)", "-", "**未定義**"))
            continue
        for rid in acc:
            covered.add(rid)
            r = reg.requirements.get(rid, {})
            ver = ", ".join(f"{v.get('kind')}:{v.get('ref')}" for v in r.get("verification") or []) or "**未定義**"
            lines.append(_row(sid, rid, r.get("statement"), ver))

    orphans = [rid for rid, r in sorted(reg.requirements.items())
               if r.get("status") == "active" and rid not in covered]
    lines += ["", "## ストーリー未紐付けの有効要求", ""]
    lines += [f"- {rid}: {_inline(reg.requirements[rid].get('statement'))}" for rid in orphans] or ["- なし"]

    active = [r for r in reg.requirements.values() if r.get("status") == "active"]
    verified = [r for r in active if r.get("verification")]
    rate = f"{len(verified)}/{len(active)}" if active else "0/0"
    pct = f"{len(verified) / len(active) * 100:.0f}%" if active else "-"
    lines += ["", "## カバレッジ", "", f"- 検証手段が定義された有効要求: {rate}（{pct}）"]
    return "\n".join(lines) + "\n"


def gen_graph(reg: Registry) -> str:
    """要求とストーリーの関係をMermaidグラフとして生成する."""
    lines = ["# 要求関係グラフ（自動生成 / 手で編集しないこと）", "", "```mermaid", "graph LR"]
    for sid in sorted(reg.stories):
        lines.append(f'  {sid.replace("-", "_")}(["{sid}"])')
    for rid in sorted(reg.requirements):
        r = reg.requirements[rid]
        node = rid.replace("-", "_")
        if r.get("status") in RETIRED_STATUS:
            lines.append(f'  {node}["{rid} (廃止)"]')
        else:
            lines.append(f'  {node}["{rid}"]')
    for sid in sorted(reg.stories):
        for rid in reg.story_reqs(sid, live_only=False):
            lines.append(f'  {sid.replace("-", "_")} --> {rid.replace("-", "_")}')
    for rid, r in sorted(reg.requirements.items()):
        node = rid.replace("-", "_")
        for dep in r.get("depends_on") or []:
            lines.append(f'  {node} -.依存.-> {dep.replace("-", "_")}')
        for old in r.get("supersedes") or []:
            lines.append(f'  {old.replace("-", "_")} ==置換==> {node}')
        for other in r.get("conflicts_with") or []:
            if rid < other:
                lines.append(f'  {node} <-.衝突許容.-> {other.replace("-", "_")}')
    lines.append("```")
    return "\n".join(lines) + "\n"


def run_generate(reg: Registry, out_dir: Path) -> list[Path]:
    """生成物4種を書き出し、書き込んだパスを返す."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, content in (("index.md", gen_index(reg)),
                          ("traceability.md", gen_traceability(reg)),
                          ("graph.md", gen_graph(reg)),
                          ("human_review.md", gen_human_review(reg))):
        path = out_dir / name
        path.write_text(content, encoding="utf-8")
        written.append(path)
    return written


# --------------------------------------------------------------------------
# human-review（人の判断が要る箇所）
# --------------------------------------------------------------------------

def collect_human_items(reg: Registry, today: datetime.date | None = None) -> list[tuple[str, str, str]]:
    """機械では判定できない箇所を (分類, 対象, 内容) で返す.

    today を渡したときだけ期限切れを含める（generated/ の再生成結果を日付に依存させないため）。
    """
    stale = int(reg.policy.get("manual_stale_days", DEFAULT_MANUAL_STALE_DAYS))
    items: list[tuple[str, str, str]] = []
    for rid, r in sorted(reg.requirements.items()):
        if r.get("status") == "draft":
            items.append(("要求の確定待ち", rid, "draft のまま。active にするか判断が必要"))
        if r.get("status") != "active":
            continue
        if r.get("type") == "functional" and not r.get("stories"):
            items.append(("要求欠落の疑い", rid, "どのストーリーにも紐付かない機能要求。要るのか、ストーリーが欠けているのか"))
        for v in r.get("verification") or []:
            if not isinstance(v, dict):
                continue
            kind, ref = v.get("kind"), v.get("ref")
            if not isinstance(kind, str):
                continue
            if kind in {"review", "metric"}:
                items.append(("検証手段の確認", rid, f"{kind}({ref}) 形だけでなく、要求を確かめる手段になっているか"))
            if not needs_human(v):
                continue
            how = f"{kind}({ref}, {v.get('method') or '種別未記入'})"
            method = v.get("method")
            if method is None or not isinstance(method, str) or method not in VERIFY_METHODS:
                items.append(("確認者不正", rid, f"{how} method（device / manual）がない、または不正"))
                continue
            vb = v.get("verified_by")
            if vb and str(vb) not in set(reg.policy.get("human_verifiers") or []) and AI_VERIFIER_RE.search(str(vb)):
                items.append(("確認者不正", rid, f"{how} verified_by が人ではない: {vb}"))
                continue
            last = v.get("last_verified")
            if not last:
                items.append(("未確認", rid, f"{how} 未確認"))
                continue
            who = v.get("verified_by")
            if not who:
                items.append(("確認者なし", rid, f"{how} 最終確認 {last} だが確認者が未記入"))
                who = "確認者不明"
            try:
                age = (today - _parse_date(last)).days if today else None
            except ValueError:
                items.append(("日付不正", rid, f"{how} last_verified={last}"))
                continue
            if age is not None and age < -FUTURE_GRACE_DAYS:
                items.append(("日付不正", rid, f"{how} last_verified={last} は未来の日付"))
                continue
            if age is not None and age > stale:
                items.append(("期限切れ", rid, f"{how} 最終確認 {last}（{who}）から {age} 日"))
                continue
            state = digest_state(r, v)
            if state == "missing":
                items.append(("要再確認", rid, f"{how} 確認記録に verified_digest がなく、何を確認したかが分からない"))
            elif state == "changed":
                items.append(("要再確認", rid, f"{how} 最終確認 {last}（{who}）のあとで要求文・制約・検証手段が変わった"))
    for sid, s in sorted(reg.stories.items()):
        if s.get("status") != "dropped" and not reg.story_reqs(sid):
            items.append(("要求欠落の疑い", sid, "ストーリーを満たす要求がない"))
    return items


def gen_human_review(reg: Registry, today: datetime.date | None = None) -> str:
    """人の判断が要る箇所の一覧を Markdown で生成する."""
    items = collect_human_items(reg, today)
    lines = ["# 人の判断が要る箇所（自動生成 / 手で編集しないこと）", "",
             "要求の欠落と検証不能は機械で確定できないため、ここに挙げた項目を人が確認・承認する。", "",
             "| 分類 | 対象 | 内容 |", "|------|------|------|"]
    lines += [_row(*item) for item in items] or ["| - | - | なし |"]
    return "\n".join(lines) + "\n"


def run_human_review(reg: Registry, check: bool, allow_unconfirmed: bool = False) -> int:
    """期限切れを含めた一覧を表示する。--check で未確認・確認者なし・期限切れ・日付不正・要再確認・確認者不正があれば exit 1.

    allow_unconfirmed（--allow-unconfirmed）は「未確認」だけを失敗にしない。確認待ちは普段の状態なので、
    夜間・main への push の検査では、確認済みの記録が後から悪くなったもの（期限切れ・要再確認など）だけで落とす。
    """
    items = collect_human_items(reg, datetime.date.today())
    print(gen_human_review(reg, datetime.date.today()), end="")
    blocking = {"未確認", "確認者なし", "期限切れ", "日付不正", "要再確認", "確認者不正"}
    if allow_unconfirmed:
        blocking.discard("未確認")
    return 1 if check and any(c in blocking for c, _, _ in items) else 0


# --------------------------------------------------------------------------
# trace（要求ID参照の突合）
# --------------------------------------------------------------------------

TRACE_ID_RE = re.compile(r"(?<![A-Za-z0-9])REQ[-_](\d{3,})(?!\d)")  # 「REQ-」＋数字と、識別子用の「REQ_」＋数字
# 実装側から既定で除く（要求IDを書くが実装ではないもの）。policy.trace_exclude（glob）で足せる
TRACE_DEFAULT_EXCLUDE = ["CHANGELOG.md", ".github", ".claude", "docs", "scripts/reqctl.py"]
# 文書（README.md・CLAUDE.md・計画メモなど）は、どこにあっても実装側に数えない
TRACE_DOC_SUFFIXES = {".md", ".markdown"}
TRACE_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", "generated"}


def expand_paths(entries: list[str]) -> list[Path]:
    """パスの並びを展開する（`*` などを含むものは glob。`**` も使える）."""
    out: list[Path] = []
    for e in entries:
        if any(c in e for c in "*?["):
            out += sorted(Path(".").glob(e))
        else:
            out.append(Path(e))
    return out


def scan_req_refs(paths: list[Path]) -> dict[str, set[str]]:
    """指定ディレクトリ配下のテキストファイルから REQ-ID の参照元を集める."""
    refs: dict[str, set[str]] = {}
    for base in paths:
        files = [base] if base.is_file() else [
            f for f in base.rglob("*")
            if f.is_file() and not (set(f.relative_to(base).parts[:-1]) & TRACE_SKIP_DIRS)]
        for f in sorted(files):
            try:
                text = f.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            for num in set(TRACE_ID_RE.findall(text)):
                rid = f"REQ-{num}"
                refs.setdefault(rid, set()).add(str(f))
    return refs


def _ref_file(ref) -> Path | None:
    """verification.ref（`path::名前` または `path`）からファイルのパスを取り出す."""
    if not isinstance(ref, str) or not ref.strip():
        return None
    path = Path(ref.split("::", 1)[0].strip())
    return path if path.is_file() else None


def _under(path: Path, bases: list[Path]) -> bool:
    """path が bases のどれかの配下（またはそのもの）か."""
    target = path.resolve()
    for base in bases:
        b = base.resolve()
        if target == b or b in target.parents:
            return True
    return False


def run_trace(reg: Registry, src: list[Path], tests: list[Path],
              exclude: list[Path] | None = None, inline_tests: bool = False) -> int:
    """要求とコード・テストの対応を突合し、漏れと要求外の参照を報告する.

    検査の単位は要求ID。--src のどこかに一度でもIDがあれば、その要求は実装ありとみなす（実装箇所ごとの
    IDの有無は見ない）。テスト側は、--tests のどこかにIDがあることに加えて、verification に登録した
    テストファイル（--tests 配下のもの）にそのIDがあることも確かめる。
    """
    missing = [str(p) for p in src if not p.exists()]
    if not src or missing:
        sys.stderr.write(f"--src（または policy.trace_src）のパスが存在しません: {', '.join(missing) or '当てはまるパスなし'}\n")
        return 3
    # テスト側は、自動テスト（test、または method のない acceptance）で検証する有効な要求があるときだけ必須にする。
    # 人の確認だけで検証するリポジトリや、要求（draft）だけを先に入れた最初のPRでは、テスト用フォルダがまだ無くてよい
    # （git は空フォルダを記録しないので、手元で作った空の tests/ はCIのチェックアウトに無い）
    needs_tests = any(
        r.get("status") == "active" and r.get("type") != "constraint" and any(
            isinstance(v, dict) and (v.get("kind") == "test" or (v.get("kind") == "acceptance" and not needs_human(v)))
            for v in r.get("verification") or [])
        for r in reg.requirements.values())
    missing_tests = [str(p) for p in tests if not p.exists()]
    if needs_tests and (not tests or missing_tests):
        sys.stderr.write(f"--tests（または policy.trace_tests）のパスが存在しません: {', '.join(missing_tests) or '当てはまるパスなし'}\n")
        return 3
    tests = [p for p in tests if p.exists()]
    # 実装側から、テスト（--tests）とレジストリ自体（--dir・spec/）と、要求IDを書くが実装ではないもの
    # （CHANGELOG.md・.github/・.claude/・docs/・reqctl.py・Markdown の文書・policy.trace_exclude）を除く。
    # --src が --tests を含む構成（components/ と components/*/test/ など）で、テストのIDが実装として数えられるのを防ぐ。
    # テストが実装と同じファイルにある言語（Rust のインラインテストなど）は policy.trace_inline_tests: true にし、
    # テストのファイルも実装側に数える（その場合、テストだけにIDがあっても実装ありとみなされる）
    excluded = [reg.root, Path("spec")] + list(exclude or [])
    if not inline_tests:
        excluded += list(tests)
    code_refs = {
        rid: kept for rid, files in scan_req_refs(src).items()
        if (kept := {f for f in files
                     if Path(f).suffix.lower() not in TRACE_DOC_SUFFIXES and not _under(Path(f), excluded)})
    }
    test_refs = scan_req_refs(tests)
    findings = []
    for rid, r in sorted(reg.requirements.items()):
        if r.get("status") != "active" or r.get("type") == "constraint":
            continue
        if rid not in code_refs and r.get("type") == "functional":
            findings.append(finding(LEVEL_ERROR, "E-TRACE-NOIMPL", rid, "実装側（--src）にこの要求IDの参照がありません（実装漏れの疑い）",
                                    "実装にIDを残す。実装のない要求は draft にする。CIのワークフローや文書で満たす要求は、"
                                    "実装側の検査から外れるので type を quality か constraint にする"))
        if rid not in test_refs and any(
                isinstance(v, dict) and (v.get("kind") == "test" or (v.get("kind") == "acceptance" and not needs_human(v)))
                for v in r.get("verification") or []):
            findings.append(finding(LEVEL_ERROR, "E-TRACE-NOTEST", rid, "テスト側（--tests）にこの要求IDの参照がありません"))
        for v in r.get("verification") or []:
            if not isinstance(v, dict) or not (v.get("kind") == "test" or (v.get("kind") == "acceptance" and not needs_human(v))):
                continue
            path = _ref_file(v.get("ref"))
            if path is None or not _under(path, tests):
                findings.append(finding(LEVEL_ERROR, "E-TRACE-REFMISSING", rid,
                                        f"verification のテスト {v.get('ref')} が、--tests の中のファイルとして見つかりません",
                                        "ref を `テストファイルのパス::テスト名` にする。テストが --tests の外にあるなら policy.trace_tests に足す"
                                        "（実装と同じファイルにテストがある言語は、そのファイルを trace_tests に足し、policy.trace_inline_tests: true にする）"))
                continue
            if rid not in scan_req_refs([path]):
                findings.append(finding(LEVEL_ERROR, "E-TRACE-REFNOID", rid,
                                        f"verification に登録したテスト {path} に、この要求IDがありません",
                                        "そのテストの直前のコメントかテスト名に要求IDを書く（別のテストで確かめているなら verification を直す）"))
    for rid in sorted(set(code_refs) | set(test_refs)):
        r = reg.requirements.get(rid)
        where = ", ".join(sorted(code_refs.get(rid, set()) | test_refs.get(rid, set()))[:3])
        if r is None:
            findings.append(finding(LEVEL_ERROR, "E-TRACE-UNKNOWN", rid, f"レジストリにない要求IDを参照しています（要求外実装の疑い）: {where}"))
        elif r.get("status") in RETIRED_STATUS:
            findings.append(finding(LEVEL_ERROR, "E-TRACE-RETIRED", rid, f"廃止済みの要求を参照しています: {where}"))
    print_findings(findings, reg)
    return 1 if findings else 0


# --------------------------------------------------------------------------
# impact
# --------------------------------------------------------------------------

def run_impact(reg: Registry, target: str) -> int:
    """指定IDの影響範囲を出力する."""
    if target not in reg.requirements and target not in reg.stories:
        sys.stderr.write(f"ID が見つかりません: {target}\n")
        return 1

    print(f"# 影響範囲: {target}")
    if target in reg.stories:
        s = reg.stories[target]
        acc = reg.story_reqs(target, live_only=False)
        print(f"\n## ストーリー\n- {s.get('as_a')} として {s.get('i_want')}（{s.get('so_that')}）")
        print(f"- 受入要求: {_link_list(acc)}")
        for rid in acc:
            r = reg.requirements.get(rid, {})
            print(f"  - {rid}: {r.get('statement','')}")
        return 0

    r = reg.requirements[target]
    print(f"\n## 対象要求\n- 要求文: {r.get('statement')}")
    print(f"- 状態: {r.get('status')} / 優先度: {r.get('priority')} / 種別: {r.get('type')}")
    print(f"- 理由: {(r.get('rationale') or {}).get('why','')}")
    print(f"- 定義元: {reg.sources.get(target)}")

    dependents = sorted(rid for rid, x in reg.requirements.items()
                        if target in (x.get("depends_on") or []) + (x.get("refines") or []))
    print("\n## この要求に依存している要求（変更時に壊れる側）")
    print("\n".join(f"- {rid}: {reg.requirements[rid].get('statement','')}" for rid in dependents) or "- なし")

    print("\n## この要求が依存している要求")
    deps = (r.get("depends_on") or []) + (r.get("refines") or [])
    print("\n".join(f"- {d}: {reg.requirements.get(d, {}).get('statement','')}" for d in deps) or "- なし")

    stories = sorted(r.get("stories") or [])
    print("\n## 関連ユーザーストーリー")
    print("\n".join(f"- {sid}: {reg.stories.get(sid, {}).get('i_want','')}" for sid in stories) or "- なし")

    print("\n## 検証手段（変更時に更新が必要なテスト）")
    print("\n".join(f"- {v.get('kind')}: {v.get('ref')}" for v in r.get("verification") or []) or "- なし")

    subjects = {m.get("subject") for m in r.get("measures") or []}
    siblings = sorted(rid for rid, x in reg.requirements.items()
                      if rid != target and subjects & {m.get("subject") for m in x.get("measures") or []})
    print("\n## 同じ測定対象を持つ要求（数値矛盾が起きやすい相手）")
    print("\n".join(f"- {rid}" for rid in siblings) or "- なし")

    print("\n## 許容済みの衝突相手")
    print("\n".join(f"- {c}" for c in r.get("conflicts_with") or []) or "- なし")
    return 0


# --------------------------------------------------------------------------
# next-id / stats
# --------------------------------------------------------------------------

def run_next_id(reg: Registry, kind: str) -> int:
    """次に採番すべきIDを出力する."""
    if not reg.requirements:
        # 新しいレジストリの最初の採番では普通の状態なので止めない。要求のファイルが抜けている場合に気づけるよう知らせる
        sys.stderr.write("要求が1件も読み込めていません（すでに要求があるなら、--dir と要求のファイルを確認してください）\n")
    if kind == "req":
        nums = [int(rid.split("-")[1]) for rid in reg.requirements if REQ_ID_RE.match(rid)]
        print(f"REQ-{max(nums, default=0) + 1:04d}")
    else:
        nums = [int(sid.split("-")[1]) for sid in reg.stories if US_ID_RE.match(sid)]
        print(f"US-{max(nums, default=0) + 1:03d}")
    return 0


def run_stats(reg: Registry) -> int:
    """要求・ストーリー・用語の件数サマリを出力する."""
    counts: dict[str, int] = {}
    for r in reg.requirements.values():
        counts[r.get("status", "?")] = counts.get(r.get("status", "?"), 0) + 1
    print(f"要求: {len(reg.requirements)} 件")
    for status in sorted(counts):
        print(f"  {status}: {counts[status]}")
    print(f"ストーリー: {len(reg.stories)} 件")
    print(f"用語: {len(reg.terms)} 件")
    return 0



def run_release_freeze(reg: Registry, base: Registry) -> int:
    """止まっているリリースの版（base）と比べ、人が確認する要求の確認対象が変わっていないかを検査する.

    タグはリリース用PRのマージコミットを指し、タグを作る直前の再判定は現在の main の確認記録で行う。
    止まっているあいだに要求を変えて変えた後の内容だけを確認し直すと、タグの版は確認し直されないまま
    再判定が通る。これを防ぐため、base で人の確認が要る要求は、確認対象（要求文・数値制約・事実主張・
    禁止事項と検証手段の記述。verification_digest の対象）・状態を変えず、消さないことを求める。
    人の確認を判定するのは active の要求だけなので、base で active の要求だけを対象にする。
    判定の基準になる policy（manual_stale_days・human_verifiers）も変えさせない（期限や確認者の基準を
    緩めると、タグの版の確認記録が確認し直されないまま再判定を通るため）。
    確認記録（last_verified・verified_by・verified_digest）の更新、要求の追加、人が確認する検証手段の追加は止めない。
    """
    problems = []
    b_stale = base.policy.get("manual_stale_days", DEFAULT_MANUAL_STALE_DAYS)
    h_stale = reg.policy.get("manual_stale_days", DEFAULT_MANUAL_STALE_DAYS)
    if str(b_stale) != str(h_stale):
        problems.append(("policy.manual_stale_days", f"{b_stale} から {h_stale} に変わっています"))
    b_hv = sorted(str(x) for x in (base.policy.get("human_verifiers") or []))
    h_hv = sorted(str(x) for x in (reg.policy.get("human_verifiers") or []))
    if b_hv != h_hv:
        problems.append(("policy.human_verifiers", "確認者として扱う名前が変わっています"))
    for rid, br in sorted(base.requirements.items()):
        if br.get("status") != "active":
            continue
        b_rows = [v for v in (br.get("verification") or []) if isinstance(v, dict) and needs_human(v)]
        if not b_rows:
            continue
        hr = reg.requirements.get(rid)
        if hr is None:
            problems.append((rid, "要求が消えています"))
            continue
        if hr.get("status") != br.get("status"):
            problems.append((rid, f"状態が {br.get('status')} から {hr.get('status')} に変わっています"))
        h_set = {verification_digest(hr, v) for v in (hr.get("verification") or [])
                 if isinstance(v, dict) and needs_human(v)}
        if any(verification_digest(br, v) not in h_set for v in b_rows):
            problems.append((rid, "要求文・数値制約・事実主張・禁止事項か、人が確認する検証手段の記述が変わっています"))
    if not problems:
        print("止まっているリリースの版から、人が確認する要求の確認対象と判定の基準は変わっていません")
        return 0
    print("リリースが止まっているあいだは、止まった版で人の確認が要る要求と、確認の判定の基準を変えられません"
          "（変えた後の内容だけを確認し直すと、タグの版が確認し直されないままリリースされるため）。")
    for rid, msg in problems:
        print(f"- {rid}: {msg}")
    print("変更を元に戻すか、止まっているリリースを先に出してから（確認記録を直して main に入れる）変更する。")
    return 1


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main(argv=None) -> int:
    """コマンドライン引数を解釈してサブコマンドを実行する."""
    parser = argparse.ArgumentParser(description="要求レジストリの検証・生成・影響分析")
    parser.add_argument("--dir", default="docs/requirements", help="レジストリのルート（既定: docs/requirements）")
    parser.add_argument("--version", action="version", version=f"reqctl {REQCTL_VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="構造・参照・矛盾を検査する")
    p_val.add_argument("--strict", action="store_true", help="警告もエラー扱いにする")
    p_val.add_argument("--json", action="store_true", help="JSON で出力する")
    p_val.add_argument("--check-tests", action="store_true", help="verification が指すテストファイルの存在も確認する")
    p_val.add_argument("--repo-root", default=".", help="テストファイル存在確認の基準ディレクトリ")

    p_gen = sub.add_parser("generate", help="index/traceability/graph/human_review を生成する")
    p_gen.add_argument("--out", default=None, help="出力先（既定: <dir>/generated）")

    p_imp = sub.add_parser("impact", help="影響範囲を出力する")
    p_imp.add_argument("id", help="REQ-XXXX または US-XXX")

    p_nid = sub.add_parser("next-id", help="次のIDを出力する")
    p_nid.add_argument("kind", choices=["req", "us"])

    sub.add_parser("stats", help="件数サマリを出力する")

    p_tr = sub.add_parser("trace", help="コード・テスト内の要求ID参照を突合する")
    p_tr.add_argument("--src", nargs="+", default=None,
                      help="実装ディレクトリ（既定: policy.trace_src、なければ src）")
    p_tr.add_argument("--tests", nargs="+", default=None,
                      help="テストディレクトリ（既定: policy.trace_tests、なければ tests）")

    p_hr = sub.add_parser("human-review", help="人の判断が要る箇所を一覧化する")
    p_hr.add_argument("--check", action="store_true", help="未確認・確認者なし・期限切れ・日付不正・要再確認・確認者不正があれば exit 1（人の承認ゲート用）")
    p_hr.add_argument("--allow-unconfirmed", action="store_true",
                      help="--check で「未確認」だけは失敗にしない（夜間・main への push の検査用。リリースの判定では使わない）")

    p_dg = sub.add_parser("digest", help="人が確認する検証手段ごとの確認対象の指紋を出力する")
    p_dg.add_argument("id", help="REQ-XXXX")

    p_fz = sub.add_parser("release-freeze",
                          help="止まっているリリースの版から、人が確認する要求の確認対象が変わっていないかを検査する")
    p_fz.add_argument("--base", required=True,
                      help="止まっているリリースの版（リリース用PRのマージコミット）のレジストリのディレクトリ")

    sub.add_parser("version", help="このスクリプトの版を出力する")

    args = parser.parse_args(argv)
    if args.command == "version":
        print(REQCTL_VERSION)
        return 0
    root = Path(args.dir)
    reg = load_registry(root)

    if args.command == "release-freeze":
        base = load_registry(Path(args.base))
        for name, r_ in (("現在", reg), ("止まっているリリースの版", base)):
            if r_.load_errors or r_.type_errors or not r_.requirements:
                # 読めないレジストリを「変わっていない」として通さない
                for src, msg in r_.load_errors:
                    sys.stderr.write(f"{name}のレジストリを読み込めません: {src}: {msg}\n")
                for f in r_.type_errors:
                    sys.stderr.write(f"{name}のレジストリの型が不正です: {f['target']}: {f['message']}\n")
                if not (r_.load_errors or r_.type_errors):
                    sys.stderr.write(f"{name}のレジストリに要求が1件もありません: {r_.root}\n")
                return 1
            # 正本から消した要求が、正本以外のファイルに残っていれば「消えていない」と見えるため、比べる前に範囲を確かめる
            canonical = check_canonical(r_)
            if canonical:
                for f in canonical:
                    sys.stderr.write(f"{name}のレジストリ: {f['code']} {f['target']}: {f['message']}\n")
                return 1
        return run_release_freeze(reg, base)

    # 要求のファイルが無い・書き出しが空のときに、要求0件を「問題なし」として通したり、生成物を空で上書きしたりしない
    if (args.command in {"validate", "generate", "trace", "human-review"}
            and not (reg.load_errors or reg.type_errors) and not reg.requirements):
        reg.load_errors.append((str(root), "要求が1件も読み込めませんでした（--dir と要求のファイルを確認してください）"))
    if args.command != "validate" and (reg.load_errors or reg.type_errors):
        # 読めないレジストリを「問題なし」として通さない（人の確認ゲートの素通り、欠けた一覧での上書き、
        # 使用中のIDの採番を防ぐ）。validate だけは検査結果として報告する
        for src, msg in reg.load_errors:
            sys.stderr.write(f"レジストリを読み込めません: {src}: {msg}\n")
        for f in reg.type_errors:
            sys.stderr.write(f"レジストリの型が不正です: {f['target']}: {f['message']}\n")
        return 1
    if args.command in {"trace", "human-review"}:
        # 正本以外に残った要求を判定に使わない（CUEの正本から消した要求が下流で生き残るのを防ぐ）
        canonical = check_canonical(reg)
        if canonical:
            print_findings(canonical, reg)
            return 1

    if args.command == "validate":
        findings = run_validate(reg, args.check_tests, Path(args.repo_root))
        if args.json:
            print(json.dumps({
                "requirements": len(reg.requirements),
                "stories": len(reg.stories),
                "findings": findings,
            }, ensure_ascii=False, indent=2))
        else:
            print_findings(findings, reg)
        if any(f["level"] == LEVEL_ERROR for f in findings):
            return 1
        if args.strict and any(f["level"] == LEVEL_WARN for f in findings):
            return 2
        return 0

    if args.command == "generate":
        out_dir = Path(args.out) if args.out else root / "generated"
        for path in run_generate(reg, out_dir):
            print(f"生成: {path}")
        return 0

    if args.command == "impact":
        return run_impact(reg, args.id)

    if args.command == "next-id":
        return run_next_id(reg, args.kind)

    if args.command == "stats":
        return run_stats(reg)

    if args.command == "trace":
        src = expand_paths(args.src or reg.policy.get("trace_src") or ["src"])
        tests = expand_paths(args.tests or reg.policy.get("trace_tests") or ["tests"])
        exclude = expand_paths(TRACE_DEFAULT_EXCLUDE + list(reg.policy.get("trace_exclude") or []))
        return run_trace(reg, src, tests, exclude, bool(reg.policy.get("trace_inline_tests", False)))

    if args.command == "digest":
        r = reg.requirements.get(args.id)
        if r is None:
            sys.stderr.write(f"要求IDが見つかりません: {args.id}\n")
            return 1
        rows = [(i, v) for i, v in enumerate(r.get("verification") or []) if isinstance(v, dict) and needs_human(v)]
        if not rows:
            sys.stderr.write(f"{args.id} に人が確認する検証手段（manual、または method のある acceptance）がありません\n")
            return 1
        for i, v in rows:
            print(f"{args.id} verification[{i}] {v.get('kind')}({v.get('ref')}): {verification_digest(r, v)}")
        return 0

    if args.command == "human-review":
        return run_human_review(reg, args.check, args.allow_unconfirmed)

    return 0


if __name__ == "__main__":
    sys.exit(main())
