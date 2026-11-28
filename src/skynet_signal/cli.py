import argparse
import asyncio
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from .config import Settings
from .contracts import Conversation
from .evaluation import evaluate, evaluate_judge
from .pipeline import Pipeline
from .validation import ResultValidationError
from . import agent_handoff


def emit(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


def batch_summary(batch):
    return {"batch_id": batch["id"], "kind": batch["kind"], "model": batch["model"],
            "status": batch["status"], "counts": batch["counts"],
            "errors": [{"conversation_id": i["conversation_id"], "error_code": i["error_code"]}
                       for i in batch["items"] if i["status"] == "failed"][:10]}


def parser():
    root = argparse.ArgumentParser(prog="skynet", description="SkyNet Signal local environment. Startup never processes datasets.")
    commands = root.add_subparsers(dest="command", required=True)
    commands.add_parser("init-db", help="Create an empty database schema")
    commands.add_parser("status", help="Show configuration booleans and database counts, never keys")
    agent = commands.add_parser("agent", help="Prepare and receive isolated tasks; never call a model")
    agent_commands = agent.add_subparsers(dest="agent_command", required=True)
    prepare = agent_commands.add_parser("prepare", help="Export one task outside the repository, without reference answers")
    prepare.add_argument("--kind", choices=["analyze", "judge"], required=True)
    prepare.add_argument("--source", type=Path)
    prepare.add_argument("--conversation-id")
    prepare.add_argument("--analysis-id")
    prepare.add_argument("--destination", type=Path, required=True)
    receive = agent_commands.add_parser("accept", help="Validate an answer; import only with --execute")
    receive.add_argument("task_id")
    receive.add_argument("--answer", type=Path, required=True)
    receive.add_argument("--metadata", type=Path)
    receive.add_argument("--execute", action="store_true")
    serve = commands.add_parser("serve", help="Start the API and dashboard; no worker")
    serve.add_argument("--host")
    serve.add_argument("--port", type=int)
    serve.add_argument("--reload", action="store_true")
    imp = commands.add_parser("import-file", help="Validate JSONL; write only with --execute")
    imp.add_argument("path", type=Path)
    imp.add_argument("--limit", type=int, default=1)
    imp.add_argument("--execute", action="store_true")
    preview = commands.add_parser("preview", help="Build a local prompt preview without any API request")
    preview.add_argument("conversation_id")
    preview.add_argument("--output", type=Path)
    enqueue = commands.add_parser("enqueue", help="Persist a batch; never execute a model")
    enqueue.add_argument("--kind", choices=["analyze", "judge"], default="analyze")
    select = enqueue.add_mutually_exclusive_group(required=True)
    select.add_argument("--ids", nargs="+")
    select.add_argument("--dataset-split")
    select.add_argument("--split", choices=["development", "judge_calibration", "holdout"])
    enqueue.add_argument("--limit", type=int)
    enqueue.add_argument("--force", action="store_true", help="Bypass successful-result cache when the worker runs")
    worker = commands.add_parser("worker", help="Preview a batch; call OpenRouter only with --execute")
    worker.add_argument("batch_id")
    worker.add_argument("--limit", type=int)
    worker.add_argument("--execute", action="store_true")
    worker.add_argument("--retry-failed", action="store_true", help="Explicitly reattempt failed/interrupted items; may incur another charge")
    batch = commands.add_parser("batch", help="Inspect batch progress")
    batch.add_argument("batch_id")
    ev = commands.add_parser("evaluate", help="Offline comparison of saved results against references")
    ev.add_argument("--split", choices=["development", "judge_calibration", "holdout"], default="holdout")
    ev.add_argument("--output", type=Path)
    judge = commands.add_parser("evaluate-judge", help="Offline comparison of saved judge verdicts against manual labels")
    judge.add_argument("reference", type=Path)
    judge.add_argument("--output", type=Path)
    return root


def write_report(path, result):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


def run(args, settings):
    if args.command == "serve":
        import uvicorn
        uvicorn.run("skynet_signal.api:create_app", factory=True,
                    host=args.host or settings.app_host, port=args.port or settings.app_port, reload=args.reload)
        return
    service = Pipeline(settings)
    store = service.store
    store.initialize()
    if args.command == "init-db":
        emit({"status": "initialized", "counts": store.counts(), "imported_by_this_command": 0})
    elif args.command == "agent":
        if args.agent_command == "prepare":
            emit(agent_handoff.prepare(service, kind=args.kind, destination=args.destination,
                source=args.source, conversation_id=args.conversation_id, analysis_id=args.analysis_id))
        else:
            emit(agent_handoff.accept(service, task_id=args.task_id, answer_path=args.answer,
                metadata_path=args.metadata, execute=args.execute))
    elif args.command == "status":
        emit({"configuration": settings.public(), "storage": store.overview(),
              "assets": {"draft": service.assets.draft, "signature": service.assets.signature,
                         "rubric_version": service.assets.rubric["version"]}})
    elif args.command == "import-file":
        if not 1 <= args.limit <= 5000:
            raise ValueError("limit_must_be_1_to_5000")
        records = []
        with args.path.open(encoding="utf-8") as file:
            for line in file:
                if line.strip():
                    records.append(Conversation.model_validate_json(line))
                if len(records) >= args.limit:
                    break
        if not records:
            raise ValueError("input_file_is_empty")
        emit(store.import_conversations(records) if args.execute else {
            "dry_run": True, "validated": len(records), "imported": 0,
            "conversation_ids": [c.conversation_id for c in records]})
    elif args.command == "preview":
        conversation = store.conversation(args.conversation_id)
        if conversation is None:
            raise ValueError("conversation_not_found")
        messages = service.assets.analyzer_messages(conversation)
        if args.output:
            write_report(args.output, {"model": settings.openrouter_analyzer_model, "messages": messages,
                                      "schema": service.assets.schema, "preview_only": True})
        emit({"preview_only": True, "api_requests": 0, "message_count": len(messages),
              "characters": sum(len(m["content"]) for m in messages),
              "model": settings.openrouter_analyzer_model or None, "draft_assets": service.assets.draft,
              "output": str(args.output) if args.output else None})
    elif args.command == "enqueue":
        limit = args.limit if args.limit is not None else (len(args.ids) if args.ids else settings.worker_default_limit)
        if not 1 <= limit <= 5000:
            raise ValueError("limit_must_be_1_to_5000")
        if args.ids:
            ids = args.ids[:limit]
        elif args.split:
            choices = json.loads((settings.artifacts_directory / "splits.json").read_text())["splits"][args.split]
            ids = [ident for ident in choices if store.conversation(ident) is not None][:limit]
        else:
            ids = store.conversation_ids(dataset_split=args.dataset_split, limit=limit)
        emit(batch_summary(service.enqueue(args.kind, ids, args.force)))
    elif args.command in {"worker", "batch"}:
        batch = store.batch(args.batch_id)
        if batch is None:
            raise ValueError("batch_not_found")
        if args.command == "worker" and args.execute:
            batch = asyncio.run(service.run_batch(args.batch_id, limit=args.limit, retry_failed=args.retry_failed))
        emit({**batch_summary(batch), "executed": args.command == "worker" and args.execute})
    elif args.command in {"evaluate", "evaluate-judge"}:
        result = evaluate(service, args.split) if args.command == "evaluate" else evaluate_judge(service, args.reference)
        if args.output:
            write_report(args.output, result)
        emit(result)


def main():
    args = parser().parse_args()
    try:
        run(args, Settings())
    except ValidationError as error:
        emit({"error": "configuration_or_input_invalid", "fields": [".".join(map(str, e["loc"])) for e in error.errors()]})
        return sys.exit(1)
    except ResultValidationError as error:
        emit({"error": "agent_answer_invalid" if args.command == "agent" and args.agent_command == "accept" else "artifact_validation_failed", "issues": error.issues})
        return sys.exit(1)
    except (ValueError, OSError) as error:
        emit({"error": str(error) if isinstance(error, ValueError) else "filesystem_error"})
        return sys.exit(1)
    except KeyboardInterrupt:
        emit({"status": "interrupted", "note": "Inspect batch before retrying interrupted requests."})
        return sys.exit(130)


if __name__ == "__main__":
    main()
