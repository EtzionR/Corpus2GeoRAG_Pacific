import pytest


def test_only_frozen_reduced_input_is_admitted():
    from replay_reduced_downstream import require_scope
    hand = {'data_version':'daniel_partof_20261103','batch_no':0,'CPU_units':521,'input_rows':170508}
    require_scope(hand, 'd85fd8896d119b75487c198ffc66d8d94336af1546c7f1a639786f3819b55cf8')


@pytest.mark.parametrize('change', [{'data_version':'legacy_full_47141678ff0f'}, {'CPU_units':5747}, {'batch_no':1}])
def test_full_corpus_or_other_baseline_is_rejected(change):
    from replay_reduced_downstream import require_scope
    hand = {'data_version':'daniel_partof_20261103','batch_no':0,'CPU_units':521,'input_rows':170508}|change
    with pytest.raises(ValueError, match='authorized frozen reduced'):
        require_scope(hand, 'd85fd8896d119b75487c198ffc66d8d94336af1546c7f1a639786f3819b55cf8')
