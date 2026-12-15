from support.model_inputs import citation_assignments


def test_verified_event_role_retains_exact_qid_and_original_ner_role():
    unit=dict(occurrences=[dict(occurrence_id='a',entity_group='MISC'),dict(occurrence_id='b',entity_group='PER')],
        decisions=[dict(occurrence_id='a',qid='Q1'),dict(occurrence_id='b',qid='Q2')])
    assert citation_assignments(unit,[],{'Q1'})==[('a','Q1::MISC'),('a','Q1::event'),('b','Q2::PER')]


def test_no_event_role_for_none_or_unrecognized_identity_and_no_duplicate():
    unit=dict(occurrences=[dict(occurrence_id='a',entity_group='event'),dict(occurrence_id='b',entity_group='MISC')],
        decisions=[dict(occurrence_id='a',qid='Q1'),dict(occurrence_id='b',qid=None)])
    assert citation_assignments(unit,[dict(occurrence_id='a',status='RESOLVED',accepted_event_qids=['Q1'])],{'Q1'})==[('a','Q1::event')]
