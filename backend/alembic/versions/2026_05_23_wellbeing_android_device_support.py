"""wellbeing android device support — add platform + app_package columns

Revision ID: wb_android_2605
Revises: gcal_v1
Create Date: 2026-05-23

Extends the wellbeing schema to support Android usage tracking alongside
existing Chrome extension (web) tracking. Adds platform/app_package columns
to events, rollups, and tracked-domains tables. Makes event.domain nullable
(Android events identify apps by package name, not domain).

Key changes:
  - wellbeing_events: +platform, +app_package, domain becomes nullable
  - wellbeing_daily_rollups: +platform, +app_package
  - wellbeing_tracked_domains: +kind (default 'web'), +app_package
  - Indexes rebuilt to include new columns for query efficiency
  - Existing rows backfilled with platform='web'
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "wb_android_2605"  # pragma: allowlist secret
down_revision: str | Sequence[str] | None = "gcal_v1"  # pragma: allowlist secret
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # --- wellbeing_events ---
    with op.batch_alter_table("wellbeing_events", recreate="always") as batch:
        batch.add_column(sa.Column("platform", sa.String(16), nullable=True))
        batch.add_column(sa.Column("app_package", sa.String(255), nullable=True))
        batch.alter_column(
            "domain",
            existing_type=sa.String(255),
            nullable=True,
        )
        # Drop old index and create new one including app_package
        batch.drop_index("ix_wellbeing_events_user_domain_occurred")
        batch.create_index(
            "ix_wellbeing_events_user_domain_occurred",
            ["user_id", "domain", "occurred_at"],
        )
        batch.create_index(
            "ix_wellbeing_events_user_app_pkg_occurred",
            ["user_id", "app_package", "occurred_at"],
        )

    # Backfill existing rows with platform='web'
    op.execute("UPDATE wellbeing_events SET platform = 'web' WHERE platform IS NULL")

    # --- wellbeing_daily_rollups ---
    with op.batch_alter_table("wellbeing_daily_rollups", recreate="always") as batch:
        batch.add_column(sa.Column("platform", sa.String(16), nullable=True))
        batch.add_column(sa.Column("app_package", sa.String(255), nullable=True))
        batch.alter_column(
            "domain",
            existing_type=sa.String(255),
            nullable=True,
        )
        # Drop old unique index and recreate with platform + app_package
        batch.drop_index("ix_wellbeing_daily_rollups_user_date_domain")
        batch.create_index(
            "ix_wellbeing_daily_rollups_user_date_domain",
            ["user_id", "date", "platform", "domain", "app_package"],
            unique=True,
        )

    # Backfill existing rollup rows with platform='web'
    op.execute("UPDATE wellbeing_daily_rollups SET platform = 'web' WHERE platform IS NULL")

    # --- wellbeing_tracked_domains ---
    with op.batch_alter_table("wellbeing_tracked_domains", recreate="always") as batch:
        batch.add_column(sa.Column("kind", sa.String(16), nullable=False, server_default="web"))
        batch.add_column(sa.Column("app_package", sa.String(255), nullable=True))
        batch.alter_column(
            "domain",
            existing_type=sa.String(255),
            nullable=True,
        )
        # Drop old unique index and recreate with kind + app_package
        batch.drop_index("ix_wellbeing_tracked_domains_user_domain")
        batch.create_index(
            "ix_wellbeing_tracked_domains_user_domain",
            ["user_id", "kind", "domain", "app_package"],
            unique=True,
        )


def downgrade() -> None:
    # --- wellbeing_tracked_domains ---
    # Remove Android-only rows (domain IS NULL) before restoring NOT NULL
    op.execute("DELETE FROM wellbeing_tracked_domains WHERE domain IS NULL")

    with op.batch_alter_table("wellbeing_tracked_domains", recreate="always") as batch:
        batch.drop_index("ix_wellbeing_tracked_domains_user_domain")
        batch.drop_column("app_package")
        batch.drop_column("kind")
        batch.alter_column(
            "domain",
            existing_type=sa.String(255),
            nullable=False,
        )
        batch.create_index(
            "ix_wellbeing_tracked_domains_user_domain",
            ["user_id", "domain"],
            unique=True,
        )

    # --- wellbeing_daily_rollups ---
    # Remove Android-only rollup rows (domain IS NULL) before restoring NOT NULL
    op.execute("DELETE FROM wellbeing_daily_rollups WHERE domain IS NULL")

    with op.batch_alter_table("wellbeing_daily_rollups", recreate="always") as batch:
        batch.drop_index("ix_wellbeing_daily_rollups_user_date_domain")
        batch.drop_column("app_package")
        batch.drop_column("platform")
        batch.alter_column(
            "domain",
            existing_type=sa.String(255),
            nullable=False,
        )
        batch.create_index(
            "ix_wellbeing_daily_rollups_user_date_domain",
            ["user_id", "date", "domain"],
            unique=True,
        )

    # --- wellbeing_events ---
    # Remove Android-only rows (domain IS NULL) before restoring NOT NULL
    op.execute("DELETE FROM wellbeing_events WHERE domain IS NULL")

    with op.batch_alter_table("wellbeing_events", recreate="always") as batch:
        batch.drop_index("ix_wellbeing_events_user_app_pkg_occurred")
        batch.drop_index("ix_wellbeing_events_user_domain_occurred")
        batch.drop_column("app_package")
        batch.drop_column("platform")
        batch.alter_column(
            "domain",
            existing_type=sa.String(255),
            nullable=False,
        )
        batch.create_index(
            "ix_wellbeing_events_user_domain_occurred",
            ["user_id", "domain", "occurred_at"],
        )
