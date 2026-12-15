"""Frozen approved behavior; provenance is in fixtures/index.json."""


def active_views(rows, population):
    qids={r['qid'] for r in population}
    return [r for r in rows if r['source'].split('::')[0] in qids and r['target'].split('::')[0] in qids
            and ('::' not in r['source'] or any(r['source']==p['qid']+'::'+p['entity_group'] for p in population))
            and ('::' not in r['target'] or any(r['target']==p['qid']+'::'+p['entity_group'] for p in population))]
