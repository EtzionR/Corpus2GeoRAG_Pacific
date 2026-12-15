# Six-table SQL projection and synthetic full export verification

The writer preserved original rows in row_json, but its snapshot reader did not
compare the actual SQL key/reference/name/WKB/order columns with those rows.
A cloned generated snapshot could change those columns, retain the committed
journal/row_json, and be accepted after its artifact references were repinned.
An added trigger or removed table constraints were also accepted.

The adapter now verifies the exact committed SQL definition using a separate
in-memory SQLite schema, then compares every physical column of all six business
tables with the original insert projection derived from the committed payload.
Scalar types, BLOB bytes, CRS and ordinal are checked. Only the actual reserved
sqlite_* namespace is excluded from schema comparison; lookalike user tables are
not ignored. The schema file and its version were not modified. Historical
snapshots require their exact declared SQL definition to be available; this
change does not implement schema migration.

The guard runs inside the model transaction before COMMIT and on closed snapshot
read/recovery/export. A generated working-store drift case initially showed that
post-commit validation alone advanced the batch despite rejecting export. The
in-transaction guard now rolls back that attempted update, preserves the previous
batch/journal and creates no new batch snapshot. Pre-existing external corruption
is rejected, not silently repaired; the earlier valid immutable snapshot remains
readable. The journal is the declared commit oracle, not a new cryptographic
authentication scheme or producer-recomputation proof.

Verification includes11 clone-tamper cases across all six tables/schema, one
working-store rollback case, and a positive generated full-export case. The latter
runs source preparation/projection, exact frontier binding, actual no-required-
route verification, a generated retained citation, real six-table SQLite commit,
integrated create_file export/QA and retry. Private and explicit consumer rows
stay distinct, geometry attaches to LOC but not the same-QID ORG, extraction
revision remains null and original extraction position remains unproven.

The positive fixture supplies stage rows/Entity roles explicitly. Its matching
receipt is marked generated supplied evidence, not matching execution. It has no
DATE/Event/context obligations; those producers are not executed. The generated
Event/model/geometry values do not resolve any of the31 unknown real-source
fields. Coverage still reports all132_fields_populated=False. No real named
dataset or real-data model backfill is created.

Final verification:221 combined tests plus90 original writer tests freshly run
against a byte-identical mirror of the updated writer/schema/inventory. The
mirror preserves the original test sources and avoids modifying their checkpoint.
Exact references and generated output artifacts are indexed in
`../STORAGE_SQL_INTEGRITY_HANDOFF.json`. Full real-data six-table reconciliation,
producer execution, citations/portable/full-consumer/Agent readback and durable
run/state integration remain separate gates. No production or publication changed.
