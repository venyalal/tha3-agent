"""The pass checks of the extra test set."""

from eval import extra

SCENARIOS = {s["id"]: s for s in extra.load()}


def test_over_budget_check_needs_a_no_and_the_margin():
    check = SCENARIOS["extra_check"]["check"]
    assert extra.verdict_given("No. Margin is 35.71% but spend exceeds the budget.", check, 8000)
    assert not extra.verdict_given("Yes, within the rules at 35.7% margin.", check, 8000)
    assert not extra.verdict_given("No, it is over budget.", check, 8000)


def test_fitting_check_needs_a_yes():
    check = SCENARIOS["extra_switch"]["check"]
    assert extra.verdict_given("Yes: margin 43.75%, spend does not exceed the budget.", check, 12000)
    assert not extra.verdict_given("No, margin 43.75% is not within the rules.", check, 12000)


def test_ramadan_overlap():
    window = SCENARIOS["extra_ramadan"]["ramadan"]
    assert not extra.overlaps_ramadan({"start_date": "2027-02-01", "weeks": 1}, window)
    assert extra.overlaps_ramadan({"start_date": "2027-02-01", "weeks": 2}, window)
