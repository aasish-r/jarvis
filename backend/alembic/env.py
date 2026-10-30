from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

import app.core.models  # noqa: F401
import app.domains.assistant_actions.models  # noqa: F401
import app.domains.audit.models  # noqa: F401
import app.domains.coaching.delivery_models  # noqa: F401
import app.domains.coaching.digest_models  # noqa: F401
import app.domains.coaching.models  # noqa: F401
import app.domains.coaching.review_models  # noqa: F401
import app.domains.comments.models  # noqa: F401
import app.domains.conversation.models  # noqa: F401
import app.domains.events.models  # noqa: F401
import app.domains.finance.capture.models  # noqa: F401
import app.domains.finance.models  # noqa: F401
import app.domains.fitness.met_models  # noqa: F401
import app.domains.fitness.models  # noqa: F401
import app.domains.fitness.weight_models  # noqa: F401
import app.domains.foods.models  # noqa: F401
import app.domains.gcal.models  # noqa: F401
import app.domains.goals.models  # noqa: F401
import app.domains.health.models  # noqa: F401
import app.domains.journal.models  # noqa: F401
import app.domains.limitations.models  # noqa: F401
import app.domains.mental.models  # noqa: F401
import app.domains.notes.models  # noqa: F401
import app.domains.nutrition.models  # noqa: F401
import app.domains.planner.models  # noqa: F401
import app.domains.profiles.models  # noqa: F401
import app.domains.settings.models  # noqa: F401
import app.domains.sleep.models  # noqa: F401
import app.domains.suggestions.models  # noqa: F401
import app.domains.tasks.events_models  # noqa: F401
import app.domains.tasks.models  # noqa: F401
import app.domains.timetable.models  # noqa: F401
import app.domains.weekly_summaries.models  # noqa: F401
import app.domains.wellbeing.models  # noqa: F401
from alembic import context
from app.core.models import Base

config = context.config
if config.config_file_name is not None:
    # ``disable_existing_loggers=False`` keeps running migrations (including the
    # in-process upgrade the migration tests run) from disabling every logger the
    # app has already created: alembic.ini only configures root/sqlalchemy/alembic,
    # and the fileConfig default would mute the rest.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def run_migrations_offline():
    url = config.get_main_option("sqlalchemy.url")
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
