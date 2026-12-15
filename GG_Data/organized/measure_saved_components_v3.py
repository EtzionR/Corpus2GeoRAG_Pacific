"""Read-only sizing of the ALREADY prepared reduced components. No model DB.

One streaming pass per pinned component, one row object at a time. This does
not invoke producers, matching, _prepare_request or update_data_model.
"""
import csv,hashlib,json,time,shutil
from pathlib import Path
import psutil
import ijson.backends.python as parser
from ijson.common import ObjectBuilder
from support import storage_json_v3 as codec
import update_data_model as writer

HERE=Path(__file__).resolve().parent
SAVED=HERE.parent/'geoai_reduced_official_completion_20261104/reduced_outputs/replay_0008/result.json'


def main():
    result=json.loads(SAVED.read_text(encoding='utf-8'))
    if result['data_version_proposed']!='daniel_partof_20261103_native_completion_v1':raise ValueError('Wrong reduced version')
    stats={name:dict(rows=0,row_json_bytes=0,typed_column_upper_bytes=0,pk_column_upper_bytes=0,
        maximum_row_json_bytes=0,maximum_sql_row_upper_bytes=0,key_presence_bytes=0) for name in writer.TABLE_KEYS}
    fields={'Entities':['entity_id','type','name'],'Mentions':['mention_id','entity_id','entity_type','wiki_site','wiki_page_id'],
        'Wiki Pages':['wiki_site','wiki_page_id','counterpart_site','counterpart_page_id'],
        'Relations':['observation_id','subject_entity_id','object_entity_id','count'],'Events':['event_id'],'Geography':['place_id']}
    refs={};source_coverage=None;started=time.monotonic();process=psutil.Process();peak=0;file_reports=[]
    def scalar_size(value):
        return len(value.encode('utf-8')) if isinstance(value,str) else 0 if value is None else 9
    for name,ref in result['components'].items():
        path=Path(ref['path']);digest=hashlib.sha256()
        class Reader:
            def read(self,size=-1):
                data=stream.read(size);digest.update(data);return data
        builder=None;root_prefix=None;kind=None;frames=[];count=0
        with path.open('rb') as stream:
            for prefix,event,value in parser.parse(Reader(),use_float=True):
                if event=='start_map':frames.append(dict(prefix=prefix,count=0,key=None,values={}))
                elif event=='map_key':frames[-1]['count']+=1;frames[-1]['key']=value
                elif event in {'string','number','boolean','null'} and frames:
                    frame=frames[-1];key=frame['key']
                    if key in {'path','sha256'} and prefix==frame['prefix']+'.'+key:frame['values'][key]=value
                if builder is None:
                    table=next((t for t in writer.TABLE_KEYS if prefix=='tables.'+t+'.item'),None)
                    if event=='start_map' and (table or (name=='source_units' and prefix=='coverage')):
                        builder=ObjectBuilder();root_prefix=prefix;kind=table or 'coverage'
                if builder is not None:
                    builder.event(event,value)
                    if prefix==root_prefix and event=='end_map':
                        row=builder.value
                        if kind=='coverage':source_coverage=row
                        else:
                            item=stats[kind];size=codec.stats(row)['bytes']
                            typed=sum(scalar_size(row.get(k)) for k in fields[kind])+18
                            key=sum(scalar_size(row.get(k)) for k in writer.TABLE_KEYS[kind])+18
                            item['rows']+=1;item['row_json_bytes']+=size;item['typed_column_upper_bytes']+=typed;item['pk_column_upper_bytes']+=key
                            item['maximum_row_json_bytes']=max(item['maximum_row_json_bytes'],size)
                            item['maximum_sql_row_upper_bytes']=max(item['maximum_sql_row_upper_bytes'],size+typed+256)
                            item['key_presence_bytes']+=codec.stats(sorted(row))['bytes']+1
                            count+=1
                            if count%10000==0:
                                peak=max(peak,process.memory_info().rss)
                                print(json.dumps(dict(component=name,rows=count,elapsed=round(time.monotonic()-started,1),rss=peak)),flush=True)
                                if peak>1024**3 or time.monotonic()-started>300:raise RuntimeError('Read-only sizing budget exceeded')
                        builder=None
                if event=='end_map':
                    frame=frames.pop()
                    if frame['count']==2 and set(frame['values'])=={'path','sha256'}:
                        r=frame['values'];refs[str(Path(r['path']).resolve())]=r['sha256']
        if digest.hexdigest()!=ref['sha256']:raise ValueError('Saved component hash differs: '+name)
        refs[str(path.resolve())]=ref['sha256']
        file_reports.append(dict(component=name,bytes=path.stat().st_size,sha256=digest.hexdigest()))
        print('COMPONENT_SIZED',name,flush=True)
    n=sum(v['rows'] for v in stats.values());t=sum(v['row_json_bytes'] for v in stats.values())
    report=dict(full_model_written=False,CPU_run=False,input=SAVED.as_posix(),components=file_reports,tables=stats,
        total_rows=n,canonical_business_row_bytes=t,discovered_artifact_refs=len(refs),
        artifact_pin_json_bytes=codec.stats(refs)['bytes'],source_coverage_json_bytes=codec.stats(source_coverage)['bytes'],
        peak_rss_sampled_bytes=max(peak,process.memory_info().rss),elapsed_seconds=round(time.monotonic()-started,2),
        free_bytes={v:shutil.disk_usage(v+':/').free for v in ['C','D']})
    (HERE/'SAVED_REDUCED_SIZE_MEASUREMENTS.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k not in {'components','tables'}}),flush=True)


if __name__=='__main__':main()
