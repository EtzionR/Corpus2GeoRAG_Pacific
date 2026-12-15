"""Read saved snapshots only, one physical page at a time; never run matching.

All original rows, including held/omitted rows, enter M1/M2 denominators.
M3 uses unique accepted QIDs, including QIDs absent from exported Entities.
Native assertion edges only: co-occurrence/default graph edges never count.
"""
import collections
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import zlib

import numpy as np
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
TASK = HERE.parent
sys.path.insert(0, str(HERE / 'support/legacy'))
from pipeline.stages.state.aggregate_occurrences import aggregate_units
from pipeline.stages.state.decision_revision_hook import content_hash

FIELDS = ('input_sha256','wiki_site','page_id','support_revision_id','source_sha256','policy_version')
OLD = Path(r'C:/Users/User/Documents/Codex/2026-11-01/task-4')
NEW = TASK/'geoai_reduced_official_completion_20261104/reduced_outputs'
SOURCE = Path(r'D:/Projects/GeoAI-incremental-dev-20261101/review_treatments/first_run_input_20261101_v1')
PINS = {}


def read(path):
    path = Path(path)
    with path.open('rb') as f: digest = hashlib.file_digest(f, 'sha256').hexdigest()
    PINS[str(path)] = dict(sha256=digest, bytes=path.stat().st_size)
    with (gzip.open(path, 'rt', encoding='utf8') if path.suffix == '.gz' else path.open(encoding='utf-8-sig')) as f:
        return json.load(f)


def pinned(ref):
    value = read(ref['path'])
    if PINS[str(Path(ref['path']))]['sha256'] != ref['sha256']: raise ValueError('Changed artifact '+ref['path'])
    return value


def raw_counts():
    old = collections.Counter(); source_pages = collections.defaultdict(set); omissions = collections.Counter()
    seal = read(SOURCE/'seal.json')
    for name, key in [('retained_mentions.parquet','retained_parquet_sha256'), ('omitted_mentions.parquet','omission_ledger_sha256')]:
        path = SOURCE/name
        with path.open('rb') as f: digest = hashlib.file_digest(f,'sha256').hexdigest()
        if digest != seal[key]: raise ValueError('Old raw population seal differs')
        PINS[str(path)] = dict(sha256=digest, bytes=path.stat().st_size)
        columns = ['page_id','Source'] + (['first_run_omission_reason'] if name.startswith('omitted') else [])
        for batch in pq.ParquetFile(path).iter_batches(columns=columns,batch_size=65536):
            rows=batch.to_pydict()
            for i,page in enumerate(rows['page_id']):
                if type(page) is not int: raise ValueError('Unmapped old raw row')
                old[page]+=1; source_pages[rows['Source'][i]].add(page)
                if 'first_run_omission_reason' in rows: omissions[rows['first_run_omission_reason'][i]]+=1
    path=TASK/'geoai_integration/corpus_intake/input/georag_selected_v2_PART_OF.parquet'
    with path.open('rb') as f: digest=hashlib.file_digest(f,'sha256').hexdigest()
    if digest!='d85fd8896d119b75487c198ffc66d8d94336af1546c7f1a639786f3819b55cf8':raise ValueError('New input changed')
    PINS[str(path)]=dict(sha256=digest,bytes=path.stat().st_size)
    new=collections.Counter()
    for batch in pq.ParquetFile(path).iter_batches(columns=['Source']):
        for source in batch.column(0).to_pylist():
            pages=source_pages[source]
            if len(pages)!=1:raise ValueError('New Source lacks unique historical page bridge: '+str(source))
            new[next(iter(pages))]+=1
    return old,new,dict(omissions)


def native(root):
    relations=read(root/'model/relations.json.gz'); events=read(root/'model/events.json.gz')
    eq={r['event_id'] for r in events}; connected=set(); event_linked=set(); unresolved=0
    for r in relations:
        if not r.get('source_record_id') or not r.get('sources'):raise ValueError('Unattributed native relation')
        if not r.get('selected_source_predicate','').startswith(('wd:','http:','https:')):raise ValueError('Unexpected native predicate')
        if r['selection_status']!='SELECTED':continue
        a,b=r['subject_entity_id'],r['object_entity_id']
        if not b:continue
        # Report unassigned Level1 separately. They are source assertions, not
        # accepted normalized semantic connections in the strict primary metric.
        if r['level1_assignment_status']!='EXISTING_CATALOG_ASSIGNMENT':unresolved+=1;continue
        connected.update((a,b))
        if a in eq:event_linked.add(b)
        if b in eq:event_linked.add(a)
    return dict(events=eq,connected=connected,event_linked=event_linked,relation_rows=len(relations),unresolved_mapping_rows=unresolved)


