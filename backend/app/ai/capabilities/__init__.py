"""The Capability registry the Assistant resolves tools from."""

from app.ai.capabilities.coaching import (
    plan_vs_actual_capability,
    review_day_capability,
    review_week_capability,
)
from app.ai.capabilities.coaching_board import board_context_capability
from app.ai.capabilities.coaching_methods import methods_capability
from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityRegistry,
    CapabilityResult,
    PermissionScope,
    UndoSpec,
    ViewReference,
    typed_runner,
)
from app.ai.capabilities.finance import (
    finance_answer_renewal_capability,
    finance_answer_review_capability,
    finance_delete_expense_capability,
    finance_list_transactions_capability,
    finance_log_expense_capability,
    finance_rename_account_capability,
    finance_restore_account_name_capability,
    finance_restore_bill_capability,
    finance_restore_expense_capability,
    finance_restore_renewal_capability,
    finance_restore_review_capability,
    finance_restore_salary_capability,
    finance_set_bill_capability,
    finance_set_salary_capability,
    finance_set_task_cost_capability,
    finance_summary_capability,
    finance_update_expense_capability,
)
from app.ai.capabilities.finance_annotate import (
    finance_annotate_transactions_capability,
    finance_restore_transactions_capability,
)
from app.ai.capabilities.fitness import (
    deficit_capability,
    delete_fitness_log_capability,
    log_weight_capability,
    log_workout_capability,
    restore_weight_capability,
    weight_trend_capability,
)
from app.ai.capabilities.focus import focus_week_capability
from app.ai.capabilities.goals import (
    create_goal_capability,
    delete_goal_capability,
    list_goals_capability,
    restore_deleted_goal_capability,
    update_goal_capability,
)
from app.ai.capabilities.health import (
    health_summary_capability,
    log_episode_capability,
    undo_episode_capability,
)
from app.ai.capabilities.journal import (
    journal_append_capability,
    journal_read_capability,
    journal_restore_note_capability,
    journal_search_capability,
    journal_settle_note_capability,
)
from app.ai.capabilities.limitations import report_limitation_capability
from app.ai.capabilities.memory import (
    clear_all_memories_capability,
    forget_memory_capability,
    list_memories_capability,
    remember_memory_capability,
    restore_memory_capability,
    search_memories_capability,
    update_memory_capability,
)
from app.ai.capabilities.notes import (
    add_note_capability,
    create_note_list_capability,
    delete_note_capability,
    delete_note_list_capability,
    link_note_list_capability,
    list_note_lists_capability,
    restore_deleted_note_capability,
    search_notes_capability,
    tag_note_capability,
    unlink_note_list_capability,
)
from app.ai.capabilities.notes_comments import (
    comment_on_note_capability,
    delete_note_comment_capability,
    read_note_comments_capability,
)
from app.ai.capabilities.nutrition import (
    delete_nutrition_log_capability,
    log_meal_capability,
    nutrition_log_capability,
    skip_meal_capability,
    update_nutrition_log_capability,
)
from app.ai.capabilities.planner import (
    cancel_slot_capability,
    complete_slot_capability,
    create_focus_session_capability,
    create_slot_capability,
    delete_slot_capability,
    finish_focus_capability,
    resolve_session_capability,
    restore_deleted_slot_capability,
    restore_session_capability,
    restore_slot_capability,
    show_day_capability,
    start_focus_capability,
    uncomplete_slot_capability,
    undo_focus_start_capability,
    update_slot_capability,
)
from app.ai.capabilities.progress import progress_summary_capability
from app.ai.capabilities.reflections import (
    reflections_daily_capability,
    reflections_monthly_capability,
    reflections_weekly_capability,
)
from app.ai.capabilities.settings import (
    read_settings_capability,
    update_settings_capability,
)
from app.ai.capabilities.sleep import (
    delete_sleep_log_capability,
    log_sleep_capability,
    sleep_summary_capability,
)
from app.ai.capabilities.suggestions import (
    approve_suggestion_capability,
    dismiss_suggestion_capability,
    restore_suggestion_capability,
    suggestions_list_capability,
    update_suggestion_capability,
)
from app.ai.capabilities.task_board import board_update_capability
from app.ai.capabilities.tasks import (
    bulk_complete_capability,
    bulk_defer_capability,
    bulk_delete_capability,
    bulk_reschedule_capability,
    bulk_update_capability,
    complete_task_capability,
    create_task_capability,
    defer_task_capability,
    delete_task_capability,
    discard_occurrence_capability,
    discard_series_capability,
    list_tasks_capability,
    log_quota_occurrence_capability,
    reorder_task_capability,
    reschedule_task_capability,
    restore_batch_capability,
    restore_deleted_tasks_capability,
    restore_occurrence_capability,
    restore_series_capability,
    restore_task_capability,
    skip_task_capability,
    start_task_capability,
    update_series_capability,
    update_task_capability,
)
from app.ai.capabilities.views import (
    VIEW_COMPONENTS,
    ViewComponentAction,
    ViewComponentSpec,
    ViewForm,
    get_view_component_spec,
    show_view_capability,
    validate_view_components,
    views_by_form,
)

