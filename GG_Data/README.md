## GG_Data pipeline overview

This folder contains the data-generation pipeline that turns raw Wikipedia articles and upstream NER mentions into a verified, map-ready WWII Pacific knowledge base for `Agent/`. Every stage preserves exact source-to-output traceability so the Agent can answer geographic OSINT/GEOINT questions with verified citations and real map geometries.

## How the parts work (business role and technical implementation)

### 1. Launcher, governance, and reproducibility
- **Business role**: Prevents accidental runs, silent data mixing, or unverified code changes across dataset versions.
- **Technical implementation**:
  - `GG_Data/run_pipeline.ps1` reads `GG_Data/current.json`, verifies the SHA-256 hash of `GG_Data/organized/run.py`, sets process-local `PYTHONPATH`, blocks network sockets via a Python audit hook (`socket.connect`) so runs stay offline, and executes `run.py <plan.json>`.
  - `GG_Data/organized/run.py` validates the plan schema (`geoai-organized-run-v1`), hashes all executable files (`code_manifest()`), acquires an exclusive lock (`runner_owner.sqlite`), and uses `GG_Data/organized/state.py` (`RunState`) to checkpoint every stage and enforce free-disk-space reserves.
  - `GG_Data/data_versions.json` registers named dataset versions and their model/export receipts; `GG_Data/read_data.py` reads the public tables for any registered version.

### 2. Input gate and text cleaning
- **Business role**: Ensures only clean, trustworthy historical prose enters the knowledge base while keeping an exact link to the original Wikipedia page and paragraph for every future citation.
- **Technical implementation**:
  - `GG_Data/organized/source_intake.py` preserves upstream NER corpus rows and validates page/revision mappings without treating source QIDs as page IDs.
  - `GG_Data/organized/clean_text.py` separates article body and infobox prose (`IN`) from Wikipedia markup noise such as references, footnotes, media tags, body tables, and raw coordinate syntax (`OUT`).
  - `GG_Data/organized/source.py` verifies each sealed input unit and projects clean source rows into raw `mentions` and `wiki_pages` table inputs.

### 3. Entity matching and identity resolution
- **Business role**: Identifies who or what each ambiguous text mention refers to (for example, linking `"Midway"` or `"IJN"` to a single canonical entity) so downstream facts are grouped under the right place, person, organization, or event.
- **Technical implementation**:
  - `GG_Data/organized/fresh_cpu.py` processes new corpus units when `received_input` is provided in the plan; `GG_Data/organized/matching.py` runs candidate matching and protected occurrence merges on sealed units.
  - `GG_Data/organized/correct_identities.py` applies source-bound, approved context corrections to affected occurrences without mutating original source records.

### 4. Events, relations, and geography
- **Business role**: Connects isolated entities into dated historical facts (who attacked or defended where, and when) and attaches real map shapes so the Agent and UI can calculate distances and render results on a map.
- **Technical implementation**:
  - `GG_Data/organized/producers.py` runs five sequential stages: `snapshot` and `counts` (CPU snapshot and link/co-occurrence counts), `event` (event grouping and dates, with optional `native_registry` selection), `ordinary` (directional entity-to-entity relations), `geometry` (point and polygon resolution from local geometry resources), and `native_model` (combined native reference).
  - `GG_Data/organized/complete_special_cases.py` resolves special-case routes such as partial or coarse historical dates.

### 5. Six-table knowledge model
- **Business role**: Stores all verified entities, events, relations, geometries, and source mentions in one auditable database so no fact is lost and every claim traces back to its source text.
- **Technical implementation**:
  - `GG_Data/organized/support/model_inputs.py` (`prepare_components`) normalizes source projections, native model outputs, and special cases into component files.
  - `GG_Data/organized/update_data_model.py` writes the six-table SQLite model (`mentions`, `wiki_pages`, `entities`, `events`, `relations`, `geography`) under `GG_Data/organized/runs/models/`.

### 6. Agent export, packaging, and runtime bridge
- **Business role**: Delivers fast, self-contained files that the Agent loads at query time without calling external APIs or touching the build database.
- **Technical implementation**:
  - `GG_Data/organized/integration.py` (`export_model`) and `GG_Data/organized/create_file.py` export `entities.json.gz`, `events.json.gz`, `relations.json.gz`, `geography.json.gz`, `geometries.parquet`, and `graph.json`, then run readback QA.
  - `GG_Data/pipeline/final_package.py` verifies source manifests, lineage, and SHA-256 checksums before assembling a final six-table delivery package.
  - `GG_Data/pipeline/` (`poc.py`, `graph_contract.py`, `graph_export.py`, `relation_selection.py`, `relations.py`, `entities.py`) and `GG_Data/mapping/` provide the runtime utilities imported directly by `Agent/` to load `graph.json`, `geometries.parquet`, and model dates.

### 7. Archived materials
- **Business role**: Preserves earlier `GG_Data` exploration, pilot scripts, and historical comparison files separately from the active pipeline.
- **Technical implementation**:
  - `GG_Data/archive/` contains `gg_data_legacy/` and earlier comparison snapshots (`DATA_VERSION_COMPARISON.json`, `new_exported_QIDs.csv`).

## Usage

Check launcher status and registered data versions:

```powershell
.\GG_Data\run_pipeline.ps1 -Status
```

Show runner help:

```powershell
.\GG_Data\run_pipeline.ps1 -Help
```

Run the pipeline with an explicit plan JSON:

```powershell
.\GG_Data\run_pipeline.ps1 -Plan path\to\plan.json
```

Read public tables for a registered data version:

```powershell
python -B GG_Data\read_data.py <data_version>
```

## Tests

Run package verification tests:

```powershell
python -m pytest GG_Data/pipeline/test_final_package.py
```

Run organized pipeline tests (requires `mwparserfromhell` and `rapidfuzz` in the active Python environment, with `GG_Data/organized` on `PYTHONPATH`):

```powershell
python -m pytest GG_Data/organized/tests
```
