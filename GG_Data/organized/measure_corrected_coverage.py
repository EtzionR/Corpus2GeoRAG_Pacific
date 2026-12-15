"""Reduce only corrected reduced CPU; reuse pinned full-baseline page vectors."""
import json
from pathlib import Path
import measure_coverage as m
from refine_coverage_inference import jackknife

HERE=Path(__file__).resolve().parent

def main():
    output=HERE/'coverage_after'
    if output.exists():raise ValueError('Never overwrite a prior coverage measurement')
    base=HERE.parent/'geoai_event_completion_v2_20261104/coverage_before'
    before=m.read(base/'report_refined.json')
    saved=m.read(base/'page_vectors.json')
    result=m.read(HERE/'corrected_downstream_0003/RESULT.json')
    if result['raw_input_rows']!=170508 or result['model_DB_written']:raise ValueError('Wrong measurement scope')
    event=m.pinned(result['event']);route=m.pinned(event['route'])
    native=m.pinned(result['native'])
    model=m.native(Path(native['graph']['path']).parent)
    old={int(k):v for k,v in saved['old'].items()}
    raw={int(k):v['raw'] for k,v in saved['new'].items()}
    new=m.pages(event['frozen_frontier'],route['artifacts']['per_unit'],raw,model,'corrected_reduced')
    shared=sorted(set(old)&set(new));a=list(old.values());b=list(new.values())
    aa=[old[p] for p in shared];bb=[new[p] for p in shared]
    report=dict(metric_order=before['metric_order'],old=m.summarize(a),new=m.summarize(b),
        shared=dict(pages=len(shared),old=m.summarize(aa),new=m.summarize(bb)),
        new_native={k:v for k,v in model.items() if not isinstance(v,set)},
        old_native=before['old_native'],old_omission_reasons=before['old_omission_reasons'],
        before_corrected_reduced=before['new'],pins=m.PINS,
        source_holds=result['source_holds'],full_corpus_processing=False,
        matching_executed_by_measurement=False,model_DB_written=False,
        limitations=before['limitations']+[
          'Baseline page vectors and denominators are reused byte-for-byte; only corrected reduced CPU was reduced again.',
          'Page-cluster uncertainty conditions on these sources/identities and does not measure annotation accuracy.',
          'All 521 pages and 170508 raw rows, including 63655 source holds, remain in the primary reduced population.'])
    output.mkdir()
    (output/'page_vectors.json').write_text(json.dumps(dict(old=old,new=new)),encoding='utf8')
    (output/'counts_and_pins.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    print(json.dumps(dict(stage='COUNTS_COMPLETE',new=report['new'],shared=report['shared'])),flush=True)
    report['whole_corpus_page_bootstrap']=m.intervals(a,b,False)
    report['shared_page_paired_bootstrap']=m.intervals(aa,bb,True)
    report['whole_corpus_page_bootstrap'][2]=jackknife(a,b,False)
    report['shared_page_paired_bootstrap'][2]=jackknife(aa,bb,True)
    report['noninferiority_margin_pp']=5
    report['all_three_noninferior_whole']=all(x['noninferior_5pp'] for x in report['whole_corpus_page_bootstrap'])
    report['all_three_noninferior_shared']=all(x['noninferior_5pp'] for x in report['shared_page_paired_bootstrap'])
    (output/'report.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    print(json.dumps(dict(stage='INFERENCE_COMPLETE',whole=report['whole_corpus_page_bootstrap'],shared=report['shared_page_paired_bootstrap'])),flush=True)

if __name__=='__main__':main()
