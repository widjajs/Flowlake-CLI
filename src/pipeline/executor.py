import runpy

from src.storage import reader, manifest, writer
from src.lineage import lineage
from src.pipeline import dag

# run every step in dependency order, recording each one as it finishes
def execute(yaml_file):
    steps = dag.load(yaml_file).get("steps", [])
    order = dag.resolve(steps)

    run_id = lineage.gen_run_id()
    print(f"Run {run_id}")

    for step in order:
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
            raise

        lineage.record(
            run_id, step,
            input_version=version, output_version=written,
            rows_in=len(df), rows_out=len(result),
        )
        print(f"{step['input']} v{version} -> {step['output']} v{written}")

    return run_id
