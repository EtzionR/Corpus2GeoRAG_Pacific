"""Isolated six-table storage from pinned full projections; no policy inference.

Current-source projection and pipeline admission remain separate. See
WRITER_TRANSPORT.md for explicit synthetic transport and recovery boundaries.
"""

import hashlib
import json
import re
from copy import deepcopy
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import uuid
from support import journal_v3 as journal
from support import storage_json_v3 as stream_json


TABLE_KEYS = {"Entities": ("entity_id", "type"), "Mentions": ("mention_id",),
              "Wiki Pages": ("wiki_site", "wiki_page_id"), "Geography": ("place_id",),
              "Events": ("event_id",), "Relations": ("observation_id",)}
SCHEMA_VERSION = "geoai-six-table-v1"
TABLE_NAMES = {"Entities": "entities", "Mentions": "mentions", "Wiki Pages": "wiki_pages",
               "Geography": "geography", "Events": "events", "Relations": "relations"}
COMPONENTS = ("counts", "source_units", "events", "relations", "geography", "special_cases")
VERSION_FIELDS = ("schema_version", "data_version", "batch_no", "parent_batch_no", "frontier_sha256")
PROJECTION_FIELDS = ("metadata", "mapping", "directions", "active_views", "active_LOC",
                     "event_observation_ids", "citations_by_node", "special_cases", "consumer_projection")


def model_request_key(*, data_version, schema_version, parent_batch_no,
                      frontier_sha256, source_hashes, policy_hashes, code_hashes):
    """Return a deterministic update ID from explicit version and evidence hashes.

    For example, replaying the same frozen frontier with the same parent gives the
    same key; changing its matching policy or model code gives another key. Paths
    are deliberately excluded: the caller must verify immutable bytes separately.
    """
    for name, value in (("data_version", data_version), ("schema_version", schema_version)):
        if not isinstance(value, str) or not value or value != value.strip():
            raise ValueError(f"{name} must be an explicit nonempty literal name")
    if parent_batch_no is not None and (type(parent_batch_no) is not int or parent_batch_no < 0):
        raise ValueError("parent_batch_no must be null or a nonnegative integer")

    for name, hashes in (("sources", source_hashes), ("policies", policy_hashes),
                         ("code", code_hashes)):
        if not isinstance(hashes, dict) or not hashes:
            raise ValueError(f"{name} must contain named evidence hashes")
        if any(not isinstance(key, str) or not key or key != key.strip() for key in hashes):
            raise ValueError(f"{name} contains an invalid evidence name")
    values = [frontier_sha256, *source_hashes.values(), *policy_hashes.values(), *code_hashes.values()]
    if any(not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value) for value in values):
        raise ValueError("Evidence must use exact lowercase SHA-256 digests")

    request = dict(data_version=data_version, schema_version=schema_version,
                   parent_batch_no=parent_batch_no, frontier_sha256=frontier_sha256,
                   source_hashes=source_hashes, policy_hashes=policy_hashes, code_hashes=code_hashes)
    raw = json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def validate_model_integrity(tables):
    """Check the six business keys and references without changing any row.

    Input is a dict of six row lists using the spec's business table names. For
    example, Q1/LOC and Q1/ORG coexist; a Relations endpoint Q1 references their
    identity once. This checks structure only, not source coverage or eligibility.
    """
    if not isinstance(tables, dict) or set(tables) != set(TABLE_KEYS):
        raise ValueError("All six business tables must be supplied explicitly")
    for table, fields in TABLE_KEYS.items():
        if not isinstance(tables[table], list):
            raise ValueError(f"{table} must be a list of rows")
        seen = set()
        for row in tables[table]:
            if not isinstance(row, dict):
                raise ValueError(f"{table} requires row objects")
            key = tuple(row.get(field) for field in fields)
            for field, value in zip(fields, key):
                if field == "wiki_page_id":
                    if type(value) is not int or value <= 0:
                        raise ValueError("Wiki Pages requires positive integer article IDs")
                elif not isinstance(value, str) or not value:
                    raise ValueError(f"{table} requires a nonempty {field}")
            if key in seen:
                raise ValueError(f"Duplicate {table} business key: {key}")
            seen.add(key)

    typed_ids = {(row["entity_id"], row["type"]) for row in tables["Entities"]}
    entity_ids = {identity for identity, kind in typed_ids}
    pages = {(row["wiki_site"], row["wiki_page_id"]) for row in tables["Wiki Pages"]}

    def optional_pair(row, fields, available):
        """Validate both-null or both-present FK fields against their exact keys."""
        pair = tuple(row.get(field) for field in fields)
        if pair == (None, None):
            return
        if any(value is None for value in pair):
            raise ValueError(f"Incomplete composite reference: {fields}")
        if fields[-1].endswith("page_id") and (type(pair[1]) is not int or pair[1] <= 0):
            raise ValueError("Page references require positive integer article IDs")
        if pair not in available:
            raise ValueError(f"Dangling composite reference: {fields} = {pair}")

    def qid_reference(value):
        """Check QID-level existence across roles, without choosing a typed row."""
        if not isinstance(value, str) or not re.fullmatch(r"Q[1-9][0-9]*", value) or value not in entity_ids:
            raise ValueError(f"Dangling or non-QID reference: {value}")

    for row in tables["Mentions"]:
        optional_pair(row, ("entity_id", "entity_type"), typed_ids)
        optional_pair(row, ("wiki_site", "wiki_page_id"), pages)
    for row in tables["Wiki Pages"]:
        optional_pair(row, ("counterpart_site", "counterpart_page_id"), pages)
        about = row.get("about_entity_id")
        if about is not None:
            qid_reference(about)
            if about != row.get("wikidata_qid"):
                raise ValueError("Page about_entity_id differs from its saved subject QID")
    for row in tables["Geography"]:
        if (row["place_id"], "LOC") not in typed_ids:
            raise ValueError("Geography requires the existing LOC role")
    for row in tables["Events"]:
        qid_reference(row["event_id"])
        if (row["event_id"], "event") not in typed_ids:
            raise ValueError("Events requires the existing event role")
    for row in tables["Relations"]:
        qid_reference(row.get("subject_entity_id"))
        if row.get("object_entity_id") is not None:
            qid_reference(row["object_entity_id"])


