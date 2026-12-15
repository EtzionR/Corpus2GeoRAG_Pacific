# Reduced C/D resource gate — frozen for independent review

**No real dataset DB has been created. No runtime was switched. All predecessors, source inputs, both data versions, holds, CPU/audit artifacts and mapping assets remain untouched. Full corpus remains frozen.**

## What changed

Only two inherited product files changed from `geoai_two_volume_candidate_20261104`:

- `update_data_model.py`: exact snapshot SQL verification now performs existing primary-key lookups and compares all typed fields, row JSON, WKB, ordinal and total count. This avoids sorting complete JSON rows. All seven connection sites use a small helper; its default behavior is unchanged. The dedicated caller alone opts into per-connection `temp_store=MEMORY`. Schema, storage format v3, row order, full-snapshot semantics, correction authority and source bindings are unchanged.
- `create_file.py`: public JSON arrays stream through the same zlib gzip codec. Four fixture classes, including Unicode, floats/bools, large scalars and 10,000 rows, prove exact bytes against the old Python 3.12 `gzip.compress(json.dumps(...),mtime=0)` output. Graph/public-table locals are released before the final unchanged-model reload. That comparison remains.

New `two_volume_resume.py` is the narrow saved-component caller. Its CLI defaults to read-only preflight; CLI execution is synthetic-only. Real execution is not approved by this handoff. The explicit real-data function additionally requires the reviewed-real-data argument and a pinned memory report matching the exact inputs and runtime code. It is restricted to `daniel_partof_20261103_native_completion_v1`, fresh batch 0, without CPU/producer execution.

## Actual SQLite spill and enforced limits

`spill_evidence_0001/FILE/result.json` records actual Windows handles opened by SQLite, not just a query plan or temp resolver. A 16 MiB toy sort returned all 16,384 rows and exposed two `etilqs` files on C; the sum of their observed allocation maxima was **18,087,936 B** (conservative sum of maxima, not necessarily simultaneous). Own handles were queried through `NtQueryInformationProcess`; no other process handles were opened. TMP/TEMP and native GetTempPathW matched the named C scratch directory.

The same toy with MEMORY temp storage and a **4 MiB hard heap limit** raised `MemoryError` before returning rows, with **zero sorter handles**. FILE mode has no universal 1.09 GB cap; that old estimate has been removed from this route only because MEMORY mode eliminates sorter/temp-table disk spill. Rollback journals remain beside the main DB on D; no claim is made that MEMORY removes rollback journals or every possible SQLite file type.

The dedicated caller verifies this build's `TEMP_STORE=1`, enables MEMORY for every model connection and installs SQLite's **256 MiB process-global hard heap limit**. It must run in a fresh dedicated process; PRAGMA cannot raise that limit back. It also wraps writable model connections with a 4,096-byte page requirement and `max_page_count`, enforcing a **3,976,720,384 B main SQLite EOF cap**. Read-only snapshots cannot grow and are checked against the same page bound. The backup source is bounded, so its complete snapshot copy is bounded by that source. A small real SQLite test set an 8-page cap and proved growth fails with SQLITE_FULL and EOF stays within 32 KiB. This is distinct from NTFS allocated bytes; the 512 MiB per-volume allocation margins remain reasoned margins.

`heap_recovery_0001/result.json` proves actual SQLite NOMEM at a 1 MiB heap cap leaves zero committed batches/Mentions. A fresh process with the normal cap recovered the identical input into batch 0 and exact replay returned it without duplication. No model data was discarded. `caller_fixture_0002/result.json` proves the final C/D heap/page policy through actual synthetic snapshot/export/readback and blocks a second launch against existing outputs.

Official semantics: https://www.sqlite.org/pragma.html#pragma_temp_store and https://www.sqlite.org/pragma.html#pragma_hard_heap_limit . These limits constrain SQLite, not the Python heap; the existing independent process/available-memory guards remain.

## Real reduced-payload RAM evidence

`full_ram_evidence_0001/result.json` is the unchanged raw measurement. The single 1,110.66 s read-only run exercised all six real saved components, canonical journal encoding/decompression/parser, consumer graph/geometry QA, every gzip array, graph JSON readback QA and final model reload with the previous bundle alive. No full SQLite DB or large output file was written; compressed chunks were held only in RAM and released on process exit.

