from src.storage import paths
from pathlib import Path
from datetime import datetime, timezone

from rich.console import Console
from rich.markup import escape
from rich.table import Table
from rich import box

import json

console = Console()

# ===============================================================
# Manifest I/O
# ===============================================================

# load a table's manifest; loads empty if !exist yet
def load(table):
    path = paths.manifest_file(table)
    if not path.exists():
        return { "table": table, "versions": [] }
    with open(path) as f:
        return json.load(f)

# write a manifest back to disk and create if needed
def save(table: str, manifest):
    path = paths.manifest_file(table)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(str(path), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=4)

# ===============================================================
# Versions
# ===============================================================

# returns version number f/next write should use.
def next_version(table: str, manifest) -> Path:
    versions = manifest["versions"]
    return versions[-1]["version"] + 1 if versions else 1

# record new version's metadata, then save the manifest.
def append_version(table: str, manifest, n, df):
    manifest["versions"].append({
        "version": n,
        "file": str(paths.version_file(table, n)),
        "rows": len(df),
        "created": datetime.now(timezone.utc).isoformat(),
        "schema": schema_of(df)
    })

    save(table, manifest)

# lists every recorded version for a table (old -> new)
def list_versions(table: str) -> list[dict]:
    manifest = load(table)
    return manifest["versions"]

# returns an existing version number 
# returns None after explaining why, if the empty table empty or version !exist
def resolve_version(table: str, version=None):
    available = [v["version"] for v in list_versions(table)]

    if not available:
        console.print(f"[yellow]No versions found for table [bold]{escape(table)}[/bold].[/yellow]")
        return None
    if version is None:
        return available[-1]
    if version not in available:
        console.print(
            f"[yellow]Table [bold]{escape(table)}[/bold] has no version [bold]v{version}[/bold] "
            f"(available: v{available[0]}–v{available[-1]}).[/yellow]"
        )
        return None
    return version

# ===============================================================
# Schema
# ===============================================================

# returns schema representation of a version
def schema_of(df) -> dict:
    return {col: str(dtype) for col, dtype in df.dtypes.items()}

# return schema latest version
def latest_schema(table: str):
    versions = list_versions(table)
    return versions[-1]["schema"] if versions else None

# compare two schemas: added, removed, or retyped.
def diff_schema(schema_1: dict, schema_2: dict) -> dict:
    return {
        "added": [(c, schema_2[c]) for c in schema_2 if c not in schema_1],
        "removed": [(c, schema_1[c]) for c in schema_1 if c not in schema_2],
        "retyped": [
            (c, schema_1[c], schema_2[c])
            for c in schema_1
            if c in schema_2 and schema_1[c] != schema_2[c]
        ],
        "common": [c for c in schema_1 if c in schema_2],
    }

# just utility for returning if a schema changed
def schema_changed(changes: dict) -> bool:
    return bool(changes["added"] or changes["removed"] or changes["retyped"])

# returns schema diff as +/-/~ lines; used by `diff` and write enforcement.
def schema_change_lines(changes: dict) -> list[str]:
    return (
        [f"  [green]+ {escape(c)}[/green] [dim]{escape(t)}[/dim]" for c, t in changes["added"]]
        + [f"  [red]- {escape(c)}[/red] [dim]{escape(t)}[/dim]" for c, t in changes["removed"]]
        + [
            f"  [yellow]~ {escape(c)}[/yellow] [dim]{escape(old)} → {escape(new)}[/dim]"
            for c, old, new in changes["retyped"]
        ]
    )

# ===============================================================
# History Printing
# ===============================================================

# turn an ISO timestamp into a compact, human-friendly string; the zone lives
# in the column header instead, which keeps the table inside 80 columns.
def _format_created(created: str) -> str:
    try:
        dt = datetime.fromisoformat(created)
    except (ValueError, TypeError):
        return created
    return dt.strftime("%Y-%m-%d %H:%M:%S")

# render a column -> dtype mapping as one aligned column per line.
def _format_schema(schema: dict) -> str:
    if not schema:
        return "[dim]—[/dim]"
    width = max(len(col) for col in schema)
    return "\n".join(
        f"[cyan]{escape(col.ljust(width))}[/cyan]  [dim]{escape(dtype)}[/dim]"
        for col, dtype in schema.items()
    )

# colored row-count change against the previous version.
def _format_delta(rows: int, prev_rows) -> str:
    if prev_rows is None:
        return "[dim]-[/dim]"
    diff = rows - prev_rows
    if diff > 0:
        return f"[green]+{diff}[/green]"
    if diff < 0:
        return f"[red]{diff}[/red]"
    return "[dim]0[/dim]"

# show the schema only when it changed
def _format_schema_cell(schema: dict, prev_schema) -> str:
    if prev_schema is None:
        return _format_schema(schema)  # baseline
    if schema == prev_schema:
        return "[dim]· unchanged[/dim]"
    return f"[yellow]changed →[/yellow]\n{_format_schema(schema)}"

# helper for printing table version history
def print_history(table: str, limit: int = 20, show_all: bool = False):
    versions = list_versions(table)

    if not versions:
        console.print(
            f"[yellow]No history found for table [bold]{escape(table)}[/bold].[/yellow]"
        )
        return

    # precompute change / schema-change against each version's true predecessor
    # over the full list, so slicing to `limit` keeps these correct.
    rows_seq = [v.get("rows", 0) for v in versions]
    schema_seq = [v.get("schema", {}) for v in versions]
    deltas = [_format_delta(rows_seq[0], None)] + [
        _format_delta(rows_seq[i], rows_seq[i - 1]) for i in range(1, len(versions))
    ]
    schema_cells = [_format_schema_cell(schema_seq[0], None)] + [
        _format_schema_cell(schema_seq[i], schema_seq[i - 1])
        for i in range(1, len(versions))
    ]

    total = len(versions)
    start = 0 if (show_all or total <= limit) else total - limit
    indices = range(start, total)

    tbl = Table(
        title=f"[bold]Version history — {escape(table)}[/bold]",
        box=box.ROUNDED,
        header_style="bold magenta",
        title_style="bold white",
        expand=False,
        show_lines=True,
    )
    tbl.add_column("Version", justify="right", style="bold green", no_wrap=True)
    tbl.add_column("Created (UTC)", justify="left", style="white", no_wrap=True)
    tbl.add_column("Rows", justify="right", style="white", no_wrap=True)
    tbl.add_column("Rows Changed", justify="right", no_wrap=True)
    # no_wrap: schema entries are pre-aligned, wrapping splits name from dtype
    tbl.add_column("Schema", justify="left", no_wrap=True)

    for i in indices:
        v = versions[i]
        tbl.add_row(
            f"v{v['version']}",
            _format_created(v.get("created", "")),
            f"{rows_seq[i]:,}",
            deltas[i],
            schema_cells[i],
        )

    footer = f"[dim]{total} version(s) · latest v{versions[-1]['version']}[/dim]"
    shown_count = len(indices)
    hint = (
        f"[yellow]Showing latest {shown_count} of {total} versions — "
        f"pass [bold]--all[/bold] to see everything.[/yellow]"
        if shown_count < total
        else None
    )

    # row = one line unless it shows a full schema (one line per column).
    est_lines = sum(
        len(schema_seq[i]) + 1 if schema_cells[i].startswith(("[cyan", "[yellow"))
        else 1
        for i in indices
    ) + 6
    use_pager = console.is_terminal and est_lines > console.size.height

    def emit():
        console.print()
        if hint:
            console.print(hint)
        console.print(tbl)
        console.print(footer)

    if use_pager:
        with console.pager(styles=True):
            emit()
    else:
        emit()
