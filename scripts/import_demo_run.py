"""Validate external bulk answers; publish to dashboard only with explicit flags."""
import argparse
import hashlib
import json
from pathlib import Path

from skynet_signal.agent_handoff import accept
from skynet_signal.config import Settings
from skynet_signal.pipeline import Pipeline


def import_run(manifest_path, *, execute=False, publish=False, allow_partial=False,
               output=Path("reports/main-demo-v2/import.json"), settings=None):
    if publish and not execute:
        raise ValueError("Publishing requires execute")
    manifest = json.loads(Path(manifest_path).read_text())
    settings = settings or Settings()
    source = Pipeline(settings.model_copy(update={"execution_backend": "agent",
                        "database_path": Path(manifest["database_path"])}))
    main_path = Path(manifest["main_database_path"]).resolve()
    main = Pipeline(settings.model_copy(update={"execution_backend": "agent", "database_path": main_path}))
    if source.store.path == main.store.path:
        raise ValueError("Bulk staging database must differ from main database")
    if source.assets.signature != manifest["assets_signature"]:
        raise ValueError("Rules changed; use the frozen configuration for this run")
    before = main.store.counts()
    root = Path(manifest["destination"])
    for name, expected in manifest["root_file_hashes"].items():
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != expected:
            raise ValueError("Bulk package file changed: " + name)
    missing, errors, valid = [], [], []
    for task in manifest["tasks"]:
        folder = Path(task["destination"])
        if not (folder / "answer.json").is_file():
            missing.append(task["conversation_id"])
            continue
        metadata = folder / "run_metadata.json"
        if not metadata.exists():
            metadata = root / "run_metadata.json"
        options = dict(task_id=task["task_id"], answer_path=folder / "answer.json",
                       metadata_path=metadata if metadata.exists() else None)
        try:
            accept(source, **options)
            valid.append(options)
        except (ValueError, KeyError, TypeError, OSError) as error:
            errors.append({"conversation_id": task["conversation_id"], "error": str(error)})
        except Exception as error:
            from skynet_signal.validation import ResultValidationError
            if not isinstance(error, ResultValidationError):
                raise
            errors.append({"conversation_id": task["conversation_id"], "error": str(error), "issues": error.issues})
    report = {"total": len(manifest["tasks"]), "valid": len(valid), "missing": len(missing),
              "invalid": len(errors), "missing_ids": missing, "errors": errors,
              "accepted": 0, "published": 0, "model_executed": False,
              "judge_run_by_this_command": False, "structural_validation_only": True}
    blocked = bool(errors) or (publish and missing and not allow_partial)
    report["write_blocked"] = blocked
    if execute and not blocked:
        # The whole available set was checked before any result is written.
        for options in valid:
            accepted = accept(source, **options, execute=True)
            report["accepted"] += 1
            if publish:
                receipt_path = source.store.path.parent / "agent_tasks" / (options["task_id"] + ".json")
                receipt = json.loads(receipt_path.read_text())
                analysis = source.store.analysis(accepted["result_id"])
                with source.store.connection() as db:
                    metadata = json.loads(db.execute("SELECT metadata FROM external_results WHERE task_id=?",
                                                     (options["task_id"],)).fetchone()[0])
                main.store.accept_external(receipt, analysis["result"], metadata)
                report["published"] += 1
    if not publish:
        assert main.store.counts() == before, "Main database unexpectedly changed"
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("runtime/main_demo_v2/manifest.json"))
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--allow-partial", action="store_true")
    args = parser.parse_args()
    result = import_run(args.manifest, execute=args.execute, publish=args.publish, allow_partial=args.allow_partial)
    print(json.dumps({key: value for key, value in result.items() if key not in {"missing_ids", "errors"}},
                     ensure_ascii=False, indent=2))
    if result["invalid"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
