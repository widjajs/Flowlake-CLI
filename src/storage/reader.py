import warnings

import pandas as pd
from src.storage import paths, manifest

from rich.console import Console
from rich.markup import escape
from rich.table import Table
from rich import box

console = Console()

# past this many columns a horizontal table won't fit on screen
_MAX_TABLE_COLUMNS = 6

# ===============================================================
# Reading
# ===============================================================

# load one version of a table as a DataFrame
def read(table, version):
    entry = paths.version_file(table, version)
    return pd.read_parquet(entry)

# print a table at a version (default latest); plain print since pandas
# already formats it and rich would parse markup in the cells
def print_read(table: str, version: int = None):
    n = manifest.resolve_version(table, version)
    if n is not None:
        print(read(table, n))

# ===============================================================
# Diffing
# ===============================================================

# pick the two versions to compare; both omitted takes the last two, only
# one given compares it against the latest
def _resolve_versions(table: str, version_1, version_2):
    if version_1 is None and version_2 is None:
        available = [v["version"] for v in manifest.list_versions(table)]
        if len(available) < 2:
            manifest.resolve_version(table)  # reports "no versions" if empty
            if available:
                console.print(
                    f"[yellow]Table [bold]{escape(table)}[/bold] has only one version "
                    f"(v{available[0]}) — nothing to compare against.[/yellow]"
                )
            return None, None
        return available[-2], available[-1]

    v1 = manifest.resolve_version(table, version_1)
    v2 = manifest.resolve_version(table, version_2)
    return (v1, v2) if v1 and v2 else (None, None)

# rows present in only one side, compared over shared columns;
# (None, None) when the versions share nothing comparable
def diff_rows(df_1, df_2, common: list[str]):
    if not common:
        return None, None

    left = df_1[common].drop_duplicates()
    right = df_2[common].drop_duplicates()
    try:
        # comparing across a retype (int -> float) is expected, so pandas'
        # warning about it is noise the user can't act on
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            merged = left.merge(right, how="outer", indicator=True)
    except (ValueError, TypeError):
        # mismatched dtypes on a shared column make the join impossible
        return None, None

    only_1 = merged[merged["_merge"] == "left_only"].drop(columns="_merge")
    only_2 = merged[merged["_merge"] == "right_only"].drop(columns="_merge")
    return only_1, only_2

# clip a cell so wide frames stay one row per line; escape after clipping
# so arbitrary data like "[red]" isn't eaten as markup
def _truncate(value, width: int = 18) -> str:
    text = str(value)
    return escape(text if len(text) <= width else text[: width - 1] + "…")

# row and column counts for both versions, side by side with the change
def _summary_table(label_1: str, df_1, label_2: str, df_2) -> Table:
    tbl = Table(box=box.ROUNDED, header_style="bold magenta", expand=False)
    tbl.add_column("", style="bold white", no_wrap=True)
    tbl.add_column(label_1, justify="right", no_wrap=True)
    tbl.add_column(label_2, justify="right", no_wrap=True)
    tbl.add_column("Change", justify="right", no_wrap=True)

    for label, a, b in (
        ("Rows", len(df_1), len(df_2)),
        ("Columns", len(df_1.columns), len(df_2.columns)),
    ):
        diff = b - a
        if diff > 0:
            delta = f"[green]+{diff}[/green]"
        elif diff < 0:
            delta = f"[red]{diff}[/red]"
        else:
            delta = "[dim]0[/dim]"
        tbl.add_row(label, f"{a:,}", f"{b:,}", delta)
    return tbl

# print added/removed/retyped columns, or say the schemas match
def _print_schema_changes(schema: dict, detailed: bool):
    if not manifest.schema_changed(schema):
        console.print("[green]✓ Schemas are identical.[/green]")
        return

    console.print("[bold]Schema changes[/bold]")
    for line in manifest.schema_change_lines(schema):
        console.print(line)

    if detailed:
        # "common" includes retyped columns; those aren't unchanged
        retyped_names = {c for c, _, _ in schema["retyped"]}
        unchanged = [c for c in schema["common"] if c not in retyped_names]
        if unchanged:
            console.print(
                f"  [dim]{len(unchanged)} column(s) unchanged: "
                f"{escape(', '.join(unchanged))}[/dim]"
            )

