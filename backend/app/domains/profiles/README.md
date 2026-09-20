# Profiles domain

Owns the user's body/profile facts (sex at birth, birth year, height, primary goal, and weekly cheat limits) used to compute fitness targets. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `UserProfile`, one row per user.
- `schemas.py` — `UserProfileResponse`, `UserProfileUpdate`.
- `service.py` — `ensure_profile`, `update_profile`, and `is_complete`.
- `router.py` — HTTP surface, mounted at `/api/profile`.

## Model and invariants

- Table `user_profiles`; primary key is `user_id` (one row per user, no surrogate id).
- Fields: `sex_at_birth`, `birth_year`, `height_cm`, `primary_goal_id` (FK to goals), `weekly_cheat_meals_limit` (default **2**), `weekly_cheat_workouts_limit` (default **1**), `updated_at`.
- `is_complete` requires all of `sex_at_birth`, `birth_year`, `height_cm` (`REQUIRED_FOR_COMPLETE`); absent defaults do not count.

## Endpoints (`/api/profile`)

- `GET ""` — ensure-and-return the profile; **never 404s** (creates a row on first call).
- `PUT ""` — partial update; only supplied fields are set (`exclude_unset=True`).

## Behavior and gotchas

- `ensure_profile` is the get-or-create used everywhere: both routes, the fitness dashboard/charts, and the assistant `settings.read` / `settings.update` capabilities.
- An incomplete profile makes the fitness kcal target `None`; `primary_goal_id` selects weight-loss vs surplus mode (see `backend/app/domains/fitness/dashboard.py`).
- The assistant's `settings.update` capability can write the body and cheat-limit fields but **not `primary_goal_id`** (not in its `PROFILE_FIELDS`); the HTTP `PUT` can.
- `PUT` emits the `profiles` Effect (via `update_profile`); the lazy create in `ensure_profile` does not.

## Frontend

- `frontend/src/components/ProfileForm.tsx` on `frontend/src/pages/Settings.tsx`; `ProfileSetupBanner.tsx` on `frontend/src/pages/Fitness.tsx`.
- API/types: `frontend/src/hooks/useProfile.ts`, `frontend/src/api/profile.ts`, `frontend/src/types/profile.ts`; also read by `frontend/src/widgets/JarvisNotices.tsx`.

## Tests

- `backend/tests/domains/test_user_profiles.py` — get-or-create, partial update marking complete, and fitness target behaviour with an incomplete/complete profile.
