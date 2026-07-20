from src.storage import manifest, paths

import pandas as pd
from rich.console import Console
from rich.markup import escape

console = Console()

# ===============================================================
# Schema Enforcement
# ===============================================================

# true if the new schema matches the newest version's, else report the drift;
# a table with no versions yet has nothing to enforce against
def _schema_matches(table, schema_new) -> bool:
    schema_old = manifest.latest_schema(table)
    if schema_old is None:
        return True

    changes = manifest.diff_schema(schema_old, schema_new)
    if not manifest.schema_changed(changes):
        return True

    console.print(
        f"[red]Schema does not match the current version of "
        f"[bold]{escape(table)}[/bold].[/red]"
    )
    for line in manifest.schema_change_lines(changes):
        console.print(line)
    console.print("[dim]Pass --override to write anyway.[/dim]")
    return False

# ===============================================================
# Writing
# ===============================================================

# write a DataFrame as the table's next version, unless the schema drifted
# and override wasn't passed; a refused write creates no version or file.
# returns the new version number, or None if the write was refused
def from_frame(df, table, override=False):
    if not override and not _schema_matches(table, manifest.schema_of(df)):
        return None

    cur_manifest = manifest.load(table)
    n = manifest.next_version(table, cur_manifest)
    manifest.append_version(table, cur_manifest, n, df)

    dest_path = paths.version_file(table, n)
    df.to_parquet(dest_path)
    return n

# write a CSV as the table's next version
def to_parquet(src_path, table, override=False):
    return from_frame(pd.read_csv(src_path), table, override)
