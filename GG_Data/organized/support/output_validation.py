"""Consumer QA and additive geometry; separate from stage execution evidence."""
import json
from pathlib import Path
import geopandas as gpd
from shapely.geometry import mapping, shape
from support.artifact_io import checked_path, sha256


def qa_model(bundle, geometry_ref):
    """Check six-table business keys, Event/LOC roles and geometry provenance.

    This is export QA, not a schema migrator: unknown/raw fields stay untouched.
    C's model writer still owns the full ERD and transactional integrity checks.
    """
    tables = bundle['tables']
    keys = dict(entities=('entity_id','type'),mentions=('mention_id',),
                wiki_pages=('wiki_site','wiki_page_id'),geography=('place_id',),
                events=('event_id',),relations=('observation_id',))
    for name, fields in keys.items():
        values = [tuple(row[k] for k in fields) for row in tables[name]]
        if len(values) != len(set(values)):
            raise ValueError('Duplicate '+name+' business key')
    typed = {(r['entity_id'],r['type']) for r in tables['entities']}
    if any((r['event_id'],'event') not in typed for r in tables['events']):
        raise ValueError('Event missing exact event-typed Entity')
    for row in tables['geography']:
        if (row['place_id'],'LOC') not in typed:
            raise ValueError('Geography missing exact LOC role')
        pointer = row.get('geometry_ref')
        if pointer is not None:
            if (not isinstance(pointer,dict) or set(pointer) != {'file','place_id','sha256'}
                    or pointer['place_id'] != row['place_id'] or pointer['sha256'] != geometry_ref['sha256']
                    or not isinstance(geometry_ref.get('path'),str)):
                raise ValueError('Geometry reference differs from pinned artifact')
            source_path = checked_path(geometry_ref).resolve()
            if (source_path.parent/pointer['file']).resolve() != source_path:
                raise ValueError('Geometry reference differs from pinned artifact')
    return dict(rows={k:len(v) for k,v in tables.items()}, consumer_completion_admitted=False)


def qa_consumer_geometry(projection, active_LOC, geometry_ref):
    """Verify explicit consumer pointers without rewriting the richer source model.

    Every active LOC sidecar must reference the exact exported file/place/hash;
    a valid inline shape cannot make a missing or broken model pointer acceptable.
    """
    rows = projection['geography']
    if len(rows) != len(set(active_LOC)) or {r['place_id'] for r in rows} != set(active_LOC):
        raise ValueError('Consumer geometry population differs')
    for row in rows:
        expected = dict(file='geometries.parquet',place_id=row['place_id'],sha256=geometry_ref['sha256'])
        if row.get('geometry_ref') != expected:
            raise ValueError('Consumer geometry pointer differs from pinned export')


def add_geometry(graph, geometry_ref, active_LOC):
    """Add exact GeoJSON from pinned EPSG:4326 WKB without changing other fields.

    Example: an ORG sharing a LOC QID does not receive the LOC geometry.
    """
    frame = gpd.read_parquet(checked_path(geometry_ref))
    if frame.crs is None or frame.crs.to_epsg() != 4326:
        raise ValueError('EPSG:4326 source required; no coordinate conversion')
    if frame.place_id.duplicated().any() or set(frame.place_id) != set(active_LOC):
        raise ValueError('Active geometry frontier differs')
    by_id = dict(zip(frame.place_id, frame.geometry))
    nodes = []
    for original in graph['nodes']:
        node = dict(original)
        if node['type'] == 'location':
            qid = node['wikidata_id']
            if node['id'] != qid+'::LOC' or qid not in by_id:
                raise ValueError('Active LOC has no verified geometry')
            geometry = by_id[qid]
            if geometry is None or geometry.is_empty or not geometry.is_valid:
                raise ValueError('Invalid or empty geometry')
            if node.get('geometry') is not None and shape(node['geometry']).wkb != geometry.wkb:
                raise ValueError('Existing inline geometry conflicts with verified source')
            node['geometry'] = json.loads(json.dumps(mapping(geometry), allow_nan=False))
            if shape(node['geometry']).wkb != geometry.wkb:
                raise ValueError('Geometry changed during JSON roundtrip')
        nodes.append(node)
    return dict(graph, nodes=nodes)


def qa_graph(graph, active_LOC, *, require_geometry=True):
    """Validate consumer IDs, endpoint existence and final LOC coverage.

    Both bare QID and exact typed endpoints are valid existing consumer forms.
    This check supplies no evidence of execution or final completion admission.
    """
    ids = [n['id'] for n in graph['nodes']]
    edge_ids = [e['id'] for e in graph['edges']]
    if len(ids) != len(set(ids)) or len(edge_ids) != len(set(edge_ids)):
        raise ValueError('Duplicate node or edge ID')
    endpoints = set(ids) | {n['wikidata_id'] for n in graph['nodes'] if n.get('wikidata_id')}
    if any(e[k] not in endpoints for e in graph['edges'] for k in ('source','target')):
        raise ValueError('Dangling edge endpoint')
    locations = [n for n in graph['nodes'] if n['type'] == 'location']
    if {n['wikidata_id'] for n in locations} != set(active_LOC):
        raise ValueError('Active LOC population differs')
    for node in locations:
        if require_geometry and node.get('geometry') is None:
            raise ValueError('Missing active LOC geometry')
        if node.get('geometry') is not None:
            geometry = shape(node['geometry'])
            if geometry.is_empty or not geometry.is_valid:
                raise ValueError('Invalid inline geometry')
    return dict(nodes=len(ids), edges=len(edge_ids), active_LOC=len(locations), consumer_completion_admitted=False)


def qa_created_files(root, receipt):
    """Read back every declared file and compare graph inline WKB with Parquet."""
    for relative, expected in receipt['outputs'].items():
        path = (root/relative).resolve()
        if not path.is_relative_to(root.resolve()) or sha256(path) != expected:
            raise ValueError('ARTIFACT_HASH_MISMATCH: '+relative)
    graph = json.loads((root/'graph.json').read_text(encoding='utf-8'))
    frame = gpd.read_parquet(root/'model/geometries.parquet')
    by_id = dict(zip(frame.place_id, frame.geometry))
    result = qa_graph(graph, receipt['active_LOC'])
    for node in graph['nodes']:
        if node['type'] == 'location' and shape(node['geometry']).wkb != by_id[node['wikidata_id']].wkb:
            raise ValueError('Inline geometry WKB differs from Parquet')
    return result
