import typer
from src.storage import writer, manifest, reader
from src.pipeline import executor
from src.pipeline import graph as graph_view
from src.lineage import lineage
from pathlib import Path

app = typer.Typer()

# ===============================================================
# Helpers
# ===============================================================

# accept a version as 7 or v7, since the output prints the v form; None
# passes through and the storage layer resolves it to the latest
def _version(value):
    if value is None:
        return None
    text = str(value).lower().removeprefix("v")
    if not text.isdigit():
        raise typer.BadParameter(f"Invalid version: {value}")
    return int(text)

# ===============================================================
# Commands
# ===============================================================

# write one or more CSVs as new versions of a table
@app.command()
def write(table: str = typer.Argument(..., help="Destination table to write into."),
          srcs: list[Path] = typer.Argument(
              ...,
              metavar="SRC...",
              exists=True, dir_okay=False, readable=True,
              help="One or more CSV paths to write as new versions."),
          override: bool = typer.Option(False, "--override", help="Override schema enforcement checks")):
    for src_path in srcs:
        writer.to_parquet(src_path, table, override)

# show a table's version history
@app.command()
def history(
    table: str,
    all: bool = typer.Option(False, "--all", help="Show every version, not just the latest."),
    limit: int = typer.Option(20, "--limit", help="How many recent versions to show."),
):
    manifest.print_history(table, limit=limit, show_all=all)

# print a table at a given version
@app.command()
def read(
    table: str,
    version: str = typer.Argument(None, help="Version to read (default: newest). Accepts 7 or v7."),
    as_of: str = typer.Option(None, "--as-of", help="Alias for the VERSION argument."),
):
    reader.print_read(table, _version(version or as_of))

# compare two versions of a table
@app.command()
def diff(
    table: str,
    version_1: str = typer.Argument(None, help="Version to compare from (default: second-newest)."),
    version_2: str = typer.Argument(None, help="Version to compare to (default: newest)."),
    detailed: bool = typer.Option(False, "--detailed", help="Show the changed rows themselves."),
    limit: int = typer.Option(10, "--limit", help="Max rows to show per side with --detailed."),
):
    reader.print_diff(table, _version(version_1), _version(version_2), detailed=detailed, limit=limit)

@app.command()
def run(
    yaml_file: str,
    resume: bool = typer.Option(
        False, "--resume",
        help="Skip steps that already succeeded and start from the one that failed."),
):
    executor.execute(yaml_file, resume=resume)

# render a pipeline's shape: which tables flow through which steps
@app.command()
def graph(yaml_file: str):
    graph_view.render(yaml_file)

# trace a table version back to the source it came from
@app.command("lineage")
def show_lineage(
    table: str,
    version: str = typer.Argument(None, help="Version to trace (default: newest). Accepts 7 or v7."),
    as_of: str = typer.Option(None, "--as-of", help="Alias for the VERSION argument."),
):
    lineage.print_trace(table, _version(version or as_of))


if __name__ == "__main__":
    app()