def model_delta(previous, current):
    """Compare two complete six-table projections; return independent row changes.

    Each table returns insert/withdraw row lists and update {before, after} pairs,
    sorted by business key. Full projection and approved withdrawals are caller
    obligations. For example, a recomputed relation changing 0.5 to 1.0 appears
    here even when its shared source page is unchanged. No database is modified.
    """
    validate_model_integrity(previous)
    validate_model_integrity(current)

    def same_value(left, right):
        """Compare nested source values exactly; bool/int/float are distinct."""
        if type(left) is not type(right):
            return False
        if isinstance(left, dict):
            return left.keys() == right.keys() and all(same_value(left[key], right[key]) for key in left)
        if isinstance(left, (list, tuple)):
            return len(left) == len(right) and all(same_value(a, b) for a, b in zip(left, right))
        if isinstance(left, float):
            return left.hex() == right.hex()
        return left == right

    changes = {}
    # ponytail: compare full projections in memory; stream keyed rows if measured
    # model size exceeds available memory. This helper is not a backfill runner.
    for table, fields in TABLE_KEYS.items():
        before = {tuple(row[field] for field in fields): row for row in previous[table]}
        after = {tuple(row[field] for field in fields): row for row in current[table]}
        changes[table] = dict(
            insert=[deepcopy(after[key]) for key in sorted(after.keys() - before.keys())],
            withdraw=[deepcopy(before[key]) for key in sorted(before.keys() - after.keys())],
            update=[dict(before=deepcopy(before[key]), after=deepcopy(after[key]))
                    for key in sorted(before.keys() & after.keys()) if not same_value(before[key], after[key])],
        )
    return changes


# Only the dedicated resource caller enables this per-connection policy.
# Legacy callers keep their existing connection configuration.
_MODEL_MEMORY_ONLY = False


def _connect(*args, **kwargs):
    connection = sqlite3.connect(*args, **kwargs)
    if _MODEL_MEMORY_ONLY:
        try:
            connection.execute('PRAGMA temp_store=MEMORY')
            if connection.execute('PRAGMA temp_store').fetchone()[0] != 2:
                raise ValueError('SQLite memory-only temporary storage unavailable')
        except BaseException:
            connection.close()
            raise
    return connection


