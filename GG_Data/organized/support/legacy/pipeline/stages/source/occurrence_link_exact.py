"""Pure, fail-closed exact evidence from a single revision-bound wikilink.

No fetching, canonical writes, label/alias matching, or historical-QID claim.
The supplied ledger is pinned by the source bridge; title assertions retain their
own current/cache temporal basis, distinct from the source processing revision.
"""
from copy import deepcopy
import hashlib
import html
import re
from urllib.parse import unquote

from pipeline.shared.pilot.GG_Data.entity_resolution.hundred_page_pilot.collect_entities import raw_links, LINK, PROTECTED

SCOPE = ('wiki_site', 'page_id', 'processing_revision_id', 'source_sha256')
VERIFIED_QID_STATUSES = {'CACHED_EXACT_ENWIKI_SITELINK', 'CURRENT_EXPLICIT_WIKIPEDIA_QID'}
LINK_FIELDS = ('target_title', 'anchor_text', 'anchor_start', 'anchor_end', 'raw_start', 'raw_end', 'link_origin')


def resolve_occurrence_links(unit, members, ledger, raw_bytes):
    """Return occurrence-keyed EXACT, FALLBACK, PENDING, or UNLINKED evidence.

    A selected raw span must equal the entire literal display anchor, not merely
    overlap it or share its name. Ledger omissions never become negative evidence.
    """
    raw = raw_bytes.decode('utf8')
    actual_hash = hashlib.sha256(raw_bytes).hexdigest()
    links = {(link['raw_start'], link['raw_end']):link for link in raw_links(raw)}
    # The retained collector omits same-page links. Keep their literal positions
    # so a section target cannot silently become an unlinked fuzzy occurrence.
    masked = PROTECTED.sub(lambda match: ' ' * len(match.group()), raw)
    literals = [(match.start(), match.end()) for match in LINK.finditer(masked)]
    targets = ledger.get('all_raw_targets_with_inclusion_evidence', [])
    ledger_scope = ledger.get('source_unit', {})
    indexed = {}
    for target in targets:
        for link in target.get('source_links', []):
            indexed.setdefault((link.get('raw_start'), link.get('raw_end')), []).append((target, link))
    active = {row['qid']: row for row in ledger.get('active_cached_candidates', [])}
    output = {}
    for member in members:
        oid = member['occurrence_id']
        if oid in output:
            raise ValueError('Duplicate source occurrence')
        left, right = member.get('selected_raw_start'), member.get('selected_raw_end')
        evidence = dict(method='VERIFIED_OCCURRENCE_WIKIPEDIA_LINK_EXACT',
            **{key: unit.get(key) for key in SCOPE}, occurrence_id=oid,
            source_row_index=member.get('source_row_index'), raw_span=[left, right],
            source_temporal_basis='VERIFIED_PROCESSING_REVISION_NOT_EXTRACTION_REVISION',
            canonical_state_not_written=True)
        record = dict(status='UNLINKED', qid=None, reasons=[], evidence=evidence)
        output[oid] = record

        def hold(reason):
            record['status'] = 'PENDING'
            record['reasons'].append(reason)

        if actual_hash != unit.get('source_sha256'):
            hold('SOURCE_LINK_SOURCE_HASH_MISMATCH')
            continue
        member_scope = dict(member, source_sha256=member.get('processing_revision_sha256'))
        if (any(unit.get(key) is None or ledger_scope.get(key) != unit[key]
                or member_scope.get(key) != unit[key] for key in SCOPE)
                or member.get('revision_id', unit['processing_revision_id']) != unit['processing_revision_id']
                or unit.get('wiki_site') != 'enwiki'):
            hold('SOURCE_LINK_SCOPE_MISMATCH')
            continue
        original = member.get('word_original', member.get('word'))
        if (type(left) is not int or type(right) is not int or not 0 <= left < right <= len(raw)
                or member.get('source_position_role') != 'VERIFIED_ORIGINAL_CONTAINING_PLACEMENT'
                or raw[left:right] != original):
            hold('SOURCE_LINK_RAW_SPAN_UNVERIFIED')
            continue
        overlaps = [(start, end) for start, end in literals if start < right and left < end]
        if not overlaps:
            continue
        evidence['overlapping_raw_links'] = deepcopy(overlaps)
        if len(overlaps) != 1:
            hold('SOURCE_LINK_AMBIGUOUS_ANCHOR')
            continue
        start, end = overlaps[0]
        evidence['raw_link'] = raw[start:end]
        target_markup = evidence['raw_link'][2:-2].partition('|')[0]
        if '#' in html.unescape(unquote(target_markup)):
            hold('SOURCE_LINK_SECTION_TARGET_REVIEW')
            continue
        link = links.get((start, end))
        if link is None:
            hold('SOURCE_LINK_UNPARSED_TARGET')
            continue
        evidence.update(target_title=link['target_title'], link=deepcopy(link))
        if (left, right) != (link['anchor_start'], link['anchor_end']):
            hold('SOURCE_LINK_PARTIAL_OVERLAP')
            continue
        records = indexed.get((link['raw_start'], link['raw_end']), [])
        if not records:
            hold('SOURCE_LINK_LEDGER_MISSING')
            continue
        evidence['ledger_links'] = deepcopy([row for _, row in records])
        if (len(records) != 1 or any(row.get(k) != link[k] for _, row in records for k in LINK_FIELDS)
                or records[0][0].get('target_title') != link['target_title']):
            hold('SOURCE_LINK_LEDGER_CONFLICT')
            continue
        target, supplied_link = records[0]
        assertions = target.get('cached_title_assertions', [])
        evidence['title_assertions'] = deepcopy(assertions)
        evidence['candidate_qids'] = deepcopy(target.get('candidate_qids', []))
        if (target.get('included_from_relevant_component') is not True
                or supplied_link.get('component', {}).get('status') != 'IN'):
            hold('SOURCE_LINK_COMPONENT_NOT_APPROVED')
            continue
        candidates = target.get('candidate_qids', [])
        malformed = not isinstance(candidates, list) or not isinstance(assertions, list)
        if not malformed:
            malformed = any(not isinstance(qid, str) for qid in candidates)
            for row in assertions:
                if not isinstance(row, dict) or not isinstance(row.get('assertion'), dict):
                    malformed = True
                    break
                assertion = row['assertion']
                if any(assertion.get(key) is not None and not isinstance(assertion[key], str)
                       for key in ('qid', 'verified_qid', 'qid_status', 'canonical_target_title')):
                    malformed = True
                chain = assertion.get('redirect_chain')
                if chain is not None and (not isinstance(chain, list) or any(not isinstance(r, dict) for r in chain)):
                    malformed = True
        if malformed:
            hold('SOURCE_LINK_QID_EVIDENCE_MALFORMED')
            continue
        if any(row.get('assertion', {}).get('target_title') != link['target_title'] for row in assertions):
            hold('SOURCE_LINK_TITLE_EVIDENCE_CONFLICT')
            continue
        candidate_qids = set(target.get('candidate_qids', []))
        claimed = {row.get('assertion', {}).get('qid') for row in assertions}
        verified_claims = {row['assertion']['verified_qid'] for row in assertions
                           if row.get('assertion', {}).get('verified_qid')}
        qids = (candidate_qids | claimed | verified_claims) - {None, ''}
        if target.get('mapping_conflict') or len(qids) > 1:
            hold('SOURCE_LINK_QID_CONFLICT')
            continue
        # Absence permits fallback, but cannot hide a separate mapping problem.
        missing_statuses = {'NO_QID', 'QID_LOOKUP_UNAVAILABLE', 'MISSING_OR_INVALID_PAGE'}
        if (any(not re.fullmatch(r'Q[1-9][0-9]*', qid) or qid not in active for qid in qids)
                or any(row['assertion'].get('qid_status') not in VERIFIED_QID_STATUSES
                       and not (not row['assertion'].get('qid')
                                and row['assertion'].get('qid_status') in missing_statuses)
                       or any('tofragment' in redirect for redirect in row['assertion'].get('redirect_chain', []) or [])
                       for row in assertions)):
            hold('SOURCE_LINK_QID_UNVERIFIED')
            continue
        if any(row['assertion'].get('canonical_target_title') not in (None, link['target_title'])
               and not row['assertion'].get('redirect_chain') for row in assertions):
            hold('SOURCE_LINK_REDIRECT_EVIDENCE_MISSING')
            continue
        if any('Q4167410' in (row.get('assertion', {}).get('native_types') or [])
               for qid in qids for row in active[qid].get('cached_metadata', [])):
            hold('SOURCE_LINK_DISAMBIGUATION_REVIEW')
            continue
        if not qids or not candidate_qids or not assertions:
            # Missing identity evidence is not a veto on the existing matcher.
            # The verified source link and its absence reason remain auditable.
            record.update(status='FALLBACK', reasons=['SOURCE_LINK_QID_MISSING'])
            continue
        qid = next(iter(qids))
        if candidate_qids != {qid} or claimed != {qid}:
            hold('SOURCE_LINK_QID_UNVERIFIED')
            continue
        record.update(status='EXACT', qid=qid)
    return output
