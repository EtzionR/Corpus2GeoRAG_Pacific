"""Exact historical directional output and failure behavior under indexed lookup."""
import pytest
from support.default_edges import iter_default_edges


def row(source, target, name='edge'):
    return dict(id=name,source=source,target=target,shared_page_count=3,directional_strength=0.25)


def historical(rows):
    result=[]
    for r in rows:
        edge=dict(id=r['id'],source=r['source'],target=r['target'],type='CO_MENTIONED',
            count=r['shared_page_count'],strength=r['directional_strength'])
        if r['source']>r['target']:
            reverse=[x for x in rows if (x['source'],x['target'])==(r['target'],r['source'])]
            if len(reverse)!=1: raise ValueError('Missing unique reverse default support')
            edge['source_edge_id']=reverse[0]['id']
        result.append(edge)
    return result


@pytest.mark.parametrize('rows',[
    [], [row('Q1','Q2','forward')], [row('Q1','Q1','self')],
    [row('Q2','Q1','back'),row('Q1','Q2','forward')],
    [row('Q1','Q2','a'),row('Q2','Q1','b'),row('Q2','Q3','c'),row('Q3','Q2','d')]])
def test_same_rows_order_fields_and_reference(rows):
    assert list(iter_default_edges(rows)) == historical(rows)


@pytest.mark.parametrize('rows',[
    [row('Q2','Q1')],
    [row('Q2','Q1'),row('Q1','Q2','a'),row('Q1','Q2','duplicate')]])
def test_missing_or_duplicate_reverse_still_fails(rows):
    with pytest.raises(ValueError,match='Missing unique reverse'):
        list(iter_default_edges(rows))
