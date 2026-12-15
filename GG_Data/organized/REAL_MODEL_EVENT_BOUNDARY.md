# Real-data transport and bounded Event reconstruction

This slice changes no pipeline runtime. It finishes two bounded checks and
stops further exploratory verification. Evidence is indexed in
`../REAL_MODEL_EVENT_HANDOFF.json`.

Seven memory-only cases loaded full original rows into the existing SQL schema:
3529 Entities,3431 Mentions,22 Wiki Pages,883 Geography,4 Events and731 Relations.
The existing physical SQL guard compared original values, types, key presence,
order and WKB. The graph reconstructed from SQL matched all3529 nodes/30809 edges
and the partial22-source citations. Missing source fields stayed missing; no
typed Mention FK, page title or extraction revision was invented. Unauthorized
correction and physical-column drift were rejected. The281202688-byte memory
database was discarded; model_meta/batch_journal stayed empty. It is a mixed
scope transport fixture, not a complete model or committed named dataset.

Seven separate Event cases executed the approved membership rule and current
native event_rows constructor for four already-retained IDs: Q1645012,Q362,
Q52418,Q713516. Independent pinned source caches supplied the raw input, using
the native compute's declared precedence. Full membership decisions, Entity
rows and Event rows matched the frozen Event outputs, including the explicit
reference_source assignment. Missing non-root source stayed unresolved; the
approved zero-hop Q362 exception retained its visible missing-source evidence;
substituted record identity was rejected. No new identity or completion receipt
was admitted. Occurrence routing, traversal, relation population and the full
Event producer were not executed.

Implemented in the isolated candidate: source/cleaning/matching and selected
counts adapters; the transactional six-table SQLite writer from explicitly
supplied projections; committed snapshot verification; file creation and QA.
This is not yet a connected end-to-end runner. complete_cases still raises
NotImplementedError, and durable run/state integration remains unfinished.

Before operational use: choose the data version and exact input scope; finish
the missing producer/orchestration and run/state connections; then perform one
frozen end-to-end acceptance run comparing intended original/candidate outputs,
model identity, unknown fields and geometry. Full source closure is still22 of
5747 units in these particular transport inputs. Unknown fields may stay unknown
when declared; this does not authorize manufactured values.

Defer extra exploratory cohorts, repeated permutations of already-covered
failures, broader search evaluation and performance tuning. Existing232+90
writer/integration and11 GraphStore results were not rerun here. No production,
peer workspace, user dataset, publication or LLM operation was changed.
