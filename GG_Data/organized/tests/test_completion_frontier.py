from copy import deepcopy
from replay_reduced_downstream import model_frontier_value


def test_completed_model_binds_actual_catalog_without_changing_cpu_or_source_policy():
    old=dict(mapping={'path':'old-map','sha256':'a'},directions={'path':'old-dir','sha256':'b'},
        source_unit_refs=[{'path':'sealed-unit','sha256':'c'}],cpu_frontier={'path':'cpu','sha256':'d'},
        policy_hashes={'matching':'m','Event_source_policy':'e'})
    before=deepcopy(old)
    catalog=dict(mapping={'path':'new-map','sha256':'x'},directions={'path':'new-dir','sha256':'y'})
    result=model_frontier_value(old,{'path':'registry','sha256':'r'},{'runner':'s'},catalog,{'path':'baseline','sha256':'z'})
    assert result['mapping']==catalog['mapping']
    assert result['directions']==catalog['directions']
    for name in ['source_unit_refs','cpu_frontier','policy_hashes']:assert result[name]==old[name]
    assert result['derived_from_model']=={'path':'baseline','sha256':'z'}
    assert old==before
