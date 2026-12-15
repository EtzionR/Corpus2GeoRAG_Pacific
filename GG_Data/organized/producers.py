"""Fixed offline downstream producers; reuse existing policies and cached sources.

Each function receives pinned inputs and its own output directory. The native
consumer is a retained model producer/reference, not production publication.
"""
from pathlib import Path
import sqlite3
import zlib

from source import SCOPE_FIELDS,validate_unit
from source_artifacts import artifact_ref,read_bytes,read_json,write_json
from support.artifact_io import content_hash
from support.backend import configure


def prepare_snapshot(units,original_frontier,version_root,output):
    """Persist admitted unit revisions privately and seal their current snapshot.

    No unit withdrawal is inferred from absence. Model correction authorization
    remains separate and is enforced by update_data_model before its commit.
    """
    modules=configure(output);frontier=read_json(original_frontier)
    root=Path(version_root);root.mkdir(parents=True,exist_ok=True)
    store=modules['store'].ContributionStore(root/'contributions.sqlite')
    loaded=[read_json(ref) for ref in units]
    wanted={tuple(unit['manifest'][k] for k in SCOPE_FIELDS) for unit in loaded}
    try:
        if set(store.active_units())-wanted:raise ValueError('Explicit source-unit withdrawal contract required')
        for unit in loaded:
            validate_unit(unit)
            scope=[unit['manifest'][k] for k in SCOPE_FIELDS]
            heads=[r for r in frontier['frontier'] if content_hash(r['scope'])==content_hash(scope)]
            if len(heads)!=1 or content_hash(heads[0]['active_head'])!=content_hash(dict(version=unit['version'],sha256=content_hash(unit))):
                raise ValueError('Source unit is not an admitted original active head')
            source=dict(path=unit['manifest']['source_path'],sha256=unit['manifest']['source_sha256'])
            raw=read_bytes(source)
            key=modules['store'].scope_key(unit['manifest'])
            if store.db.execute('SELECT 1 FROM active WHERE scope=?',(key,)).fetchone():
                store.apply(unit,raw)
            else:
                # Bootstrap a previously admitted active snapshot, not a new
                # decision. Preserve prior_version; earlier history is not faked.
                payload=modules['store'].encoded(unit)
                store.db.execute('BEGIN IMMEDIATE')
                try:
                    seq=store.db.execute('INSERT INTO contributions(scope,version,sha256,payload) VALUES(?,?,?,?)',
                        (key,unit['version'],content_hash(unit),zlib.compress(payload))).lastrowid
                    store.db.execute('INSERT INTO active(scope,seq) VALUES(?,?)',(key,seq))
                    store.db.execute('COMMIT')
                except BaseException:
                    store.db.execute('ROLLBACK');raise
        database=Path(output)/'cpu.sqlite'
        with sqlite3.connect(database) as target:store.db.backup(target)
        history=store.db.execute('SELECT COUNT(*) FROM contributions').fetchone()[0]
    finally:store.close()
    selected=[r for r in frontier['frontier'] if tuple(r['scope']) in wanted]
    if len(selected)!=len(units):raise ValueError('Duplicate or missing source units')
    result=dict(frontier,database=artifact_ref(database),canonical_source_store=str(root/'contributions.sqlite'),
        active_units=len(selected),history_contributions=history,frontier=selected,frontier_sha256=content_hash(selected),
        reader=artifact_ref(modules['reader'].__file__),original_frontier=original_frontier,
        history_import='ADMITTED_ACTIVE_HEADS_ONLY_EARLIER_HISTORY_NOT_COPIED',
        corpus_frontier_units=frontier['active_units'],canonical_store_write_allowed=False)
    return write_json(output,'cpu_frontier.json',result)


def prepare_counts(frontier,output):
    module=configure(output.parent)['counts'];folder=output/'native'
    module.prepare_consumer_inputs(frontier,folder)
    return artifact_ref(folder/'receipt.json')


def prepare_events(frontier,counts,matching_refs,config_ref,output):
    """Execute the existing full Event compute at these exact admitted heads."""
    module=configure(output.parent)['event'];prepared=read_json(counts);config=read_json(config_ref)
    entries=[]
    for ref in matching_refs:
        matching=read_json(ref)
        entries.append(dict(unit=matching['unit_ref'],outcomes=matching['policy_verification'],matching=ref))
    inventory=write_json(output,'active_units.json',dict(units=entries,frozen_frontier=frontier))
    config.update(active_units=inventory,frozen_cpu_frontier=frontier,counts_snapshot=prepared['counts_snapshot'],
        count_receipt=prepared['consumer_inputs']['count_receipt'])
    current=write_json(output,'config.json',config)
    hand=module.refresh(current,output/'generation')
    result=dict(status='VERIFIED_GENERIC_CURRENT_EVENT_FRONTIER',frozen_frontier=frontier,
        route=artifact_ref(output/'generation/handoff.json'),count_receipt=config['count_receipt'],
        native_registry=config['native_registry'],source_policy=config['source_policy'],config=current,
        processor=hand['processor'],units=len(entries),source_gaps=hand['source_gaps'],
        full_process_completion=False,publication=False)
    return write_json(output,'event.json',result)


def prepare_ordinary(frontier,event,output):
    module=configure(output.parent)['ordinary'];folder=output/'native'
    module.produce_ordinary_relations(frontier,event,folder)
    return artifact_ref(folder/'HANDOFF.json')


def prepare_geometry(frontier,counts,resources,output):
    module=configure(output.parent)['geometry'];folder=output/'native'
    module.prepare_geometry(frontier,counts,folder,source_resources_descriptor=resources)
    return artifact_ref(folder/'PUBLISHER_HANDOFF.json')


def prepare_native_model(counts,event,ordinary,geometry,output):
    modules=configure(output.parent);folder=output/'native'
    modules['consumer'].materialize_frozen_consumer(folder,event_handoff=event,
        ordinary_handoff=ordinary,geo_handoff=geometry,count_preparation=counts)
    return artifact_ref(folder/'VERIFIED_HANDOFF.json')
