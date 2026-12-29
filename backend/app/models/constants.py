"""Shared constants and fixed UUID identifiers matching the SyllabusSync schema."""

import uuid

NIL_UUID = "00000000-0000-0000-0000-000000000000"

# Fixed deterministic UUIDs for seeded task-space-isolated embedding profiles
# (required so partial HNSW indexes bind to literal immutable profile IDs).
EMBEDDING_PROFILE_RETRIEVAL_DOC_ID = uuid.UUID("11111111-1111-4111-8111-111111111101")
EMBEDDING_PROFILE_SEMANTIC_SIM_ID = uuid.UUID("11111111-1111-4111-8111-111111111102")

DEFAULT_EMBEDDING_DIMENSIONS = 768
MAX_PDF_UPLOAD_BYTES = 15_728_640  # 15 MB
MAX_PDF_PAGES = 50
