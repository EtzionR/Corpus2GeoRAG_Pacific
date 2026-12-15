# Selected-cohort counts and correction equivalence

`counts.py` is a bounded adapter. It does not run a producer, admit a canonical
decision, create a named dataset, publish an output or claim downstream completion.

- `prepare_counts(unit_refs, frontier_ref, output_dir)` binds every selected
  sealed unit to its exact six-field scope and canonical active head in the
  pinned immutable CPU frontier, verifies source bytes, then rebuilds counts.
  Duplicate/missing scopes and stale heads fail before output. The result labels
  `DECLARED_COHORT_ONLY`, selected/frontier unit counts, `complete_frontier`, and
  `consumer_completion_admitted=False`.
- `refresh_counts(state, handoff, source_bytes, previous, history)` operates only
  on caller-owned memory. The original replacement hook validates prior versions,
  preserves source/members, rejects stale restoration and exact-version mutation,
  and commits memory only after successful full reference recomputation. Replay
  does not append history. This is not a durable cross-stage transaction.
- `require_current(receipt, state)` rederives the complete expected count
  projection from active contributions. A changed and rehashed projection or a
  false consumer-export flag is rejected. The copied original hook's self-digest
  check alone is insufficient for this boundary, so the adapter adds this guard.

Adapter boundary comparisons preserve JSON numeric/boolean types. Python's
`1.0 == True` must not authorize an exact replay, a changed source member or
manifest in a replacement, or a changed receipt's decision binding. These values
are compared canonically before calling the unchanged original hook. Pair mode
requires an actual boolean; the declared active-unit count must canonically equal
the integer number of frontier entries. Regression fixtures check rejection before
any state/history mutation, including rehashed pair strengths.

`support/reference_counts.py` contains11 original pure function bodies, copied
from five hash-pinned source files. Only CRLF line endings are normalized to LF.
The manifest records full original file and normalized function hashes; tests
verify the copied module and every function. Original CLI/self-check code, path
configuration, producer imports and filesystem writers are excluded.

Original-row deduplication across revisions, unresolved identity/type conflicts,
explicit NONE vs pending, typed counts and physical-page denominators are
unchanged. Pair expansion is optional and off for real-cohort checks because its
all-pairs output is quadratic. The generated two-page withdrawal regression
executes the exact original pair reducer: removing Q1/page2 changes Q1->Q2 from
0.5 to1.0 even though the shared page itself does not change.

## Evidence and its limits

- All13 legacy active units /2313 original rows produce a count object exactly
  equal to their pinned native `counts_snapshot.json`, including the complete
  selected frontier, identity/typed counts, pending/unmatched/conflict counters
  and physical pages.
- The original pending seals and actual declared C2 prior/version links were
  replayed for all13 units in owned memory. Initial2313 pending records become
  the same native13 count object;1040 occurrences count as identities. Replaying
  every active version leaves the receipt/history unchanged, and restoring an
  old pending version is rejected. No real decision or source value is invented.
- The fixed22-unit cohort /3431 rows also has an explicit partial-cohort count
  output. It does not have a separate saved native22 count snapshot; its matching
  outputs were independently compared to native routing rows in the prior slice.
- Generated tests cover the withdrawal denominator, cross-revision disagreement,
  rollback on callback failure, stale/rehashed count rejection, mode consistency,
  and snapshot/source custody. Generated withdrawal is not a real-world correction
  authorization or a claim that real downstream relations were rebuilt.

The parent `COUNTS_CORRECTION_HANDOFF.json` indexes exact test/report references.
The selected13/22 views are partial relative to the frozen5747-unit frontier.
They must not replace complete-corpus denominators in a real model or export.

Still required: complete-frontier count reconciliation, actual DATE/context/Event
execution on the same cohort, native relation/relevance and geometry adapters,
same-cohort six-table model/citations/WKB/export comparisons, durable run/state
and single-writer recovery, portable delivery/readback and a separate activation
decision. The real data-version name remains unchosen and31 source fields remain
unknown/unpopulated. Nothing in this slice fills them.
