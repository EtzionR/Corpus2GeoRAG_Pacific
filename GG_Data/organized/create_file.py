"""Model projection, file writing and QA. No runtime state or stage producers."""
from support.graph_projection import build_graph
from support.citations import attach_sources
from support.active_scope import active_views
import gzip
import json
from pathlib import Path
import shutil
import tempfile
import zlib
from support.artifact_io import read, checked_path, write, sha256, pin
from support.output_validation import add_geometry, qa_model, qa_graph, qa_created_files, qa_consumer_geometry
from support.local_export import local_export_files, qa_local_export
from support.p05_contract import validate_model_envelope
from copy import deepcopy
from support.default_edges import iter_default_edges
from support import storage_json_v3 as stream_json


def consumer_tables(bundle):
    """Copy the explicit P05 consumer projection; raw model rows stay private.

    Source producers own names, aliases, eligibility and active-row selection.
    This adapter never reconstructs approved consumer values from rich rows.
    """
    projection = bundle.get('consumer_projection')
    if not isinstance(projection, dict) or set(projection) != {'entities','events','relations','geography'} or any(not isinstance(rows,list) for rows in projection.values()):
        raise ValueError('Explicit four-table consumer projection required')
    return deepcopy(projection)


def project_model(bundle):
    """Return the existing consumer graph from completed rows and active views.

    Example: one QID with LOC and ORG roles keeps two nodes; DATE stays model-only.
    Sources must supply already-scoped ordinary views and final active LOC IDs.
    """
    tables = consumer_tables(bundle)
    entities = tables['entities']
    graph, _ = build_graph(entities, tables['events'], tables['relations'],
                           bundle['mapping'], bundle['directions'], bundle['metadata'])
    event_ids = set(bundle['event_observation_ids'])
    event_views = [r for r in graph['edges'] if r['id'] in event_ids or r.get('source_edge_id') in event_ids]
    population = [dict(qid=r['entity_id'],entity_group=r['type']) for r in entities if r['type'] != 'DATE']
    views = active_views(bundle['active_views'],population)
    defaults = [r for r in views if r.get('kind') == 'CO_MENTIONED']
    graph['edges'] = [dict(r) for r in views if r.get('kind') != 'CO_MENTIONED']
    graph['edges'].extend(iter_default_edges(defaults))
    if {r['id'] for r in graph['edges']} & {r['id'] for r in event_views}:
        raise ValueError('Event directional view collides with ordinary edge')
    graph['edges'].extend(event_views)
    return attach_sources(graph, bundle['citations_by_node'])


def load_model(model_ref):
    """Read one pinned committed envelope; reject mixed version/batch/frontier.

    Database/schema writing belongs to update_data_model. The producer supplies
    the pinned consumer_export described in CONTRACT.md; this reader fills nothing.
    """
    for key in ('manifest','database','geometry','coverage'):
        checked_path(model_ref[key])
    manifest = read(model_ref['manifest'])
    path=checked_path(manifest['consumer_export'])
    with path.open('rb') as stream:bundle=stream_json.load(stream)
    checked_path(manifest['consumer_export'])
    validate_model_envelope(model_ref, manifest, bundle)
    if set(bundle['tables']) != {'entities','mentions','wiki_pages','events','relations','geography'}:
        raise ValueError('All six unchanged source tables required')
    if read(bundle['special_cases']).get('complete') is not True:
        raise ValueError('Incomplete special cases')
    qa_model(bundle, model_ref['geometry'])
    qa_consumer_geometry(consumer_tables(bundle),bundle['active_LOC'],model_ref['geometry'])
    return bundle


def _gzip_parts(rows):
    """Same Python 3.12 gzip bytes, without a complete JSON array byte buffer."""
    compressor=zlib.compressobj(9,zlib.DEFLATED,31)
    encoder=json.JSONEncoder(ensure_ascii=False,allow_nan=False)
    for token in encoder.iterencode(rows):
        for offset in range(0,len(token),8192):
            yield compressor.compress(token[offset:offset+8192].encode('utf-8'))
    yield compressor.flush()


def _write_json_gzip(path,rows):
    with Path(path).open('xb') as stream:
        for part in _gzip_parts(rows):stream.write(part)


def create_file(model_ref, output_dir):
    """Export one model version/batch to a new local directory and verify readback.

    Exact retries verify prior files and return the same batch. Staging is private;
    a failed attempt leaves no ready output. Only the caller admits completion.
    """
    output = Path(output_dir).resolve()
    bundle = load_model(model_ref)
    if output.exists():
        receipt = json.loads((output/'private/readback.json').read_text(encoding='utf-8'))
        if receipt['model_ref'] != model_ref:
            raise ValueError('Changed export cannot overwrite a generation')
        qa_created_files(output, receipt)
        qa_local_export(output)
        return pin(output/'private/readback.json')
    graph = add_geometry(project_model(bundle), model_ref['geometry'], bundle['active_LOC'])
    qa_graph(graph, bundle['active_LOC'])
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.'+output.name+'-pending-', dir=output.parent))
    (stage/'model').mkdir(); (stage/'private').mkdir()
    write(stage/'graph.json', graph)
    tables = bundle['tables']
    public = consumer_tables(bundle)
    population = [dict(qid=r['entity_id'],entity_group=r['type']) for r in public['entities'] if r['type'] != 'DATE']
    public['cooccurrence_support'] = [r for r in active_views(bundle['active_views'],population) if r.get('kind') == 'CO_MENTIONED']
    for name, rows in public.items():
        _write_json_gzip(stage/'model'/f'{name}.json.gz',rows)
    shutil.copyfile(checked_path(model_ref['geometry']), stage/'model/geometries.parquet')
    model_outputs = {p.name:sha256(p) for p in (stage/'model').iterdir()}
    version = {k:model_ref[k] for k in ('schema_version','data_version','batch_no','parent_batch_no','frontier_sha256')}
    write(stage/'model/manifest.json', dict(version, outputs=model_outputs))
    write(stage/'private/source_tables.json', tables)
    outputs = {p.relative_to(stage).as_posix():sha256(p) for p in stage.rglob('*') if p.is_file()}
    receipt = dict(version, status='PASS_LOCAL_CREATED_FILE_READBACK', model_ref=model_ref,
                   outputs=outputs, active_LOC=bundle['active_LOC'], readback_verified=True,
                   consumer_completion_admitted=False, publication=False,
                   manifest=dict(path=str(output/'model/manifest.json'),sha256=outputs['model/manifest.json']),
                   private_tables=dict(path=str(output/'private/source_tables.json'),sha256=outputs['private/source_tables.json']))
    qa_created_files(stage, receipt)
    qa_local_export(stage)
    # Output and QA are complete; only bundle is needed for the unchanged-model
    # comparison. Do not retain graph/public copies during the second load.
    del graph,public,tables,population,rows
    # Reverify every input after export. A changed source never gets a ready output.
    if load_model(model_ref) != bundle:
        raise ValueError('Model changed during export')
    write(stage/'private/readback.json', receipt)
    stage.rename(output)  # Exclusive directory rename; another writer cannot be overwritten.
    return pin(output/'private/readback.json')
