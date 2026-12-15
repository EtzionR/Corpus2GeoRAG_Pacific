"""Run the historical source-only completion for the pinned reduced input only."""
import hashlib
import importlib
import json
import os
from pathlib import Path
import shutil
import sys
import threading
import time

import psutil
from support.backend import configure

HERE = Path(__file__).resolve().parent
APPROVED = HERE.parent/'geoai_integration/candidate_p05'
JOB = APPROVED/'runs/jobs/partof521_organized_resume1'
OWNER = HERE/'reduced_outputs'


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def main():
    if shutil.disk_usage(HERE).free < 12*1024**3:
        raise ValueError('Preparation reserve unavailable')
    handoff = read(HERE.parent/'geoai_integration/partof_comparison100/FULL_CORPUS_HANDOFF.json')
    if handoff['data_version'] != 'daniel_partof_20261103' or handoff['batch_no'] != 0:
        raise ValueError('Not the authorized frozen reduced-input batch')
    receipt_ref = read(JOB/'ordinary-1/native/HANDOFF.json')['relation_receipt']
    with Path(receipt_ref['path']).open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != receipt_ref['sha256']:
            raise ValueError('Reduced count/relationship receipt changed')
    receipt = read(receipt_ref['path'])
    qids = sorted(row['qid'] for row in receipt['projection']['counts']['identity_counts'])
    if len(qids) != 4821 or len(set(qids)) != len(qids):
        raise ValueError('Reduced accepted identity scope differs')
    prior = read(JOB/'event-1/event.json')['native_registry']
    OWNER.mkdir(exist_ok=True)
    configure(OWNER)
    module = importlib.import_module('pipeline.stages.relations.registry_completion')
    sys.addaudithook(lambda event, args: (_ for _ in ()).throw(RuntimeError('Offline completion blocks network'))
                    if event == 'socket.connect' else None)
    start = time.monotonic()
    done = threading.Event()
    def monitor():
        process = psutil.Process()
        while not done.wait(10):
            free = shutil.disk_usage(HERE).free
            rss = process.memory_info().rss
            elapsed = time.monotonic()-start
            print(json.dumps(dict(phase='PINNED_LOCAL_SOURCE_COMPLETION', elapsed_seconds=round(elapsed,1),
                pid=os.getpid(), free_bytes=free, rss_bytes=rss)), flush=True)
            if free < 12*1024**3 or rss > 8*1024**3 or elapsed > 600:
                print(json.dumps(dict(status='STOPPED_OWN_SOURCE_COMPLETION_GUARD',
                    full_corpus_touched=False, model_written=False)), flush=True)
                os._exit(82)
    threading.Thread(target=monitor, daemon=True).start()
    print(json.dumps(dict(phase='START', accepted_reduced_QIDs=len(qids), network_allowed=False,
                         owner=str(OWNER), full_corpus_frozen=True)), flush=True)
    try:
        result = module.complete_registry(qids, prior_registry=prior['path'], prior_sha256=prior['sha256'],
            output_dir=OWNER/'native_registry_0001', output_owner=OWNER, max_public_qids=0)
    finally:
        done.set()
    print(json.dumps(dict(status=result['status'], completed_QIDs=len(result['completed_qids']),
        missing_QIDs=len(result['missing_qids']), network_requests=result['network_requests'],
        registry=result['native_registry'], elapsed_seconds=round(time.monotonic()-start,1),
        model_written=False, batch0_unchanged=True)), flush=True)


if __name__ == '__main__':
    main()
