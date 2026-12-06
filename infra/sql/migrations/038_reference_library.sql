CREATE TABLE cognition.reference_documents (
  world_id uuid NOT NULL REFERENCES sim.worlds(id),
  id uuid NOT NULL,
  section text NOT NULL CHECK (section IN ('DM_BOOKS', 'LORE')),
  title text NOT NULL CHECK (char_length(title) BETWEEN 1 AND 160),
  edition text NOT NULL CHECK (char_length(edition) <= 120),
  source_hash text NOT NULL CHECK (source_hash ~ '^[0-9a-f]{64}$'),
  source_pdf bytea NOT NULL CHECK (octet_length(source_pdf) BETWEEN 1 AND 67108864),
  status text NOT NULL DEFAULT 'QUEUED' CHECK (status IN ('QUEUED', 'READY', 'NEEDS_OCR', 'FAILED')),
  page_count integer CHECK (page_count BETWEEN 1 AND 1000),
  failure text,
  PRIMARY KEY (world_id, id),
  UNIQUE (world_id, section, source_hash, title, edition)
);

CREATE TABLE cognition.reference_chunks (
  world_id uuid NOT NULL,
  document_id uuid NOT NULL,
  page integer NOT NULL CHECK (page BETWEEN 1 AND 1000),
  ordinal integer NOT NULL CHECK (ordinal >= 0),
  printed_page text CHECK (char_length(printed_page) <= 32),
  content text NOT NULL CHECK (char_length(content) BETWEEN 1 AND 1400),
  content_hash text NOT NULL CHECK (content_hash ~ '^[0-9a-f]{64}$'),
  terms tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
  PRIMARY KEY (world_id, document_id, page, ordinal),
  FOREIGN KEY (world_id, document_id) REFERENCES cognition.reference_documents(world_id, id)
);
CREATE INDEX reference_chunks_terms ON cognition.reference_chunks USING GIN (terms);

ALTER TABLE cognition.reference_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE cognition.reference_documents FORCE ROW LEVEL SECURITY;
ALTER TABLE cognition.reference_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE cognition.reference_chunks FORCE ROW LEVEL SECURITY;

CREATE POLICY reference_documents_read ON cognition.reference_documents FOR SELECT
  USING (sim.has_world_capability(world_id, 'world.read.all')
         AND sim.has_world_capability(world_id, 'entity.control'));
CREATE POLICY reference_chunks_read ON cognition.reference_chunks FOR SELECT
  USING (sim.has_world_capability(world_id, 'world.read.all')
         AND sim.has_world_capability(world_id, 'entity.control'));
CREATE POLICY reference_documents_insert ON cognition.reference_documents FOR INSERT
  WITH CHECK (sim.has_world_capability(world_id, 'world.read.all')
              AND sim.has_world_capability(world_id, 'entity.control')
              AND NOT sim.has_world_capability(world_id, 'campaign.operator'));
CREATE POLICY reference_documents_index ON cognition.reference_documents FOR UPDATE
  USING (sim.has_world_capability(world_id, 'world.read.all')
         AND sim.has_world_capability(world_id, 'entity.control')
         AND NOT sim.has_world_capability(world_id, 'campaign.operator'))
  WITH CHECK (sim.has_world_capability(world_id, 'world.read.all')
              AND sim.has_world_capability(world_id, 'entity.control')
              AND NOT sim.has_world_capability(world_id, 'campaign.operator'));
CREATE POLICY reference_chunks_insert ON cognition.reference_chunks FOR INSERT
  WITH CHECK (sim.has_world_capability(world_id, 'world.read.all')
              AND sim.has_world_capability(world_id, 'entity.control')
              AND NOT sim.has_world_capability(world_id, 'campaign.operator'));

GRANT SELECT, INSERT ON cognition.reference_documents TO tabletop_app;
GRANT UPDATE (status, page_count, failure) ON cognition.reference_documents TO tabletop_app;
GRANT SELECT, INSERT ON cognition.reference_chunks TO tabletop_app;
