"""Frozen approved behavior; provenance is in fixtures/index.json."""
import hashlib, json
ORIGINAL='VERIFIED_ORIGINAL_CONTAINING_PLACEMENT'
REPRESENTATIVE='DETERMINISTIC_REPRESENTATIVE_NOT_PROVEN_ORIGINAL'


def digest(value):return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def source_for(row,manifest,raw_text):
    for field in ['page_id','wiki_site','processing_revision_id']:
        if row.get(field)!=manifest[field]:raise ValueError('SOURCE_SCOPE_MISMATCH: '+field)
    if row.get('processing_revision_sha256')!=manifest['source_sha256']:raise ValueError('SOURCE_REVISION_HASH_MISMATCH')
    if row['wiki_site']!='enwiki':raise ValueError('UNSUPPORTED_WIKI_SITE')
    page=row['page_id'];revision=row['processing_revision_id']
    if type(page)is not int or page<=0 or type(revision)is not int or revision<=0:raise ValueError('INVALID_WIKIPEDIA_ID')
    text=row.get('Text')
    if not isinstance(text,str) or not text:raise ValueError('MISSING_RETAINED_TEXT')
    extraction=row.get('extraction_revision_id')
    if extraction is not None and (type(extraction)is not int or extraction<=0):raise ValueError('INVALID_EXTRACTION_REVISION_ID')
    start,end=row.get('selected_raw_start'),row.get('selected_raw_end');surface=row.get('processing_surface')
    anchor_ok=(type(start)is int and type(end)is int and 0<=start<end<=len(raw_text)
        and isinstance(surface,str) and raw_text[start:end]==surface)
    # Prove a full quote span only from the existing local and raw offsets plus
    # exact character equality. A failed proof leaves the mapping explicitly null.
    quote_span=None
    local_start,local_end=row.get('start'),row.get('end')
    if anchor_ok and type(local_start)is int and type(local_end)is int and 0<=local_start<local_end<=len(text) and text[local_start:local_end]==surface:
        candidate=start-local_start
        if candidate>=0 and raw_text[candidate:candidate+len(text)]==text:quote_span=[candidate,candidate+len(text)]
    role=row.get('source_position_role')
    position=dict(source_position_role=role or 'UNKNOWN',representative=True if role==REPRESENTATIVE else False if role==ORIGINAL else None,
        proof_scope='PROCESSING_REVISION_ONLY',raw_anchor_span=[start,end] if anchor_ok else None,
        anchor_text=surface,anchor_verified=anchor_ok,retained_text_raw_span=quote_span,
        original_extraction_position_proven=bool(anchor_ok and role==ORIGINAL and extraction==revision))
    return dict(page=f'enwiki:{page}',page_id=page,wiki_site='enwiki',url=f'https://en.wikipedia.org/?curid={page}',
        processing_revision_url=f'https://en.wikipedia.org/w/index.php?oldid={revision}',occurrence_id=row['occurrence_id'],
        text=text,text_basis='EXACT_RETAINED_EXTRACTION_TEXT',processing_revision_id=revision,
        processing_revision_sha256=manifest['source_sha256'],extraction_revision_id=extraction,position=position)


def deduplicate(sources):
    unique={}
    for source in sources:
        value={k:v for k,v in source.items() if k not in ['occurrence_id','occurrence_ids']};key=digest(value)
        if key not in unique:unique[key]=dict(value,occurrence_ids=set())
        unique[key]['occurrence_ids'].update(source.get('occurrence_ids',[source['occurrence_id']]))
    result=[]
    for source in unique.values():
        ids=sorted(source['occurrence_ids']);result.append(dict(source,occurrence_id=ids[0],occurrence_ids=ids))
    return sorted(result,key=lambda x:(x['page_id'],x['processing_revision_id'],x['occurrence_id']))


def source_for_decision(row,manifest,raw_text,decision):
    """Cite the verified completed anchor while keeping raw NER fields intact."""
    evidence=(decision or {}).get('evidence',{})
    if evidence.get('method')!='native-event-visible-context-correction-v1':return source_for(row,manifest,raw_text)
    visible=evidence['verified_visible_surface'];left,right=visible['raw_span']
    if raw_text[left:right]!=visible['text']:raise ValueError('CORRECTED_CITATION_ANCHOR_DIFFERS')
    derived=dict(row,processing_surface=visible['text'],selected_raw_start=left,selected_raw_end=right)
    result=source_for(derived,manifest,raw_text)
    result['position'].update(anchor_derivation=evidence['method'],original_NER_span=[row['start'],row['end']])
    return result


def attach_sources(graph,by_node):
    result=dict(graph);nodes=[]
    for node in graph['nodes']:
        added=by_node.get(node['id'],[])
        nodes.append(dict(node,sources=list(node.get('sources',[]))+added) if added else dict(node))
    result['nodes']=nodes
    return result
