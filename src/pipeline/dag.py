from collections import defaultdict, deque
from pathlib import Path
import yaml

# every step must declare all of these
REQUIRED_KEYS = ["name", "input", "script", "function", "output"]

# read a pipeline definition off disk
def load(yaml_file):
    path = Path(yaml_file)
    with open(path, "r", encoding="utf-8") as file:
        data = yaml.safe_load(file)

    # scripts sit alongside the pipeline file, so resolve them against it
    # rather than the shell's cwd; the pipeline then runs from anywhere
    for step in data.get("steps", []):
        if "script" in step:
            step["script"] = str(path.parent / step["script"])
    return data

# order the steps so every step runs after the one producing its input.
# steps are the nodes: A -> B when A's output is B's input.
def resolve(steps):
    producer = {}
    for i, step in enumerate(steps):
        # catch a malformed step here rather than as a KeyError mid-run
        missing = [k for k in REQUIRED_KEYS if k not in step]
        if missing:
            raise ValueError(
                f"Step {i} ({step.get('name', 'unnamed')}) is missing: {', '.join(missing)}"
            )

        # a missing script should fail before any step writes a table
        if not Path(step["script"]).is_file():
            raise ValueError(
                f"Step '{step['name']}' points at a missing script: {step['script']}"
            )

        output = step["output"]
        if output in producer:
            raise ValueError(
                f"Two steps both produce '{output}': "
                f"'{steps[producer[output]]['name']}' and '{step['name']}'"
            )
        producer[output] = i

    graph = defaultdict(list)
    in_deg = {i: 0 for i in range(len(steps))}
    for i, step in enumerate(steps):
        dep = producer.get(step["input"])
        if dep is not None:
            graph[dep].append(i)
            in_deg[i] += 1

    queue = deque(i for i in in_deg if in_deg[i] == 0)

    order = []
    while queue:
        i = queue.popleft()
        order.append(steps[i])
        for nei in graph[i]:
            in_deg[nei] -= 1
            if in_deg[nei] == 0:
                queue.append(nei)

    if len(order) != len(steps):
        stuck = [steps[i]["name"] for i in in_deg if in_deg[i] > 0]
        raise ValueError(f"Cycle detected in pipeline: {', '.join(stuck)}")
    return order
