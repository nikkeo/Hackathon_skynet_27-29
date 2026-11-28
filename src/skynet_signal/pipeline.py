import asyncio
import fcntl
from contextlib import contextmanager

from .artifacts import Assets
from .config import Settings
from .contracts import digest
from .openrouter import OpenRouterClient, ProviderError
from .storage import Store
from .validation import JUDGE_SCHEMA, ResultValidationError, validate_analysis, validate_judgment


@contextmanager
def worker_lock(store):
    """One worker per SQLite database; OS releases the lock on process death."""
    path = store.path.with_suffix(".worker.lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("worker_already_running") from None
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


class Pipeline:
    def __init__(self, settings: Settings, *, store=None, assets=None, client=None):
        self.settings = settings
        self.store = store or Store(settings.database_path)
        self.assets = assets or Assets.load(settings)
        self.client = client or (OpenRouterClient(settings) if settings.execution_backend == "openrouter" else None)

    @property
    def analyzer_signature(self):
        identity = "agent:" + self.settings.agent_analyzer_label if self.settings.execution_backend == "agent" else self.settings.openrouter_analyzer_model
        return self.assets.analyzer_signature(identity)

    @property
    def judge_signature(self):
        identity = "agent:" + self.settings.agent_judge_label if self.settings.execution_backend == "agent" else self.settings.openrouter_judge_model
        return self.assets.judge_signature(identity)

    def enqueue(self, kind, ids, force=False):
        if self.settings.execution_backend == "agent":
            raise ValueError("agent_mode_use_agent_prepare")
        if kind not in {"analyze", "judge"}:
            raise ValueError("invalid_batch_kind")
        model = self.settings.openrouter_analyzer_model if kind == "analyze" else self.settings.openrouter_judge_model
        signature = self.assets.analyzer_signature(model) if kind == "analyze" else self.assets.judge_signature(model)
        return self.store.create_batch(kind=kind, ids=ids, model=model,
                                       assets_signature=self.assets.signature, signature=signature,
                                       force=force, analyzer_signature=self.analyzer_signature)

    async def analyze_one(self, conversation, batch):
        cache_key = digest({"content": conversation.content_hash, "signature": batch["signature"]})
        cached = None if batch["force"] else self.store.cached_analysis(cache_key)
        if cached:
            return "cached", cached["id"], None
        data = {"conversation_id": conversation.conversation_id, "content_hash": conversation.content_hash,
                "signature": batch["signature"], "cache_key": cache_key, "model": batch["model"],
                "assets_signature": self.assets.signature, "rubric_version": self.assets.rubric["version"],
                "status": "failed", "usage": {}}
        try:
            messages = self.assets.analyzer_messages(conversation)
            response = await self.client.complete(model=batch["model"], messages=messages, schema=self.assets.schema, name="skynet_analysis")
            data.update(usage=response.usage, provider_request_id=response.request_id, actual_model=response.actual_model)
            validate_analysis(response.value, conversation, self.assets.schema)
            data.update(status="succeeded", result=response.value)
        except ProviderError as error:
            data.update(error_code=error.code, usage=error.usage)
        except ResultValidationError as error:
            data.update(error_code="analysis_validation_failed", issues=error.issues)
        except ValueError:
            data.update(error_code="unknown_offer_or_invalid_input")
        ident = self.store.save_analysis(**data)
        return ("completed" if data["status"] == "succeeded" else "failed"), ident, data.get("error_code")

    async def judge_one(self, conversation, item, batch):
        analysis = self.store.analysis(item["analysis_id"])
        if analysis is None or analysis["status"] != "succeeded" or analysis["content_hash"] != conversation.content_hash:
            return "failed", None, "analysis_missing_or_stale"
        cached = None if batch["force"] else self.store.latest_judgment(analysis["id"], batch["signature"])
        if cached:
            return "cached", cached["id"], None
        data = {"analysis_id": analysis["id"], "signature": batch["signature"], "model": batch["model"],
                "status": "failed", "usage": {}}
        try:
            response = await self.client.complete(model=batch["model"],
                messages=self.assets.judge_messages(conversation, analysis["result"]), schema=JUDGE_SCHEMA, name="skynet_judgment")
            data.update(usage=response.usage, provider_request_id=response.request_id)
            validate_judgment(response.value, conversation, analysis["result"])
            data.update(status="succeeded", result=response.value)
        except ProviderError as error:
            data.update(error_code=error.code, usage=error.usage)
        except ResultValidationError as error:
            data.update(error_code="judge_validation_failed", issues=error.issues)
        ident = self.store.save_judgment(**data)
        return ("completed" if data["status"] == "succeeded" else "failed"), ident, data.get("error_code")

    async def run_batch(self, ident, *, limit=None, retry_failed=False):
        if self.settings.execution_backend == "agent":
            raise ValueError("agent_mode_network_worker_disabled")
        batch = self.store.batch(ident)
        if batch is None:
            raise ValueError("batch_not_found")
        if batch["assets_signature"] != self.assets.signature:
            raise ValueError("assets_changed_create_new_batch")
        if not self.settings.openrouter_api_key.get_secret_value():
            raise ValueError("api_key_missing")
        limit = self.settings.worker_default_limit if limit is None else limit
        if not 1 <= limit <= 5000:
            raise ValueError("limit_must_be_1_to_5000")
        with worker_lock(self.store):
            self.store.start_batch(ident, retry_failed)
            inflight = None
            try:
                for _ in range(limit):
                    item = self.store.next_item(ident)
                    if item is None:
                        break
                    inflight = item
                    conversation = self.store.conversation(item["conversation_id"])
                    if batch["kind"] == "analyze":
                        state, result_id, error = await self.analyze_one(conversation, batch)
                    else:
                        state, result_id, error = await self.judge_one(conversation, item, batch)
                    self.store.finish_item(item["id"], status=state, result_id=result_id, error_code=error)
                    inflight = None
                    if error in {"authentication_failed", "credits_or_budget_exhausted", "model_or_route_not_found",
                                 "unsupported_request_or_schema", "request_forbidden", "rate_limited", "transport_error_billing_unknown"}:
                        break  # Leave remaining items queued until configuration/service recovers.
            finally:
                if inflight:
                    self.store.finish_item(inflight["id"], status="failed", error_code="interrupted_billing_unknown")
                self.store.finish_batch(ident)
        return self.store.batch(ident)
