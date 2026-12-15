"""Reuse exact saved counts; fix M3 uncertainty for a deduplicated QID universe.

Naive percentile page bootstrap loses rare identities and biases the ratio.
Use a delete-one-page cluster jackknife for M3, conditional on the observed
identity universe and frozen native graph. No source/CPU scan is repeated.
"""
import collections
import json
import math
from pathlib import Path
from statistics import NormalDist

from measure_coverage import summarize


def leave_one(rows):
    frequency=collections.Counter(q for r in rows for q in r['qids'])
    connected=set().union(*(set(r['connected_qids']) for r in rows))
    d=len(frequency);n=len(connected)
    return [100*(n-sum(q in connected and frequency[q]==1 for q in r['qids'])) /
        (d-sum(frequency[q]==1 for q in r['qids'])) for r in rows]


def jackknife(old,new,paired):
    a,b=leave_one(old),leave_one(new)
    if paired:
        values=[y-x for x,y in zip(a,b)];mean=sum(values)/len(values)
        variance=(len(values)-1)/len(values)*sum((x-mean)**2 for x in values)
    else:
        variance=0
        for values in [a,b]:
            mean=sum(values)/len(values)
            variance+=(len(values)-1)/len(values)*sum((x-mean)**2 for x in values)
    se=math.sqrt(variance)
    delta=summarize(new)['metrics'][2]['percent']-summarize(old)['metrics'][2]['percent']
    lower=delta-NormalDist().inv_cdf(.95)*se
    return dict(delta_pp=delta,cluster_jackknife_standard_error_pp=se,
        ci95_two_sided_pp=[delta-NormalDist().inv_cdf(.975)*se,delta+NormalDist().inv_cdf(.975)*se],
        lower95_one_sided_pp=lower,noninferior_5pp=lower>-5,
        method='delete-one-page cluster jackknife; normal approximation; frozen observed QID universe and native graph')


def main():
    root=Path(__file__).resolve().parent/'coverage_before';report=json.loads((root/'report.json').read_text())
    vectors=json.loads((root/'page_vectors.json').read_text());old,new=vectors['old'],vectors['new'];shared=sorted(set(old)&set(new))
    report['whole_corpus_page_bootstrap'][2]=jackknife(list(old.values()),list(new.values()),False)
    report['shared_page_paired_bootstrap'][2]=jackknife([old[p] for p in shared],[new[p] for p in shared],True)
    report['supersedes']='report.json M3 percentile bootstrap intervals only; counts and M1/M2 unchanged'
    report['limitations'].append('M3 jackknife conditions on observed QIDs/graph; overlapping entities and unseen-identity sampling limit population generalization. Whole-corpus composition changes remain confounded.')
    p=root/'report_refined.json'
    with p.open('x',encoding='utf8') as f:json.dump(report,f,indent=2)
    print(json.dumps({k:report[k] for k in ['whole_corpus_page_bootstrap','shared_page_paired_bootstrap']}))


if __name__=='__main__':main()