__all__ = [
    "VIEW_COMPONENTS",
    "Capability",
    "CapabilityContext",
    "CapabilityRegistry",
    "CapabilityResult",
    "PermissionScope",
    "UndoSpec",
    "ViewComponentAction",
    "ViewComponentSpec",
    "ViewForm",
    "ViewReference",
    "build_default_registry",
    "get_capability_registry",
    "get_view_component_spec",
    "typed_runner",
    "views_by_form",
]


def build_default_registry() -> CapabilityRegistry:
    """A fresh registry with the product's Capabilities registered.

    The registry is one flat catalog: every visible Capability is exposed to the
    Assistant on every turn (ADR-0041), and ``hidden`` keeps undo/restore-only
    Capabilities off the model's tool list.
    """
    capabilities = [
        list_tasks_capability,
        create_task_capability,
        log_quota_occurrence_capability,
        board_update_capability,
        update_task_capability,
        update_series_capability,
        reschedule_task_capability,
        complete_task_capability,
        skip_task_capability,
        start_task_capability,
        defer_task_capability,
        reorder_task_capability,
        delete_task_capability,
        bulk_delete_capability,
        bulk_complete_capability,
        bulk_update_capability,
        bulk_reschedule_capability,
        bulk_defer_capability,
        restore_task_capability,
        restore_batch_capability,
        restore_deleted_tasks_capability,
        restore_series_capability,
        restore_occurrence_capability,
        discard_occurrence_capability,
        discard_series_capability,
        resolve_session_capability,
        show_day_capability,
        complete_slot_capability,
        uncomplete_slot_capability,
        start_focus_capability,
        finish_focus_capability,
        create_focus_session_capability,
        create_slot_capability,
        update_slot_capability,
        delete_slot_capability,
        restore_deleted_slot_capability,
        cancel_slot_capability,
        restore_slot_capability,
        restore_session_capability,
        undo_focus_start_capability,
        list_goals_capability,
        restore_deleted_goal_capability,
        create_goal_capability,
        update_goal_capability,
        delete_goal_capability,
        remember_memory_capability,
        list_memories_capability,
        search_memories_capability,
        update_memory_capability,
        forget_memory_capability,
        restore_memory_capability,
        clear_all_memories_capability,
        restore_deleted_note_capability,
        search_notes_capability,
        list_note_lists_capability,
        add_note_capability,
        tag_note_capability,
        create_note_list_capability,
        link_note_list_capability,
        unlink_note_list_capability,
        delete_note_capability,
        delete_note_list_capability,
        read_note_comments_capability,
        comment_on_note_capability,
        delete_note_comment_capability,
        read_settings_capability,
        update_settings_capability,
        show_view_capability,
        report_limitation_capability,
        methods_capability,
        board_context_capability,
        review_day_capability,
        plan_vs_actual_capability,
        review_week_capability,
        log_workout_capability,
        weight_trend_capability,
        deficit_capability,
        log_weight_capability,
        restore_weight_capability,
        delete_fitness_log_capability,
        log_meal_capability,
        update_nutrition_log_capability,
        skip_meal_capability,
        nutrition_log_capability,
        delete_nutrition_log_capability,
        log_sleep_capability,
        sleep_summary_capability,
        delete_sleep_log_capability,
        journal_append_capability,
        journal_read_capability,
        journal_search_capability,
        journal_settle_note_capability,
        journal_restore_note_capability,
        reflections_daily_capability,
        reflections_weekly_capability,
        reflections_monthly_capability,
        suggestions_list_capability,
        update_suggestion_capability,
        approve_suggestion_capability,
        dismiss_suggestion_capability,
        restore_suggestion_capability,
        progress_summary_capability,
        focus_week_capability,
        health_summary_capability,
        log_episode_capability,
        undo_episode_capability,
        finance_summary_capability,
        finance_list_transactions_capability,
        finance_log_expense_capability,
        finance_update_expense_capability,
        finance_annotate_transactions_capability,
        finance_set_task_cost_capability,
        finance_set_bill_capability,
        finance_set_salary_capability,
        finance_rename_account_capability,
        finance_answer_review_capability,
        finance_answer_renewal_capability,
        finance_delete_expense_capability,
        finance_restore_expense_capability,
        finance_restore_bill_capability,
        finance_restore_review_capability,
        finance_restore_transactions_capability,
        finance_restore_renewal_capability,
        finance_restore_salary_capability,
        finance_restore_account_name_capability,
    ]
    return CapabilityRegistry(capabilities)


def get_capability_registry() -> CapabilityRegistry:
    """FastAPI dependency: the Capability registry used for Conversation turns."""
    return build_default_registry()


# Import-time guard (ADR-0012): a View Component that points at a missing
# Capability fails here rather than at request time.
validate_view_components(build_default_registry())
