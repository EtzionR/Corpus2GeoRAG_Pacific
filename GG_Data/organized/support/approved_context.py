"""Approved context validator only; extracted without changing its statements."""
import html,json

def decide(row,word,raw_source,scope):
    REV=scope["support_revision_id"];unit=scope;g={"members":[row]};usable=[];bad=[]
    def basis(m, word):
        text = m['prepared_text']
        a, b = (m['prepared_start'], m['prepared_end'])
        rs, re = (m.get('selected_raw_start'), m.get('selected_raw_end'))
        if isinstance(rs, int) and isinstance(re, int) and (raw_source[rs:re] == word):
            return 'DIRECT_RAW_MENTION_SPAN'
        try:
            segments = json.loads(m.get('prepared_provenance_json') or 'null')
        except (ValueError, TypeError):
            return None
        if isinstance(segments, list) and len(segments) == len(text) and all((isinstance(x, list) and len(x) == 2 for x in segments)):
            if html.unescape(''.join((raw_source[x:y] for x, y in segments[a:b]))) == word:
                return 'VERIFIED_PREPARED_CHARACTER_SOURCE_MAP'
        if isinstance(segments, list) and all((isinstance(x, list) and len(x) >= 5 for x in segments)):
            chars = []
            for j in range(a, b):
                seg = next((x for x in segments if x[0] <= j < x[1] and x[4] == 'linear'), None)
                if seg is None:
                    return None
                pos = seg[2] + j - seg[0]
                chars.append(raw_source[pos:pos + 1])
            if ''.join(chars) == word:
                return 'VERIFIED_PREPARED_LINEAR_SEGMENTS'
        return None
    for member in g['members']:
        text = member.get('prepared_text')
        start, end = (member.get('prepared_start'), member.get('prepared_end'))
        why = []
        if not isinstance(text, str) or not isinstance(start, int) or (not isinstance(end, int)) or (not 0 <= start < end <= len(text)) or (text[start:end] != word):
            why.append('PREPARED_SPAN_NOT_VERIFIED')
        if member.get('processing_revision_id') != REV or member.get('processing_revision_sha256') != unit['source_sha256']:
            why.append('PROCESSING_REVISION_MISMATCH')
        if member.get('processing_surface_status') not in {'VERIFIED_ORIGINAL_SPAN_ONLY', 'VERIFIED_EXPANDED_SOURCE_ANCHOR'}:
            why.append('UNAPPROVED_SURFACE_STATUS')
        support = basis(member, word) if not why else None
        if not support:
            why.append('RAW_OR_PREPARED_SOURCE_MAP_NOT_VERIFIED')
        if why:
            bad.append(dict(occurrence_id=member['occurrence_id'], reasons=why))
            continue
        left, right = (min(160, start), min(160, len(text) - end))
        usable.append((-(left + right), member['source_row_index'], member['occurrence_id'], member, left, right, support))
    return dict(occurrence_id=row["occurrence_id"],status="UNRESOLVED" if bad else "RESOLVED",method="PINNED_EXISTING_DATA_CONTEXT_VALIDATOR",reason=";".join(bad[0]["reasons"]) if bad else "VERIFIED_SOURCE_CONTEXT"),dict(original=row,group_name=word,repeated=bad,usable_source_context=bool(usable))
