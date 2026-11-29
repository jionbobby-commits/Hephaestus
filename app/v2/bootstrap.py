"""Bootstrap V2 tables for a brand-new, completely empty desktop database.

The V2 schema is normally created only by the explicit B1 migration. A fresh
Windows install has no legacy snapshot to migrate, so without this bootstrap
the installed app would stay in legacy mode and the AI workspace would be
unavailable. This helper is deliberately narrow:

* it refuses to run when any V2 table already exists;
* it refuses to run when the legacy notes or frontend_state tables contain any
  row, so an existing user database is never migrated implicitly;
* it only creates the V2 schema and a version-1 migration marker.

Existing legacy data must still go through the explicit, backed-up B1
migration. Nothing here reads, rewrites or deletes legacy rows.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import Engine, func, inspect, select
from sqlalchemy.orm import Session

from app.models import FrontendState, Note
from app.v2.contracts import utc_now_iso
from app.v2.db import create_v2_db, get_v2_engine
from app.v2.migrate import MIGRATION_CHECKSUM, MIGRATION_VERSION
from app.v2.models import SchemaMigrationV2

_REASON_V2_PRESENT = "v2_schema_present"
_REASON_LEGACY_MISSING = "legacy_schema_missing"
_REASON_USER_DATA = "legacy_data_present"


def bootstrap_empty_v2(engine: Engine | None = None) -> dict[str, Any]:
    """Create V2 tables only for a completely empty local database.

    Returns a small JSON-safe result for logging and tests. The function is
    idempotent: a second call observes the V2 tables and does nothing.
    """
    target = engine or get_v2_engine()
    tables = set(inspect(target).get_table_names())

    if any(name.startswith("v2_") for name in tables):
        return {"bootstrapped": False, "reason": _REASON_V2_PRESENT}
    if "notes" not in tables or "frontend_state" not in tables:
        return {"bootstrapped": False, "reason": _REASON_LEGACY_MISSING}

    with Session(target, expire_on_commit=False) as session:
        note_count = int(session.scalar(select(func.count()).select_from(Note)) or 0)
        state_count = int(
            session.scalar(select(func.count()).select_from(FrontendState)) or 0
        )
    if note_count or state_count:
        return {
            "bootstrapped": False,
            "reason": _REASON_USER_DATA,
            "legacy_notes": note_count,
            "legacy_states": state_count,
        }

    create_v2_db(target)
    now = utc_now_iso()
    with Session(target, expire_on_commit=False) as session:
        if session.get(SchemaMigrationV2, MIGRATION_VERSION) is None:
            session.add(
                SchemaMigrationV2(
                    version=MIGRATION_VERSION,
                    applied_at=now,
                    checksum=MIGRATION_CHECKSUM,
                )
            )
            session.commit()
    return {
        "bootstrapped": True,
        "reason": "empty_database",
        "migration_version": MIGRATION_VERSION,
        "bootstrapped_at": now,
    }
