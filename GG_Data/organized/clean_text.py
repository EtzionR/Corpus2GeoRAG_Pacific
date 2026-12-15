"""Approved category cleaning with exact origins; original unit rows stay intact.

Body/infobox prose stays IN; references, notes, media, body tables and coordinate
syntax stay OUT. Unknown standalone syntax stays pending. The frozen helper
comments carry the original category examples and display-family rules.
"""
from pathlib import Path

from source_artifacts import artifact_ref, read_bytes, read_json, write_json

HERE = Path(__file__).resolve().parent


def _policy():
    """Load only isolated runtime helpers after checking their exact byte pins."""
    manifest = artifact_ref(HERE/'support/cleaning/source_manifest.json')
    for item in read_json(manifest):
        read_bytes(dict(path=str(HERE/item['output']), sha256=item['output_sha256']))
    from support.cleaning import narrow_source_policy
    return narrow_source_policy


def cleaning_view(raw):
    """The USS Hornet display retains its exact source origins; raw is untouched."""
    policy = _policy()
    view = policy.build_view(raw)
    return dict(cleaned_text=view['cleaned_text'], origins=[list(pair) for pair in view['origins']],
        origin_segments=policy.origin_segments(view['origins']), codes=list(view['codes']), geo=view['geo'])


def classify_span(raw, start, end):
    """Classify an explicit verified-source interval; never find/relocate a mention."""
    policy = _policy()
    return list(policy.classify(policy.build_view(raw), start, end))


def prepare_text(source_ref, output_dir):
    """Return a pinned cleaned source view; do not filter or rewrite original rows."""
    from source import validate_unit
    value = read_json(source_ref)
    unit = value['unit']
    validate_unit(unit)
    if read_json(value['unit_ref']) != unit:
        raise ValueError('Prepared source differs from original unit')
    expected_source = dict(path=unit['manifest']['source_path'], sha256=unit['manifest']['source_sha256'])
    if value['source'] != expected_source:
        raise ValueError('Prepared source binding differs')
    raw = read_bytes(expected_source).decode('utf8')
    result = dict(stage='approved_category_source_view', source_unit=source_ref, source=expected_source,
        raw_sha256=expected_source['sha256'], raw_length=len(raw), **cleaning_view(raw),
        policy_source_sha256='94d1629eccac04a7c7b1a70066c3ae0a4008afac4aa53ecb3cd0e54027e4732e',
        runtime_manifest=artifact_ref(HERE/'support/cleaning/source_manifest.json'),
        adapter=artifact_ref(Path(__file__)), completion_admitted=False)
    read_bytes(source_ref)
    read_bytes(value['unit_ref'])
    read_bytes(expected_source)
    return write_json(output_dir, 'text.json', result)
