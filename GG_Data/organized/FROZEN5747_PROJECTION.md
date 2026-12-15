# Frozen5747 consumer graph boundary comparison

The current candidate's `create_file.project_model` was executed against the
completed native model/ordinary/Event inputs for immutable CPU frontier
bbebe4035e1ead727f0bca048ed3849fb5c8afdba926094e552e97d19015f550.
The parent `FROZEN5747_PROJECTION_HANDOFF.json` indexes exact inputs and evidence.

The canonical entire bare graph matches the existing native graph:3529 nodes,
30809 edges, relation catalog, scalar values/types, list order, names, aliases,
Event dates and directional edge fields. No missing, added or changed node/edge
was found. Export metadata is explicitly supplied from the frozen output
contract; its meaning is not independently re-established by this comparison.
Expected nodes/edges are never used as reconstruction inputs.

Inputs are the actual pinned native completed Entity/Event/Relation/Geography
tables, the ordinary active-view projection and the mapping/direction catalogs.
The267MiB uncompressed Entity array is read one JSON object at a time, retaining
only the four Entity fields consumed by the graph builder. Raw source records
are not copied or turned into missing model fields. Five Event observations
also owned by the ordinary producer are checked for exact canonical equality
and excluded from Event's added-observation list, following the native seam;
127 added Event observations remain. Source records/count populations are not
recomputed or changed by this export-boundary verification.

The candidate's additive geometry helper and graph QA also ran against the
same pinned GeoParquet. All883 EPSG:4326 WKB values survive GeoJSON roundtrip
exactly. Other node fields and all non-LOC nodes remain unchanged. The enriched
graph is a separate local verification artifact; the original graph stays bare
and untouched. GEO source selection, mask processing and geometry generation
were not rerun.

The bare graph has no citation additions; `citations_by_node` is empty. This
comparison does not certify full-corpus citation generation. It also does not
execute upstream Event/ordinary/GEO producers, source ingestion or the model
writer, and does not create a real named data version or committed model batch.
`create_file`'s complete envelope/file-writing path is not exercised here;
only its graph projection and additive geometry/QA functions are.

The prior205-test code checkpoint remains unchanged in this slice; no extra
full-suite rerun is claimed. This audit is new real-artifact comparison evidence,
not proof that the simplified pipeline reproduces every stage end-to-end.
Complete-frontier count reconstruction, candidate Event/relation/GEO stage
execution, six-table source/model reconciliation, citations, committed export,
durable run/state, portable readback and independent review remain gates. No
production state, active process, real dataset or publication was modified.
