import typer
from src.storage import writer, manifest, reader
from pathlib import Path

app = typer.Typer()

# ===============================================================
# Commands
# ===============================================================

# write one or more CSVs as new versions of a table
@app.command()
def write(args: list[str] = typer.Argument(
              ...,
              metavar="TABLE SRC...",
              help="Destination table, followed by one or more CSV paths to write into it."),
          override: bool = typer.Option(False, "--override", help="Override schema enforcement checks")):
    dest_table = args[0]
    for i, src_path in enumerate(args[1::]):
        src_path = Path(src_path)
        if src_path.is_file():
            writer.to_parquet(src_path, dest_table, override)
        else:
            print(f"Invalid path provided: {src_path}")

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
def read(table: str, version: int = typer.Option(None, "--as-of", help = "Specify the version you want to read")):
    reader.print_read(table, version)

# compare two versions of a table
@app.command()
def diff(
    table: str,
    version_1: int = typer.Argument(None, help="Version to compare from (default: second-newest)."),
    version_2: int = typer.Argument(None, help="Version to compare to (default: newest)."),
    detailed: bool = typer.Option(False, "--detailed", help="Show the changed rows themselves."),
    limit: int = typer.Option(10, "--limit", help="Max rows to show per side with --detailed."),
):
    reader.print_diff(table, version_1, version_2, detailed=detailed, limit=limit)

if __name__ == "__main__":
    app()
