# Retained helpers

The runtime imports local files only. Frozen definitions retain their original text so extraction does not change policy; source/copy hashes and original locators are recorded in `fixtures/index.json`. The following documentation supplements original comments/docstrings.

| Helper | Inputs ג†’ output and reason | Example |
|---|---|---|
| graph_node_id | existing ID + type ג†’ original typed identity | Q1 + LOC ג†’ Q1::LOC; same QID ORG remains separate |
| endpoint_index | nodes + QID edges ג†’ all typed candidates per QID, without expanding assertions | Q1 edge sees both Q1::LOC and Q1::ORG |
| date_parts | native signed timestamp ג†’ sortable integer tuple, or original SourceException | +1890-00-00T00:00:00Z preserves partial month/day |
| SourceException | reason + source case ג†’ original ValueError subtype | malformed native date is rejected, never repaired |
| event_date_attributes | original Event date lists ג†’ approved selected scalar attributes | multiple bounded points keep bounds and omit scalar point |
| build_graph | completed rows + catalogs + metadata ג†’ graph and serialization report | one native assertion gets its approved reverse view |
| active_views | existing relation views + typed population ג†’ current permitted endpoints | OUTSIDE LOC view removed; same-QID ORG view can stay |
| digest | JSON evidence ג†’ original canonical SHA-256 | exact citation evidence gets stable dedup key |
| source_for | occurrence + source manifest + raw text ג†’ retained citation and honest position proof | processing revision never becomes extraction revision |
| deduplicate | citation records ג†’ distinct position records with all occurrence IDs | identical evidence one/two keeps occurrence_ids=[one,two] |
| attach_sources | graph + per-node verified citations ג†’ additive copied graph | edges and other node fields stay unchanged |

Original `build_graph` is longer than the plan's approximate 180-line target (its policy checks and catalog logic are retained). It is deliberately not split during this extraction. All new runtime modules are under 180 lines and their helpers document purpose and input/output. Further legacy splitting needs another strict golden comparison.

`artifact_io` supplies only hash-checked local JSON I/O; it can be replaced by I's frozen `common.py`. `output_validation` supplies export QA, separate from special-case execution. `local_export` supplies the local artifact allowlist, without delivery or publication. The existing portable public contract is separately captured in fixtures/delivery_contract.json.

P05 adds three local, source-pinned helpers: `p05_contract` retains the owner's exact version and decision-version guards; `required_routes` retains the original DATE/Event/context obligation rules; `approved_date.decide` retains the approved same-occurrence QID/native-source adjudication. The adapters add no new DATE interpretation. Copies and original-source lineage are recorded in fixtures/p05_lineage.json and fixtures/route_lineage.json; selected AST equality is independently recorded in evidence/p05-source-audit.json. Runtime never imports the original checkout.
