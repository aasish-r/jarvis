from datetime import date

from app.domains.health.occurrences import covered_dates, observed_runs


def test_covered_dates_is_inclusive_and_observed_runs_are_adjacent():
    assert list(covered_dates(date(2026, 7, 1), date(2026, 7, 3))) == [
        date(2026, 7, 1),
        date(2026, 7, 2),
        date(2026, 7, 3),
    ]
    assert observed_runs([date(2026, 7, 1), date(2026, 7, 2), date(2026, 7, 4)]) == [
        (date(2026, 7, 1), date(2026, 7, 2), 2)
    ]
