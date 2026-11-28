import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .contracts import Conversation, canonical


def now():
    return datetime.now(timezone.utc).isoformat()


SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
 id TEXT PRIMARY KEY, employee_id TEXT NOT NULL, employee_name TEXT NOT NULL,
 started_at TEXT NOT NULL, month TEXT NOT NULL, dataset_split TEXT NOT NULL,
 content_hash TEXT NOT NULL, payload TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS conversation_filters ON conversations(dataset_split,employee_id,month);
CREATE TABLE IF NOT EXISTS analyses (
 id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES conversations(id),
 content_hash TEXT NOT NULL, signature TEXT NOT NULL, cache_key TEXT NOT NULL,
 model TEXT NOT NULL, actual_model TEXT, assets_signature TEXT NOT NULL,
 rubric_version TEXT NOT NULL, status TEXT NOT NULL,
 result TEXT, error_code TEXT, issues TEXT, usage TEXT NOT NULL,
 provider_request_id TEXT, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS analyses_cache ON analyses(cache_key,status);
CREATE INDEX IF NOT EXISTS analyses_current ON analyses(conversation_id,signature,status);
CREATE TABLE IF NOT EXISTS judgments (
 id TEXT PRIMARY KEY, analysis_id TEXT NOT NULL REFERENCES analyses(id),
 signature TEXT NOT NULL, model TEXT NOT NULL, status TEXT NOT NULL,
 result TEXT, error_code TEXT, issues TEXT, usage TEXT NOT NULL,
 provider_request_id TEXT, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS judgment_cache ON judgments(analysis_id,signature,status);
CREATE TABLE IF NOT EXISTS batches (
 id TEXT PRIMARY KEY, kind TEXT NOT NULL, model TEXT NOT NULL,
 assets_signature TEXT NOT NULL, signature TEXT NOT NULL, force INTEGER NOT NULL,
 status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS batch_items (
 id INTEGER PRIMARY KEY AUTOINCREMENT, batch_id TEXT NOT NULL REFERENCES batches(id),
 conversation_id TEXT NOT NULL REFERENCES conversations(id),
 analysis_id TEXT REFERENCES analyses(id), status TEXT NOT NULL,
 result_id TEXT, error_code TEXT, UNIQUE(batch_id,conversation_id)
);
CREATE TABLE IF NOT EXISTS external_results (
 task_id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('analyze','judge')),
 result_id TEXT NOT NULL, answer_hash TEXT NOT NULL, receipt_hash TEXT NOT NULL,
 metadata TEXT NOT NULL, created_at TEXT NOT NULL
);
PRAGMA user_version=2;
"""


class Store:
    def __init__(self, path: Path):
        self.path = Path(path).resolve()

    @contextmanager
    def connection(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def initialize(self):
        with self.connection() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > 2:
                raise RuntimeError("Database schema is newer than this application")
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    def counts(self):
        with self.connection() as db:
            return {table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                    for table in ["conversations", "analyses", "judgments", "batches", "external_results"]}

    def import_conversations(self, conversations: list[Conversation]):
        added, skipped = 0, 0
        with self.connection() as db:
            for c in conversations:
                payload = canonical(c.model_dump(mode="json"))
                existing = db.execute("SELECT payload FROM conversations WHERE id=?", (c.conversation_id,)).fetchone()
                if existing:
                    if existing["payload"] != payload:
                        raise ValueError("conversation_id_conflict")
                    skipped += 1
                    continue
                db.execute("INSERT INTO conversations VALUES (?,?,?,?,?,?,?,?,?)", (
                    c.conversation_id, c.employee_id, c.employee_name, c.started_at.isoformat(),
                    c.started_at.strftime("%Y-%m"), c.dataset_split, c.content_hash, payload, now()))
                added += 1
        return {"imported": added, "skipped": skipped}

    def conversation(self, ident: str) -> Conversation | None:
        with self.connection() as db:
            row = db.execute("SELECT payload FROM conversations WHERE id=?", (ident,)).fetchone()
        return Conversation.model_validate_json(row[0]) if row else None

    def conversation_ids(self, *, dataset_split: str | None = None, limit: int = 1):
        with self.connection() as db:
            query = "SELECT id FROM conversations"
            args = []
            if dataset_split:
                query += " WHERE dataset_split=?"
                args.append(dataset_split)
            query += " ORDER BY id LIMIT ?"
            return [r[0] for r in db.execute(query, [*args, limit])]

    @staticmethod
    def decoded(row):
        if row is None:
            return None
        result = dict(row)
        for key in ["result", "issues", "usage"]:
            if result.get(key) is not None:
                result[key] = json.loads(result[key])
        return result

    def analysis(self, ident):
        with self.connection() as db:
            return self.decoded(db.execute("SELECT * FROM analyses WHERE id=?", (ident,)).fetchone())

    def latest_analysis(self, conversation_id, signature):
        with self.connection() as db:
            row = db.execute("""SELECT a.* FROM analyses a JOIN conversations c ON c.id=a.conversation_id
                WHERE a.conversation_id=? AND a.signature=? AND a.status='succeeded'
                AND a.content_hash=c.content_hash ORDER BY a.rowid DESC LIMIT 1""", (conversation_id, signature)).fetchone()
            return self.decoded(row)

    def cached_analysis(self, cache_key):
        with self.connection() as db:
            return self.decoded(db.execute("SELECT * FROM analyses WHERE cache_key=? AND status='succeeded' ORDER BY rowid DESC LIMIT 1", (cache_key,)).fetchone())

    def latest_judgment(self, analysis_id, signature=None):
        with self.connection() as db:
            query = "SELECT * FROM judgments WHERE analysis_id=? AND status='succeeded'"
            args = [analysis_id]
            if signature:
                query += " AND signature=?"
                args.append(signature)
            return self.decoded(db.execute(query + " ORDER BY rowid DESC LIMIT 1", args).fetchone())

    def save_analysis(self, **data):
        ident = str(uuid4())
        keys = ["conversation_id", "content_hash", "signature", "cache_key", "model", "actual_model", "assets_signature", "rubric_version", "status", "result", "error_code", "issues", "usage", "provider_request_id"]
        for key in ["result", "issues", "usage"]:
            data[key] = canonical(data[key]) if data.get(key) is not None else None
        with self.connection() as db:
            db.execute("INSERT INTO analyses (id," + ",".join(keys) + ",created_at) VALUES (" + ",".join("?" for _ in range(len(keys)+2)) + ")",
                       [ident, *[data.get(k) for k in keys], now()])
        return ident

    def save_judgment(self, **data):
        ident = str(uuid4())
        keys = ["analysis_id", "signature", "model", "status", "result", "error_code", "issues", "usage", "provider_request_id"]
        for key in ["result", "issues", "usage"]:
            data[key] = canonical(data[key]) if data.get(key) is not None else None
        with self.connection() as db:
            db.execute("INSERT INTO judgments (id," + ",".join(keys) + ",created_at) VALUES (" + ",".join("?" for _ in range(len(keys)+2)) + ")",
                       [ident, *[data.get(k) for k in keys], now()])
        return ident

    def create_batch(self, *, kind, ids, model, assets_signature, signature, force=False, analyzer_signature=None):
        if not model:
            raise ValueError("model_missing")
        if not ids or len(set(ids)) != len(ids):
            raise ValueError("empty_or_duplicate_ids")
        items = []
        for ident in ids:
            if not self.conversation(ident):
                raise ValueError("conversation_not_found")
            analysis = self.latest_analysis(ident, analyzer_signature) if kind == "judge" else None
            if kind == "judge" and not analysis:
                raise ValueError("current_analysis_missing")
            items.append((ident, analysis["id"] if analysis else None))
        batch_id = str(uuid4())
        with self.connection() as db:
            db.execute("INSERT INTO batches VALUES (?,?,?,?,?,?,?,?,?)", (batch_id, kind, model, assets_signature, signature, int(force), "queued", now(), now()))
            db.executemany("INSERT INTO batch_items (batch_id,conversation_id,analysis_id,status) VALUES (?,?,?,'queued')", [(batch_id, ident, aid) for ident, aid in items])
        return self.batch(batch_id)

    def batch(self, ident):
        with self.connection() as db:
            row = db.execute("SELECT * FROM batches WHERE id=?", (ident,)).fetchone()
            if row is None:
                return None
            result = dict(row)
            result["items"] = [dict(r) for r in db.execute("SELECT * FROM batch_items WHERE batch_id=? ORDER BY id", (ident,))]
            result["counts"] = dict(db.execute("SELECT status,COUNT(*) FROM batch_items WHERE batch_id=? GROUP BY status", (ident,)).fetchall())
            return result

    def list_batches(self):
        with self.connection() as db:
            return [dict(r) for r in db.execute("SELECT * FROM batches ORDER BY rowid DESC LIMIT 100")]

    def start_batch(self, ident, retry_failed=False):
        with self.connection() as db:
            # Called only after the OS worker lock is acquired. A running item
            # left by a dead worker has an uncertain billing/result outcome.
            db.execute("UPDATE batch_items SET status='failed',error_code='interrupted_billing_unknown' WHERE batch_id=? AND status='running'", (ident,))
            if retry_failed:
                db.execute("UPDATE batch_items SET status='queued',error_code=NULL WHERE batch_id=? AND status='failed'", (ident,))
            db.execute("UPDATE batches SET status='running',updated_at=? WHERE id=?", (now(), ident))

    def next_item(self, batch_id):
        with self.connection() as db:
            row = db.execute("SELECT * FROM batch_items WHERE batch_id=? AND status='queued' ORDER BY id LIMIT 1", (batch_id,)).fetchone()
            if row:
                db.execute("UPDATE batch_items SET status='running' WHERE id=?", (row["id"],))
            return dict(row) if row else None

    def finish_item(self, ident, *, status, result_id=None, error_code=None):
        with self.connection() as db:
            db.execute("UPDATE batch_items SET status=?,result_id=?,error_code=? WHERE id=?", (status, result_id, error_code, ident))

    def finish_batch(self, ident):
        batch = self.batch(ident)
        counts = batch["counts"]
        state = "queued" if counts.get("queued", 0) else "partial_failed" if counts.get("failed", 0) else "completed"
        with self.connection() as db:
            db.execute("UPDATE batches SET status=?,updated_at=? WHERE id=?", (state, now(), ident))
        return self.batch(ident)

    def overview(self):
        with self.connection() as db:
            records = [dict(r) for r in db.execute("SELECT status,usage FROM analyses UNION ALL SELECT status,usage FROM judgments")]
            interrupted = db.execute("SELECT COUNT(*) FROM batch_items WHERE error_code='interrupted_billing_unknown'").fetchone()[0]
        costs = []
        unknown = 0
        for row in records:
            usage = json.loads(row["usage"])
            if "cost" in usage:
                costs.append(usage["cost"])
            if "cost" not in usage or usage.get("billing_unknown"):
                unknown += 1
        return {**self.counts(), "reported_cost_usd": sum(costs), "attempts_with_incomplete_billing": unknown + interrupted,
                "reported_cost_is_full_bill": unknown + interrupted == 0}

    def dashboard_rows(self, signature, judge_signature, *, employee_id=None, dataset_split=None):
        query = """SELECT c.*,a.id AS analysis_id,a.result AS analysis_result,
            j.result AS judgment_result FROM conversations c
            LEFT JOIN analyses a ON a.rowid=(SELECT a2.rowid FROM analyses a2
                WHERE a2.conversation_id=c.id AND a2.signature=? AND a2.content_hash=c.content_hash
                AND a2.status='succeeded' ORDER BY a2.rowid DESC LIMIT 1)
            LEFT JOIN judgments j ON j.rowid=(SELECT j2.rowid FROM judgments j2
                WHERE j2.analysis_id=a.id AND j2.signature=? AND j2.status='succeeded'
                ORDER BY j2.rowid DESC LIMIT 1) WHERE 1=1"""
        args = [signature, judge_signature]
        if employee_id:
            query += " AND c.employee_id=?"
            args.append(employee_id)
        if dataset_split:
            query += " AND c.dataset_split=?"
            args.append(dataset_split)
        else:
            query += " AND c.dataset_split NOT IN ('evaluation_candidate','evaluation')"
        with self.connection() as db:
            rows = [dict(r) for r in db.execute(query + " ORDER BY c.started_at,c.id", args)]
        for row in rows:
            row["payload"] = json.loads(row["payload"])
            analysis, judgment = row.pop("analysis_result"), row.pop("judgment_result")
            row["analysis"] = json.loads(analysis) if analysis else None
            row["judgment"] = json.loads(judgment) if judgment else None
        return rows

    def filter_metadata(self, dataset_split=None):
        query = "SELECT DISTINCT employee_id,employee_name,month FROM conversations"
        if dataset_split:
            query += " WHERE dataset_split=?"
            args = [dataset_split]
        else:
            query += " WHERE dataset_split NOT IN ('evaluation_candidate','evaluation')"
            args = []
        with self.connection() as db:
            rows = [dict(r) for r in db.execute(query, args)]
            where = " WHERE dataset_split=?" if dataset_split else " WHERE dataset_split NOT IN ('evaluation_candidate','evaluation')"
            count = db.execute("SELECT COUNT(*) FROM conversations" + where, args).fetchone()[0]
        return rows, count

    def accept_external(self, receipt, answer, metadata):
        """Atomically attach a validated external answer to its frozen source.

        The caller validates hashes, schemas and evidence before entering here.
        A repeated task/answer is idempotent; conflicting answers never overwrite.
        """
        from .contracts import digest
        conversation = Conversation.model_validate(receipt["conversation"])
        answer_hash, receipt_hash = digest(answer), digest(receipt)
        metadata_text = canonical(metadata)
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT * FROM external_results WHERE task_id=?", (receipt["task_id"],)).fetchone()
            if old:
                if old["answer_hash"] != answer_hash or old["receipt_hash"] != receipt_hash or old["metadata"] != metadata_text:
                    raise ValueError("external_task_already_imported_with_different_answer_or_metadata")
                return {"task_id": receipt["task_id"], "kind": receipt["kind"], "result_id": old["result_id"], "cached": True}
            payload = canonical(conversation.model_dump(mode="json"))
            existing = db.execute("SELECT payload FROM conversations WHERE id=?", (conversation.conversation_id,)).fetchone()
            if existing and existing["payload"] != payload:
                raise ValueError("conversation_id_conflict")
            result_id = str(uuid4())
            usage = canonical({"source": "external_agent", "billing_unknown": True})
            if receipt["kind"] == "analyze":
                if not existing:
                    db.execute("INSERT INTO conversations VALUES (?,?,?,?,?,?,?,?,?)", (
                        conversation.conversation_id, conversation.employee_id, conversation.employee_name,
                        conversation.started_at.isoformat(), conversation.started_at.strftime("%Y-%m"),
                        conversation.dataset_split, conversation.content_hash, payload, now()))
                db.execute("""INSERT INTO analyses (id,conversation_id,content_hash,signature,cache_key,
                    model,actual_model,assets_signature,rubric_version,status,result,usage,provider_request_id,created_at)
                    VALUES (?,?,?,?,?,?,?,?,?,'succeeded',?,?,?,?)""", (
                    result_id, conversation.conversation_id, conversation.content_hash, receipt["signature"],
                    digest({"content": conversation.content_hash, "signature": receipt["signature"]}),
                    receipt["identity"], metadata.get("model"), receipt["assets_signature"], receipt["rubric_version"],
                    canonical(answer), usage, "external:" + receipt["task_id"], now()))
            else:
                base = db.execute("SELECT * FROM analyses WHERE id=?", (receipt["analysis_id"],)).fetchone()
                if not existing or base is None or base["status"] != "succeeded" or base["content_hash"] != conversation.content_hash:
                    raise ValueError("external_judge_source_missing_or_changed")
                if digest(json.loads(base["result"])) != receipt["analysis_hash"]:
                    raise ValueError("external_judge_analysis_changed")
                db.execute("""INSERT INTO judgments (id,analysis_id,signature,model,status,result,usage,provider_request_id,created_at)
                    VALUES (?,?,?,?,'succeeded',?,?,?,?)""", (
                    result_id, receipt["analysis_id"], receipt["signature"], receipt["identity"],
                    canonical(answer), usage, "external:" + receipt["task_id"], now()))
            db.execute("INSERT INTO external_results VALUES (?,?,?,?,?,?,?)", (
                receipt["task_id"], receipt["kind"], result_id, answer_hash, receipt_hash, metadata_text, now()))
        return {"task_id": receipt["task_id"], "kind": receipt["kind"], "result_id": result_id, "cached": False}