def _encoded(value):
    """Encode lossless JSON row values deterministically, rejecting non-JSON NaN."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def _artifact(path):
    """Describe existing bytes; filenames alone never identify an artifact."""
    path = Path(path).resolve()
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return dict(path=str(path), sha256=digest)


def _check_ref(ref, pins=None):
    """Validate an exact ArtifactRef and remember the bytes used by this request."""
    if not isinstance(ref, dict) or set(ref) != {"path", "sha256"} or not isinstance(ref["path"], str):
        raise ValueError("Exact path/sha256 ArtifactRef required")
    if not isinstance(ref["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", ref["sha256"]):
        raise ValueError("ArtifactRef requires lowercase SHA-256")
    path = Path(ref["path"]).resolve()
    if not path.is_file() or _artifact(path)["sha256"] != ref["sha256"]:
        raise ValueError("Missing or changed artifact: " + str(path))
    if pins is not None:
        pins[str(path)] = ref["sha256"]
    return path


def _read_ref(ref, pins):
    """Read verified JSON, then check its bytes again to detect concurrent edits."""
    path = _check_ref(ref, pins)
    with path.open('rb') as stream:
        value = stream_json.load(stream)
    stream_json.digest(value)
    _check_ref(ref, pins)
    return value


def _nested_refs(value, pins):
    """Verify explicitly embedded ArtifactRefs, retaining all other raw evidence."""
    if isinstance(value, dict):
        if set(value) == {"path", "sha256"}:
            _check_ref(value, pins)
        else:
            for child in value.values():
                _nested_refs(child, pins)
    elif isinstance(value, list):
        for child in value:
            _nested_refs(child, pins)


def _geometry_bytes(ref, rows, pins):
    """Join original GeoParquet WKB by place ID without reserializing a shape."""
    import pyarrow.parquet as pq
    from pyproj import CRS
    from shapely import from_wkb

    path = _check_ref(ref, pins)
    metadata = pq.read_schema(path).metadata or {}
    geo = json.loads(metadata.get(b"geo", b"{}"))
    column = geo.get("primary_column")
    definition = geo.get("columns", {}).get(column, {})
    if definition.get("encoding") != "WKB" or not definition.get("crs"):
        raise ValueError("GeoParquet requires explicit WKB and CRS metadata")
    if not CRS.from_user_input(definition["crs"]).equals(CRS.from_epsg(4326)):
        raise ValueError("Geometry CRS must be EPSG:4326")
    records = pq.read_table(path, columns=["place_id", column], use_threads=False).to_pylist()
    by_id = {}
    for record in records:
        identity, raw = record["place_id"], record[column]
        if identity in by_id or not isinstance(raw, bytes):
            raise ValueError("Duplicate place or missing native WKB")
        shape = from_wkb(raw)
        if shape is None or shape.is_empty or not shape.is_valid:
            raise ValueError("Invalid or empty source geometry")
        by_id[identity] = raw
    selected = {}
    for row in rows:
        pointer = row.get("geometry_ref")
        if pointer is None:
            continue
        if not isinstance(pointer, dict) or set(pointer) != {"file", "place_id", "sha256"}:
            raise ValueError("Exact original geometry_ref required")
        located = (path.parent / pointer["file"]).resolve()
        if (located != path or pointer["sha256"] != ref["sha256"] or
                pointer["place_id"] != row["place_id"] or row["place_id"] not in by_id):
            raise ValueError("Geometry file/hash/place identity differs")
        selected[row["place_id"]] = by_id[row["place_id"]].hex()
    _check_ref(ref, pins)
    return selected


def _prepare_request(data_version, parent_batch_no, frontier_ref, component_refs, *, _code_refs=None):
    """Validate pinned transport and merge equal base rows, never derive decisions."""
    pins = {}
    frontier = _read_ref(frontier_ref, pins)
    request_id = frontier.get("request_id")
    if not isinstance(request_id, str) or not request_id or request_id != request_id.strip():
        raise ValueError("Explicit request_id required")
    if not isinstance(component_refs, dict) or set(component_refs) != set(COMPONENTS):
        raise ValueError("All six pinned components are required")
    documents = {name: _read_ref(component_refs[name], pins) for name in COMPONENTS}
    tables, indexes = {}, {}
    for document in documents.values():
        if document.get("frontier_sha256") != frontier_ref["sha256"]:
            raise ValueError("Component belongs to another frontier")
        _nested_refs(document, pins)
        supplied = document.get("tables", {})
        if not isinstance(supplied, dict) or set(supplied) - set(TABLE_KEYS):
            raise ValueError("Unknown business table in component")
        for table, rows in supplied.items():
            if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                raise ValueError("Explicit row lists required")
            tables.setdefault(table, [])
            index = indexes.setdefault(table, {})
            local_keys = set()
            for row in rows:
                key = _encoded([row.get(field) for field in TABLE_KEYS[table]])
                if key in local_keys:
                    raise ValueError("Duplicate business key within component")
                local_keys.add(key)
                if key in index:
                    if _encoded(index[key]) != _encoded(row):
                        raise ValueError("Conflicting base row across components")
                else:
                    index[key] = row
                    tables[table].append(row)
    validate_model_integrity(tables)
    for row in tables["Entities"]:
        if not isinstance(row.get("name"), str) or not row["name"]:
            raise ValueError("Required Entities.name source gap")
    for row in tables["Relations"]:
        if type(row.get("count")) is not int or row["count"] != 1:
            raise ValueError("Required base Relations.count must be integer 1")
    source_report = documents["source_units"].get("coverage")
    if (not isinstance(source_report, dict) or type(source_report.get("source_scope_complete")) is not bool
            or not isinstance(source_report.get("field_gaps"), list)):
        raise ValueError("Explicit source coverage report required")
    geometry = documents["geography"].get("geometry")
    wkb = _geometry_bytes(geometry, tables["Geography"], pins)
    projection = documents["special_cases"].get("consumer_export")
    if not isinstance(projection, dict) or any(key not in projection for key in PROJECTION_FIELDS):
        raise ValueError("Explicit P05 consumer projection evidence required")
    public = projection["consumer_projection"]
    if (not isinstance(public, dict) or set(public) != {"entities", "events", "relations", "geography"}
            or any(not isinstance(rows, list) for rows in public.values())):
        raise ValueError("Explicit four-table consumer projection required")
    _nested_refs(frontier, pins)
    source_hashes = {name: component_refs[name]["sha256"] for name in COMPONENTS}
    source_hashes["geometry"] = geometry["sha256"]
    refs = _code_refs or dict(inventory=_artifact(Path(__file__).with_name('model_field_coverage.csv')),
        writer=_artifact(__file__), schema=_artifact(Path(__file__).with_name('model_schema_v3.sql')),
        storage_journal=_artifact(journal.__file__), storage_json=_artifact(stream_json.__file__))
    if set(refs) not in ({'inventory','writer','schema'},{'inventory','writer','schema','storage_journal','storage_json'}):
        raise ValueError('Exact preserved writer/schema code evidence required')
    inventory_ref,writer_ref,schema_ref=(refs[name] for name in ['inventory','writer','schema'])
    for reference in refs.values():
        _check_ref(reference, pins)
    source_hashes["field_inventory"] = inventory_ref["sha256"]
    code_hashes = {"upstream/" + name: digest for name, digest in frontier.get("code_hashes", {}).items()}
    code_hashes.update(writer=writer_ref["sha256"], schema=schema_ref["sha256"])
    if 'storage_journal' in refs:
        code_hashes.update({name:refs[name]['sha256'] for name in ['storage_journal','storage_json']})
    if not frontier.get("code_hashes"):
        raise ValueError("Explicit upstream code hashes required")
    key = model_request_key(data_version=data_version, schema_version=SCHEMA_VERSION,
                            parent_batch_no=parent_batch_no, frontier_sha256=frontier_ref["sha256"],
                            source_hashes=source_hashes, policy_hashes=frontier.get("policy_hashes"), code_hashes=code_hashes)
    result = dict(request_id=request_id, request_key=key, frontier=frontier, tables=tables,
                frontier_ref=frontier_ref, component_refs=component_refs, source_hashes=source_hashes,
                code_hashes=code_hashes, pins=pins, geometry=geometry, wkb=wkb,
                projection=projection, source_report=source_report)
    if 'storage_journal' in refs:result['code_refs']=refs
    return result


def _read_tables(connection):
    """Restore original row lists in their supplied order from one SQL snapshot."""
    return {table: [json.loads(row[0]) for row in connection.execute(
        f"SELECT row_json FROM {sql_name} ORDER BY ordinal")] for table, sql_name in TABLE_NAMES.items()}


def _sql_values(table, row, ordinal, wkb):
    """Return typed key/reference columns alongside unchanged serialized row data."""
    fields = {
        "Entities": ("entity_id", "type", "name"),
        "Mentions": ("mention_id", "entity_id", "entity_type", "wiki_site", "wiki_page_id"),
        "Wiki Pages": ("wiki_site", "wiki_page_id", "counterpart_site", "counterpart_page_id"),
        "Relations": ("observation_id", "subject_entity_id", "object_entity_id", "count"),
        "Events": ("event_id",), "Geography": ("place_id",),
    }[table]
    values = {name: row.get(name) for name in fields}
    if table == "Events":
        values["entity_type"] = "event"
    if table == "Geography":
        raw = wkb.get(row["place_id"])
        values.update(entity_type="LOC", geometry_wkb=bytes.fromhex(raw) if raw is not None else None,
                      crs="EPSG:4326" if raw is not None else None)
    values.update(ordinal=ordinal, row_json=_encoded(row).decode("utf-8"))
    return values


def _apply_delta(connection, previous, prepared, delta):
    """Apply declared row deltas inside the caller's transaction; preserve order."""
    for table, sql_name in TABLE_NAMES.items():
        keys = TABLE_KEYS[table]
        where = " AND ".join(field + "=?" for field in keys)
        for row in delta[table]["withdraw"]:
            connection.execute(f"DELETE FROM {sql_name} WHERE {where}", tuple(row[field] for field in keys))
        changed = {tuple(row[field] for field in keys) for row in delta[table]["insert"]}
        changed.update(tuple(update["after"][field] for field in keys) for update in delta[table]["update"])
        for ordinal, row in enumerate(prepared["tables"][table]):
            key = tuple(row[field] for field in keys)
            if key in changed:
                values = _sql_values(table, row, ordinal, prepared["wkb"])
                columns = list(values)
                assignments = ",".join(name + "=excluded." + name for name in columns if name not in keys)
                connection.execute(f"INSERT INTO {sql_name}({','.join(columns)}) VALUES({','.join('?' for _ in columns)}) "
                                   f"ON CONFLICT({','.join(keys)}) DO UPDATE SET {assignments}", tuple(values.values()))
            else:
                connection.execute(f"UPDATE {sql_name} SET ordinal=? WHERE {where}", (ordinal, *key))
    # The indexed verifier below binds every SQL row/column and ordinal to this
    # validated complete model. Re-reading/sorting all JSON rows adds no invariant
    # and can exhaust SQLite's bounded MEMORY temp store after a large insert.
    validate_model_integrity(prepared["tables"])
    if connection.execute("PRAGMA foreign_key_check").fetchall():
        raise ValueError("SQL references failed before commit")
    _verify_sql_projection(connection, prepared)


