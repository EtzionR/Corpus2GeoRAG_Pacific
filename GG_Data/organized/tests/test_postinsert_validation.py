"""Exact post-insert path: low SQLite heap, complete rows and corruption."""
import copy,importlib.util,json,sqlite3,subprocess,sys
from pathlib import Path
import pytest
import update_data_model as writer
from support.artifact_io import read
from test_track_integration import request,source_projection

ROOT=Path(writer.__file__).parent
SOURCE=Path(json.loads((ROOT/'POSTINSERT_BASELINE.json').read_text())['source'])

def prior_writer():
    spec=importlib.util.spec_from_file_location('before_postinsert_fix',SOURCE/'update_data_model.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

@pytest.fixture
def prepared(tmp_path,bundle,source_projection):
    call,_=request(tmp_path,bundle,source_projection)
    value=writer._prepare_request(call['data_version'],None,call['frontier_ref'],call['component_refs'])
    value['tables']['Mentions'][0]['raw']['synthetic_postinsert_types']=[True,1,1.0,-0.0,None]
    return value

def connection(factory=sqlite3.Connection):
    c=sqlite3.connect(':memory:',isolation_level=None,factory=factory)
    c.executescript((ROOT/'model_schema_v3.sql').read_text());return c

def test_full_postinsert_path_succeeds_where_old_full_sort_exhausts_heap(tmp_path):
    program=r'''
import copy,importlib.util,json,sqlite3,sys
from pathlib import Path
import update_data_model as current
root=Path(sys.argv[1]);kind=sys.argv[2]
sys.path.insert(0,str(Path(current.__file__).parent/'tests'))
from test_track_integration import request,source_projection
if kind=='old':
 source=Path(json.loads(Path('POSTINSERT_BASELINE.json').read_text())['source'])/'update_data_model.py'
 spec=importlib.util.spec_from_file_location('old_postinsert',source);w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
else:w=current
root.mkdir();fixture=json.loads(Path('fixtures/consumer.json').read_text())
call,_=request(root,fixture,source_projection.__wrapped__(root))
p=current._prepare_request(call['data_version'],None,call['frontier_ref'],call['component_refs'])
template=p['tables']['Mentions'][0]
p['tables']['Mentions']=[dict(copy.deepcopy(template),mention_id='generated-'+str(i),raw=dict(template['raw'],synthetic_payload='x'*8192,unknown=[True,1,1.0,-0.0,None])) for i in range(1024,0,-1)]
previous={t:[] for t in p['tables']};delta=w.model_delta(previous,p['tables']);observed=[]
class Observed(sqlite3.Connection):
 def execute(self,sql,parameters=()):
  if sql.startswith('SELECT row_json FROM '):
   counts={t:sqlite3.Connection.execute(self,'SELECT COUNT(*) FROM '+n).fetchone()[0] for t,n in current.TABLE_NAMES.items()}
   observed.append(dict(query=sql,counts_before_read=counts))
  return super().execute(sql,parameters)
c=sqlite3.connect(root/'synthetic.sqlite',isolation_level=None,factory=Observed)
c.executescript(Path('model_schema_v3.sql').read_text());c.execute('PRAGMA temp_store=MEMORY')
limit=c.execute('PRAGMA hard_heap_limit=4194304').fetchone()[0];assert limit==4194304
c.execute('BEGIN IMMEDIATE');error=None
try:w._apply_delta(c,previous,p,delta)
except MemoryError:error='MemoryError'
if kind=='old':
 assert error=='MemoryError' and any('FROM mentions ORDER BY ordinal' in v['query'] and v['counts_before_read']['Mentions']==1024 for v in observed)
 c.rollback()
else:
 assert error is None and observed==[],(error,observed)
 c.commit();assert c.execute('SELECT COUNT(*) FROM mentions').fetchone()[0]==1024
 current._verify_sql_projection(c,p)
 first=c.execute('SELECT mention_id,ordinal FROM mentions WHERE ordinal=0').fetchone()
 assert first==('generated-1024',0),first
c.close()
out=dict(kind=kind,status='PASS',sqlite_heap_limit=limit,error=error,full_readback_queries=observed,source_mentions=1024,synthetic_only=True)
(root/'result.json').write_text(json.dumps(out,indent=2));print(json.dumps(out))
'''
    results=[]
    for kind in ['old','new']:
        child=subprocess.run([sys.executable,'-B','-c',program,str(tmp_path/kind),kind],cwd=ROOT,capture_output=True,text=True,timeout=45)
        assert child.returncode==0,(kind,child.stdout,child.stderr)
        results.append(json.loads(child.stdout))
    assert results[0]['error']=='MemoryError' and results[1]['error'] is None

@pytest.mark.parametrize('fault',['none','typed-column','raw-json','missing-row','extra-row','ordinal','wkb','schema','dangling-fk'])
def test_postinsert_acceptance_matches_previous_validator(prepared,fault):
    results=[]
    for module in [prior_writer(),writer]:
        class Fault(sqlite3.Connection):
            injected=False
            def execute(self,sql,parameters=()):
                result=super().execute(sql,parameters)
                if not self.injected and sql.startswith('INSERT INTO relations('):
                    self.injected=True
                    if fault=='typed-column':super().execute("UPDATE entities SET name='changed' WHERE entity_id='Q1' AND type='LOC'")
                    elif fault=='raw-json':
                        value=json.loads(super().execute('SELECT row_json FROM mentions LIMIT 1').fetchone()[0]);value['raw']['synthetic_postinsert_types'][0]=1
                        super().execute('UPDATE mentions SET row_json=?',(writer._encoded(value).decode(),))
                    elif fault=='missing-row':super().execute('DELETE FROM mentions')
                    elif fault=='extra-row':super().execute("INSERT INTO entities VALUES('Q999','LOC','extra',999,?)",(writer._encoded(dict(entity_id='Q999',type='LOC',name='extra')).decode(),))
                    elif fault=='ordinal':super().execute('UPDATE mentions SET ordinal=ordinal+10')
                    elif fault=='wkb':super().execute("UPDATE geography SET geometry_wkb=X'00'")
                    elif fault=='schema':super().execute('CREATE INDEX unapproved_ordinal ON mentions(ordinal)')
                    elif fault=='dangling-fk':super().execute("UPDATE mentions SET entity_id='Q999',entity_type='LOC'")
                return result
        c=connection(Fault);previous={t:[] for t in prepared['tables']};delta=module.model_delta(previous,prepared['tables'])
        c.execute('BEGIN IMMEDIATE')
        try:
            module._apply_delta(c,previous,prepared,delta);accepted=True
        except (ValueError,sqlite3.Error):accepted=False
        finally:c.rollback();c.close()
        results.append(accepted)
    assert results==([True,True] if fault=='none' else [False,False]),(fault,results)

def test_reorder_updates_exact_ordinals_without_sorting_json(prepared):
    p=copy.deepcopy(prepared);row=p['tables']['Mentions'][0]
    p['tables']['Mentions']=[dict(copy.deepcopy(row),mention_id='second'),dict(copy.deepcopy(row),mention_id='first')]
    c=connection();c.execute('BEGIN IMMEDIATE');empty={t:[] for t in p['tables']}
    writer._apply_delta(c,empty,p,writer.model_delta(empty,p['tables']))
    changed=copy.deepcopy(p);changed['tables']['Mentions'].reverse()
    queries=[];c.set_trace_callback(queries.append)
    writer._apply_delta(c,p['tables'],changed,writer.model_delta(p['tables'],changed['tables']))
    assert not any('SELECT ROW_JSON FROM' in q.upper() and 'ORDER BY ORDINAL' in q.upper() for q in queries)
    assert c.execute("SELECT ordinal FROM mentions WHERE mention_id='first'").fetchone()[0]==0
    assert c.execute("SELECT ordinal FROM mentions WHERE mention_id='second'").fetchone()[0]==1
    writer._verify_sql_projection(c,changed);c.rollback();c.close()

def test_postinsert_model_integrity_still_rejects_non_sql_qid_reference(prepared):
    for module in [prior_writer(),writer]:
        p=copy.deepcopy(prepared);empty={t:[] for t in p['tables']};delta=module.model_delta(empty,p['tables'])
        # Relations endpoints are validated at the model level, not SQL FK.
        # Simulate mutation after delta formation to exercise the postcheck.
        p['tables']['Relations'][0]['subject_entity_id']='Q999999'
        c=connection();c.execute('BEGIN IMMEDIATE')
        with pytest.raises(ValueError,match='Dangling or non-QID'):module._apply_delta(c,empty,p,delta)
        c.rollback();c.close()
