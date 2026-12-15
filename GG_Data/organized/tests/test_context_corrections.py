import copy
import correct_identities as correction


NAMES = {'Battle of Tarawa': {'Q1'}, 'Battle of Saipan': {'Q2'},
         'Battle of Iwo Jima': {'Q3'}, 'Doolittle Raid': {'Q4'},
         'Battle of Guam': {'Q5', 'Q6'}}


def member(text, word, kind='MISC'):
    a=text.index(word)
    return dict(word=word,entity_group=kind,prepared_text=text,processing_surface=word,
        processing_surface_start=a,processing_surface_end=a+len(word),
        selected_raw_start=a,selected_raw_end=a+len(word))


def refine(m, qid=None, links=(), protected=False):
    return correction.refine(m, qid, m['prepared_text'], links, NAMES, protected=protected)


def test_same_truncated_surface_gets_distinct_source_supported_names():
    a=refine(member('The Battle of Tarawa was fought.', 'Battle of'),'Q2')
    b=refine(member('After the Battle of Saipan in June.', 'Battle of'),'Q2')
    assert (a['qid'],a['surface'])==('Q1','Battle of Tarawa')
    assert (b['qid'],b['surface'])==('Q2','Battle of Saipan')


def test_doolittle_raid_canonical_event_name_is_not_the_person():
    m=member('Following the Doolittle Raid, the crews returned.', 'Doolittle Raid')
    before=copy.deepcopy(m);result=refine(m,'Q366547')
    assert result['qid']=='Q4' and result['status']=='IDENTITY'
    assert m==before


def test_iwo_island_context_is_pending_despite_event_link():
    m=member('The islands, such as Iwo Jima, were uninhabited.', 'Iwo Jima','LOC')
    a,b=m['selected_raw_start'],m['selected_raw_end']
    value=refine(m,'Q3',[dict(anchor_start=a,anchor_end=b,anchor_text='Iwo Jima',candidate_qids=['Q3'],status='IN',target_title='Battle of Iwo Jima')])
    assert value['status']=='PENDING' and value['qid'] is None


def test_two_guam_events_require_target_disambiguation():
    m=member('The Battle of Guam began.', 'Battle of Guam')
    assert refine(m,'Q5')['status']=='PENDING'
    a,b=m['selected_raw_start'],m['selected_raw_end']
    result=refine(m,None,[dict(anchor_start=a,anchor_end=b,anchor_text='Battle of Guam',candidate_qids=['Q6'],status='IN',target_title='Battle of Guam (1944)')])
    assert result['qid']=='Q6'


def test_incomplete_or_unproven_surface_never_becomes_a_match():
    assert refine(member('A Battle of unknown name.', 'Battle of'),'Q2')['status']=='PENDING'
    m=member('The Battle of Tarawa began.', 'Battle of');m['selected_raw_start']+=1
    assert refine(m,'Q2')['status']=='PENDING'


def test_valid_neighbours_and_protected_identity_are_not_silently_overwritten():
    assert refine(member('Jimmy Doolittle flew.', 'Jimmy Doolittle','PER'),'Q366547') is None
    assert refine(member('Iwo Jima is an island.', 'Iwo Jima','LOC'),'Q187759') is None
    assert refine(member('Battle of Iwo Jima began.', 'Battle of Iwo Jima'),'Q3') is None
    assert refine(member('Doolittle Raid began.', 'Doolittle Raid'),'Q99',protected=True)['status']=='PENDING'


def test_replacement_preserves_source_members_and_rejects_wrong_prior():
    import pytest
    unit=dict(version='before',prior_version=None,manifest={},occurrences=[dict(member('Battle of Tarawa began.','Battle of'),occurrence_id='a',source_row_index=0)],
        decisions=[dict(occurrence_id='a',qid='Q2',evidence={'old':True})],pending_evidence=[])
    change=dict(occurrence_id='a',changed=True,before=dict(status='IDENTITY',qid='Q2',surface='Battle of'),
        after=refine(unit['occurrences'][0],'Q2'))
    before=copy.deepcopy(unit)
    actual=correction.replacement(unit,[change],dict(path='audit.json',sha256='a'*64))
    assert actual['decisions'][0]['qid']=='Q1'
    assert actual['occurrences']==unit['occurrences'] and unit==before
    assert actual['prior_version']=='before' and actual['version']!='before'
    change['before']['qid']='Q999'
    with pytest.raises(ValueError,match='prior'):correction.replacement(unit,[change],dict(path='audit.json',sha256='a'*64))


def test_corrected_citation_uses_proved_full_anchor_without_changing_ner():
    from support.citations import source_for_decision
    raw='The Battle of Tarawa began.';m=member(raw,'Battle of')
    m.update(wiki_site='enwiki',page_id=1,processing_revision_id=2,processing_revision_sha256='a'*64,
        Text=raw,start=4,end=13,occurrence_id='a',source_position_role='VERIFIED_ORIGINAL_CONTAINING_PLACEMENT',extraction_revision_id=None)
    before=copy.deepcopy(m);proposal=refine(m,'Q2')
    decision=dict(evidence=dict(method=correction.VERSION,verified_visible_surface=dict(text=proposal['surface'],raw_span=proposal['raw_span'])))
    source=source_for_decision(m,dict(wiki_site='enwiki',page_id=1,processing_revision_id=2,source_sha256='a'*64),raw,decision)
    assert source['position']['anchor_text']=='Battle of Tarawa'
    assert source['position']['anchor_verified'] is True and m==before
