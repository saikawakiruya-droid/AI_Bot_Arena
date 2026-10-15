"""SQLite の保存: 版・採用中の版・評価・試合・判定・未使用条件の利用回数。

- 各公開メソッドは1トランザクション(書き込みの途中で失敗したら何も残らない)。
- 書き込みは呼び出し側のスレッド(主スレッド)だけで行う。
- 組み込みボットは versions に入れない(登録表が正)。BotRef は文字列表記で保存する。
- 未使用条件(holdout)の試合の replay_path は常に NULL。
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import pathlib
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from .errors import ConfigError, StoreError
from .settings import SandboxSettings
from .types import BotRef, MatchRecord, MatchSpec, SeatStats

SCHEMA_VERSION = 1
_NAME_RE = re.compile(r"^[A-Za-z0-9_\-]+$")

_SCHEMA = """
CREATE TABLE bots (name TEXT PRIMARY KEY, adopted_version INTEGER NULL);
CREATE TABLE versions (
    id INTEGER PRIMARY KEY, bot TEXT NOT NULL, number INTEGER NOT NULL, source TEXT NOT NULL,
    sha256 TEXT NOT NULL, parent INTEGER NULL, note TEXT NOT NULL, created_at TEXT NOT NULL,
    UNIQUE(bot, number), UNIQUE(bot, sha256));
