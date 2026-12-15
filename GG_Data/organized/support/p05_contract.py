"""Exact selected P05 guards; source pins in fixtures/p05_lineage.json."""
import re
VERSION_FIELDS=("schema_version","data_version","batch_no","parent_batch_no","frontier_sha256")

def _validate_version(version):
    """Require an explicit model identity and a contiguous committed batch chain."""
    if any(key not in version for key in VERSION_FIELDS):
        raise ValueError('Missing explicit model version field')
    for key in ('schema_version', 'data_version'):
        value = version[key]
        if not isinstance(value, str) or not value or value != value.strip():
            raise ValueError('Explicit nonempty ' + key + ' is required')
    batch, parent = version['batch_no'], version['parent_batch_no']
    if type(batch) is not int or batch < 0:
        raise ValueError('batch_no must be a nonnegative integer')
    if (batch == 0 and parent is not None) or (batch > 0 and (type(parent) is not int or parent != batch - 1)):
        raise ValueError('Batch must name its contiguous parent; batch zero has no parent')
    if not isinstance(version['frontier_sha256'], str) or not re.fullmatch('[0-9a-f]{64}', version['frontier_sha256']):
        raise ValueError('Exact lowercase frontier SHA-256 required')

def validate_model_envelope(model_ref, manifest, bundle):
    """Reject mixing schema, version, batch, parent or frontier across export inputs.

    The writer and caller still verify files, SQL commit and source scope. This
    check alone cannot turn a placeholder database into a committed model.
    """
    _validate_version(model_ref)
    for record in (manifest, bundle):
        for key in VERSION_FIELDS:
            if key not in record or type(record[key]) is not type(model_ref[key]) or record[key] != model_ref[key]:
                raise ValueError('Mixed model ' + key)

def validate_route_versions(unit, required, stages):
    """Reject route evidence produced for an older decision on the same source.

    Missing execution stays missing for the existing route verifier. A receipt
    that is present must name the unit's exact active decision version.
    """
    version = unit.get('version')
    if not isinstance(version, str) or not version:
        raise ValueError('Explicit unit decision version required')
    for route, ids in required.items():
        if ids and route in stages and stages[route].get('decision_version') != version:
            raise ValueError('Route decision version differs: ' + route)