def _authorize_correction(prepared, previous_identity, delta):
    """Require exact prior snapshot and explicit keys for every update/withdrawal."""
    changed = {}
    for table, operations in delta.items():
        keys = [list(row[field] for field in TABLE_KEYS[table]) for row in operations["withdraw"]]
        keys += [list(update["before"][field] for field in TABLE_KEYS[table]) for update in operations["update"]]
        if keys:
            changed[table] = sorted(keys)
    correction = prepared["frontier"].get("correction")
    if not changed and correction is None:
        return
    if not isinstance(correction, dict) or previous_identity is None:
        raise ValueError("Explicit correction authorization required for changed/withdrawn rows")
    if (type(correction.get("parent_batch_no")) is not int or
            correction["parent_batch_no"] != previous_identity["batch_no"] or
            correction.get("prior_frontier_sha256") != previous_identity["frontier_sha256"]):
        raise ValueError("Correction prior snapshot differs")
    _check_ref(correction.get("evidence"), prepared["pins"])
    authorized = correction.get("authorized_changes")
    if not isinstance(authorized, dict) or set(authorized) != set(changed):
        raise ValueError("Correction must authorize exactly the changed business keys")
    if any(_encoded(sorted(authorized[table])) != _encoded(changed[table]) for table in changed):
        raise ValueError("Correction business keys differ")


def _publish_bytes(path, raw):
    """Atomically create an immutable artifact; an existing different file fails."""
    path = Path(path)
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("Immutable artifact differs: " + str(path))
        return _artifact(path)
    temporary = path.with_name(path.name + ".partial-" + uuid.uuid4().hex)
    with temporary.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    return _artifact(path)


def _verify_pins(pins):
    """Reject any changed source between preparation, commit and export retry."""
    for path, digest in pins.items():
        _check_ref(dict(path=path, sha256=digest))


def _coverage_report(prepared, identity):
    """Report actual key presence and original source gaps; never claim full132."""
    import csv

    fields = []
    with Path(__file__).with_name("model_field_coverage.csv").open(encoding="utf-8", newline="") as stream:
        for field in csv.DictReader(stream):
            rows = prepared["tables"][field["table"]]
            present = null = 0
            for row in rows:
                value = row
                for key in field["field"].split("."):
                    if not isinstance(value, dict) or key not in value:
                        break
                    value = value[key]
                else:
                    present += 1
                    null += value is None
            fields.append(dict(table=field["table"], field=field["field"], rows=len(rows),
                               present=present, missing=len(rows) - present, explicit_null=null))
    return dict(**identity, all132_fields_populated=False, source_report=prepared["source_report"],
                fields=fields, table_counts={name: len(rows) for name, rows in prepared["tables"].items()},
                accepted_geometry_wkb=len(prepared["wkb"]),
                geometry_without_pointer=sum(row.get("geometry_ref") is None for row in prepared["tables"]["Geography"]),
                original_key_presence={name: [sorted(row) for row in rows] for name, rows in prepared["tables"].items()})


