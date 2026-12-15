"""One isolated runner, durable stage checkpoints and exact immutable replay.

The model writer owns model batches/corrections. This file records pipeline
progress only; it never edits CPU contributions or admits production completion.
"""
import json
from pathlib import Path
import sqlite3

from source_artifacts import read_bytes,write_json
from support.artifact_io import content_hash


def verify_refs(value):
    """Recheck every explicit artifact before reusing a saved stage result."""
    if isinstance(value,dict):
        if set(value)=={'path','sha256'}:read_bytes(value)
        else:
            for child in value.values():verify_refs(child)
    elif isinstance(value,list):
        for child in value:verify_refs(child)


class RunState:
    """Hold one SQLite owner lock while persisting checkpoints separately.

    A crash releases the lock. A started/failed stage gets a new attempt directory;
    partial outputs remain available for diagnosis and are never overwritten.
    """
    def __init__(self,root,binding):
        self.root=Path(root).resolve();self.root.mkdir(parents=True,exist_ok=True)
        self.lock=None;self.db=None
        try:
            self.lock=sqlite3.connect(self.root/'owner.sqlite',timeout=0,isolation_level=None)
            self.lock.execute('BEGIN EXCLUSIVE')
            write_json(self.root,'run_binding.json',binding)
            self.db=sqlite3.connect(self.root/'checkpoints.sqlite',timeout=0,isolation_level=None)
            self.db.execute('PRAGMA synchronous=FULL')
            self.db.execute('CREATE TABLE IF NOT EXISTS stages(name TEXT PRIMARY KEY,input_sha256 TEXT NOT NULL,status TEXT NOT NULL,attempt INTEGER NOT NULL,result_json TEXT,error TEXT)')
        except BaseException:
            self.close();raise

    def __enter__(self):return self

    def __exit__(self,*args):self.close()

    def close(self):
        if self.db is not None:self.db.close();self.db=None
        if self.lock is not None:self.lock.close();self.lock=None

    def stage(self,name,inputs,execute):
        """Execute once or return the exact pinned prior result after a crash.

        execute receives its private attempt directory and returns JSON containing
        artifact references. A failed model export can retry its committed batch.
        """
        verify_refs(inputs);digest=content_hash(inputs)
        previous=self.db.execute('SELECT input_sha256,status,attempt,result_json FROM stages WHERE name=?',(name,)).fetchone()
        if previous and previous[0]!=digest:raise ValueError('Changed stage inputs require a new run: '+name)
        if previous and previous[1]=='DONE':
            result=json.loads(previous[3]);verify_refs(result);return result
        attempt=1 if previous is None else previous[2]+1
        folder=self.root/(name+'-'+str(attempt));folder.mkdir(exist_ok=False)
        self.db.execute("INSERT INTO stages VALUES(?,?,'STARTED',?,NULL,NULL) ON CONFLICT(name) DO UPDATE SET status='STARTED',attempt=excluded.attempt,result_json=NULL,error=NULL",(name,digest,attempt))
        try:
            result=execute(folder)
            verify_refs(inputs);verify_refs(result)
            encoded=json.dumps(result,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
            receipt=write_json(folder,'stage_result.json',dict(stage=name,input_sha256=digest,result=result))
            read_bytes(receipt)
            self.db.execute("UPDATE stages SET status='DONE',result_json=? WHERE name=?",(encoded,name))
            print('STAGE_DONE '+name,flush=True)
            return result
        except BaseException as error:
            self.db.execute("UPDATE stages SET status='FAILED',error=? WHERE name=?",(type(error).__name__+': '+str(error),name))
            raise
