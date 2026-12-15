"""Actual versioned count/relation/identity frontier -> fresh proposed component receipt.
Run python -B materialize_components.py for the existing verified baseline check.
"""
from pipeline.paths import code_path, config_path, consumer_path, resource_path
from support.default_edges import iter_default_edges
import hashlib,json,sys
from pathlib import Path
HERE=resource_path('incremental', 'publisher_direct_20261101/private_exception_v2_0001')
PUBLISHER=resource_path('incremental', 'publisher_direct_20261101')
ROOT=resource_path('incremental', '.')
pass
from pipeline.stages.state.decision_revision_hook import decision_binding, require_current, content_hash
from pipeline.stages.export.publisher_refresh import validate_geometry_scope
NAME_HELPER_PATH=code_path('D:\\Projects\\GeoAI-incremental-dev-20261101\\pair_relations_direct_20261101\\registry_completion_0001\\registry_completion.py')
pass
from pipeline.stages.relations.registry_completion import choose_name

def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
from pipeline.stages.export.exception_io_v2 import read_json, write_private_summary
def read(path):return read_json(path)
NAME_HELPER_SHA256=sha(NAME_HELPER_PATH)

def materialize_components(output_dir, *, identity_state=None, count_receipt, relation_receipt,
                           geometry_receipt, native_registry, source_receipts, consumer_root,
                           event_route=None, approved_event_selection=None, event_route_test_only=False,
                           approved_mask_result=None, compact_frontier=None):
    """Consume current actual projections, never an old consumer receipt as frontier proof.

    geometry_receipt uses the same decision_binding/projection/projection_sha256
    wrapper as count/relation receipts; see GEO_INPUT_INTERFACE.txt.
    """
    import csv,gzip,shutil,subprocess
    from pipeline.stages.state.real_counts_revision import recompute_counts
    if sha(NAME_HELPER_PATH)!=NAME_HELPER_SHA256:raise ValueError('Native name helper changed since loading')
    from pipeline.shared.main.GG_Data.pipeline.graph_export import build_graph
    output=Path(output_dir).resolve()
    if not output.is_relative_to(PUBLISHER.resolve()) or output.exists():raise ValueError('Use a new owned output directory')
    # The existing reducer verifies all closed units, including explicitly pending source units.
    compact=None;compact_pins={}
    if compact_frontier is None:
        require_current(count_receipt,identity_state)
        current_binding=decision_binding(identity_state)
    else:
        if identity_state is not None:raise ValueError('Choose compact frontier or historical identity_state, never both')
        pass
        from pipeline.stages.export.compact_checkpoint import verify_compact_frontier
        compact,compact_pins=verify_compact_frontier(compact_frontier,count_receipt,relation_receipt,geometry_receipt)
        current_binding=compact['decision_binding']
    counts=count_receipt['projection']
    for row in counts['typed_counts']:
        if row['entity_group'] not in {'LOC','ORG','PER','MISC','DATE'}:
            raise ValueError('Unsupported accepted type: '+row['entity_group']+'; no implicit Event mapping')
    if compact is None:
        expected_counts=recompute_counts(identity_state,None,[])
        if counts!=expected_counts:raise ValueError('Counts do not reproduce the actual supplied identity frontier')
        require_current(relation_receipt,identity_state)
        require_current(geometry_receipt,identity_state)
    relation=relation_receipt['projection']
    if relation['counts']!=counts or relation['input_binding']['count_receipt_sha256']!=content_hash(count_receipt):
        raise ValueError('Relation projection uses different counts')
    geometry=geometry_receipt['projection']
    expected_source=dict(count_receipt_sha256=content_hash(count_receipt),relation_receipt_sha256=content_hash(relation_receipt))
    if geometry['source_binding']!=expected_source:raise ValueError('Full geometry projection uses different counts/relations')
    if geometry['scope_kind']!='FULL_LOC_POPULATION':raise ValueError('Full geometry projection required, not a fragment')
    pass
    from pipeline.stages.export.active_loc_projection import admit_population, active_views, write_active_geometry
    population,loc_audit,loc_pins=admit_population(counts,geometry_receipt)
    event_data=None
    if event_route is not None:
        pass
        from pipeline.stages.export.event_input import load_event_route
        event_data=load_event_route(event_route,count_receipt=count_receipt,native_registry=native_registry,
            approved_event_selection=approved_event_selection,test_only=event_route_test_only,approved_mask_result=approved_mask_result,relation_receipt=relation_receipt)
        if event_data['status']!='VERIFIED_EVENT_CONSUMER_INPUTS':return event_data
    pinned={str(NAME_HELPER_PATH):NAME_HELPER_SHA256}
    for name in ['exception_codec.py','exception_io_v2.py']:pinned[str(HERE/name)]=sha(HERE/name)
    pinned.update(compact_pins)
    pinned.update(loc_pins)
    if loc_audit is not None:pinned[str(code_path('D:\\Projects\\GeoAI-incremental-dev-20261101\\publisher_direct_20261101\\active_loc_0001\\active_loc_projection.py'))]=sha(code_path('D:\\Projects\\GeoAI-incremental-dev-20261101\\publisher_direct_20261101\\active_loc_0001\\active_loc_projection.py'))
    if compact is not None:pinned[str(code_path('D:\\Projects\\GeoAI-incremental-dev-20261101\\publisher_direct_20261101\\compact_checkpoint_0001\\compact_checkpoint.py'))]=sha(code_path('D:\\Projects\\GeoAI-incremental-dev-20261101\\publisher_direct_20261101\\compact_checkpoint_0001\\compact_checkpoint.py'))
    if event_data is not None:
        pinned.update(event_data['input_sha256'])
        pinned[str(code_path('D:\\Projects\\GeoAI-incremental-dev-20261101\\publisher_direct_20261101\\event_consumer_0001\\event_input.py'))]=sha(code_path('D:\\Projects\\GeoAI-incremental-dev-20261101\\publisher_direct_20261101\\event_consumer_0001\\event_input.py'))
    for source in source_receipts:
        if sha(source['path'])!=source['sha256']:raise ValueError('Source receipt/artifact hash differs')
        pinned[source['path']]=source['sha256']
    if not source_receipts:raise ValueError('Pinned source receipts required')
    registry_path=Path(native_registry['path'])
    if sha(registry_path)!=native_registry['sha256'] or relation['input_binding']['native_registry_sha256']!=native_registry['sha256']:
        raise ValueError('Native source registry differs from relation projection')
    pinned[str(registry_path)]=native_registry['sha256']
    registry=read(registry_path)
    # Entity names may use a separately pinned whole-record registry without changing relation coverage.
    identity_registry=native_registry.get('identity_registry',dict(path=str(registry_path),sha256=native_registry['sha256']))
    if sha(identity_registry['path'])!=identity_registry['sha256']:raise ValueError('Identity source registry hash differs')
    pinned[identity_registry['path']]=identity_registry['sha256']
    identity_sources=read(identity_registry['path'])
    from support.final_types import with_event_roles
    pre_exception_view_count=len(active_views(relation['active_views'],with_event_roles(population,event_data['entities'] if event_data is not None else []))) if loc_audit is not None else len(relation['active_views'])
    entities=[];data_exceptions=[];safe_population=[]
    def quarantine(row,reason,reference=None):
        data_exceptions.append(dict(qid=row['qid'],entity_group=row['entity_group'],status='QUARANTINED_UNRESOLVED',resolved=False,
            occurrences=dict(mention_count=row['mention_count'],page_count=row['page_count'],occurrence_ids=None,
                lookup=dict(qid=row['qid'],entity_group=row['entity_group'],decision_binding=current_binding,count_projection_sha256=count_receipt['projection_sha256'])),
            source=dict(identity_registry=identity_registry,selected_reference=reference),reason=reason,
            needed_remedy='Provide a verified whole same-QID source with a supported source name; regenerate affected consumer projection',
            raw_identity_and_counts_preserved=True))
    for row in population:
        qid=row['qid']
        reference=identity_sources['selected_references'].get(qid)
        if reference is None and event_data is not None:reference=event_data.get('supporting_references',{}).get(qid)
        if reference is None:
            quarantine(row,'MISSING_WHOLE_NATIVE_SOURCE');continue
        envelope=reference['envelope']
        raw=envelope['entity']
        if envelope['requested_qid']!=qid or raw.get('id')!=qid or 'claims' not in raw:
            raise ValueError('Whole source record is not the accepted QID')
        try:name=choose_name(qid,raw,{},[])
        except ValueError as error:
            if str(error)!=f'Conflicting Daniel fallback names: {qid}: []':raise
            quarantine(row,'MISSING_SUPPORTED_SOURCE_NAME',reference);continue
        safe_population.append(row)
        entities.append(dict(entity_id=qid,type=row['entity_group'],name=name['value'],aliases=[],
            name_selection=name,raw_reference=dict(full=envelope),sources=[reference['provenance']]))
    if data_exceptions:
        from pipeline.stages.export.data_exception_occurrences import attach_occurrences
        helper=code_path('D:\\Projects\\GeoAI-incremental-dev-20261101\\publisher_direct_20261101\\active_loc_0001\\data_exception_occurrences.py');pinned[str(helper)]=sha(helper)
        attach_occurrences(data_exceptions,source_receipts+(event_data.get('exception_occurrence_sources',[]) if event_data is not None else []),current_binding,pinned,read,sha)
    population=safe_population
    relation_population=with_event_roles(population,event_data['entities'] if event_data is not None else [])
    active_LOC=sorted(r['qid'] for r in population if r['entity_group']=='LOC')
    filtered_population=loc_audit is not None or bool(data_exceptions)
    events=[]
    if event_data is not None:
        events=event_data['events']
        entities.extend(event_data['entities'])
    # Final role merging happens only after the verified full GEO admission.
    from support.final_types import finalize_entities,finalize_views
    entities,type_selection=finalize_entities(entities)
    type_selection['geometry_projection_sha256']=geometry_receipt['projection_sha256']
    pinned[str(Path(sys.modules['support.final_types'].__file__))]=sha(sys.modules['support.final_types'].__file__)
    final_population=[dict(qid=r['entity_id'],entity_group=r['type']) for r in entities if r['type']!='DATE']
    mapping_path=resource_path('main', 'GG_Data/mapping/RELATION_MAPPING_TABLE_v2.1.1.csv')
    directions_path=mapping_path.with_name('RELATION_DIRECTION_LOOKUP_v2.1.1.csv')
    if relation.get('catalog_artifacts'):
        extension=relation['catalog_artifacts']
        mapping_path=Path(extension['mapping']['path']);directions_path=Path(extension['directions']['path'])
        for ref in [extension['mapping'],extension['directions']]+([extension['evidence']] if extension.get('evidence') else [])+extension['saved_property_sources']:
            if sha(Path(ref['path']))!=ref['sha256']:raise ValueError('Extended relation catalog evidence differs')
            pinned[ref['path']]=ref['sha256']
    for path,key in [(mapping_path,'mapping_sha256'),(directions_path,'direction_sha256')]:
        if sha(path)!=relation['input_binding'][key]:raise ValueError('Relation catalog differs')
        pinned[str(path)]=sha(path)
    def csv_rows(path):
        with path.open(encoding='utf-8-sig',newline='') as stream:return list(csv.DictReader(stream))
    event_relations=event_data.get('relations',[]) if event_data is not None else []
    qids={r['qid'] for r in relation_population}
    native_relations=[r for r in relation['relations'] if r['subject_entity_id'] in qids and (r.get('object_entity_id') is None or r.get('object_entity_id') in qids)] if filtered_population else relation['relations']
    all_relations=native_relations+event_relations
    graph_metadata=dict(registry['native_producer_graph']['metadata'])
    if relation.get('catalog_artifacts'):graph_metadata['relation_map_version']=relation['catalog_artifacts']['extension_version']
    graph,graph_report=build_graph(entities,events,all_relations,csv_rows(mapping_path),csv_rows(directions_path),graph_metadata)
    event_ids={row['observation_id'] for row in event_relations}
    event_views=[row for row in graph['edges'] if row['id'] in event_ids or row.get('source_edge_id') in event_ids]
    source_admitted_views=active_views(relation['active_views'],relation_population) if filtered_population else relation['active_views']
    admitted_views=active_views(finalize_views(source_admitted_views,type_selection['redirected_typed_ids']),final_population)
    admitted_view_ids={r['id'] for r in admitted_views}
    temporal_qids={r['entity_id'] for r in entities if r['type']=='DATE'}-{r['entity_id'] for r in entities if r['type']!='DATE'}
    removed_temporal_views=[r for r in source_admitted_views if r['id'] not in admitted_view_ids]
    if any(not any(r[k].split('::')[0] in temporal_qids for k in ('source','target')) for r in removed_temporal_views):
        raise ValueError('Final type selection lost a non-temporal relation view')
    type_selection.update(model_only_date_qids=sorted(temporal_qids),model_only_date_assertions=graph_report.get('model_only_date_assertions',0),model_only_date_relation_views=len(removed_temporal_views))
    defaults=[row for row in admitted_views if row.get('kind')=='CO_MENTIONED']
    graph['edges']=[row for row in admitted_views if row.get('kind')!='CO_MENTIONED']
    graph['edges'].extend(iter_default_edges(defaults))
    if {row['id'] for row in graph['edges']}&{row['id'] for row in event_views}:raise ValueError('Event directional view collides with ordinary edge')
    graph['edges'].extend(event_views)
    geometry_version='sha256:'+sha(geometry['geoparquet_path'])
    geometry_component=dict(version=geometry_version,decision_version=counts['decision_version'],
        scope=dict(kind='FULL_LOC_POPULATION',place_ids=geometry['scope_qids']),
        artifacts=dict(geography=geometry['geography_path'],geoparquet=geometry['geoparquet_path']))
    for path in geometry_component['artifacts'].values():
        if geometry['artifact_sha256'].get(path)!=sha(path):raise ValueError('Full geometry artifact is not bound to its projection')
        pinned[path]=sha(path)
    if not filtered_population:validate_geometry_scope(geometry_component,graph)
    consumer=Path(consumer_root).resolve()
    consumer_pins={str(consumer/'geo_agent'/name):sha(consumer/'geo_agent'/name) for name in ['__init__.py','graph_store.py','model_dates.py']}
    pinned.update(consumer_pins)
    output.mkdir()
    model=output/'model';model.mkdir()
    private=output/'private';private.mkdir()
    def write(path,value):path.write_text(json.dumps(value,indent=2),encoding='utf-8')
    def compressed(path,value):path.write_bytes(gzip.compress(json.dumps(value).encode(),mtime=0))
    write(output/'graph.json',graph)
    compressed(model/'entities.json.gz',entities)
    compressed(model/'events.json.gz',events)
    compressed(model/'relations.json.gz',all_relations)
    compressed(model/'cooccurrence_support.json.gz',defaults)
    if not filtered_population:
        shutil.copyfile(geometry['geography_path'],model/'geography.json.gz')
        shutil.copyfile(geometry['geoparquet_path'],model/'geometries.parquet')
    else:
        geometry_component['artifacts']=write_active_geometry(geometry,set(active_LOC),model)
        geometry_component['scope']['place_ids']=active_LOC
        geometry_version='sha256:'+sha(model/'geometries.parquet')
        validate_geometry_scope(geometry_component,graph)
        if loc_audit is not None:write(private/'active_LOC_admission.json',loc_audit)
    exception_summary=dict(schema='geoai-data-exceptions-v1',items=data_exceptions,quarantined_typed_items=len(data_exceptions),quarantined_mentions=sum(r['occurrences']['mention_count'] for r in data_exceptions),raw_relation_views=len(relation['active_views']),exported_relation_views=len(admitted_views),excluded_relation_views=len(relation['active_views'])-len(admitted_views),excluded_GEO_relation_views=len(relation['active_views'])-pre_exception_view_count,excluded_quarantine_relation_views=pre_exception_view_count-len(source_admitted_views),excluded_model_only_DATE_relation_views=len(removed_temporal_views),resolved=False)
    write_private_summary(private/'data_exceptions.json',exception_summary)
    write(private/'identity_frontier.json',dict(decision_binding=current_binding,compact_frontier=compact_frontier) if compact is not None else dict(decision_binding=current_binding,units=list(identity_state.values())))
    write(private/'count_receipt.json',count_receipt)
    write(private/'final_type_selection.json',type_selection)
    write(private/'relation_frontier.json',relation_receipt)
    write(private/'full_geometry_receipt.json',geometry_receipt)
    shutil.copyfile(registry_path,private/'native_registry.json')
    if Path(identity_registry['path']).resolve()!=registry_path.resolve():shutil.copyfile(identity_registry['path'],private/'identity_native_registry.json')
    write(private/'source_receipts.json',source_receipts)
    if event_data is not None:
        shutil.copyfile(event_route['path'],private/'event_route_receipt.json')
        if event_data.get('supporting_references'):write(private/'event_supporting_references.json',event_data['supporting_references'])
        if 'scope_audit' in event_data:
            write(private/'event_scope_admission.json',event_data['scope_audit'])
            write(private/'event_unresolved.json',dict(outcomes=event_data['retained_unresolved'],decisions=event_data.get('retained_unresolved_decisions',[]),data_exceptions=event_data.get('data_exceptions',[]),source_gaps=event_data.get('source_gaps',[])))
    reader=r"""import hashlib,json,sys
from pathlib import Path
root=Path(sys.argv[1]);consumer=Path(sys.argv[2]);pass
from pipeline.consumer.geo_agent.graph_store import GraphStore
import pipeline.consumer.geo_agent.graph_store as module
assert Path(module.__file__).resolve()==(consumer/'geo_agent/graph_store.py').resolve()
for name,digest in json.loads(sys.stdin.read()).items():
 with (root/name).open('rb') as stream:assert hashlib.file_digest(stream,'sha256').hexdigest()==digest,name
store=GraphStore.from_json(root/'graph.json',model_dir=root/'model')
print(json.dumps(dict(nodes=len(store.nodes),edges=len(store.edges),geometries=len(store.geoms),support_identities=store.schema()['assertion_count'])))
"""
    artifacts={path.relative_to(output).as_posix():sha(path) for path in output.rglob('*') if path.is_file()}
    process=subprocess.run([sys.executable,'-B','-c',reader,str(output),str(consumer)],input=json.dumps(artifacts),text=True,capture_output=True,check=True,timeout=60)
    checks=json.loads(process.stdout)
    if checks['nodes']!=sum(r['type']!='DATE' for r in entities) or checks['edges']!=len(graph['edges']):raise ValueError('Consumer projection differs')
    if not all(sha(path)==digest for path,digest in pinned.items()):raise ValueError('Source changed during materialization')
    write(private/'readback.json',dict(status='PASS_FRESH_COMPONENT_CONSUMER_READBACK',checks=checks,artifact_sha256=artifacts))
    relation_version='sha256:'+relation_receipt['projection_sha256']
    if event_relations:
        relation_version='sha256:'+content_hash(dict(ordinary_projection_sha256=relation_receipt['projection_sha256'],
            event_route_sha256=event_route['sha256'],event_selection_version=event_data['selection_version'],
            event_scope_version=event_data['scope_version'],native_event_relations=event_relations))
    receipt=dict(status='PASS_NEW_FRONTIER_COMPONENT_MATERIALIZATION',new_materialization=True,proposed_contract=True,daniel_approval='not recorded',
        decision_version=counts['decision_version'],decision_binding=current_binding,pair_projection_version=relation_version,
        count_projection_sha256=count_receipt['projection_sha256'],relation_projection_sha256=relation_receipt['projection_sha256'],geometry_projection_sha256=geometry_receipt['projection_sha256'],
        entity_source_registry=identity_registry,relation_source_registry=native_registry['path'],consumer_supported_types=['LOC','ORG','PER','MISC'],temporal_model_types=['DATE'],
        consumer_checks=checks,source_receipts=source_receipts,inputs_sha256=pinned,consumer_copy_sha256=consumer_pins,
        materializer_code_sha256=sha(code_path('D:\\Projects\\GeoAI-incremental-dev-20261101\\publisher_direct_20261101\\private_exception_v2_0001\\materialize_components_v2.py')),artifact_sha256={path.relative_to(output).as_posix():sha(path) for path in output.rglob('*') if path.is_file()},publication=False)
    if event_data is not None:
        receipt.update(event_route=event_route,event_selection_version=event_data['selection_version'],
            event_scope_version=event_data['scope_version'],event_route_complete=event_data['event_route_complete'],
            test_only=event_data['test_only'],event_count=len(events))
        receipt['consumer_supported_types'].append('event')
        if event_relations:
            receipt.update(native_event_assertions=len(event_relations),event_directional_views=len(event_views))
        if 'admission_format' in event_data:
            receipt.update(event_admission_format=event_data['admission_format'],event_resolved_occurrences=event_data['resolved_occurrences'],
                event_unresolved_occurrences=event_data['unresolved_occurrences'],event_scope_counts=event_data['scope_audit']['counts'],
                event_bounded_scope=event_data['bounded_scope'],event_global_source_completeness=False)
        if 'stage_status' in event_data:
            receipt.update(event_stage_status=event_data['stage_status'],event_pending_inputs=event_data['pending_inputs'],
                root_hop_expansion=event_data['root_hop_expansion'],root_identity_occurrences=event_data['root_identity_occurrences'])
        if event_data['test_only']:receipt['status']='PASS_EVENT_CONSUMER_FIXTURE'
        elif not event_data['event_route_complete']:receipt['status']='PASS_PARTIAL_EVENT_CONSUMER_MATERIALIZATION'
    if compact is not None:
        receipt.update(compact_frontier=compact_frontier,count_verification_mode='PINNED_C3_SUMMARY_NOT_RAW_HISTORY_RECOMPUTATION',test_only=compact['test_only'])
        if compact['test_only']:receipt['status']='PASS_COMPACT_CHECKPOINT_FIXTURE'
    if loc_audit is not None:
        receipt['active_LOC_projection']=dict(source_receipt=loc_audit['source_receipt'],active_LOC=len(loc_audit['active_LOC']),inactive_LOC=len(loc_audit['inactive_LOC']),raw_typed_count=loc_audit['raw_typed_count'],active_typed_count=loc_audit['active_typed_count'])
        if loc_audit['test_only']:
            receipt.update(status='PASS_ACTIVE_LOC_FIXTURE',test_only=True)
    receipt['data_exceptions']=dict(path='private/data_exceptions.json',sha256=sha(private/'data_exceptions.json'),quarantined_typed_items=len(data_exceptions),quarantined_mentions=exception_summary['quarantined_mentions'],resolved=False)
    receipt_path=private/'receipt.json';write(receipt_path,receipt)
    def component(version,roles):return dict(version=version,decision_version=counts['decision_version'],artifacts={k:str(output/v) for k,v in roles.items()})
    identity_component=component(counts['decision_version'],dict(graph='graph.json',entities='model/entities.json.gz',events='model/events.json.gz'))
    relation_component=component(relation_version,dict(graph='graph.json',relations='model/relations.json.gz',cooccurrence_support='model/cooccurrence_support.json.gz',pair_views='private/relation_frontier.json'))
    geometry_component=component(geometry_version,dict(geography='model/geography.json.gz',geoparquet='model/geometries.parquet'))
    geometry_component['scope']=dict(kind='FULL_LOC_POPULATION',place_ids=active_LOC if filtered_population else geometry['scope_qids'])
    proof=dict(path=str(receipt_path),sha256=sha(receipt_path),artifact_root=str(output))
    result=dict(status=receipt['status'],receipt_path=str(receipt_path),receipt_sha256=proof['sha256'],
        frontier=dict(identity_version=counts['decision_version'],relation_version=relation_version,geometry_version=geometry_version),
        identities=identity_component,relations=relation_component,geometries=geometry_component,
        source_receipts={name:proof for name in ['identities','relations','geometries']},consumer_root=str(consumer))
    if event_data is not None:result.update(test_only=event_data['test_only'],event_route_complete=event_data['event_route_complete'])
    if compact is not None:result['test_only']=compact['test_only']
    if receipt.get('test_only'):result['test_only']=True
    write(private/'refresh_inputs.json',result)
    return result



