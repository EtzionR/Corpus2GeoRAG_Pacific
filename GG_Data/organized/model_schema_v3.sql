-- Internal storage v3; business schema remains geoai-six-table-v1.
PRAGMA user_version=3;
-- Storage schema for geoai-six-table-v1. Original field presence lives in row_json;
-- unspecified ERD fields receive no manufactured SQL defaults.
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS entities (
    entity_id TEXT NOT NULL, type TEXT NOT NULL, name TEXT NOT NULL,
    ordinal INTEGER NOT NULL, row_json TEXT NOT NULL CHECK(json_valid(row_json)),
    PRIMARY KEY(entity_id,type)
);
CREATE TABLE IF NOT EXISTS wiki_pages (
    wiki_site TEXT NOT NULL, wiki_page_id INTEGER NOT NULL CHECK(typeof(wiki_page_id)='integer' AND wiki_page_id>0),
    counterpart_site TEXT, counterpart_page_id INTEGER,
    ordinal INTEGER NOT NULL, row_json TEXT NOT NULL CHECK(json_valid(row_json)),
    PRIMARY KEY(wiki_site,wiki_page_id),
    CHECK((counterpart_site IS NULL)=(counterpart_page_id IS NULL)),
    FOREIGN KEY(counterpart_site,counterpart_page_id) REFERENCES wiki_pages(wiki_site,wiki_page_id)
        DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE IF NOT EXISTS mentions (
    mention_id TEXT PRIMARY KEY NOT NULL, entity_id TEXT, entity_type TEXT,
    wiki_site TEXT, wiki_page_id INTEGER, ordinal INTEGER NOT NULL,
    row_json TEXT NOT NULL CHECK(json_valid(row_json)),
    CHECK((entity_id IS NULL)=(entity_type IS NULL)),
    CHECK((wiki_site IS NULL)=(wiki_page_id IS NULL)),
    FOREIGN KEY(entity_id,entity_type) REFERENCES entities(entity_id,type) DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY(wiki_site,wiki_page_id) REFERENCES wiki_pages(wiki_site,wiki_page_id) DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE IF NOT EXISTS geography (
    place_id TEXT PRIMARY KEY NOT NULL, entity_type TEXT NOT NULL CHECK(entity_type='LOC'),
    geometry_wkb BLOB, crs TEXT, ordinal INTEGER NOT NULL,
    row_json TEXT NOT NULL CHECK(json_valid(row_json)),
    FOREIGN KEY(place_id,entity_type) REFERENCES entities(entity_id,type) DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY NOT NULL, entity_type TEXT NOT NULL CHECK(entity_type='event'),
    ordinal INTEGER NOT NULL, row_json TEXT NOT NULL CHECK(json_valid(row_json)),
    FOREIGN KEY(event_id,entity_type) REFERENCES entities(entity_id,type) DEFERRABLE INITIALLY DEFERRED
);
-- QID-level endpoints are validated across distinct entity IDs before commit;
-- no UNIQUE(entity_id) or typed relation expansion is introduced.
CREATE TABLE IF NOT EXISTS relations (
    observation_id TEXT PRIMARY KEY NOT NULL, subject_entity_id TEXT NOT NULL, object_entity_id TEXT,
    count INTEGER NOT NULL CHECK(typeof(count)='integer' AND count=1),
    ordinal INTEGER NOT NULL, row_json TEXT NOT NULL CHECK(json_valid(row_json))
);
CREATE TABLE IF NOT EXISTS model_meta (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1), identity_json TEXT NOT NULL CHECK(json_valid(identity_json))
);
CREATE TABLE IF NOT EXISTS batch_journal (
    batch_no INTEGER PRIMARY KEY CHECK(batch_no>=0), request_id TEXT NOT NULL UNIQUE,
    request_key TEXT NOT NULL UNIQUE, payload_json TEXT NOT NULL CHECK(json_valid(payload_json)),
    result_json TEXT CHECK(result_json IS NULL OR json_valid(result_json))
);
CREATE TABLE IF NOT EXISTS attempts (
    attempt_no INTEGER PRIMARY KEY, request_id TEXT NOT NULL, request_key TEXT NOT NULL,
    status TEXT NOT NULL, detail_json TEXT NOT NULL CHECK(json_valid(detail_json))
);

CREATE TABLE IF NOT EXISTS journal_chunks (
    batch_no INTEGER NOT NULL, ordinal INTEGER NOT NULL CHECK(ordinal>=0),
    raw_bytes INTEGER NOT NULL CHECK(raw_bytes>0), stored_bytes INTEGER NOT NULL CHECK(stored_bytes>0),
    sha256 TEXT NOT NULL, data BLOB NOT NULL CHECK(length(data)=stored_bytes),
    PRIMARY KEY(batch_no,ordinal),
    FOREIGN KEY(batch_no) REFERENCES batch_journal(batch_no) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED
);
