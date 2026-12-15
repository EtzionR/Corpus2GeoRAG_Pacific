"""Bind newly produced model rows to preserved source tables and exact frontier."""
from collections import defaultdict
import csv
import gzip
import io
import json
from pathlib import Path

from integration import bind_source_units
from source_artifacts import artifact_ref,read_bytes,read_json,write_json
from support.citations import source_for_decision,deduplicate
from support.final_types import finalize_views


def citation_assignments(unit, event_outcomes, discovered_events, *, redirects=None):
    """Keep the CPU QID and attach an independently verified additional Event role.

    A MISC mention of a verified battle supports both role nodes of the same
    identity. Its raw mention and unknown source-model composite FK stay intact.
    """
    members={r['occurrence_id']:r for r in unit['occurrences']}
    assignments=[]
    for row in unit['decisions']:
        if row.get('qid'):
            assignments.append((row['occurrence_id'],row['qid']+'::'+members[row['occurrence_id']]['entity_group']))
            if row['qid'] in discovered_events:
                assignments.append((row['occurrence_id'],row['qid']+'::event'))
    assignments.extend((r['occurrence_id'],r['accepted_event_qids'][0]+'::event')
        for r in event_outcomes if r['status']=='RESOLVED')
    redirects=redirects or {}
    for before,after in redirects.items():
        if before.split('::')[0]!=after.split('::')[0] or before.endswith('::LOC') or after.endswith('::LOC'):
            raise ValueError('Final role redirects must preserve the same identity and never consume Place')
    return list(dict.fromkeys((oid,redirects.get(node,node)) for oid,node in assignments))


def prepare_components(frontier_ref,source_projection,native_ref,event_ref,ordinary_ref,special_ref,output):
    """Keep raw tables private and supply the explicit unchanged consumer rows.

    Unknown Mention fields remain absent. A count's supplied typed role is used
    only for citation placement, never to manufacture a source-model Entity FK.
    """
    native=read_json(native_ref);root=Path(native['graph']['path']).parent
    public={name:json.loads(gzip.decompress((root/'model'/(name+'.json.gz')).read_bytes()))
            for name in ['entities','events','relations','geography']}
    graph=read_json(native['graph']);population={r['id'] for r in graph['nodes']}
    selection=read_json(native['final_type_selection']) if native.get('final_type_selection') else {}
    redirects=selection.get('redirected_typed_ids',{})
    original=read_json(source_projection);citations=defaultdict(list);outside=[]
    hand=read_json(read_json(event_ref)['route']);event_rows=read_json(hand['artifacts']['per_unit'])
    event_normalized=read_json(hand['artifacts']['normalized'])
    discovered_events=set(event_normalized.get('event_discovery',{}).get('accepted',{}))
    event_by_unit={row['source_unit']['sha256']:row for row in event_rows}
    for ref in original['source_units']:
        prepared=read_json(ref);unit=prepared['unit'];members={r['occurrence_id']:r for r in unit['occurrences']}
        raw=read_bytes(prepared['source']).decode('utf-8')
        assignments=citation_assignments(unit,event_by_unit[prepared['unit_ref']['sha256']]['outcomes'],discovered_events,redirects=redirects)
        decisions={r['occurrence_id']:r for r in unit['decisions']}
        for oid,node in assignments:
            if node not in population:outside.append(dict(occurrence_id=oid,node_id=node,reason='OUTSIDE_EXPORTED_TYPED_POPULATION'));continue
            citations[node].append(source_for_decision(members[oid],unit['manifest'],raw,decisions.get(oid)))
    citations={key:deduplicate(value) for key,value in citations.items()}
    citation_report=write_json(output,'citation_scope.json',dict(source_units=len(original['source_units']),
        supplied_scope_only=True,outside_population=outside,unknown_revisions_preserved=True))
    ordinary=read_json(read_json(ordinary_ref)['relation_receipt'])
    ordinary_ids={row['observation_id'] for row in ordinary['projection']['relations']}
    event_relations=read_json(hand['artifacts']['relations'])
    def csv_rows(ref):return list(csv.DictReader(io.StringIO(read_bytes(ref).decode('utf-8-sig'))))
    frontier=read_json(frontier_ref)
    projection=dict(consumer_projection=public,metadata=graph['metadata'],mapping=csv_rows(frontier['mapping']),
        directions=csv_rows(frontier['directions']),active_views=finalize_views(ordinary['projection']['active_views'],redirects),
        active_LOC=sorted(r['entity_id'] for r in public['entities'] if r['type']=='LOC'),
        event_observation_ids=[r['observation_id'] for r in event_relations if r['observation_id'] not in ordinary_ids],
        citations_by_node=citations,special_cases=special_ref,citation_scope=citation_report)
    geometry=artifact_ref(root/'model/geometries.parquet')
    refs={'source_units':bind_source_units(source_projection,frontier_ref,output/'source')}
    for name,table,rows in [('counts','Entities',public['entities']),('events','Events',public['events']),
                            ('relations','Relations',public['relations']),('geography','Geography',public['geography']),
                            ('special_cases',None,None)]:
        value=dict(frontier_sha256=frontier_ref['sha256'],tables={} if table is None else {table:rows},native_producer=native_ref)
        if name=='geography':value['geometry']=geometry
        if name=='special_cases':value['consumer_export']=projection
        refs[name]=write_json(output,name+'.json',value)
    return refs