CREATE TABLE evaluations (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, game TEXT NOT NULL, condition_set_id TEXT NULL,
    uses_holdout INTEGER NOT NULL, limits_json TEXT NOT NULL, fingerprints_json TEXT NOT NULL,
    truncated INTEGER NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE matches (
    evaluation_id INTEGER NOT NULL, idx INTEGER NOT NULL, split TEXT NOT NULL, scenario TEXT NOT NULL,
    seed INTEGER NOT NULL, seat0 TEXT NOT NULL, seat1 TEXT NOT NULL, pair_key TEXT NOT NULL,
    winner INTEGER NULL, ticks INTEGER NOT NULL, stats_json TEXT NOT NULL, rules_fingerprint TEXT NOT NULL,
    replay_path TEXT NULL, engine_error TEXT NULL, PRIMARY KEY(evaluation_id, idx));
CREATE TABLE decisions (
    id INTEGER PRIMARY KEY, evaluation_id INTEGER NOT NULL, bot TEXT NOT NULL, before_ref TEXT NOT NULL,
    after_ref TEXT NOT NULL, verdict TEXT NOT NULL, reasons_json TEXT NOT NULL, rule_json TEXT NOT NULL,
    metrics_json TEXT NOT NULL, adopted_at TEXT NULL);
"""


@dataclass(frozen=True)
class VersionInfo:
    ref: BotRef
    sha256: str
    parent: int | None
    note: str
    created_at: str
    adopted: bool


@dataclass(frozen=True)
class EvaluationRow:
    """保存する評価の見出し。比較(compare)のときは before / after を入れる。"""

    kind: str                          # "tournament" / "compare"
    game: str
    condition_set_id: str | None
    uses_holdout: bool
    limits: dict = field(default_factory=dict)
    fingerprints: dict = field(default_factory=dict)   # シナリオ→ルールの値の指紋(6.6)
    truncated: bool = False
    before: BotRef | None = None
    after: BotRef | None = None


@dataclass(frozen=True)
class EvaluationSummary:
    """ボットの評価と判定の履歴の1行(10.4)。"""

    evaluation_id: int
    kind: str
    game: str
    condition_set_id: str | None
    uses_holdout: bool
    truncated: bool
    created_at: str
    matches: int
    decision_id: int | None = None
    before: BotRef | None = None
    after: BotRef | None = None
    verdict: str | None = None
    reasons_ja: list[str] = field(default_factory=list)
    adopted: bool = False


@dataclass(frozen=True)
class DecisionInfo:
    """保存した判定(規則の値と指標つき。9.7 の再現に使う)。"""

    id: int
    evaluation_id: int
    bot: str
    before: BotRef
    after: BotRef
    verdict: str
    reasons_ja: list[str]
    rule: dict
    metrics: dict
    adopted_at: str | None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _plain(obj: Any) -> Any:
    """dataclass・tuple を JSON にできる値にする(BotRef は表記の文字列)。"""
    if isinstance(obj, BotRef):
        return str(obj)
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {f.name: _plain(getattr(obj, f.name)) for f in dataclasses.fields(obj)}
    if isinstance(obj, dict):
        return {str(k): _plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_plain(v) for v in obj]
    return obj


def _dumps(obj: Any) -> str:
    return json.dumps(_plain(obj), ensure_ascii=False, sort_keys=True)


def _check_name(bot: str) -> None:
    if not isinstance(bot, str) or not _NAME_RE.match(bot):
        raise ConfigError(f"ボットの名前 {bot!r} が使えません。",
                          "英数字・_・- だけの空でない名前にしてください(例: my_bot)。")


class Store:
    """runner の保存先(SQLite)。path のフォルダが無ければ作る。"""

    def __init__(self, path: pathlib.Path, max_source_bytes: int = SandboxSettings().max_source_bytes) -> None:
        self.path = pathlib.Path(path)
        self.max_source_bytes = max_source_bytes
        self._conn: sqlite3.Connection | None = None
        hint = "ファイルを別の場所へ移すか消してから、もう一度実行してください。"
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(self.path))
        except (OSError, sqlite3.Error) as e:
            raise StoreError(f"保存先 {self.path.name} を開けません({e})。", hint) from e
        try:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                with conn:
                    conn.executescript(f"BEGIN;{_SCHEMA}PRAGMA user_version = {SCHEMA_VERSION};COMMIT;")
            elif version != SCHEMA_VERSION:
                raise StoreError(f"保存先 {self.path.name} の形式の版 {version} に対応していません"
                                 f"(対応は {SCHEMA_VERSION})。", hint)
        except sqlite3.Error as e:
            conn.close()
            raise StoreError(f"保存先 {self.path.name} が SQLite の保存先として読めません({e})。", hint) from e
        except StoreError:
            conn.close()
            raise
        self._conn = conn

    # --- 開閉 ---
    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise StoreError("保存先はすでに閉じられています。", "Store を開き直してください。")
        return self._conn

    # --- 版 ---
    def register_version(self, bot: str, source: str, parent: int | None, note: str) -> tuple[BotRef, bool]:
        """ソースを登録して (版, 新規か) を返す。同じ内容(sha256)は既存の版を返す(10.1, 10.2)。"""
        _check_name(bot)
        if not isinstance(source, str):
            raise ConfigError("ボットのソースが文字列ではありません。", "Python のソースを文字列で渡してください。")
        size = len(source.encode("utf-8"))
        if size > self.max_source_bytes:
            raise ConfigError(f"ボット {bot} のソースが {size} バイトで、上限 {self.max_source_bytes} バイトを超えています。",
                              "ソースを小さくしてから登録してください。")
        digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
        with self.conn as c:
            row = c.execute("SELECT number FROM versions WHERE bot = ? AND sha256 = ?", (bot, digest)).fetchone()
            if row is not None:
                return BotRef("script", bot, row[0]), False
            if parent is not None and c.execute("SELECT 1 FROM versions WHERE bot = ? AND number = ?",
                                                (bot, parent)).fetchone() is None:
                raise ConfigError(f"元にした版 {bot}@{parent} が登録されていません。",
                                  f"`versions {bot}` で登録済みの版を確かめてください。")
            number = c.execute("SELECT COALESCE(MAX(number), 0) + 1 FROM versions WHERE bot = ?", (bot,)).fetchone()[0]
            c.execute("INSERT OR IGNORE INTO bots (name) VALUES (?)", (bot,))
            c.execute("INSERT INTO versions (bot, number, source, sha256, parent, note, created_at) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?)", (bot, number, source, digest, parent, note or "", _now()))
        return BotRef("script", bot, number), True

    def has_version(self, ref: BotRef) -> bool:
        if ref.kind != "script":
            return False
        return self.conn.execute("SELECT 1 FROM versions WHERE bot = ? AND number = ?",
                                 (ref.name, ref.version)).fetchone() is not None

    def get_source(self, ref: BotRef) -> str:
        row = None
        if ref.kind == "script":
            row = self.conn.execute("SELECT source FROM versions WHERE bot = ? AND number = ?",
                                    (ref.name, ref.version)).fetchone()
        if row is None:
            raise ConfigError(f"ボットの版 {ref} は登録されていません。",
                              f"`versions {ref.name}` で登録済みの版を確かめてください。")
        return row[0]

    def list_versions(self, bot: str) -> list[VersionInfo]:
        adopted = self.adopted(bot)
        rows = self.conn.execute("SELECT number, sha256, parent, note, created_at FROM versions "
                                 "WHERE bot = ? ORDER BY number", (bot,)).fetchall()
        return [VersionInfo(BotRef("script", bot, n), h, p, note, t, adopted is not None and adopted.version == n)
                for n, h, p, note, t in rows]

    def adopted(self, bot: str) -> BotRef | None:
        row = self.conn.execute("SELECT adopted_version FROM bots WHERE name = ?", (bot,)).fetchone()
        if row is None or row[0] is None:
            return None
        return BotRef("script", bot, row[0])

    def adopt(self, ref: BotRef, decision_id: int) -> None:
        """判定が adopt で ref がその判定の after のときだけ、採用中の版にする(10.3)。"""
        info = self.get_decision(decision_id)
        if info.verdict != "adopt":
            raise ConfigError(f"判定 {decision_id} は「{info.verdict}」なので採用できません。",
                              "採用(adopt)と判定された判定の番号を指定してください。")
        if info.after != ref:
            raise ConfigError(f"判定 {decision_id} で採用と判定されたのは {info.after} で、{ref} ではありません。",
                              f"{info.after} を採用するか、{ref} を評価し直してください。")
        if not self.has_version(ref):
            raise ConfigError(f"ボットの版 {ref} は登録されていません。", "登録済みのスクリプト型の版だけ採用できます。")
        with self.conn as c:
            c.execute("INSERT OR IGNORE INTO bots (name) VALUES (?)", (ref.name,))
            c.execute("UPDATE bots SET adopted_version = ? WHERE name = ?", (ref.version, ref.name))
            c.execute("UPDATE decisions SET adopted_at = ? WHERE id = ?", (_now(), decision_id))

    # --- 評価と判定 ---
    def save_evaluation(self, ev: EvaluationRow, records: list[MatchRecord], decision: Any | None) -> int:
        """評価・試合・判定をまとめて保存し、評価の番号を返す。判定の番号は decision_id() で引く。"""
        if decision is not None and (ev.before is None or ev.after is None):
            raise ConfigError("判定を保存するには、評価に修正前と修正後の版(before / after)が必要です。",
                              "EvaluationRow の before と after を指定してください。")
        with self.conn as c:
            eid = c.execute(
                "INSERT INTO evaluations (kind, game, condition_set_id, uses_holdout, limits_json, fingerprints_json, "
                "truncated, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (ev.kind, ev.game, ev.condition_set_id, int(bool(ev.uses_holdout)), _dumps(ev.limits),
                 _dumps(ev.fingerprints), int(bool(ev.truncated)), _now())).lastrowid
            for r in records:
                s = r.spec
                replay = None if s.split == "holdout" else r.replay_path   # 未使用条件のリプレイは残さない(6.4)
                c.execute(
                    "INSERT INTO matches (evaluation_id, idx, split, scenario, seed, seat0, seat1, pair_key, winner, "
                    "ticks, stats_json, rules_fingerprint, replay_path, engine_error) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (eid, s.index, s.split, s.scenario, s.seed, str(s.seats[0]), str(s.seats[1]), s.pair_key,
                     r.winner, r.ticks, json.dumps(_plain(r.seats), ensure_ascii=False), r.rules_fingerprint,
                     replay, r.engine_error))
            if decision is not None:
                metrics = {k: getattr(decision, k, None) for k in ("dev", "holdout", "before_metrics", "after_metrics")}
                c.execute(
                    "INSERT INTO decisions (evaluation_id, bot, before_ref, after_ref, verdict, reasons_json, "
                    "rule_json, metrics_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (eid, ev.after.name, str(ev.before), str(ev.after), decision.verdict,
                     _dumps(list(decision.reasons_ja)), _dumps(decision.rule), _dumps(metrics)))
        return eid

    def decision_id(self, evaluation_id: int) -> int | None:
        row = self.conn.execute("SELECT id FROM decisions WHERE evaluation_id = ? ORDER BY id",
                                (evaluation_id,)).fetchone()
        return None if row is None else row[0]

    def get_decision(self, decision_id: int) -> DecisionInfo:
        row = self.conn.execute(
            "SELECT id, evaluation_id, bot, before_ref, after_ref, verdict, reasons_json, rule_json, metrics_json, "
            "adopted_at FROM decisions WHERE id = ?", (decision_id,)).fetchone()
        if row is None:
            raise ConfigError(f"判定 {decision_id} は保存されていません。",
                              "`versions <ボット名>` の履歴で判定の番号を確かめてください。")
        i, eid, bot, b, a, verdict, reasons, rule, metrics, adopted_at = row
        return DecisionInfo(i, eid, bot, BotRef.parse(b), BotRef.parse(a), verdict, json.loads(reasons),
                            json.loads(rule), json.loads(metrics), adopted_at)

    def load_records(self, evaluation_id: int) -> list[MatchRecord]:
        """保存した試合の記録を通し番号の順に返す(判定の再現に使う、9.7)。"""
        game = self.conn.execute("SELECT game FROM evaluations WHERE id = ?", (evaluation_id,)).fetchone()
        if game is None:
            raise ConfigError(f"評価 {evaluation_id} は保存されていません。", "評価の番号を確かめてください。")
        rows = self.conn.execute(
            "SELECT idx, split, scenario, seed, seat0, seat1, pair_key, winner, ticks, stats_json, rules_fingerprint, "
            "replay_path, engine_error FROM matches WHERE evaluation_id = ? ORDER BY idx", (evaluation_id,)).fetchall()
        out = []
        for idx, split, scen, seed, s0, s1, pk, winner, ticks, stats, fp, replay, err in rows:
            spec = MatchSpec(idx, game[0], scen, seed, (BotRef.parse(s0), BotRef.parse(s1)), split, pk)
            seats = tuple(SeatStats(**d) for d in json.loads(stats))
            out.append(MatchRecord(spec, winner, ticks, seats, fp, replay, err))  # type: ignore[arg-type]
        return out

    def history(self, bot: str) -> list[EvaluationSummary]:
        """そのボット(名前)の版が出た評価と判定を古い順に返す(10.4)。"""
        def involves(text: str) -> bool:
            return BotRef.parse(text).name == bot

        rows = self.conn.execute(
            "SELECT e.id, e.kind, e.game, e.condition_set_id, e.uses_holdout, e.truncated, e.created_at, "
            "(SELECT COUNT(*) FROM matches m WHERE m.evaluation_id = e.id) FROM evaluations e ORDER BY e.id").fetchall()
        out = []
        for eid, kind, game, csid, holdout, truncated, created, n in rows:
            did = self.decision_id(eid)
            dec = self.get_decision(did) if did is not None else None
            if dec is not None and bot in (dec.before.name, dec.after.name):
                hit = True
            else:
                seats = self.conn.execute("SELECT DISTINCT seat0 FROM matches WHERE evaluation_id = ? UNION "
                                          "SELECT DISTINCT seat1 FROM matches WHERE evaluation_id = ?",
                                          (eid, eid)).fetchall()
                hit = any(involves(s[0]) for s in seats)
            if not hit:
                continue
            out.append(EvaluationSummary(
                eid, kind, game, csid, bool(holdout), bool(truncated), created, n,
                decision_id=did, before=dec.before if dec else None, after=dec.after if dec else None,
                verdict=dec.verdict if dec else None, reasons_ja=list(dec.reasons_ja) if dec else [],
                adopted=bool(dec and dec.adopted_at)))
        return out

    def holdout_usage_count(self, condition_set_id: str) -> int:
        """その条件の組の未使用条件を使った評価の回数(6.5)。"""
        return self.conn.execute("SELECT COUNT(*) FROM evaluations WHERE condition_set_id = ? AND uses_holdout = 1",
                                 (condition_set_id,)).fetchone()[0]