def _verify_sql_schema(connection, schema_hash):
    """Reject missing/altered tables or triggers before any schema initialization."""
    fmt=journal.storage_format(connection)
    name='model_schema_v3.sql' if fmt==journal.FORMAT else 'model_schema.sql'
    schema = Path(__file__).with_name(name).read_bytes()
    if hashlib.sha256(schema).hexdigest() != schema_hash:
        raise ValueError("SQLite storage schema requires its exact declared definition")
    query = "SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT GLOB 'sqlite_*' ORDER BY type,name"
    reference = _connect(":memory:")
    try:
        reference.executescript(schema.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n"))
        expected_schema = reference.execute(query).fetchall()
    finally:
        reference.close()
    if connection.execute(query).fetchall() != expected_schema:
        raise ValueError("SQLite storage schema differs from committed definition")


def _verify_sql_projection(connection, committed):
    """Bind actual SQL keys/values/WKB/order and schema to the committed batch.

    row_json alone cannot prove indexed/reference columns are unchanged. Compare
    every stored scalar/blob with the original insert projection, preserving types.
    """
    _verify_sql_schema(connection, committed["code_hashes"]["schema"])
    for table, sql_name in TABLE_NAMES.items():
        fields=TABLE_KEYS[table]
        where=' AND '.join(field+'=?' for field in fields)
        query=f"SELECT * FROM {sql_name} WHERE {where}"
        columns=[item[0] for item in connection.execute(f'SELECT * FROM {sql_name} LIMIT 0').description]
        if connection.execute(f'SELECT COUNT(*) FROM {sql_name}').fetchone()[0]!=len(committed['tables'][table]):
            raise ValueError("SQLite stored columns contain uncommitted rows: " + table)
        for ordinal, row in enumerate(committed["tables"][table]):
            expected = _sql_values(table, row, ordinal, committed["wkb"])
            actual = connection.execute(query,tuple(row[field] for field in fields)).fetchone()
            values = [expected[column] for column in columns]
            if actual is None or any(type(a) is not type(b) or a != b for a,b in zip(actual,values)):
                raise ValueError("SQLite stored columns differ from committed projection: " + table)


def _legacy_code_refs(committed):
    """Locate preserved legacy code bytes; do not relabel them as current code."""
    refs={}
    for role,digest in [('writer',committed['code_hashes']['writer']),
                        ('schema',committed['code_hashes']['schema']),
                        ('inventory',committed['source_hashes']['field_inventory'])]:
        paths=sorted(path for path,value in committed['pins'].items() if value==digest)
        if not paths:raise ValueError('Legacy replay requires its preserved code/schema evidence')
        refs[role]=dict(path=paths[0],sha256=digest)
    return refs


def _bound_journal(connection,batch_no,version_dir=None):
    """Re-derive payload from independent pinned INPUTS, never from journal rows.

    The fixed batch commitment is outside the mutable working SQLite database.
    It is immutable through this API. Snapshot/result refs provide the other
    independent anchor after export. Rehashing chunks/markers is not authority.
    """
    fmt,marker=journal.header(connection,batch_no)
    committed=journal.read(connection,batch_no) if fmt==journal.LEGACY_FORMAT else None
    sql=connection.execute('SELECT request_id,request_key FROM batch_journal WHERE batch_no=?',(batch_no,)).fetchone()
    if fmt==journal.FORMAT:
        proof_ref=marker['commitment']
        if version_dir is not None:
            path=Path(version_dir)/'commitments'/f'batch_{batch_no:06d}.json'
            if Path(proof_ref['path']).resolve()!=path.resolve():raise ValueError('Journal commitment ownership differs')
        proof=journal.read_commitment(proof_ref)
        if proof.get('format')!=journal.FORMAT:raise ValueError('Commitment format differs')
        identity=proof['identity'];code_refs=proof['code_refs']
        expected=_prepare_request(identity['data_version'],identity['parent_batch_no'],
            proof['frontier_ref'],proof['component_refs'],_code_refs=code_refs)
        if (sql!=(proof['request_id'],proof['request_key']) or expected['request_id']!=proof['request_id']
            or expected['request_key']!=proof['request_key']):raise ValueError('Journal request differs from independent inputs')
    else:
        identity=committed['identity']
        expected=_prepare_request(identity['data_version'],identity['parent_batch_no'],
            committed['frontier_ref'],committed['component_refs'],_code_refs=_legacy_code_refs(committed))
    if (identity.get('schema_version')!=SCHEMA_VERSION or type(identity.get('batch_no')) is not int
        or identity['batch_no']!=batch_no or identity.get('frontier_sha256')!=expected['frontier_ref']['sha256']):
        raise ValueError('Journal identity differs from independent inputs')
    expected['identity']=identity
    if fmt==journal.FORMAT or 'coverage_sha256' in committed:
        expected['coverage_sha256']=stream_json.digest(_coverage_report(expected,identity))
    actual=stream_json.stats(expected)
    if committed is not None and stream_json.digest(committed)!=actual['sha256']:
        raise ValueError('Journal projection differs from pinned source inputs')
    if fmt==journal.FORMAT and (actual['sha256']!=proof['prepared_sha256'] or actual['bytes']!=proof['raw_bytes']):
        raise ValueError('Commitment differs from independently derived source projection')
    if fmt==journal.FORMAT:
        journal.verify(connection,batch_no)
        if marker['sha256']!=actual['sha256'] or marker['raw_bytes']!=actual['bytes']:
            raise ValueError('Journal bytes differ from independently derived inputs')
    if sql!=(expected['request_id'],expected['request_key']):raise ValueError('Journal key differs from source request')
    return expected


def _bind_new_journal(connection,version_dir,batch_no,prepared):
    marker=journal.store(connection,batch_no,prepared['request_id'],prepared['request_key'],prepared)
    directory=Path(version_dir)/'commitments';directory.mkdir(exist_ok=True)
    proof=dict(format=journal.FORMAT,identity=prepared['identity'],request_id=prepared['request_id'],
        request_key=prepared['request_key'],frontier_ref=prepared['frontier_ref'],component_refs=prepared['component_refs'],
        code_refs=prepared['code_refs'],prepared_sha256=marker['sha256'],raw_bytes=marker['raw_bytes'])
    ref=stream_json.publish(directory/f'batch_{batch_no:06d}.json',proof)
    journal.bind(connection,batch_no,ref)


def _same_request(current,committed):
    """Replay may relocate identical code, but cannot change any supplied value."""
    fields=['request_id','tables','projection','wkb','source_report','source_hashes']
    if any(stream_json.digest(current[k])!=stream_json.digest(committed[k]) for k in fields):
        raise ValueError('Replay differs from independently supplied inputs')
    if current['frontier_ref']['sha256']!=committed['frontier_ref']['sha256']:
        raise ValueError('Replay source frontier differs')
    if {k:v for k,v in current['code_hashes'].items() if k.startswith('upstream/')}!={k:v for k,v in committed['code_hashes'].items() if k.startswith('upstream/')}:
        raise ValueError('Replay upstream code differs')


def _snapshot_commit(connection,batch_no,manifest=None):
    """Read a caller-pinned immutable artifact, not authorize a working update.

    Complete snapshots retain their original offline-read contract. Source
    re-derivation is mandatory in _bound_journal for writes/recovery instead.
    """
    fmt,marker=journal.header(connection,batch_no)
    if manifest is not None:
        if manifest.get('storage_format',journal.LEGACY_FORMAT)!=fmt:
            raise ValueError('Model manifest storage format differs from SQLite schema')
        if fmt==journal.FORMAT and manifest.get('commitment')!=marker['commitment']:
            raise ValueError('Model manifest commitment differs')
    committed=journal.read(connection,batch_no)
    if fmt==journal.FORMAT:
        proof=journal.read_commitment(marker['commitment'])
        for key in ['identity','request_id','request_key','frontier_ref','component_refs','code_refs']:
            if _encoded(proof.get(key))!=_encoded(committed.get(key)):
                raise ValueError('Snapshot provenance differs from independent commitment')
    key=model_request_key(data_version=committed['identity']['data_version'],schema_version=SCHEMA_VERSION,
        parent_batch_no=committed['identity']['parent_batch_no'],frontier_sha256=committed['frontier_ref']['sha256'],
        source_hashes=committed['source_hashes'],policy_hashes=committed['frontier']['policy_hashes'],code_hashes=committed['code_hashes'])
    row=connection.execute('SELECT request_id,request_key FROM batch_journal WHERE batch_no=?',(batch_no,)).fetchone()
    if key!=committed['request_key'] or row!=(committed['request_id'],key):raise ValueError('Snapshot request identity differs')
    return committed


def _assert_snapshot(path,expected):
    """Compare immutable SQL and its complete transport to independently derived rows."""
    with closing(_connect(Path(path).resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as c:
        if c.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('SQLite snapshot integrity failure')
        fmt,marker=journal.verify(c,expected['identity']['batch_no'])
        digest=stream_json.digest(expected)
        actual=marker['sha256'] if fmt==journal.FORMAT else stream_json.digest(marker)
        if actual!=digest:raise ValueError('Snapshot backup differs from committed projection')
        identity=json.loads(c.execute('SELECT identity_json FROM model_meta WHERE singleton=1').fetchone()[0])
        if _encoded(identity)!=_encoded(expected['identity']):raise ValueError('Snapshot model identity differs')
        _verify_sql_projection(c,expected)


def _verify_working_state(connection, data_version, version_dir):
    """Use the latest committed journal as the prior-state consistency oracle.

    Missing rows must never become apparently new inserts that bypass correction
    authorization. A failed first transaction may leave an initialized empty
    store; it is reusable only with no identity, committed batch or snapshot.
    """
    fmt=journal.storage_format(connection)
    schema_hash = hashlib.sha256(Path(__file__).with_name('model_schema_v3.sql' if fmt==journal.FORMAT else 'model_schema.sql').read_bytes()).hexdigest()
    _verify_sql_schema(connection, schema_hash)
    latest = connection.execute(
        "SELECT batch_no,request_id,request_key,result_json FROM batch_journal ORDER BY batch_no DESC LIMIT 1").fetchone()
    saved = connection.execute("SELECT identity_json FROM model_meta WHERE singleton=1").fetchone()
    if latest is None:
        if saved is not None or any(version_dir.glob("batch_*")):
            raise ValueError("SQLite working state is missing its committed journal")
        _verify_sql_projection(connection, dict(code_hashes=dict(schema=schema_hash),
            tables={name: [] for name in TABLE_KEYS}, wkb={}))
        if fmt==journal.FORMAT and connection.execute('SELECT 1 FROM journal_chunks LIMIT 1').fetchone():
            raise ValueError('Empty working state contains orphan journal chunks')
        return None
    committed = _bound_journal(connection,latest[0],version_dir)
    identity = committed["identity"]
    if (saved is None or _encoded(json.loads(saved[0])) != _encoded(identity)
            or type(identity["batch_no"]) is not int or identity["batch_no"] != latest[0]
            or identity["data_version"] != data_version or identity["schema_version"] != SCHEMA_VERSION
            or latest[1] != committed["request_id"] or latest[2] != committed["request_key"]):
        raise ValueError("SQLite working identity differs from latest committed journal")
    _verify_sql_projection(connection, committed)
    if connection.execute('PRAGMA foreign_key_check').fetchall():raise ValueError('Working journal/SQL references differ')
    batches=[r[0] for r in connection.execute('SELECT batch_no FROM batch_journal ORDER BY batch_no')]
    if batches!=list(range(latest[0]+1)):raise ValueError('Working journal history is incomplete')
    for number in batches[:-1]:
        historical=_bound_journal(connection,number,version_dir)
        path=Path(version_dir)/f'batch_{number:06d}'/'model.sqlite'
        if not path.exists():raise ValueError('Historical immutable snapshot missing')
        _assert_snapshot(path,historical)
    # A rehashed working journal cannot replace an already exported snapshot.
    snapshot=Path(version_dir)/f'batch_{latest[0]:06d}'/'model.sqlite'
    if snapshot.exists():
        _assert_snapshot(snapshot,committed)
    elif latest[3] is not None:raise ValueError('Exported working batch is missing its immutable snapshot')
    return identity


def _snapshot_contents(path):
    """Read a closed immutable SQLite snapshot without creating a journal or WAL."""
    connection = _connect(Path(path).resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        if connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("SQLite snapshot integrity failure")
        identity = json.loads(connection.execute("SELECT identity_json FROM model_meta WHERE singleton=1").fetchone()[0])
        committed=_snapshot_commit(connection,identity['batch_no'])
        _verify_sql_projection(connection, committed)
        return dict(identity=identity, tables=committed['tables'])
    finally:
        connection.close()


def _verify_result(result):
    """Verify completed storage refs on replay; storage is not pipeline admission."""
    for name in ("manifest", "database", "geometry", "coverage"):
        _check_ref(result[name])
    manifest = json.loads(Path(result["manifest"]["path"]).read_text(encoding="utf-8"))
    for name in ("database", "geometry", "coverage"):
        if manifest.get(name) != result[name]:
            raise ValueError("Artifact ref is not linked by model manifest: " + name)
    _check_ref(manifest["consumer_export"])
    if any(type(manifest[key]) is not type(result[key]) or manifest[key] != result[key] for key in VERSION_FIELDS):
        raise ValueError("Mixed manifest model identity")
    connection = _connect(Path(result["database"]["path"]).resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        row = connection.execute("SELECT request_id,request_key FROM batch_journal WHERE batch_no=?", (result["batch_no"],)).fetchone()
        fmt,marker=journal.header(connection,result['batch_no'])
        committed=_snapshot_commit(connection,result['batch_no'],manifest)
        if connection.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('SQLite snapshot integrity failure')
        stored_identity=json.loads(connection.execute('SELECT identity_json FROM model_meta WHERE singleton=1').fetchone()[0])
        _verify_sql_projection(connection,committed)
    finally:
        connection.close()
    if row is None:
        raise ValueError("Committed journal batch is missing")
    request_id, request_key = row
    declared=manifest.get('storage_format',journal.LEGACY_FORMAT)
    if declared!=fmt:raise ValueError('Model manifest storage format differs from SQLite schema')
    if fmt==journal.FORMAT and manifest.get('commitment')!=marker['commitment']:
        raise ValueError('Model manifest commitment differs')
    identity = committed["identity"]
    if any(type(stored_identity[key])is not type(result[key]) or stored_identity[key]!=result[key] for key in VERSION_FIELDS):
        raise ValueError('Mixed SQLite model identity')
    if _encoded(identity) != _encoded(stored_identity):
        raise ValueError("SQLite snapshot differs from committed journal")
    coverage_digest = committed.get("coverage_sha256")
    if coverage_digest is None:
        # Older immutable snapshots have the complete journal inputs but no
        # coverage digest. Reproduce their full report only with the exact
        # committed field inventory; never trust a rehashed supplied report.
        inventory = _artifact(Path(__file__).with_name("model_field_coverage.csv"))
        if inventory["sha256"] != committed["source_hashes"]["field_inventory"]:
            raise ValueError("Coverage legacy journal requires its exact field inventory")
        coverage_digest = hashlib.sha256(_encoded(_coverage_report(committed, identity))).hexdigest()
    if result["coverage"]["sha256"] != coverage_digest:
        raise ValueError("Coverage report differs from committed batch journal")
    provenance = dict(**identity, request_id=request_id, request_key=request_key,
        frontier=committed["frontier_ref"], components=committed["component_refs"],
        source_hashes=committed["source_hashes"], policy_hashes=committed["frontier"]["policy_hashes"],
        code_hashes=committed["code_hashes"], geometry=committed["geometry"],
        storage_status="COMMITTED_SNAPSHOT_ONLY", pipeline_complete=False)
    if fmt==journal.FORMAT:provenance.update(storage_format=fmt,commitment=marker['commitment'])
    if any(key not in manifest or _encoded(manifest[key]) != _encoded(value) for key,value in provenance.items()):
        raise ValueError("Model provenance differs from committed journal")
    expected_bundle = {**identity,
        "tables": {TABLE_NAMES[name]: rows for name,rows in committed["tables"].items()},
        **{name: committed["projection"][name] for name in PROJECTION_FIELDS}}
    if manifest['consumer_export']['sha256']!=stream_json.digest(expected_bundle):
        raise ValueError("Consumer projection differs from committed journal SQLite snapshot")
    _check_ref(result['database'])
    return result


def _export_committed(connection, version_dir, batch_no):
    """Recover/export one committed batch; never allocate another on retry."""
    result = connection.execute("SELECT result_json FROM batch_journal WHERE batch_no=?", (batch_no,)).fetchone()[0]
    if result is not None:
        return _verify_result(json.loads(result))
    prepared = _bound_journal(connection,batch_no,version_dir)
    identity = prepared["identity"]
    _verify_pins(prepared["pins"])
    folder = version_dir / f"batch_{batch_no:06d}"
    folder.mkdir(exist_ok=True)
    snapshot = folder / "model.sqlite"
    if not snapshot.exists():
        temporary = folder / ("model.sqlite.partial-" + uuid.uuid4().hex)
        target = _connect(temporary)
        try:
            connection.backup(target)
        finally:
            target.close()
        _assert_snapshot(temporary,prepared)
        os.replace(temporary, snapshot)
    else:
        _assert_snapshot(snapshot,prepared)
    database = _artifact(snapshot)
    coverage_value = _coverage_report(prepared, identity)
    if prepared.get('coverage_sha256') is not None and stream_json.digest(coverage_value)!=prepared['coverage_sha256']:
        raise ValueError("Coverage export differs from committed batch journal")
    coverage = stream_json.publish(folder / 'coverage.json',coverage_value)
    bundle = {**identity, "tables": {TABLE_NAMES[name]: rows for name, rows in prepared["tables"].items()},
              **{name: prepared["projection"][name] for name in PROJECTION_FIELDS}}
    consumer = stream_json.publish(folder / 'consumer_export.json',bundle)
    manifest = dict(**identity, request_id=prepared["request_id"], request_key=prepared["request_key"],
                    frontier=prepared["frontier_ref"], components=prepared["component_refs"],
                    source_hashes=prepared["source_hashes"], policy_hashes=prepared["frontier"]["policy_hashes"],
                    code_hashes=prepared["code_hashes"], database=database, geometry=prepared["geometry"],
                    coverage=coverage, consumer_export=consumer, pipeline_complete=False,
                    storage_status="COMMITTED_SNAPSHOT_ONLY")
    fmt,marker=journal.header(connection,batch_no)
    if fmt==journal.FORMAT:manifest.update(storage_format=fmt,commitment=marker['commitment'])
    manifest_ref = _publish_bytes(folder / "manifest.json", _encoded(manifest))
    _verify_pins(prepared["pins"])
    result = dict(**identity, manifest=manifest_ref, database=database, geometry=prepared["geometry"], coverage=coverage)
    _verify_result(result)
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute("UPDATE batch_journal SET result_json=? WHERE batch_no=?", (_encoded(result).decode(), batch_no))
        connection.execute("UPDATE attempts SET status='EXPORTED' WHERE request_key=? AND status='COMMITTED_PENDING_EXPORT'", (prepared["request_key"],))
        connection.execute("COMMIT")
    except BaseException:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise
    return result


def read_model_snapshot(model_ref):
    """Return exact version/tables from a pinned immutable committed database."""
    _verify_result(model_ref)
    return _snapshot_contents(model_ref["database"]["path"])


def _version_name(name):
    """Require a literal safe directory name; never pick a default data version."""
    if (not isinstance(name, str) or not name or name != name.strip() or name in (".", "..")
            or name.endswith(".") or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
            or name.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}):
        raise ValueError("Explicit safe literal data_version required; no placeholder is created")


def update_data_model(data_version, parent_batch_no, frontier_ref, component_refs, output_root):
    """Commit one pinned full projection atomically and return its immutable refs.

    The caller owns source projection, correction scope and pipeline completion.
    Generated fixture names are supplied explicitly in tests; no real version
    name is configured here. SQL commit survives an export failure without a new
    batch number. A version-local SQLite lock serializes commit plus export.
    """
    _version_name(data_version)
    prepared = _prepare_request(data_version, parent_batch_no, frontier_ref, component_refs)
    root = Path(output_root).resolve()
    version_dir = (root / data_version).resolve()
    if version_dir.parent != root:
        raise ValueError("Data version leaves output_root")
    version_dir.mkdir(parents=True, exist_ok=True)
    lock = _connect(version_dir / "writer_lock.sqlite", timeout=0, isolation_level=None)
    connection = None
    try:
        lock.execute("BEGIN EXCLUSIVE")
        connection = _connect(version_dir / "working.sqlite", timeout=0, isolation_level=None)
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA synchronous=FULL")
        connection.execute("BEGIN IMMEDIATE")
        initialized = connection.execute("SELECT 1 FROM sqlite_master WHERE name NOT GLOB 'sqlite_*' LIMIT 1").fetchone()
        if initialized:
            _verify_working_state(connection, data_version, version_dir)
        elif any(version_dir.glob("batch_*")):
            raise ValueError("SQLite working state is missing its committed database")
        connection.execute("COMMIT")
        if not initialized:
            connection.executescript("BEGIN IMMEDIATE;\n" +
                Path(__file__).with_name('model_schema_v3.sql').read_text(encoding='utf-8') + "\nCOMMIT;")
        known = connection.execute("SELECT batch_no,request_key FROM batch_journal WHERE request_id=?", (prepared["request_id"],)).fetchone()
        if known:
            existing=_bound_journal(connection,known[0],version_dir)
            _same_request(prepared,existing)
            if known[1]!=prepared['request_key'] and journal.storage_format(connection)!=journal.LEGACY_FORMAT:
                raise ValueError('Existing request_id has different payload')
            return _export_committed(connection, version_dir, known[0])
        if journal.storage_format(connection)!=journal.FORMAT:
            raise ValueError('Legacy working stores support verified replay only; no silent storage migration')
        for (pending,) in connection.execute("SELECT batch_no FROM batch_journal WHERE result_json IS NULL ORDER BY batch_no").fetchall():
            _export_committed(connection, version_dir, pending)
        connection.execute("UPDATE attempts SET status='INTERRUPTED_BEFORE_COMMIT' WHERE request_key=? AND status='STARTED'", (prepared["request_key"],))
        # Persist attempt evidence before the model transaction: an abrupt process
        # exit must not erase the record while SQLite rolls back business rows.
        attempt = connection.execute("INSERT INTO attempts(request_id,request_key,status,detail_json) VALUES(?,?,'STARTED',?)",
            (prepared["request_id"], prepared["request_key"], _encoded(dict(
                parent_batch_no=parent_batch_no, frontier=frontier_ref,
                components=component_refs, input_pins=prepared["pins"])).decode())).lastrowid
        connection.execute("BEGIN IMMEDIATE")
        try:
            previous_identity = _verify_working_state(connection, data_version, version_dir)
            expected_parent = previous_identity["batch_no"] if previous_identity else None
            if parent_batch_no != expected_parent or type(parent_batch_no) is not type(expected_parent):
                raise ValueError("Stale or invalid parent_batch_no")
            if previous_identity and (previous_identity["data_version"] != data_version or previous_identity["schema_version"] != SCHEMA_VERSION):
                raise ValueError("Working database belongs to another data/schema version")
            batch_no = 0 if expected_parent is None else expected_parent + 1
            identity = dict(schema_version=SCHEMA_VERSION, data_version=data_version, batch_no=batch_no,
                            parent_batch_no=parent_batch_no, frontier_sha256=frontier_ref["sha256"])
            previous = _read_tables(connection)
            delta = model_delta(previous, prepared["tables"])
            _authorize_correction(prepared, previous_identity, delta)
            _apply_delta(connection, previous, prepared, delta)
            prepared["identity"] = identity
            prepared['coverage_sha256'] = stream_json.digest(_coverage_report(prepared,identity))
            _verify_pins(prepared["pins"])
            _bind_new_journal(connection,version_dir,batch_no,prepared)
            connection.execute("INSERT INTO model_meta(singleton,identity_json) VALUES(1,?) ON CONFLICT(singleton) DO UPDATE SET identity_json=excluded.identity_json", (_encoded(identity).decode(),))
            connection.execute("UPDATE attempts SET status='COMMITTED_PENDING_EXPORT' WHERE attempt_no=?", (attempt,))
            connection.execute("COMMIT")
        except BaseException as error:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            connection.execute("UPDATE attempts SET status='FAILED_BEFORE_COMMIT',detail_json=? WHERE attempt_no=?",
                (_encoded(dict(error_type=type(error).__name__, reason=str(error),
                               frontier=frontier_ref, components=component_refs, input_pins=prepared["pins"])).decode(), attempt))
            raise
        prepared=previous=delta=None
        return _export_committed(connection, version_dir, batch_no)
    finally:
        if connection is not None:
            connection.close()
        lock.close()
