# flowlake

A tiny **versioned lakehouse** CLI. Write CSVs into versioned tables, read and
diff any version, and run multi-step pipelines that remember what they did,
with lineage tracing and crash-resume built in.

Every write creates a new immutable version of a table, so nothing is ever
overwritten: you can always read an old version, diff two of them, or trace
exactly which run and source produced a given version.

---

## Install

### Run it without cloning (like `npx`)

`flowlake` operates on the current directory (its `tables/` and `.flowlake/`
live under wherever you run it), so you can point an ephemeral install at your
own data, no repo checkout needed. Using [uv]:

```bash
uvx --from git+https://github.com/widjajs/Flowlake-CLI.git flowlake --help
uvx --from git+https://github.com/widjajs/Flowlake-CLI.git flowlake run my_pipeline.yaml
```

Or [pipx]:

```bash
pipx run --spec git+https://github.com/widjajs/Flowlake-CLI.git flowlake --help
```

### Install the `flowlake` command persistently

```bash
uv tool install git+https://github.com/widjajs/Flowlake-CLI.git   # uv
pipx install    git+https://github.com/widjajs/Flowlake-CLI.git   # pipx
pip install     git+https://github.com/widjajs/Flowlake-CLI.git   # plain pip
```

Then just `flowlake <command> ...`.

### For local development

```bash
git clone https://github.com/widjajs/Flowlake-CLI.git && cd Flowlake-CLI
python -m venv venv && source venv/bin/activate
pip install -e .                # editable install + the `flowlake` command
```

Every command also works as `python -m src.cli <command> ...`. The example
commands below assume a clone (the bundled `examples/` ship with the repo, not
with the installed package).

[uv]: https://docs.astral.sh/uv/
[pipx]: https://pipx.pypa.io/

---

## Where data lives

```
tables/
  <table>/
    <table>_v1.parquet        # one immutable file per version
    <table>_v2.parquet
    manifest.json             # version history, schema, row counts
.flowlake/
  lineage.jsonl               # one JSON line per pipeline step, ever
  run_state.json              # resume bookkeeping for interrupted runs (gitignored)
```

`tables/` is your versioned data. `.flowlake/` holds run bookkeeping;
`run_state.json` is transient and git-ignored, while `lineage.jsonl` is the
durable record of every pipeline step.

---

## Commands

### `write`: add a version

```bash
flowlake write products data/products.csv
flowlake write products jan.csv feb.csv        # each CSV becomes a new version
flowlake write products odd.csv --override     # skip schema enforcement
```

Each CSV is written as the next version of the table. New tables are created on
first write; later writes must match the established schema unless `--override`
is passed.

### `read`: print a version

```bash
flowlake read products            # newest version
flowlake read products 3          # version 3 (also accepts v3)
flowlake read products --as-of v3 # same, named flag
```

### `history`: version log

```bash
flowlake history products             # recent versions
flowlake history products --all       # every version
flowlake history products --limit 50
```

Shows each version's timestamp, row count, rows changed, and schema.

### `diff`: compare two versions

```bash
flowlake diff products              # second-newest vs newest
flowlake diff products 2 5          # v2 vs v5
flowlake diff products 2 5 --detailed --limit 20   # show the changed rows
```

### `run`: execute a pipeline

```bash
flowlake run examples/pipeline.yaml
flowlake run examples/pipeline.yaml --resume
```

Runs the steps in dependency order, writing a new version of each output table
and recording lineage as it goes. See [Pipelines](#pipelines) below.

### `graph`: see the pipeline shape

```bash
flowlake graph examples/pipeline.yaml
```

```
Pipeline: examples/pipeline.yaml · 3 step(s)

products
└── clean → products_clean
    └── enrich → products_enriched
        └── restock → restock_list
```

Tables are the nodes, steps are the edges. Branching pipelines (one table
feeding several steps) render as a tree. This also validates the pipeline
(missing fields, duplicate outputs, cycles) without running anything.

### `lineage`: trace a version's origin

```bash
flowlake lineage restock_list      # newest version
flowlake lineage restock_list v4
```

Walks backward from a table version through the steps that produced it, all the
way to the source table it started from.

---

## Pipelines

A pipeline is a YAML file listing steps. Each step reads one input table, calls
a named function in a Python script, and writes the result as a new version of
its output table.

```yaml
# script paths are relative to THIS file, not your shell's cwd
steps:
  - name: clean
    input: products
    script: clean_products.py
    function: clean
    output: products_clean

  - name: enrich
    input: products_clean
    script: enrich_products.py
    function: enrich
    output: products_enriched

  - name: restock
    input: products_enriched
    script: restock_list.py
    function: restock
    output: restock_list
```

Each step function takes the input table as a pandas `DataFrame` and returns the
`DataFrame` to write:

```python
def clean(df):
    df = df.copy()
    # ... transform ...
    return df
```

Steps are ordered automatically: a step runs after whichever step produces its
input (`A → B` when `A`'s output is `B`'s input). Order in the file doesn't
matter; cycles and duplicate outputs are rejected before anything runs.

---

## Failure and resume

Long pipelines fail partway through: a bad script, malformed data. When a step
raises, the run stops cleanly at that step and records which steps already
succeeded in `.flowlake/run_state.json`.

Fix the broken script and rerun with `--resume`: the already-completed steps are
skipped and execution picks up from the one that broke, reusing the original run
id so it stays one logical run. On a clean finish the resume state is cleared.

```bash
flowlake run examples/pipeline.yaml            # stops at the broken step
# ... fix the script ...
flowlake run examples/pipeline.yaml --resume   # continues from that step
```

`--resume` with nothing to resume just runs the pipeline normally. Because each
completed step's output is already a committed table version, the resumed step
reads exactly the data its upstream steps produced; resume is correct even
when steps have side effects.

---

## Example end to end

```bash
flowlake write products examples/products.csv        # seed a source table
flowlake graph examples/pipeline.yaml                # inspect the shape
flowlake run examples/pipeline.yaml                  # run it
flowlake history restock_list                        # see the new version
flowlake lineage restock_list                        # trace it back to products
```

---

## Design notes

**Storage is a single seam.** The pipeline, lineage, and CLI code never build a
filesystem path or open a file directly; every location funnels through
`src/storage/paths.py`, and every read and write goes through the storage layer
(`reader`, `writer`, `manifest`). Writing a version is one line
(`df.to_parquet(dest_path)`); reading is its mirror.

Because the core logic is decoupled from *where* bytes actually live, the
backend could later point at cloud object storage (S3, GCS) instead of local
disk without rewriting the executor, DAG resolver, lineage tracer, or commands;
you'd repoint `paths.py` and swap the handful of I/O calls in the storage layer.
pyarrow already reads and writes `s3://` / `gs://` URIs directly, so the change
stays contained to that one layer. It isn't built today, but the boundary is
drawn so it wouldn't require touching the rest of the system.
