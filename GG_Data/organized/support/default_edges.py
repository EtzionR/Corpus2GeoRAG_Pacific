"""Historical co-mention edges with one reverse-support index instead of N scans."""
from collections import defaultdict


def iter_default_edges(rows):
    """Preserve row order, orientation, IDs and missing/duplicate reverse failures."""
    by_pair=defaultdict(list)
    for row in rows:
        by_pair[row['source'],row['target']].append(row)
    for row in rows:
        edge=dict(id=row['id'],source=row['source'],target=row['target'],type='CO_MENTIONED',
            count=row['shared_page_count'],strength=row['directional_strength'])
        if row['source']>row['target']:
            reverse=by_pair[row['target'],row['source']]
            if len(reverse)!=1:raise ValueError('Missing unique reverse default support')
            edge['source_edge_id']=reverse[0]['id']
        yield edge
