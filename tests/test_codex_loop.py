import argparse
import importlib.util
import json
from pathlib import Path
import sys

from skynet_signal.config import ROOT


def load_loop():
    spec = importlib.util.spec_from_file_location("codex_loop_test", ROOT / "scripts/codex_loop.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def package(tmp_path, conversation, analysis, assets, fake_behavior="valid"):
    root = tmp_path / "public"
    root.mkdir()
    tasks = []
    for ident in ["UNIT-001", "UNIT-002"]:
        folder = root / "tasks" / ident
        folder.mkdir(parents=True)
        c = conversation.model_copy(update={"conversation_id": ident})
        payload = {"messages": [{"role": "user", "content": json.dumps(c.prompt_input())}], "response_schema": assets.schema}
        (folder / "task.json").write_text(json.dumps(payload))
        for name in ["TASK.md", "ATTRIBUTION.md", "RUN_METADATA.example.json"]:
            (folder / name).write_text("unit-test-only")
        tasks.append({"conversation_id": ident, "folder": str(folder.relative_to(root))})
    (root / "manifest.json").write_text(json.dumps({"tasks": tasks}))
    (root / "response_schema.json").write_text(json.dumps(assets.schema))
    fixture = tmp_path / "fixture.json"
    fixture.write_text(json.dumps(analysis))
    trace = tmp_path / "trace.jsonl"
    fake = tmp_path / "fake-codex"
    fake.write_text(f'''#!{sys.executable}
import json, sys, time
from pathlib import Path
if '--version' in sys.argv:
    print('codex-cli unit-test')
    raise SystemExit(0)
args=sys.argv[1:]
work=Path(args[args.index('--cd')+1])
target=Path(args[args.index('--output-last-message')+1])
task=json.loads((work/'task.json').read_text())
c=json.loads(task['messages'][-1]['content'])
with Path({str(trace)!r}).open('a') as log:
    log.write(json.dumps({{'args':args,'work':str(work),'id':c['conversation_id']}})+'\\n')
sys.stdin.read()
if {fake_behavior!r}=='timeout':
    time.sleep(30)
if {fake_behavior!r}=='schema_error':
    message=json.dumps({{'error':{{'code':'invalid_json_schema','message':'uniqueItems is not permitted'}},'status':400}})
    print(json.dumps({{'type':'error','message':message}}))
    raise SystemExit(1)
answer=json.loads(Path({str(fixture)!r}).read_text())
answer['conversation_id']=c['conversation_id']
if {fake_behavior!r}=='invalid':
    answer['outcome']['evidence_turn_ids']=['u99']
target.write_text(json.dumps(answer))
''')
    fake.chmod(0o700)
    args = argparse.Namespace(codex=str(fake), limit=2, timeout=10, retries=0,
                              model=None, execute=True, yolo=True)
    return root, tasks, args, trace


def test_one_fresh_process_per_case_and_resume_skips_completed(tmp_path, conversation, analysis, assets):
    loop = load_loop()
    root, tasks, args, trace = package(tmp_path, conversation, analysis, assets)
    assert loop.execute(args, root) == 0
    events = [json.loads(line) for line in trace.read_text().splitlines()]
    assert len(events) == 2
    assert events[0]['work'] != events[1]['work']
    for event in events:
        assert '--ephemeral' in event['args'] and '--yolo' in event['args']
        assert '--ignore-user-config' in event['args']
        assert 'resume' not in event['args']
        assert not Path(event['work']).exists()
    for task in tasks:
        folder = root/task['folder']
        assert json.loads((folder/'answer.json').read_text())['conversation_id'] == task['conversation_id']
        metadata = json.loads((folder/'run_metadata.json').read_text())
        assert metadata['model'] is None
        assert metadata['agent_version'] == 'codex-cli unit-test'
    assert loop.execute(args, root) == 0
    assert len(trace.read_text().splitlines()) == 2


def test_dry_run_does_not_start_codex(tmp_path, conversation, analysis, assets):
    loop = load_loop()
    root, tasks, args, trace = package(tmp_path, conversation, analysis, assets)
    args.execute = False
    assert loop.execute(args, root) == 0
    assert not trace.exists()
    assert all(not (root/task['folder']/'answer.json').exists() for task in tasks)


def test_invalid_output_stops_without_committing_or_starting_next_case(tmp_path, conversation, analysis, assets):
    loop = load_loop()
    root, tasks, args, trace = package(tmp_path, conversation, analysis, assets, 'invalid')
    assert loop.execute(args, root) == 1
    assert len(trace.read_text().splitlines()) == 1
    assert all(not (root/task['folder']/'answer.json').exists() for task in tasks)


def test_timeout_terminates_child_and_retains_no_partial_answer(tmp_path, conversation, analysis, assets):
    loop = load_loop()
    root, tasks, args, trace = package(tmp_path, conversation, analysis, assets, 'timeout')
    args.timeout = 1
    assert loop.execute(args, root) == 1
    assert all(not (root/task['folder']/'answer.json').exists() for task in tasks)


def test_transport_schema_omits_unsupported_constraints_but_local_check_preserves_them(analysis, conversation, assets):
    import copy
    import pytest
    loop = load_loop()
    schema = loop.output_schema(assets.schema)
    evidence = schema['properties']['outcome']['properties']['evidence_turn_ids']
    assert 'uniqueItems' not in evidence and 'minItems' not in evidence
    assert 'pattern' not in evidence['items']
    assert assets.schema['properties']['outcome']['properties']['evidence_turn_ids']['uniqueItems'] is True
    duplicate = copy.deepcopy(analysis)
    duplicate['outcome']['evidence_turn_ids'] = ['u03', 'u03']
    loop.queue.schema_check(duplicate, schema)
    with pytest.raises(ValueError, match='duplicate'):
        loop.queue.validate(duplicate, conversation.prompt_input(), assets.schema)


def test_schema_error_is_reported_and_not_retried(tmp_path, conversation, analysis, assets):
    loop = load_loop()
    root, tasks, args, trace = package(tmp_path, conversation, analysis, assets, 'schema_error')
    args.retries = 3
    assert loop.execute(args, root) == 1
    assert len(trace.read_text().splitlines()) == 1
    progress = json.loads((root/'codex_progress.json').read_text())
    assert 'uniqueItems is not permitted' in progress['last_error']
    assert progress['failed_this_run'] == 1
