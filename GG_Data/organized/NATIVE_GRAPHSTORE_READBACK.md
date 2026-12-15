# Full native GraphStore readback of frozen real inputs

The earlier Source/Node schema check did not execute the complete GraphStore.
This slice imports the exact pinned native graph_store.py and model_dates.py,
then calls GraphStore.from_json with the existing frozen5747 model directory.
It compares the original native graph with the candidate graph that differs
only by the previously verified partial22-source annotations. Existing source
and projection handoffs bind those input graphs. No model version is created.

Eleven pytest cases passed in the existing bridge environment. Every original
field and type roundtrips through all3529 Node and30809 Edge objects. The
catalog/schema agree with the native baseline. All QID/typed edge indices keep
the same assertion objects;354 QIDs preserve separate ORG and LOC roles. All883
stored geometries match native WKB and generated map features exactly; geometry
never attaches to the same-QID ORG. Model-backed date joins cover1265 edge views
and4 Events. Three date-filter queries agree with the native date adapter and
baseline; this does not independently prove all date/calendar semantics.

The actual query boundary retains986 citations on327 nodes. Explicit unknown
extraction_revision_id remains null in the loaded Source model. The original
get_entity serializer deliberately omits null-valued source keys; all986 null
revision keys are omitted in its response, while every original non-null field
and type remains equal. No extraction revision is invented or response contract
changed. Coverage is still22 selected units, not all5747 units.

Twelve entity-name queries,24 directional relation queries and8 spatial point
queries agree with the unannotated native baseline. Four negative cases reject
duplicate nodes, unknown endpoints, changed geometry hashes and graph/model date
disagreement. Only small temporary model-component copies are mutated for the
last two cases; no source artifact is changed. All input/helper pins are checked
before and after execution. Current local GG_Data helper bytes are explicitly
frozen as runtime dependencies, not asserted to be producer recomputation.

All graph Node.text values are empty in these inputs. search_text consequently
returns an empty list in both stores; meaningful BM25 retrieval is NOT_PROVEN.
GraphStore query/map execution is now verified in this scope, but Agent tool
wrappers, response rendering, LLM execution, portable delivery, full-corpus
citations, actual six-table real-data commit/export, complete producer execution
and durable run/state integration remain separate gates. There were no LLM
calls, real named data-version creation, production/peer writes or publication.

Evidence: ../NATIVE_GRAPHSTORE_HANDOFF.json and
../consumer_readback_slice_1/test_native_reader.py. The candidate runtime remains
byte-identical to54554aad1005a1a06e55297b189d97729734f028; this slice adds only
documentation and isolated verification artifacts. The prior232 combined and90
writer results remain historical evidence and were not rerun for this slice.
