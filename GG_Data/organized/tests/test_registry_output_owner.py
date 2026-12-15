"""Output isolation only; keep historical native-record selection policy."""
import importlib
from pathlib import Path
import json
import pytest
from support.backend import configure


def setup_registry(tmp_path, monkeypatch):
    configure(tmp_path/'backend')
    module = importlib.import_module('pipeline.stages.relations.registry_completion')
    readonly = tmp_path/'historical-source-catalog'; readonly.mkdir()
    monkeypatch.setattr(module, 'PAIR', readonly)
    prior = tmp_path/'prior.json'
    prior.write_text(json.dumps({'selected_references': {}, 'native_producer_graph': {}}), encoding='utf-8')
    owner = tmp_path/'isolated-output'; owner.mkdir()
    return module, prior, owner


def test_explicit_owner_writes_only_isolated_generation_and_replays(tmp_path, monkeypatch):
    module, prior, owner = setup_registry(tmp_path, monkeypatch)
    before = prior.read_bytes()
    call = dict(prior_registry=prior, prior_sha256=module.sha(prior), output_dir=owner/'generation',
                output_owner=owner, max_public_qids=0)
    try:
        result = module.complete_registry([], **call)
    except TypeError as error:
        pytest.fail('Historical completion cannot yet select a separate safe output owner: '+str(error))
    marker = owner/'generation/completion_receipt.json'
    stat = marker.stat().st_mtime_ns
    assert result['network_requests'] == 0
    assert module.complete_registry([], **call) == result
    assert marker.stat().st_mtime_ns == stat
    assert prior.read_bytes() == before
    assert list(module.PAIR.iterdir()) == []


def test_explicit_owner_rejects_path_escape_before_creating_output(tmp_path, monkeypatch):
    module, prior, owner = setup_registry(tmp_path, monkeypatch)
    target = owner/'..'/'escaped'
    with pytest.raises(ValueError, match='ownership'):
        module.complete_registry([], prior_registry=prior, prior_sha256=module.sha(prior),
            output_dir=target, output_owner=owner, max_public_qids=0)
    assert not target.exists()
