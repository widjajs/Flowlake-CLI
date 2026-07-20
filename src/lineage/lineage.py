from datetime import datetime, timezone
from uuid import uuid4
import json

from rich.console import Console
from rich.markup import escape

from src.storage import paths, manifest

console = Console()

# ===============================================================
# Run IDs
# ===============================================================

# one id per pipeline execution: sortable timestamp plus a random suffix, so
# two runs in the same second can't collide and no read-modify-write is needed
def gen_run_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    return f"{stamp}-{uuid4().hex[:4]}"

# ===============================================================
# Lineage I/O
# ===============================================================

# append one step's record; one JSON object per line, so writing is a single
# append instead of reserializing every record that came before
def record(run_id: str, step: dict, status: str = "ok", **fields) -> dict:
    entry = {
        "run_id": run_id,
        "step": step["name"],
        "input": step["input"],
        "output": step["output"],
        "status": status,
        "finished": datetime.now(timezone.utc).isoformat(),
        **fields,
    }

    path = paths.lineage_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")
    return entry

# every record ever written, oldest first; empty if the log doesn't exist
def load() -> list[dict]:
    path = paths.lineage_file()
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]

# ===============================================================
# Querying
# ===============================================================

# the record that produced a given version of a table, or None
def producer_of(table: str, version: int):
    for entry in reversed(load()):
        if entry["status"] == "ok" and entry["output"] == table:
            if entry.get("output_version") == version:
                return entry
    return None

# walk backwards from a version to the source table that fed it, oldest first.
# failed records are skipped: they have no output_version, so they would all
# collide on the same key and shadow a real producer
def trace(table: str, version: int) -> list[dict]:
    by_output = {
        (e["output"], e.get("output_version")): e
        for e in load()
        if e["status"] == "ok"
    }

    chain, seen = [], set()
    key = (table, version)
    # `seen` guards against a table that transitively produced itself across
    # two pipelines, which dag.resolve can't rule out on its own
    while key in by_output and key not in seen:
        seen.add(key)
        entry = by_output[key]
        chain.append(entry)
        key = (entry["input"], entry.get("input_version"))

    return list(reversed(chain))

# ===============================================================
# Printing
# ===============================================================

# compact timestamp; the zone is stated in the footer instead
def _format_when(finished: str) -> str:
    try:
        return datetime.fromisoformat(finished).strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError):
        return finished

# print the chain that produced a version, source table first
def print_trace(table: str, version: int = None):
    n = manifest.resolve_version(table, version)
    if n is None:
        return

    chain = trace(table, n)
    if not chain:
        console.print(
            f"[yellow]No lineage recorded for [bold]{escape(table)}[/bold] "
            f"[bold]v{n}[/bold].[/yellow]"
        )
        console.print(
            "[dim]Only pipeline runs are recorded — this version was likely "
            "written directly.[/dim]"
        )
        return

    console.print()
    console.print(
        f"[bold white]Lineage: [/bold white][bold]{escape(table)}[/bold] "
        f"[bold green]v{n}[/bold green]"
    )
    console.print()

    # the source table starts the chain; every hop after prints its own output
    source = chain[0]
    console.print(
        f"  [bold green]{escape(source['input'])} v{source['input_version']}[/bold green]"
    )
    for e in chain:
        console.print(
            f"     [dim]│[/dim]  [cyan]{escape(e['step'])}[/cyan] "
            f"[dim]· {e['rows_in']:,} → {e['rows_out']:,} rows "
            f"· {_format_when(e['finished'])}[/dim]"
        )
        console.print(f"     [dim]│  {escape(e['run_id'])}[/dim]")
        console.print("     [dim]▼[/dim]")
        console.print(
            f"  [bold green]{escape(e['output'])} v{e['output_version']}[/bold green]"
        )

    console.print()
    console.print(f"[dim]{len(chain)} step(s) · times in UTC[/dim]")
    console.print()
