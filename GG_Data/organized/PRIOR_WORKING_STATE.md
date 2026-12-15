# Prior working-state integrity before correction authorization

Independent review of checkpoint 4def46e reproduced a correction bypass: after
deleting an existing working entity row, the same unauthorized name change was
classified as an insert and committed. A missing business table was also rebuilt
before validation. Checking only the resulting projection did not prove that
the delta had been calculated from the last committed state.

The writer now checks the existing schema, six physical business-table
projections and model identity against the latest committed batch journal before
initialization, known-request replay or pending export. It never runs the schema
creation script on an initialized store. Missing tables, extra triggers, altered
identity, missing journal or deleted rows fail without attempting a repair or
allocating another batch. A missing/empty working database beside existing batch
snapshots is rejected. New schema initialization is transactional.

The same prior-state check runs again inside BEGIN IMMEDIATE before delta
calculation and correction authorization. The existing post-delta/pre-commit
physical projection check and immutable snapshot checks remain in place.
An initialized empty store after a failed first transaction may retry when it
has no identity, committed journal or snapshot and all business tables are empty.
Recovery from a committed but unfinished export and historical replay are still
supported on an intact store.

Nine new regressions first failed on the prior code. Eleven new cases now cover
deleted entity/mention rows, dropped business/journal tables, missing or altered
identity, erased journal/identity, injected trigger, damaged-store replay and a
lost working database. The entity case first proves that the identical request
is rejected on the healthy store for missing correction authorization. Rejection
preserves the corrupted database dump exactly, allocates no new snapshot and
leaves the prior immutable snapshot readable. The complete storage module has
24 cases including the earlier SQL/schema and generated full-export checks.

Fresh verification: 232 combined tests and 90 original writer tests passed.
The original writer tests ran unchanged against a separate byte-identical copy
of the current writer/schema/inventory. Detailed references are in
`../PRIOR_WORKING_STATE_HANDOFF.json`.

This is consistency checking against the declared journal oracle, not protection
against coordinated replacement of the journal, rows and all snapshot evidence.
Corrupt working stores require a separate explicit recovery procedure; this
change does not rebuild them. Schema migration, real-data model backfill, the
31 unknown real-source fields, producer/full-output equivalence, full Agent
readback and durable run/state integration remain unresolved. No production,
peer workspace, live output, real data version or publication was changed.
