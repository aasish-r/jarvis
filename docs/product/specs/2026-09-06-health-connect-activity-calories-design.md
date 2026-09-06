# Health Connect activity calories

## Intent

Use Health Connect's daily active-calorie aggregate for movement already known to Health Connect while still crediting workouts logged only in Jarvis. Steps remain daily activity and do not become synthetic workouts.

## Flow

- Android requests period, steps, exercise, and active-calorie read permissions. Once all are granted, Connect disappears; Sync and Disconnect remain.
- Android aggregates `ActiveCaloriesBurnedRecord.ACTIVE_CALORIES_TOTAL` per local day and sends it with the existing daily step row.
- The backend stores nullable active calories on `health_connect_daily_activity`.
- Credited daily burn is Health Connect active calories plus confirmed workouts whose `source_kind` is not `health_connect`. Health Connect-imported workout calories are already represented by the aggregate and are not added again.
- If no Health Connect active-calorie value exists for a day, existing workout and NEAT behavior remains unchanged.
- Physical labels the summary `Activity burn`; individual workouts and steps remain separately visible.

## Validation and errors

- Active calories are optional, finite, and between 0 and 20,000 kcal per day.
- Missing or revoked permission leaves prior data intact and uses the existing fallback.
- Sync remains idempotent by user and date.

## Non-goals

- No synthetic walking workout, step-to-calorie estimate, manual/imported workout reconciliation, nutrition import, or historical backfill.

## Acceptance criteria

1. Connect is hidden only when every requested read permission is granted.
2. Daily active calories sync with steps and update idempotently.
3. Health Connect active calories and Health Connect workouts are never counted twice.
4. A confirmed Jarvis-only workout is added to Health Connect active calories.
5. Days without active-calorie data retain the current calculation.
6. Physical and deficit views call the credited total activity rather than workouts alone.