def pages(frontier_ref, event_ref, raw, model, label):
    frontier=pinned(frontier_ref); routes=pinned(event_ref)
    heads={tuple(r['scope']):r['active_head'] for r in frontier['frontier']}
    route_by_scope={tuple(r['source_scope'][k] for k in FIELDS):r for r in routes}
    out={};total_cpu=0;event_added=0;unit_count=0
    with sqlite3.connect('file:'+Path(frontier['database']['path']).as_posix()+'?mode=ro&immutable=1',uri=True) as db:
        metadata=list(db.execute('SELECT a.scope,c.seq,c.sha256,c.version FROM active a JOIN contributions c ON c.seq=a.seq'))
        grouped=collections.defaultdict(list)
        for scope,seq,sha,version in metadata:
            scope=tuple(json.loads(scope))
            if heads.get(scope)!=dict(version=version,sha256=sha):raise ValueError('Frozen CPU head changed')
            grouped[scope[2]].append((scope,seq,sha,version))
        if len(metadata)!=len(heads):raise ValueError('Frozen frontier membership differs')
        for index,(page,entries) in enumerate(sorted(grouped.items())):
            state={};event_by_origin=collections.defaultdict(set)
            for scope,seq,sha,version in entries:
                blob=db.execute('SELECT payload FROM contributions WHERE seq=?',(seq,)).fetchone()[0]
                decoded=zlib.decompress(blob)
                if hashlib.sha256(decoded).hexdigest()!=sha:raise ValueError('CPU payload changed')
                unit=json.loads(decoded);state[scope]=[unit];unit_count+=1
                route=route_by_scope[scope]
                if route['decision_version']!=version:raise ValueError('Event decision version changed')
                members={r['occurrence_id']:r['original_row_index'] for r in unit['occurrences']}
                selected={r['occurrence_id'] for r in route['outcomes']}
                if not selected <= members.keys():raise ValueError('Event scope includes another unit')
                selected_members=sorted([r for r in unit['occurrences'] if r['occurrence_id'] in selected],key=lambda r:r['occurrence_id'])
                if content_hash(selected_members)!=route['input_occurrences_sha256']:raise ValueError('Event source occurrences changed')
                for outcome in route['outcomes']:
                    if outcome['status']=='RESOLVED':
                        values=outcome['accepted_event_qids']
                        if len(values)!=1:raise ValueError('Ambiguous Event resolution')
                        event_by_origin[members[outcome['occurrence_id']]].add(values[0])
            aggregate=aggregate_units(state);qids=set();m1=direct=linked=0;cpu=0
            for occurrence in aggregate['occurrences']:
                origin=occurrence['original_identity']['original_row_index'];qid=None
                if not occurrence['not_counted_reasons']:
                    qid=occurrence['decision_values'][0];cpu+=1
                ev=event_by_origin.get(origin,set())
                if len(ev)>1 or (qid is not None and ev and ev!={qid}):raise ValueError('Cross-route identity conflict')
                if qid is None and len(ev)==1:qid=next(iter(ev));event_added+=1
                if qid is not None:
                    m1+=1;qids.add(qid)
                    direct+=qid in model['events']
                    linked+=qid in model['event_linked'] or qid in model['events']
            if m1>raw[page] or aggregate['unique_occurrences']>raw[page]:raise ValueError('Count exceeds original population')
            total_cpu+=cpu
            out[page]=dict(raw=raw[page],admitted=aggregate['unique_occurrences'],ordinary_cpu=cpu,
                qid_rows=m1,direct_event_rows=direct,event_linked_rows=linked,qids=sorted(qids),
                connected_qids=sorted(qids & model['connected']))
            if index%250==0:print(json.dumps(dict(stage='SAVED_CPU_PAGE_REDUCTION',arm=label,pages=index+1,units=unit_count,cpu=total_cpu)),flush=True)
    for page,n in raw.items():out.setdefault(page,dict(raw=n,admitted=0,ordinary_cpu=0,qid_rows=0,direct_event_rows=0,event_linked_rows=0,qids=[],connected_qids=[]))
    print(json.dumps(dict(stage='SAVED_CPU_COMPLETE',arm=label,pages=len(out),cpu=total_cpu,event_added=event_added)),flush=True)
    return out


def summarize(rows):
    q=set().union(*(set(r['qids']) for r in rows)); connected=set().union(*(set(r['connected_qids']) for r in rows))
    raw=sum(r['raw'] for r in rows)
    pairs=[(sum(r['qid_rows'] for r in rows),raw),(sum(r['event_linked_rows'] for r in rows),raw),(len(connected),len(q))]
    return dict(pages=len(rows),raw_rows=raw,admitted=sum(r['admitted'] for r in rows),
        direct_event_rows=sum(r['direct_event_rows'] for r in rows),
        metrics=[dict(numerator=n,denominator=d,percent=100*n/d if d else None) for n,d in pairs])


