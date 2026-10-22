from app.ai.prompts import weekly_summary_prompt


def test_weekly_summary_prompt_mentions_why_guidance():
    goals = [{"id": "g1", "name": "Run marathon", "description": "", "why": "to turn 35 strong"}]
    system, user = weekly_summary_prompt("Aasish", 3, [], {}, goals)
    combined = system + "\n" + user
    assert "why" in combined.lower()
    assert "to turn 35 strong" in combined


def test_weekly_summary_prompt_contains_reinforcement_guidance():
    goals = [{"id": "g1", "name": "x", "description": "", "why": "reason"}]
    system, _ = weekly_summary_prompt("A", 3, [], {}, goals)
    # Prompt must explicitly instruct the model how to use `why`
    assert "why" in system.lower()


def test_weekly_summary_prompt_separates_plans_from_wins():
    system, _ = weekly_summary_prompt("A", 3, [], {}, [])
    assert "Plans are not achievements" in system
    assert "never an intention" in system
    assert "outrun what was completed" in system


def test_weekly_summary_prompt_does_not_extract_commitments():
    # The coach tracks tasks itself; the summary prompt must not extract them.
    system, _ = weekly_summary_prompt("A", 3, [], {}, [])
    assert "promises:" not in system
    assert "future self-commitments" not in system
