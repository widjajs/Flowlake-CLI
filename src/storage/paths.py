from pathlib import Path

TABLES_ROOT = Path("./tables")

# transient run bookkeeping (lineage log, resume state) lives outside the
# table data so it can be managed and gitignored separately
FLOWLAKE_ROOT = Path("./.flowlake")

# directory holding a table's versions and manifest
def table_dir(table: str) -> Path:
    return TABLES_ROOT / table

# parquet file for one version of a table
def version_file(table: str, version: int) -> Path:
    return table_dir(table) / f"{table}_v{version}.parquet"

# a table's manifest file
def manifest_file(table: str) -> Path:
    return table_dir(table) / "manifest.json"

# log for pipeline runs; one JSON object per line, appended as steps finish
def lineage_file() -> Path:
    return FLOWLAKE_ROOT / "lineage.jsonl"

# per-pipeline resume state: which steps of an interrupted run already succeeded
def run_state_file() -> Path:
    return FLOWLAKE_ROOT / "run_state.json"
