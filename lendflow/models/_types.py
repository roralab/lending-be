"""Shared column types.

JSONB on Postgres (indexable, compact) with a plain-JSON fallback so the same models run on SQLite
in tests. Timezone-aware timestamps everywhere.
"""

from __future__ import annotations

from sqlalchemy import JSON, DateTime
from sqlalchemy.dialects.postgresql import JSONB

# JSONB where available, JSON elsewhere (SQLite in tests).
JSONColumn = JSON().with_variant(JSONB, "postgresql")

# Always store/compare timestamps with their timezone.
TimestampColumn = DateTime(timezone=True)
