# Domain navigation labels

**Date:** 2026-07-31  
**Status:** Ready for user review  
**Companion mockup:** `docs/superpowers/mockups/2026-07-31-domain-navigation-mockup.html`

## Intent

Make the existing Jarvis pages easier to find by grouping them as clear domain rooms. Today remains the shared starting point. This changes labels and menu grouping only; it does not turn the product into a unified data model or add a new Finance domain.

## Navigation

The desktop top navigation and its mobile equivalent show:

| Top-level item | Destination or menu contents |
| --- | --- |
| Today | Existing `/` route |
| Planner | Tasks (`/tasks`), Calendar (`/planner`), Goals (`/goals`), Progress (`/progress`) |
| Health | Physical (`/fitness`), Mental (`/mental-health`), Wholistic Health View (`/health`) |
| Reflect | Journal (`/journal`), Learnings (`/learnings`), Weekly Summary (`/weekly-summary`) |
| Settings | Existing `/settings` route |

The existing Jarvis companion rail remains available where it is supported; it is not promoted to a new navigation room in this change.

## User flow

1. From any authenticated page, the user can return to Today.
2. The user opens Planner, Health, or Reflect to choose a page by its domain and plain-language label.
3. Selecting an item follows its existing route and preserves its current page behavior, state, API calls, and permissions.
4. On mobile, the same groups and item order appear in the existing menu.

## Implementation boundaries

- Reuse `TopNav` and its existing dropdown/mobile-menu behavior.
- Replace the current Reflect / Track / Plan grouping and labels with the specified grouping.
- Update only visible page headings whose current name directly conflicts with the new menu labels: Physical, Mental, and Wholistic Health View. Do not rename internal types, route paths, API endpoints, backend domains, or health-domain values.
- Keep `Today` named Today. A future Home/dashboard redesign is separate work.

## Validation and errors

This is navigation-only, so it creates no new user input, writes, or error states. Existing route fallbacks, authentication, and mobile menu behavior remain unchanged.

## Non-goals

- No Finance page, records, migration, or navigation entry.
- No new assistant page or changes to assistant permissions.
- No route renames or redirects.
- No changes to Planner, Health, Journal, Goals, Progress, Learnings, or Weekly Summary data and workflows.
- No mega-dashboard or Today-page redesign.

## Acceptance criteria

1. Top navigation exposes Today, Planner, Health, Reflect, and Settings with the specified menu contents and labels.
2. Planner includes Calendar at `/planner` and Progress at `/progress`.
3. Health exposes Physical, Mental, and Wholistic Health View, while retaining existing routes and data boundaries.
4. Reflect exposes Journal, Learnings, and Weekly Summary.
5. The desktop and mobile menus contain the same groups and destinations.
6. Existing top-nav route activation, companion rail behavior, and all page workflows remain intact.
