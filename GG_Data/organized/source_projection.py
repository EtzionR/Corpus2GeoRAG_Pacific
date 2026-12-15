"""Explicit P05 table-boundary mappings, with absent values and raw evidence intact."""
import copy
import json

# These direct fields were observed in the frozen 347 original occurrence rows.
MENTION_FIELDS = dict(mention_id='occurrence_id', input_row_number='original_row_index',
    wiki_site='wiki_site', wiki_page_id='page_id', word='word', entity_group='entity_group',
    subtype='subtype', ner_score='score', start='start', end='end', Source='Source', Index='Index', Text='Text')
MENTION_OPTIONAL = ('entity_id', 'entity_type', 'page_id_source', 'page_resolution', 'assigned_id',
    'matched_stage', 'matched_name', 'match_score', 'raw_name_similarity', 'adjusted_similarity',
    'matching_penalties', 'type_metadata', 'attempts', 'unresolved_reason', 'date', 'resolution_run_id')
PAGE_FIELDS = ('language', 'title', 'url', 'requested_titles', 'wikidata_qid', 'about_entity_id',
    'revision_id', 'revision_timestamp', 'revision_url', 'counterpart_site', 'counterpart_page_id',
    'evidence_source', 'dump_date', 'links_updated', 'link_scope', 'lookup_evidence')


def project_units(sources, source_refs, page_rows=None, page_index_ref=None):
    """One physical-page row; every distinct unit/revision stays in reference_payload."""
    mentions, pages, seen = [], {}, set()
    for source, ref in zip(sources, source_refs):
        unit = source['unit']
        manifest = unit['manifest']
        decisions = {r['occurrence_id']: r for r in unit['decisions']}
        pending = {r['occurrence_id']: r for r in unit['pending_evidence']}
        for original in unit['occurrences']:
            oid = original['occurrence_id']
            if oid in seen:
                raise ValueError('Duplicate occurrence across supplied units; replacement must be explicit')
            seen.add(oid)
            row = {target: copy.deepcopy(original[field]) for target, field in MENTION_FIELDS.items() if field in original}
            row.update({key: copy.deepcopy(original[key]) for key in MENTION_OPTIONAL if key in original})
            entity_keys = ('entity_id', 'entity_type')
            if any(k in row for k in entity_keys) and (not all(k in row for k in entity_keys) or (row['entity_id'] is None) != (row['entity_type'] is None)):
                raise ValueError('Unproven half entity composite FK')
            row['raw'] = copy.deepcopy(original)
            row['resolution_evidence'] = dict(decision_version=unit['version'],
                decisions=[copy.deepcopy(decisions[oid])] if oid in decisions else [],
                pending_evidence=[copy.deepcopy(pending[oid])] if oid in pending else [])
            mentions.append(row)
        # Typed serialization prevents int page 4 from silently merging with string '4'.
        key = json.dumps([manifest['wiki_site'], manifest['page_id']], ensure_ascii=False, separators=(',', ':'))
        if key not in pages:
            pages[key] = dict(wiki_site=manifest['wiki_site'], wiki_page_id=manifest['page_id'], reference_payload=[])
        page = pages[key]
        # No implicit revision_id/language/title/URL derived from manifest or Source.
        page['reference_payload'].append(dict(unit=copy.deepcopy(ref), manifest=copy.deepcopy(manifest),
            source=copy.deepcopy(source['source']), decision_version=unit['version']))
        if page_rows is not None:
            matches = [record for record in page_rows if
                type(record.get('wiki_page_id')) is type(manifest['page_id']) and record.get('wiki_page_id') == manifest['page_id']
                and type(record.get('revision_id')) is type(manifest.get('processing_revision_id'))
                and record.get('revision_id') == manifest.get('processing_revision_id')
                and record.get('raw_sha256') == manifest['source_sha256'] and record.get('raw_path') == manifest['source_path']]
            titles = [record['title'] for record in matches if 'title' in record]
            if not matches or any(type(title) is not type(titles[0]) or title != titles[0] for title in titles):
                raise ValueError('Saved page index source/revision join missing or conflicting')
            if titles:
                if 'title' in page and (type(page['title']) is not type(titles[0]) or page['title'] != titles[0]):
                    raise ValueError('Saved page index titles conflict across revisions')
                page['title'] = copy.deepcopy(titles[0])
            page['reference_payload'].extend(dict(page_index=copy.deepcopy(page_index_ref), page_index_record=copy.deepcopy(record),
                revision_role='RETRIEVED_PROCESSING_REVISION_NOT_EXTRACTION') for record in matches)
    coverage = dict(all_fields_populated=False, source_unit_count=len(sources), mention_count=len(mentions), physical_page_count=len(pages),
        mentions={key: sum(key in row for row in mentions) for key in (*MENTION_FIELDS, *MENTION_OPTIONAL, 'raw')},
        wiki_pages={key: sum(key in row for row in pages.values()) for key in ('wiki_site','wiki_page_id',*PAGE_FIELDS,'reference_payload')},
        gaps=dict(entity_role='No QID role inferred from NER tag; retain decision QID/evidence separately',
            matching='Legacy similarity, stage, attempts and date columns have no frozen evidence mapping',
            page_metadata='Only exact saved-index titles are mapped when supplied; other page metadata remains unproven',
            revisions='Processing/support revisions stay explicit in reference_payload; extraction revision is not inferred'),
        source_scope='SUPPLIED_PINNED_UNITS_ONLY', completion_admitted=False)
    return dict(contract_id='geoai-p05-interface-1', source_units=copy.deepcopy(source_refs),
        mentions=mentions, wiki_pages=list(pages.values()), coverage=coverage)
