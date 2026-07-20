import runpy

from src.storage import reader, manifest, writer
from src.pipeline import dag

def execute(yaml_file):
    steps = dag.load(yaml_file).get("steps", [])
    order = dag.resolve(steps)

    for step in order:
        print(f"Running step: {step['name']}")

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

        written = writer.from_frame(namespace[step["function"]](df), step["output"])
        if written is None:
            raise ValueError(f"step '{step['name']}': write to {step['output']} refused")

        print(f"{step['input']} v{version} -> {step['output']} v{written}")
