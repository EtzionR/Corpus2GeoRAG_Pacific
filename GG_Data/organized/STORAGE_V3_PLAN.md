# Bounded journal v3 — isolated review candidate

Goal: store the reduced model already prepared in replay_0008 without a single >=1 GB SQLite journal value. This phase builds/tests code only; no real model population, CPU, full corpus, deployment, cleanup or guard reduction.

Decision: new explicit SQLite storage version 3; independently compressed bounded canonical UTF-8 chunks inside one full-snapshot transaction. One chunk never means one model batch. Keep the six business-table schema/version and IDs. Read legacy v1; reject v2/inline downgrade and silent migration. A compressed single BLOB was rejected because incompressible/scalar payloads can still exceed the value cap.

Trust: mutable journal root/chunk hashes are integrity checks, not authorization. A separate immutable request commitment pins source refs, code/schema refs, identity, expected canonical payload digest and coverage. Re-derive the prepared projection from those pinned inputs; validate a completed prior immutable snapshot before delta/correction authorization. Replay additionally compares the caller's fresh preparation. Missing/mismatched custody fails before working-store mutation. Trust still requires caller-pinned source/result refs and preserved code; this is not protection against an attacker replacing every trusted input and trust anchor.

Reader: match exact schema/user_version/marker/manifest format. Query SQLite type/length/ordinal metadata before fetching any BLOB; bound compressed and decompressed chunk sizes, order/count/total/digests and trailing data. UTF-8/scalars may cross chunks. Business rows exceeding SQLite per-row limits must fail before mutation. No giant-fixture allocations.

Memory: stream canonical encoding, hashing, journal parsing and export bytes. The existing business preparation, table lists and JSON scalar construction still materialize values; document measured RSS and remaining limits. No claim of unbounded streaming scalability.

Tasks:
1. Pin this code-only baseline; tests for codec legacy/roundtrip/scalar/size and format tampering, then implement codec + versioned schema.
2. Tests reproducing mutable-journal correction/recovery attacks; implement independent source commitments, strict snapshot binding and replay validation.
3. Integrate bounded journal and streaming output; test correction/parent conflicts, partial-write/commit/export failures and recoveries, order/completeness and legacy behavior.
4. Run focused existing storage/consumer checks; prepare a reproducible diff and frozen candidate for independent review.
5. Measure small-fixture final/peak allocated bytes, SQLite rollback/staging/snapshots/exports and RSS at multiple modest sizes. Initial incremental disk budget <=250 MB. Count real saved-input serialization without DB writes only if needed for justified capacity bounds. Keep the existing real-run guard unchanged; estimate is not permission to lower it.

Before real population: independent review accepted, verified source pins, measured/bounded first-batch disk+RAM and sufficient reserve; only then resume from saved components. New storage commits remain prohibited during this phase except named synthetic test fixtures.
