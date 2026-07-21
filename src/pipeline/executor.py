import json
import runpy
from datetime import datetime, timezone
from pathlib import Path

from src.storage import reader, manifest, writer, paths
from src.lineage import lineage
from src.pipeline import dag

# ===============================================================
# Resume state
# ===============================================================
#
# A single JSON object keyed by the absolute pipeline path, so several
# pipelines can have in-flight state side by side. Each entry records the run
# that was interrupted and which of its steps already succeeded, letting a later
# `--resume` skip them and pick up from the break.


# the entry for one pipeline, or None if there's nothing saved for it
def _load_state(key: str):
    path = paths.run_state_file()
    if not path.exists():
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f).get(key)


# read-modify-write the whole file so other pipelines' entries are preserved
def _save_state(key, run_id, completed, failed=None, error=None):
    path = paths.run_state_file()
    path.parent.mkdir(parents=True, exist_ok=True)

    data = {}
    if path.exists():
        with open(path, encoding="utf-8") as f:
            data = json.load(f)

    data[key] = {
        "run_id": run_id,
        "completed": list(completed),
        "failed": failed,
        "error": error,
        "updated": datetime.now(timezone.utc).isoformat(),
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


# drop one pipeline's entry once its run finishes cleanly; remove the file
# entirely when nothing is left in flight
def _clear_state(key: str):
    path = paths.run_state_file()
    if not path.exists():
        return
    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    data.pop(key, None)
    if data:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    else:
        path.unlink()


# ===============================================================
# Execution
# ===============================================================

# run every step in dependency order, recording each one as it finishes. with
# resume=True, steps that already succeeded in an interrupted run are skipped
# and execution picks up from the one that broke.
def execute(yaml_file, resume=False):
    steps = dag.load(yaml_file).get("steps", [])
    order = dag.resolve(steps)

    # the pipeline's identity is its file, resolved so it's stable regardless of
    # which directory the command was invoked from
    key = str(Path(yaml_file).resolve())

    completed = set()
    run_id = None
    if resume:
        state = _load_state(key)
        if state:
            # keep the original run id so the resumed steps join the same
            # logical run rather than starting a new one
            run_id = state["run_id"]
            completed = set(state["completed"])
            print(f"Resuming run {run_id}: skipping {len(completed)} completed step(s)")
        else:
            print("Nothing to resume; starting a fresh run.")

    if run_id is None:
        run_id = lineage.gen_run_id()
        print(f"Run {run_id}")

    for step in order:
        if step["name"] in completed:
            print(f"Skipping (already done): {step['name']}")
            continue

        print(f"Running step: {step['name']}")

        # a failed step is recorded before re-raising, so a partial run leaves
        # both its finished steps and the reason it stopped on disk
        try:
            version = manifest.resolve_version(step["input"])
            if version is None:
                raise ValueError(f"step '{step['name']}': no table '{step['input']}'")
            df = reader.read(step["input"], version)

            # the script is just a file of definitions; the yaml names which
            # function in it to call
            namespace = runpy.run_path(step["script"])
            if step["function"] not in namespace:
                raise ValueError(
                    f"step '{step['name']}': {step['script']} defines no "
                    f"'{step['function']}'"
                )

            result = namespace[step["function"]](df)

            written = writer.from_frame(result, step["output"])
            if written is None:
                raise ValueError(
                    f"step '{step['name']}': write to {step['output']} refused"
                )
        except Exception as e:
            lineage.record(run_id, step, status="failed", error=str(e))
            _save_state(key, run_id, sorted(completed), failed=step["name"], error=str(e))
            raise

        lineage.record(
            run_id, step,
            input_version=version, output_version=written,
            rows_in=len(df), rows_out=len(result),
        )
        # persist progress after every step so even a non-Exception interrupt
        # (e.g. Ctrl-C) leaves an accurate record of what's already done
        completed.add(step["name"])
        _save_state(key, run_id, sorted(completed))
        print(f"{step['input']} v{version} -> {step['output']} v{written}")

    # the whole pipeline succeeded — nothing left to resume
    _clear_state(key)
    return run_id
