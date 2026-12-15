# C2 admitted-commit bridge and remaining equivalence gates

`matching.prepare_c2_matching(commit_ref, frontier_ref, output_dir)` imports one
already admitted C2v3 CPU commit. It does not build a new candidate inventory,
replace a unit, write a dataset, execute special cases or admit completion.

The selected immutable frontier must identify the exact commit/evidence hash,
six-field scope and canonical active head. Pending/active raw rows, all source
pins, policy hashes and explicit correction descriptor must agree. The copied
source-only correction verifier is byte-pinned to45577487... and rechecks same-
source corrections idempotently. Its assertions require normal Python mode;
optimized assertion-disabled execution fails closed. No old scorer decisions
are imported as a learned seed.

The first13 admitted units use a legacy `unit_result.json` and one shared
counts snapshot rather than individual canonical commit receipts. For these
three observed legacy statuses, the bridge selects by the sealed six-field
scope, checks its exact content head in the selected immutable frontier, then
checks the same scope/version/content hash exactly once in the frontier-pinned
shared snapshot. A result status alone proves nothing. The actual result and
shared evidence references remain explicit in the output; missing source/head
fields are not fabricated. CPU source/policy/pool replay checks stay identical.

The existing local matching kernel replays the declared pool. Complete saved
group scores, occurrence outcomes and the exact decision patch must agree,
including the protected exact records and the decisions in the sealed unit.
Output carries the exact active unit/decision/input hash required by route v2.
Context aliases use precisely the current pinned route processor's mapping;
original reasons stay intact with a separate explicit alias proof.

Evidence outside this code checkout is indexed in `../C2_WIDER_HANDOFF.json`.
The fixed cohort was frozen before replay: all first13 legacy units plus modern
indices13,14,15,100,546,652,1000,2588,5746. All22 units (3431 rows) passed exact
replay/source/active-head checks and persisted native routing-row comparison.
Legacy units account for2313 rows; modern units1118. This includes Japan14 held
pending, unit3's25 protected exact records,32 eligible-top ties, and248 hold
memberships. Two holds overlap protected exact records; the original policy
explicitly gives protected exact priority, and both unchanged identities remain.
The cohort has no empty or incomplete entity pools; these cases remain bounded
fixture evidence only. No all5747 or end-to-end proof is inferred from samples.

| Gate | Current scope/result | Required before full equivalence |
|---|---|---|
| Frozen inputs/policy | Exact commit/frontier and input hashes for selected C2 units | Owner-selected complete cohort and declared dependency closure |
| Source/cleaning | Earlier347 cleaning proof; fixed22 source projection3431 Mentions/22 Wiki Pages preserves all raw fields/types/IDs, see SOURCE_CITATIONS22.md | Full-corpus source/cleaning and same-cohort six-table reconciliation; never merge differently scoped proof claims |
| Matching | Tiny goldens, real121 prepared transport and fixed22/3431 C2 rows including ties/holds | Real empty/incomplete candidate inventory and broader conflict/cohort coverage; fresh candidate construction proof |
| Corrections | Legacy first13, Japan14, protected25, protected/hold overlaps; real pending-to-C2 lineage and selected-cohort count replay | Complete-corpus correction dependencies, durable admission and downstream replacement proof |
| Required routes | All3431 input rows match native audit; original526 DATE/59 context/48 Event execution receipts verified for fixed22; missing-Event negative stays NOT_RUN | Candidate processor orchestration and stage/output equivalence; see NATIVE_ROUTE_EVIDENCE.md |
| Counts/relations/geometry | Native13 count equality, selected22 counts, generated withdrawal0.5->1.0; see COUNTS_EQUIVALENCE_GATES.md | Complete-frontier denominator reconciliation and native relation/geometry recomputation on identical inputs |
| Model/export | Synthetic batches; frozen5747 graph/WKB equality; selected22 adds986 citation records with native Source/Node schema readback | Complete six-table/producer/committed-export/full-corpus citation and portable equivalence; selected22 citations remain partial |
| Completion/package | Every new completion/publication flag remains false | Single writer/ordered state/admission, sanitized portable runtime readback and separate activation decision |

Unknown source columns remain absent; cached evidence is retained rather than
turned into an entity role, legacy score or extraction revision. This runtime
adapter reads explicit external data refs, never imports the original checkout's
producer modules. Fresh ingestion/candidate construction remains separate.
