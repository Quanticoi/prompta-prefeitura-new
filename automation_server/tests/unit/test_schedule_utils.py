from core.schedule_utils import build_crons_from_schedule, infer_schedule_from_crons


def test_weekdays_use_apscheduler_monday_to_friday_range() -> None:
    assert build_crons_from_schedule("weekdays", ["08:10", "13:00"]) == [
        "10 8 * * 0-4",
        "0 13 * * 0-4",
    ]


def test_github_actions_weekday_cron_is_inferred_as_weekdays() -> None:
    schedule = infer_schedule_from_crons(["10 8 * * 1-5"])

    assert schedule.mode == "weekdays"
    assert schedule.time_slots == ["08:10"]


def test_apscheduler_weekday_cron_is_inferred_as_weekdays() -> None:
    schedule = infer_schedule_from_crons(["10 8 * * 0-4"])

    assert schedule.mode == "weekdays"
    assert schedule.time_slots == ["08:10"]
