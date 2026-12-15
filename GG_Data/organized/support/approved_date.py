"""Exact approved definitions; provenance: fixtures/route_lineage.json."""


METHOD = "APPROVED_STRUCTURED_QID_ONLY_DATE_CHECK_V1"

def decide(row, decisions, scope, registry):
    """Missing same-scope identity is terminal unresolved, never another entity's dates."""
    oid = row["occurrence_id"]
    matching = [d for d in decisions if d["occurrence_id"] == oid and d.get("qid")]
    qids = sorted({d["qid"] for d in matching})
    result = {"occurrence_id": oid, "status": "UNRESOLVED", "method": METHOD,
              "reason": "NO_SAME_PAGE_REVISION_RESOLVED_QID", "qid": None,
              "original_occurrence": row, "page_id": scope["page_id"],
              "processing_revision_id": scope["processing_revision_id"],
              "evidence": {"accepted_qids_for_occurrence": qids, "raw_text_parsed": False,
                 "structured_time_lookup": "NOT_APPLICABLE_WITHOUT_RESOLVED_QID",
                 "classification": "NOT_APPLICABLE_WITHOUT_RESOLVED_QID"}}
    if not qids: return result
    if len(qids) != 1:
        result["reason"] = "CONFLICTING_SAME_SCOPE_QID_DECISIONS"
        return result
    qid = qids[0]
    result["qid"] = qid
    ref = registry.get(qid)
    if ref is None:
        result["reason"] = "MISSING_NATIVE_RECORD_FOR_RESOLVED_QID"
        return result
    native = ref["envelope"]["entity"]
    if native.get("id") != qid or ref["envelope"].get("requested_qid") != qid:
        raise ValueError("NATIVE_QID_MISMATCH")
    result["evidence"].update(structured_time_lookup="NATIVE_RECORD_INSPECTED",
        classification="UNKNOWN_NO_APPROVED_DATE_OR_PERIOD_CLASSIFICATION_BINDING",
        native_revision=native.get("lastrevid"), native_type_statements=native.get("claims",{}).get("P31",[]),
        native_time_statements={k:v for k,v in native.get("claims",{}).items()
          if any(s.get("mainsnak",{}).get("datatype")=="time" for s in v)}, provenance=ref.get("provenance"))
    result["reason"] = "UNKNOWN_APPROVED_TEMPORAL_CLASSIFICATION"
    return result