def intervals(old,new,paired,replicates=2000):
    """Page cluster bootstrap, retaining whole-page QID sets for unique M3.

    Point M3 is globally deduplicated; bootstrap M3 deduplicates within each
    resampled corpus. Repeated pages have their original multiplicity for M1/2.
    """
    from scipy.sparse import csr_matrix
    def prepare(rows):
        qids=sorted(set().union(*(set(r['qids']) for r in rows)));index={q:i for i,q in enumerate(qids)}
        left=[];right=[]
        for p,r in enumerate(rows):
            for q in r['qids']:left.append(index[q]);right.append(p)
        matrix=csr_matrix((np.ones(len(left),dtype=np.int32),(left,right)),shape=(len(qids),len(rows)))
        linked=set().union(*(set(r['connected_qids']) for r in rows))
        connected=np.array([q in linked for q in qids])
        counts=np.array([[r['qid_rows'],r['event_linked_rows'],r['raw']] for r in rows],dtype=np.int64)
        return matrix,connected,counts
    def sample(prepared,ix):
        matrix,connected,counts=prepared;weights=np.bincount(ix,minlength=counts.shape[0])
        sums=weights@counts;present=matrix@weights>0
        return np.array([100*sums[0]/sums[2],100*sums[1]/sums[2],100*np.count_nonzero(present&connected)/np.count_nonzero(present)])
    a_prepared,b_prepared=prepare(old),prepare(new)
    rng=np.random.default_rng(20261104);values=[]
    for _ in range(replicates):
        ix=rng.integers(0,len(old),len(old)); iy=ix if paired else rng.integers(0,len(new),len(new))
        values.append(sample(b_prepared,iy)-sample(a_prepared,ix))
    arr=np.array(values);delta=[y['percent']-x['percent'] for x,y in zip(summarize(old)['metrics'],summarize(new)['metrics'])]
    return [dict(delta_pp=d,ci95_two_sided_pp=np.nanquantile(arr[:,i],[.025,.975]).tolist(),
        lower95_one_sided_pp=float(np.nanquantile(arr[:,i],.05)),
        noninferior_5pp=bool(np.nanquantile(arr[:,i],.05)>-5)) for i,d in enumerate(delta)]


def main():
    output=HERE/'coverage_before'
    if output.exists():raise ValueError('Do not repeat/overwrite an existing coverage measurement')
    old_raw,new_raw,omissions=raw_counts()
    report=read(TASK/'pipeline_activation_20261103/DATA_VERSION_COMPARISON_FINAL.json')
    old_model=native(Path(report['old_root']));new_model=native(NEW/'replay_0006/native_model-1/native/components')
    old_event=read(OLD/'downstream_stage_outputs/event/bbebe4035e1ead72_autochain-C-v1/generation_001/handoff.json')['artifacts']['per_unit']
    new_event=read(NEW/'replay_0004/event-1/generation/handoff.json')['artifacts']['per_unit']
    old=pages(report['evidence']['old_frontier'],old_event,old_raw,old_model,'old')
    new_frontier=dict(path=str(TASK/'geoai_integration/candidate_p05/runs/jobs/partof521_organized_resume1/snapshot-1/cpu_frontier.json'),sha256='9d7b65504cfe690f6b1aa7510579b6db9a740c767638c10205aa9ae0ed7c1b51')
    new=pages(new_frontier,new_event,new_raw,new_model,'new')
    output.mkdir();(output/'page_vectors.json').write_text(json.dumps(dict(old=old,new=new)),encoding='utf8')
    shared=sorted(set(old)&set(new));allold=list(old.values());allnew=list(new.values())
    result=dict(metric_order=['original_rows_with_QID','original_rows_directly_or_native_linked_to_Event','unique_QID_entities_with_native_catalog_assigned_relation'],
        old=summarize(allold),new=summarize(allnew),shared=dict(pages=len(shared),old=summarize([old[p] for p in shared]),new=summarize([new[p] for p in shared])),
        old_omission_reasons=omissions,old_native={k:v for k,v in old_model.items() if not isinstance(v,set)},new_native={k:v for k,v in new_model.items() if not isinstance(v,set)},
        pins=PINS,full_corpus_processing=False,CPU_matching_executed=False,
        limitations=['Native linkage measures coverage, not correctness; source records can refer to different text/revisions even on shared pages.',
        'M2 includes direct Event identities and one native catalog-assigned source edge, never co-occurrence.',
        'M3 unique-QID coverage depends on corpus size; whole-corpus cluster bootstrap has unequal-species/coverage limitations and is descriptive.',
        'Source-held and source-omitted rows remain in denominators; they have no fabricated QID/Event.'])
    # Save exact counts before inference so an interrupted bootstrap never loses evidence.
    (output/'counts_and_pins.json').write_text(json.dumps(result,indent=2),encoding='utf8')
    print(json.dumps(dict(stage='COUNTS_COMPLETE',old=result['old'],new=result['new'],shared=result['shared'])),flush=True)
    result['whole_corpus_page_bootstrap']=intervals(allold,allnew,False)
    result['shared_page_paired_bootstrap']=intervals([old[p] for p in shared],[new[p] for p in shared],True)
    (output/'report.json').write_text(json.dumps(result,indent=2),encoding='utf8')
    print(json.dumps(dict(stage='INFERENCE_COMPLETE',path=str(output/'report.json'))),flush=True)


if __name__=='__main__':main()
