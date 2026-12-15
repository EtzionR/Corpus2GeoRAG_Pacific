# Organized GeoAI pipeline

The authorized project entry point is now
`D:\Projects\GeoAI\run_pipeline.ps1`. It selects this organized implementation;
`-Status` reports the pinned code and named data versions without processing.
The actual code/output location remains this C: workspace because D: is low on
space. Existing application deployments and data selection remain separate.

`D:\Projects\GeoAI\pipeline\data_versions.json` preserves both versions:
the previous full corpus (5,747 units / 5,693 pages) has approved legacy public
tables and CPU state, but its six-table model was not populated; the new
`daniel_partof_20261103` version has batch0, 521 pages and 106,853 model Mentions.
Its 63,655 source-pending input records remain preserved. All170,508 new input
rows passed exact raw-field conservation. The final run reused100 prior and235
interrupted CPU units and computed only186 more units.

The frozen same-input100 comparison passed. The cross-data-version comparison
and exact denominators are documented in the project `pipeline/README.md` and
`pipeline/DATA_VERSION_COMPARISON.json`. Legacy code is saved in a byte-pinned
code-only ZIP under the project's `archive/`; original provenance locators and
the active retained algorithms in this copy's `support/legacy` remain intact.

Read `run.py` for the complete stage order. All generated output stays under
`runs/`; production CPU data and existing consumer output are read-only inputs.
The current implementation starts from explicitly admitted sealed CPU units.

`source_intake.py` prepares a pinned nine-field NER corpus before that boundary.
It preserves original row numbers, selects reproducible Source groups, and joins
all nine raw fields against explicitly pinned prior sealed source evidence.
Unknown or ambiguous bindings remain gaps. It creates no CPU units, runner plan,
matching decisions or model batch. A Source group is not automatically a CPU unit.
The actual 2026-11-03 input is Daniel's `georag_selected_v2_PART_OF.parquet`
(PR42, commit `fc3be9a004c4dae61186968989c1a48db96daa42`), not the older v3.

| File | Responsibility |
|---|---|
| fresh_source.py / fresh_cpu.py | Fresh pinned NER admission, independent CPU execution and verified commit-only recovery |
| source.py / clean_text.py | Verify preserved source units and existing category-based cleaning |
| matching.py | Approved matching and exact C2 active-head replay |
| producers.py | Offline counts, Event, ordinary relations, GEO and native model production |
| complete_special_cases.py | Execute DATE/context and bind same-unit Event execution |
| update_data_model.py | Six-table SQLite delta, explicit correction approval, version/batch journal and immutable snapshots |
| create_file.py | Consumer projection, files and readback QA |
| run.py / state.py | One version owner, fixed stage order, durable checkpoints and retry |

The main files call retained algorithms under `support/`. `support/legacy` holds
existing code with its original package layout; read those files when changing
an algorithm. Data/cache locations are explicit in
`support/legacy/config/resources.local.json`. No bulk dataset or credential was
copied. Output ownership is redirected separately from the read-only data roots.
The small source-preserving context kernel is `support/approved_context.py`.
Some frozen receipts/policies still pin original code locators as read-only
provenance dependencies. Runtime algorithms use local copies; portability to a
host without those evidence locators has not been validated.

A run plan supplies a literal data_version, parent_batch_no, run_id, request_id,
ordered unit/commit refs, immutable original frontier, source registries, Event
configuration, GEO resources and mapping refs. There are no default dataset names
or invented source values. `schema_version` remains separate from data_version;
the model writer allocates the next committed batch. A correction must retain
its exact prior batch/frontier and explicit authorized business keys.

Run with an environment containing the dependencies in `requirements.txt`:

```text
python -B run.py path/to/plan.json
```

The plan schema is `geoai-organized-run-v1`. The private review fixture is
`../connected_acceptance/plan_v2.json`; it is an example, not a user dataset or
production configuration. Its final acceptance status is recorded in the parent
handoff; an in-progress artifact is not completion proof.
The completed focused acceptance passed all14 stage checkpoints:295 nodes,
7184 edges,111 geometries and six model tables including3431 Mentions/22 pages.
It compared the P05 model/export with the retained-original producer output for
the same22 inputs. It does not prove full5747 equivalence. No additional sample,
stress or performance suite was run. One initial attempt stopped at a retained
private-output ownership check; the local boundary was corrected before the
successful run. Partial output from that attempt remains private and preserved.

A version-local SQLite owner lock serializes runs. Stage checkpoints verify input
and output pins before reuse. Failed attempts get a new directory and preserve
partial output. A changed plan/code generation requires a new run_id. The model
runner is synchronous; parallel versions use separate processes because retained
modules keep process-local output roots. The model
writer independently verifies prior working state against its committed journal,
keeps correction approval intact and recovers committed exports without a new
batch. CPU active-head bootstrap preserves original prior_version and explicitly
marks that earlier CPU history was not copied. Source-unit withdrawal needs an
explicit contract and currently fails closed; model-row withdrawals are supported
with exact correction authorization.

Missing/unavailable sources remain gaps or quarantine. DATE uses same-occurrence
QID-linked structured evidence, not parsed mention text. The approved Q362 root
exception is retained exactly. Unknown source fields/extraction revisions remain
unknown. Current citation placement supports enwiki; unsupported wiki sources
are not silently assigned fabricated citations.

Every run retains consumer_completion_admitted=False and publication=False.
The project CLI default is activated; no scheduler, application deployment,
remote publication or live legacy CPU writer is connected. Historical scope/evidence is
preserved in the other gate documents and parent handoffs; prior passing test
counts are not a claim that those suites ran against the new runner.
