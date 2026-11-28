import copy
from dataclasses import replace

import httpx
import pytest

from skynet_signal.artifacts import Assets
from skynet_signal.config import Settings
from skynet_signal.contracts import CRITERIA, Conversation
from skynet_signal.openrouter import Completion
from skynet_signal.pipeline import Pipeline
from skynet_signal.storage import Store


@pytest.fixture(autouse=True)
def forbid_live_openrouter(monkeypatch):
    async def blocked(*args, **kwargs):
        raise AssertionError("Live network is forbidden in tests")
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", blocked)


@pytest.fixture
def settings(tmp_path):
    return Settings(_env_file=None, database_path=tmp_path / "test.sqlite3", execution_backend="openrouter",
                    openrouter_api_key="unit-test-placeholder", openrouter_analyzer_model="test/analyzer",
                    openrouter_judge_model="test/judge", openrouter_max_retries=0)


@pytest.fixture
def store(settings):
    result = Store(settings.database_path)
    result.initialize()
    return result


@pytest.fixture
def assets(settings):
    # Real schema/rubric, no project dataset or golden-set conversations.
    return replace(Assets.load(settings), examples=[], signature="unit-test-assets")


@pytest.fixture
def conversation():
    return Conversation.model_validate({
        "conversation_id": "UNIT-001", "employee_id": "unit_seller", "employee_name": "Тестовый сотрудник",
        "started_at": "2026-11-05T12:00:00+03:00", "duration_seconds": 60,
        "is_synthetic": True, "dataset_split": "demo", "offer_id": "DEMO-HOME-250-v1",
        "utterances": [
            {"id": "u01", "role": "customer", "text": "Сколько первый платёж?"},
            {"id": "u02", "role": "seller", "text": "6100: период 4800, подключение 1000, аренда 300. Свой роутер проверим до согласования замены."},
            {"id": "u03", "role": "customer", "text": "Понятно, пока подумаю."},
        ],
    })


def analysis_for(conversation):
    criteria = {k: {"status": "not_applicable", "evidence_turn_ids": [], "reason": "Изолированная справка."} for k in CRITERIA}
    criteria["price_transparency"] = {"status": "met", "evidence_turn_ids": ["u01", "u02"], "reason": "Итог и состав объяснены."}
    criteria["next_step"] = {"status": "insufficient_data", "evidence_turn_ids": ["u03"], "reason": "Продолжение не представлено."}
    return {"conversation_id": conversation.conversation_id,
            "outcome": {"value": "deferred", "evidence_turn_ids": ["u03"]},
            "sentiment_start": {"value": "neutral", "evidence_turn_ids": ["u01"], "note": "Деловой вопрос."},
            "sentiment_end": {"value": "neutral", "evidence_turn_ids": ["u03"], "note": "Деловой ответ."},
            "criteria": criteria, "to_improve": [],
            "what_is_good": [{"code": "price_transparency", "title": "Первый платёж", "action": "Объяснять состав и итог.", "evidence_turn_ids": ["u02"]}],
            "real_connection_status": "unknown", "revenue_rub": None}


@pytest.fixture
def analysis(conversation):
    return analysis_for(conversation)


class FakeClient:
    def __init__(self, values):
        self.values = list(values)
        self.calls = []

    async def complete(self, **kwargs):
        self.calls.append(kwargs)
        value = self.values.pop(0)
        if isinstance(value, Exception):
            raise value
        return Completion(copy.deepcopy(value), {"prompt_tokens": 5, "completion_tokens": 7, "cost": .001}, "unit-request", "unit-model")


@pytest.fixture
def pipeline(settings, store, assets, analysis):
    return Pipeline(settings, store=store, assets=assets, client=FakeClient([analysis]))
