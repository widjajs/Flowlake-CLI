from rich.console import Console
from rich.tree import Tree
from rich.markup import escape

from src.pipeline import dag

console = Console()

# ===============================================================
# Shape
# ===============================================================
#
# Tables are the nodes and steps are the edges: a step turns its input table
# into its output table. Rendering starts from the source tables (the ones no
# step produces) and follows the edges outward, so the printed tree matches the
# order the pipeline would run in.


def _build(steps):
    # output table -> the step that produces it
    produced_by = {step["output"]: step for step in steps}

    # input table -> the steps that read it
    consumers = {}
    for step in steps:
        consumers.setdefault(step["input"], []).append(step)

    # a source is any input table that no step produces
    sources = [t for t in consumers if t not in produced_by]
    return produced_by, consumers, sources


# hang each step reading `table` under `node`, then recurse into what it
# produces. `seen` stops a table that two paths converge on from being expanded
# twice (and guards against cycles, though dag.resolve already rules them out)
def _attach(node, table, consumers, seen):
    for step in consumers.get(table, []):
        out = step["output"]
        edge = node.add(
            f"[cyan]{escape(step['name'])}[/cyan] [dim]→[/dim] "
            f"[bold green]{escape(out)}[/bold green]"
        )
        if out in seen:
            edge.add("[dim]… (shown above)[/dim]")
            continue
        seen.add(out)
        _attach(edge, out, consumers, seen)


# print the pipeline's shape: source tables at the roots, steps as the edges
def render(yaml_file):
    steps = dag.load(yaml_file).get("steps", [])
    # resolve validates the pipeline (missing keys, duplicate outputs, cycles)
    # and raises with a clear message before we try to draw anything
    dag.resolve(steps)

    produced_by, consumers, sources = _build(steps)

    console.print()
    console.print(
        f"[bold white]Pipeline:[/bold white] {escape(str(yaml_file))} "
        f"[dim]· {len(steps)} step(s)[/dim]"
    )
    console.print()

    seen = set(sources)
    for src in sources:
        tree = Tree(f"[bold green]{escape(src)}[/bold green]")
        _attach(tree, src, consumers, seen)
        console.print(tree)
        console.print()
