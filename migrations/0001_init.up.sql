CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE TABLE documents (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    type text NOT NULL,
    number integer NOT NULL CHECK (number > 0),
    year integer NOT NULL,
    source_url text NOT NULL,
    sha256 text NOT NULL UNIQUE CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    effective_date date NOT NULL,
    UNIQUE (type, number, year)
);

CREATE TABLE provision_versions (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    reference text NOT NULL,
    text text,
    valid_from date NOT NULL,
    valid_to date,
    status text NOT NULL CHECK (status IN ('in_force', 'amended', 'revoked', 'unverified')),
    changed_by integer NOT NULL REFERENCES documents (id),
    verified_at date,
    CHECK (valid_to > valid_from),
    CHECK (text IS NOT NULL OR status IN ('revoked', 'unverified')),
    UNIQUE (reference, valid_from),
    EXCLUDE USING gist (reference WITH =, daterange(valid_from, valid_to, '[)') WITH &&)
);

CREATE TABLE provision_replacements (
    provision_version_id integer NOT NULL REFERENCES provision_versions (id) ON DELETE CASCADE,
    replacement_version_id integer NOT NULL REFERENCES provision_versions (id) ON DELETE CASCADE,
    PRIMARY KEY (provision_version_id, replacement_version_id),
    CHECK (provision_version_id <> replacement_version_id)
);

CREATE TABLE court_rulings (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ruling_number text NOT NULL,
    decided_on date NOT NULL,
    reference text NOT NULL,
    holding_summary text NOT NULL,
    document_id integer REFERENCES documents (id),
    UNIQUE (ruling_number, reference)
);

CREATE TABLE chunks (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id integer NOT NULL REFERENCES documents (id),
    provision_version_id integer NOT NULL REFERENCES provision_versions (id) ON DELETE CASCADE,
    section_type text NOT NULL CHECK (section_type IN ('body', 'elucidation')),
    text text NOT NULL,
    tsv tsvector GENERATED ALWAYS AS (to_tsvector('simple', text)) STORED,
    embedding vector(1024),
    UNIQUE (document_id, provision_version_id, section_type)
);

CREATE INDEX chunks_tsv_idx ON chunks USING gin (tsv);
