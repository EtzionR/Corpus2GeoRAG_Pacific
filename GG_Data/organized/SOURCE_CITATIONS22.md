# Selected22 source tables and partial citation boundary

The candidate source preparation and table-projection APIs ran on the fixed22
active sealed units. All3431 Mention rows and22 physical Wiki Pages preserve
original raw values, types and IDs. Direct/optional mappings preserve key absence;
NER tags and decision QIDs do not invent entity composite foreign keys. No page
index was supplied, so titles and other unproven Wiki Page metadata remain
absent. Extraction revisions are never inferred from processing revisions.
This is a source projection artifact, not a committed
six-table model, real named dataset or new batch.

Three new regressions reproduced a source-boundary defect: Python structural
equality could accept a changed score, manifest count or decision-evidence value
when1.0/1 was replaced byTrue in a rehashed source envelope. The adapter now
compares the embedded unit canonically against its pinned original before any
projection output. Coverage scope is generically `SUPPLIED_PINNED_UNITS_ONLY`,
without a hardcoded earlier935 cohort number. The combined208-test suite passed.

The same source cohort was used for citation verification against the original
hash-pinned exporter. Its four pure function bodies match the candidate's ASTs;
source derivation on all3431 raw occurrences, deduplication, reversed input order
and additive node augmentation agree. Ordinary assignments come from the pinned
active unit; separate Event assignments come from existing source-bound native
per-unit outputs. No Event identity or producer execution is inferred anew.

The reference graph is the separately verified5747-unit consumer graph. This
is explicitly partial22-source annotation on that graph, not full-corpus
citation coverage. Of1461 ordinary plus48 Event assignments,522 target typed
nodes outside that exported population and stay in a ledger. No node is invented
to absorb them. The987 attached occurrence supports become986 source records
on327 nodes; deduplication retains all supporting occurrence IDs.3202 graph
nodes have no citation from this selected cohort. There are0 missing citations
among the selected assignments whose typed nodes are in the graph.

Of987 attached supports,966 processing anchors and963 full retained quote spans
are proven at the processing revision. The remaining quote spans stay null;
all987 extraction revisions remain unknown and0 original extraction positions
are proven. One representative placement is explicitly labelled. Retained Text
is verbatim stored evidence and is never rewritten into a claimed original quote.
Only node.sources changes; graph identities, names, other node fields and edges
remain unchanged.

The actual native consumer's Source/Node schema definitions were extracted from
its pinned reader module and executed without importing the full reader/Agent.
All3529 nodes and986 source records validate and preserve all supplied fields
and types on roundtrip. A missing required Source.page is rejected. This is
schema readback, not full GraphStore, Agent search, answer rendering or portable
package execution. Exact references are in `../SOURCE_CITATIONS22_HANDOFF.json`.

Still pending: full-corpus citations, same-cohort source-to-six-table writer
reconciliation, producer execution, committed export, durable run/state and
portable readback. No production/canonical/dataset/publication state was changed.