def self_check():
    from copy import deepcopy
    context_path=ROOT/'orchestration_direct_20261101/count_relation_chain_0001/result.json'
    proof=read(context_path.parent/'verification.json')
    assert sha(context_path)==proof['result_sha256']
    context=read(context_path)['before']
    state={tuple(row['scope']):versions for row,versions in zip(context['count_receipt']['decision_binding'],context['units'])}
    base=PUBLISHER/'proposed_strength_0001/snapshot_0007_retry_0001'
    geometry_paths={str(base/'model/geography.json.gz'):sha(base/'model/geography.json.gz'),str(base/'model/geometries.parquet'):sha(base/'model/geometries.parquet')}
    projection=dict(scope_kind='FULL_LOC_POPULATION',scope_qids=sorted(row['qid'] for row in context['count_receipt']['projection']['typed_counts'] if row['entity_group']=='LOC'),
        geography_path=str(base/'model/geography.json.gz'),geoparquet_path=str(base/'model/geometries.parquet'),artifact_sha256=geometry_paths,
        source_binding=dict(count_receipt_sha256=content_hash(context['count_receipt']),relation_receipt_sha256=content_hash(context['relation_receipt'])),baseline_only=True)
    geometry=dict(decision_binding=decision_binding(state),projection=projection,projection_sha256=content_hash(projection))
    native=ROOT/'pair_relations_direct_20261101/real_pair_views_v2_20261101T205143791359Z/pair_views.json'
    sources=[dict(path=str(path),sha256=sha(path)) for path in [context_path,context_path.parent/'verification.json',native,base/'private/receipt.json']]
    parameters=dict(identity_state=state,count_receipt=context['count_receipt'],relation_receipt=context['relation_receipt'],geometry_receipt=geometry,
        native_registry=dict(path=str(native),sha256='1770c78950a542f336047dda8033d0231c6b0e2d4f86ed45ed1fe26fdb2029e4'),
        source_receipts=sources,consumer_root=consumer_path())
    result=materialize_components(HERE/'baseline_0003',**parameters)
    assert result and result['status']=='PASS_NEW_FRONTIER_COMPONENT_MATERIALIZATION','No fresh component materialization receipt'
    receipt=read(Path(result['receipt_path']))
    assert receipt['decision_version']=='first-unit-exact-v1' and receipt['new_materialization'] is True
    assert receipt['consumer_checks']==dict(nodes=10,edges=90,geometries=5,support_identities=45)
    for label,name in [('stale_relations','relation_receipt'),('stale_geometry','geometry_receipt')]:
        invalid=deepcopy(parameters)
        invalid[name]['decision_binding'][0]['decision_version']='STALE'
        try:materialize_components(HERE/label,**invalid)
        except ValueError:pass
        else:raise AssertionError('Stale component receipt accepted')
        assert not (HERE/label).exists()
    invalid=deepcopy(parameters)
    invalid['count_receipt']['projection']['typed_counts'][0]['entity_group']='event'
    invalid['count_receipt']['projection_sha256']=content_hash(invalid['count_receipt']['projection'])
    try:materialize_components(HERE/'unsupported_event',**invalid)
    except ValueError as error:assert 'Unsupported accepted type' in str(error)
    else:raise AssertionError('Event was silently mapped')
    assert not (HERE/'unsupported_event').exists()
    report=dict(status='PASS_ACTUAL_BASELINE_COMPONENT_MATERIALIZER',baseline_only=True,real_model_decisions_changed=False,
        decision_version=receipt['decision_version'],nodes=10,edges=90,geometries=5,new_receipt=True,
        stale_relation_and_geometry_rejected=True,unsupported_Event_rejected=True,proposed_contract=True,
        daniel_approval='not recorded',receipt_sha256=result['receipt_sha256'],code_sha256=sha(code_path('D:\\Projects\\GeoAI-incremental-dev-20261101\\publisher_direct_20261101\\private_exception_v2_0001\\materialize_components_v2.py')),publication=False)
    (HERE/'verification.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))

if __name__=='__main__':self_check()



