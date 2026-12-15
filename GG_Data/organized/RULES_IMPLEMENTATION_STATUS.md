# GeoAI production correction candidate

Status: The candidate is saved and inactive. The 521-page rerun has not started. Existing production still selects candidate_p05. Do not call this task complete.

## Implemented and reviewed

- A verified unique Wikipedia link on the same Daniel mention is exact before trigram, regardless of raw type.
- Fresh source-context decisions are reproduced before sealing. No prior CPU decisions are reused.
- Native source records are selected from fresh counts. DATE and the final model use the fresh registry and selected relation catalog.
- Entity-role merging and type selection occur only after GEO admission: retain Place independently; Event wins all other non-Place roles; otherwise ORG > PER > MISC > DATE.
- Citations and typed relation endpoints follow only same-QID non-Place redirects. Original source rows and types remain intact.
- DATE-only records remain in the model; graph projection excludes temporal-only nodes.
- A surviving Event retains its assertions when its raw LOC fails GEO. Excluded LOC nodes and geometry are not restored.
- Contradictory source evidence cannot re-enter Event name matching.
- An explicit components-ready checkpoint stops before the writer/export and still requires separate resource admission.

## Validation

Small native materializer and actual consumer readback passed: runs/native_small_0003/RESULT.json.
Actual materializer regression covers Event survival after LOC exclusion and the no-Event control. Its compact/Event admission boundaries use labeled fixtures; the downstream materializer, GEO filtering, graph, geometry writer and consumer readback are real.
Fresh-context and checkpoint tests passed after the final registry/catalog fix.
The final broad suite completed: 503 passed and 4 failed with FileNotFoundError for omitted historical context/RAM fixtures. Both actual materializer composition tests pass. Evidence is in runs/final_suite_0002; source hashes were unchanged during and after the run. Historical context and RAM evidence folders are not in this code-only candidate; do not weaken guards to hide their absence.
Final review found no remaining issue in the changed logic.

Real-example readback: runs/real_examples_0002/REPORT.json. This reuses the existing corrected export, not a fresh 521/GEO run:
- Midway becomes Event-only; June 4-7, 1942; location, participants and part-of remain.
- Tarawa becomes Event-only; November 20-23, 1943; part-of remains. Existing missing location and participant detail is not repaired by type selection.
- Hiroshima remains PER without Place/GEO in this slice.
- Existing neighboring geometries keep identical WKB and pass actual spatial queries.

## Blocked work

Space is insufficient. Recent free space is about C 17.1 GB and D 12.7 GB. The reviewed model-only requirement is C 15,251,238,662 and D 15,790,183,328 bytes. D therefore lacks about 3.13 GB before any fresh upstream work. Historical retained upstream output was 7,358,379,407 bytes. Adding that benchmark gives about 10.49 GB extra needed on D, but it is not an exact new-run admission bound. C and D cannot be pooled to satisfy per-volume guards. Temp is C; no alternate usable local volume was verified. G capacity is unavailable and file-intensive work is prohibited there.

After capacity is available, build a new upstream and model resource plan. The reviewed two-volume caller still needs adaptation for a new version and fresh component/runtime proofs. Do not run the old-version caller or direct writer for this corpus. Keep the RSS, RAM, heap, disk, journal and database caps unchanged.

NEXT_RUN_REQUIREMENTS.json records verified inputs and required stages. It is deliberately not an executable plan.

## Preservation and planning

Prior inputs, models and exports remain in place. The raw PART_OF parquet SHA256 is unchanged: d85fd8896d119b75487c198ffc66d8d94336af1546c7f1a639786f3819b55cf8.
No deletion, file move, package installation, guard reduction, permission change or external publication occurred.
No coordinate-derived Place-production policy was added; retaining an admitted Place is implemented, but creating one for an entity that lacks GEO admission is separate.

Ponytail full and Superpowers were used. Epoch runtime is unavailable; estimates remain provisional manual estimates. Owner approved the 60-120 minute production task and trying another drive. Active work, approval waits and connection waits were not mechanically measured.
Backup status: Unprotected. This code-only candidate has not been committed or pushed.
