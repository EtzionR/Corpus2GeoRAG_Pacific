"""Offline DATE adapter; orchestration of other special-case processors is pending."""
from pathlib import Path
from functools import lru_cache
from support import approved_date
from support.artifact_io import read, write, pin, checked_path, content_hash
from support.p05_contract import validate_route_versions

SCOPE_FIELDS = ('input_sha256','wiki_site','page_id','support_revision_id','source_sha256','policy_version')


@lru_cache(maxsize=1)
def _registry(path,sha256):
    """Decode once per immutable source hash; each call still rechecks file bytes."""
    return read(dict(path=path,sha256=sha256))


def run_date_receipt(unit_ref, registry_ref, output_dir):
    """Execute the unchanged approved DATE kernel on one pinned sealed unit.

    Another occurrence's QID cannot supply a DATE identity. Raw mention text is
    never parsed. This bounded adapter writes local evidence and admits nothing.
    """
    unit = read(unit_ref)
    registry_path = checked_path(registry_ref)
    registry = _registry(str(registry_path),registry_ref['sha256'])
    validate_route_versions(unit, {}, {})
    scope = {key:unit['manifest'][key] for key in SCOPE_FIELDS}
    rows = sorted((r for r in unit['occurrences'] if r['entity_group']=='DATE'),key=lambda r:r['occurrence_id'])
    if len({r['occurrence_id'] for r in rows}) != len(rows):
        raise ValueError('Duplicate DATE occurrence ID')
    for row in rows:
        for key in ('page_id','processing_revision_id'):
            if row[key] != unit['manifest'][key]:
                raise ValueError('DATE source scope differs: '+key)
        if row['processing_revision_sha256'] != scope['source_sha256']:
            raise ValueError('DATE processing revision hash differs')
    outcomes = [approved_date.decide(row,unit['decisions'],unit['manifest'],registry['selected_references']) for row in rows]
    checked_path(unit_ref); checked_path(registry_ref)
    output = Path(output_dir)
    output.mkdir(parents=True,exist_ok=False)
    outcome_ref = write(output/'date_outcomes.json',outcomes)
    receipt = dict(route='date_route',status='COMPLETED_UNRESOLVED' if any(r['status']=='UNRESOLVED' for r in outcomes) else 'COMPLETED',
                   execution='EXECUTED',source_scope=scope,decision_version=unit['version'],
                   input_occurrences_sha256=content_hash(rows),outcomes=[{key:r[key] for key in ('occurrence_id','status','method','reason')} for r in outcomes],
                   processor=pin(approved_date.__file__),execution_adapter=pin(__file__),
                   artifacts=[outcome_ref,unit_ref,registry_ref],temporal_basis='STRUCTURED_QID_WIKIDATA',
                   raw_text_parsed=False,execution_scope='PINNED_SEALED_UNIT',
                   consumer_completion_admitted=False,publication=False)
    return write(output/'date_route.json',receipt)
