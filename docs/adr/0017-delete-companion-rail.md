# Delete the Companion Rail stack

The Companion Rail was no longer mounted anywhere in the app, so we deleted the dead frontend stack (`CompanionRail`, `RailWidget`, `RailEditMode`, `useRailWidgets`, `api/widgets`, the `widgets/` library, and the duplicate `PAGE_META`/`WIDGET_CATALOG` metadata) along with its tests. This completes the reversal in ADR-0001: the Conversation is the product surface, and read-only aggregations reach it as View Components rather than as rail Widgets.