# render differing rows as a compact table (narrow frames only)
def _print_rows_as_table(frame, label: str, style: str, limit: int):
    tbl = Table(
        title=f"[{style}]{label}[/{style}]",
        box=box.ROUNDED,
        header_style="bold magenta",
        expand=False,
    )
    for col in frame.columns:
        tbl.add_column(escape(str(col)), no_wrap=True, overflow="ellipsis")
    for _, row in frame.head(limit).iterrows():
        tbl.add_row(*[_truncate(x) for x in row])
    console.print(tbl)

# render differing rows one field per line when too wide to table
def _print_rows_as_records(frame, label: str, style: str, limit: int):
    console.print(f"[{style}]{label}[/{style}]")
    width = max(len(str(col)) for col in frame.columns)
    for i, (_, row) in enumerate(frame.head(limit).iterrows(), start=1):
        console.print(f"  [dim]#{i}[/dim]")
        for col in frame.columns:
            console.print(
                f"    [cyan]{escape(str(col).ljust(width))}[/cyan]  {_truncate(row[col], 60)}"
            )

# report how many rows differ; with --detailed, the rows themselves
def _print_row_changes(only_1, only_2, label_1, label_2, detailed: bool, limit: int):
    if only_1 is None:
        console.print(
            "[yellow]Rows not compared — the versions share no comparable columns.[/yellow]"
        )
        return

    if only_1.empty and only_2.empty:
        console.print("[green]✓ Rows are identical.[/green]")
        return

    console.print("[bold]Row changes[/bold]")
    console.print(f"  [red]- {len(only_1):,}[/red] row(s) only in [bold]{label_1}[/bold]")
    console.print(f"  [green]+ {len(only_2):,}[/green] row(s) only in [bold]{label_2}[/bold]")

    if not detailed:
        console.print("  [dim]pass --detailed to see the rows themselves.[/dim]")
        return

    for frame, label, style in (
        (only_1, f"Only in {label_1}", "red"),
        (only_2, f"Only in {label_2}", "green"),
    ):
        if frame.empty:
            continue
        console.print()
        # a horizontal table only works while columns still fit on screen;
        # past that rich collapses them to nothing, so list rows instead
        if len(frame.columns) <= _MAX_TABLE_COLUMNS:
            _print_rows_as_table(frame, label, style, limit)
        else:
            _print_rows_as_records(frame, label, style, limit)
        if len(frame) > limit:
            console.print(f"  [dim]… {len(frame) - limit:,} more row(s) not shown.[/dim]")

# compare two versions and report schema + row differences
def print_diff(
    table: str,
    version_1: int = None,
    version_2: int = None,
    detailed: bool = False,
    limit: int = 10,
):
    v1, v2 = _resolve_versions(table, version_1, version_2)
    if v1 is None:
        return

    df_1, df_2 = read(table, v1), read(table, v2)
    label_1, label_2 = f"v{v1}", f"v{v2}"

    console.print()
    console.print(
        f"[bold white]Diff: [/bold white][bold]{escape(table)}[/bold] "
        f"[bold green]{label_1}[/bold green] [bold white]->[/bold white] "
        f"[bold green]{label_2}[/bold green]"
    )
    console.print(_summary_table(label_1, df_1, label_2, df_2))

    schema = manifest.diff_schema(manifest.schema_of(df_1), manifest.schema_of(df_2))
    _print_schema_changes(schema, detailed)

    console.print()
    only_1, only_2 = diff_rows(df_1, df_2, schema["common"])
    _print_row_changes(only_1, only_2, label_1, label_2, detailed, limit)
    console.print()
