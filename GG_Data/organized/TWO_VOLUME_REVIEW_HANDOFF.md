# Code-only successor: export memory lifetime

This handoff supersedes the inherited r2 review status for this successor only. All r2 product code except `integration.py` remains byte-identical. R2 itself remains frozen and unchanged.

The sole product change streams the canonical table comparison and releases both verification models before export loads its own model. Snapshot verification, input hashing, typed comparisons, DB identity, transaction/replay/recovery, full-snapshot semantics, output layout, output values and guards remain unchanged. This avoids holding two verification roots throughout graph/export/readback and avoids two complete serialized comparison strings; it does not claim a measured full-data peak-memory bound or true end-to-end streaming.

`tests/test_export_memory_lifetime.py` has five regressions. The lifetime assertion failed on the old code. The successor's relevant full package passed 91 tests in 44.63 s; exact command is in `TWO_VOLUME_TEST_RESULTS.json`. Review scope is `integration.py`, that test, and `EXPORT_MEMORY.patch`. Do not rerun real data or populate a DB for review.

Storage investigation and actual cross-volume fixtures live in `../geoai_two_volume_study_20261104/HANDOFF.md`. Its arithmetic planner is read-only and explicitly refuses admission. Neither this successor nor the study changes `run.py`, applies a new guard, enables cross-volume execution, deploys anything or provides permission for a real model run.