- Counts: 3,253 Entities; 106,853 Mentions; 521 Wiki Pages; 542 Geography; 4 Events; 11,379 Relations.
- Actual graph: 3,253 nodes, 403,365 edges, 542 active LOC.
- Exact encoded journal: **1,121,339,249 B**, 1,070 chunks, **100,428,533 B compressed** using the same chunk size/zlib level. No compression ratio is extrapolated to other data.
- Observed RSS peak: **10,257,989,632 B**. All 12 GiB RSS / 8 GiB available RAM / 10 GiB C-free guards remained active.
- Caller memory admission conservatively adds the full 256 MiB SQLite cap and **1 GiB additional filesystem/QA allowance**, totaling **11,600,166,912 B**, below 12 GiB by **1,284,734,976 B**. The allowance covers whole graph text/UTF-8 decoding and extra Parquet QA buffers absent from the in-memory readback probe; it is a reasoned allowance, not a measured allocation.

`runtime_pins.json` was captured while the measured process was active; code/input mtimes preceded its CIM-confirmed start. Source preparation already checked all component hashes. Sandbox psutil could not see the child process; read-only CIM resolved PID 424 and its start time without stopping it. `RAM_ADMISSION_BINDING.json` binds the raw report and runtime pins; its metadata was consolidated after successful exit without rewriting either source report. The caller rechecks bounded proof reads, pinned raw values, input identity and current code hashes; an altered/rehashed aggregate cannot lower the pinned peak.

Actual full SQLite snapshot validation was not run because that DB does not exist. Actual SQLite snapshot/type/schema/recovery paths were exercised with small fixtures and the backend is synchronously heap/page bounded. Full-payload Python paths were measured in RAM. Large filesystem export hashing/Parquet QA was not executed on a newly generated full export; its extra-memory allowance and fixture checks are explicit. Observed 250 ms RSS samples are not a mathematical instantaneous peak proof.

## Separate volume budget and safe launch scope

`REAL_PREFLIGHT_PLAN.json` selects NEW roots explicitly:

- D model: `D:/Projects/GeoAI_reduced_model_gate_20261104`.
- C export: this candidate's `real_export_native_completion_v1`.
- C temp: this candidate's `real_temp_native_completion_v1`.

`REAL_PREFLIGHT_REPORT.json` is read-only. Requirements remain **C 15,219,379,236 B** and **D 15,774,114,004 B**, checked separately against fresh free bytes. C preserves 10 GiB system reserve; D proposes an additional 2 GiB workspace reserve. Both retain 512 MiB allocation margins, D one failed full snapshot and C one failed export. The measured 100 MB journal was NOT used to lower the D guard. The stock run.py and its original 19.93 GB single-volume guard remain unchanged.

Roots are resolved and checked by native Windows volume GUID, including mounted paths, not just drive letters; model/export/temp cannot overlap. Exclusive root/owner creation prevents silently reusing prior outputs. Any existing files, partials or owner/result receipt block this fresh-batch caller. Its safety budget is not an unbounded retry budget: recovery after an uncertain attempt requires a stopped-state inventory and recalculated remaining requirements. The writer's source-bound same-batch recovery remains intact and tested. No partial is deleted or silently credited against space.

Each rename stays on its own destination volume. Model commit/snapshot can finish on D even if C export fails; a model checkpoint is retained on C before export. Before/after stage checks and a 100 ms runtime watcher preserve 12 GiB RSS / 8 GiB available / 10 GiB C-free / 2 GiB D-free. Other processes can consume space after preflight; these guards do not reserve disk or guarantee against unrelated writes. NTFS overhead margins and full-data file allocation remain review items, not claimed measurements.

## Tests and review boundary

105 focused package tests passed in 52.78 s; final caller checks are recorded separately after the additional pre-write root recheck. New cases cover typed/order/count SQL verification, opt-in MEMORY mode, exact gzip bytes, independent-volume capacity, mount identity, existing partial refusal, actual page-cap failure and pinned memory-proof drift. The two synthetic C/D caller cases and SQLite NOMEM/recovery fixture passed. Existing pyreadline3 destructor warning appeared after successful pytest exit 0.

Review `RESOURCE_GATE.patch`, `two_volume_resume.py`, `RESOURCE_GATE_CODE_MANIFEST.json`, the spill/NOMEM/caller reports, and RAM binding. No code is active against this candidate now. Approve or reject the per-volume resource policy and its remaining allocation/QA assumptions before any real DB population. No extra storage purchase or cleanup is currently required by the conditional preflight, but current free bytes must be measured again immediately before an approved attempt.
