from __future__ import annotations

from dataclasses import dataclass


DEFAULT_TIME_SLOTS = ["08:00", "10:00", "12:00", "14:00", "16:00", "17:00"]
# APScheduler's CronTrigger numbers weekdays from Monday=0 to Sunday=6.
APSCHEDULER_WEEKDAYS = "0-4"


@dataclass(frozen=True)
class ScheduleConfig:
    mode: str
    time_slots: list[str]
    weekday: str
    cron_expressions: list[str]
    custom_cron: str


def normalize_time_slots(raw: str | list[str] | None) -> list[str]:
    values: list[str]
    if raw is None:
        values = []
    elif isinstance(raw, list):
        values = [str(item).strip() for item in raw]
    else:
        values = [chunk.strip() for chunk in str(raw).split(",")]

    unique: list[str] = []
    seen: set[str] = set()
    for value in values:
        if not value:
            continue
        if ":" not in value:
            raise ValueError(f"Horario invalido: {value}")
        hour_str, minute_str = value.split(":", 1)
        if not (hour_str.isdigit() and minute_str.isdigit()):
            raise ValueError(f"Horario invalido: {value}")
        hour = int(hour_str)
        minute = int(minute_str)
        if hour < 0 or hour > 23 or minute < 0 or minute > 59:
            raise ValueError(f"Horario fora do intervalo: {value}")
        normalized = f"{hour:02d}:{minute:02d}"
        if normalized not in seen:
            seen.add(normalized)
            unique.append(normalized)

    unique.sort()
    return unique


def build_crons_from_schedule(mode: str, time_slots: list[str], weekday: str = "1") -> list[str]:
    if mode not in {"daily", "weekdays", "weekly"}:
        raise ValueError("Modo de agendamento invalido")
    if mode == "weekly":
        if not weekday.isdigit() or int(weekday) < 0 or int(weekday) > 6:
            raise ValueError("Dia da semana invalido")

    crons: list[str] = []
    for slot in normalize_time_slots(time_slots):
        hour_str, minute_str = slot.split(":", 1)
        hour = int(hour_str)
        minute = int(minute_str)
        if mode == "daily":
            crons.append(f"{minute} {hour} * * *")
        elif mode == "weekdays":
            crons.append(f"{minute} {hour} * * {APSCHEDULER_WEEKDAYS}")
        else:
            crons.append(f"{minute} {hour} * * {int(weekday)}")
    return crons


def infer_schedule_from_crons(cron_expressions: list[str] | None) -> ScheduleConfig:
    crons = [str(item).strip() for item in (cron_expressions or []) if str(item).strip()]
    if not crons:
        crons = build_crons_from_schedule("weekdays", DEFAULT_TIME_SLOTS, "1")
        return ScheduleConfig(
            mode="weekdays",
            time_slots=DEFAULT_TIME_SLOTS.copy(),
            weekday="1",
            cron_expressions=crons,
            custom_cron="",
        )

    parsed: list[tuple[int, int, str, str, str]] = []
    for cron in crons:
        parts = cron.split()
        if len(parts) != 5:
            return ScheduleConfig(
                mode="custom",
                time_slots=[],
                weekday="1",
                cron_expressions=crons,
                custom_cron=" | ".join(crons),
            )
        minute, hour, dom, month, dow = parts
        if not (minute.isdigit() and hour.isdigit() and dom == "*" and month == "*"):
            return ScheduleConfig(
                mode="custom",
                time_slots=[],
                weekday="1",
                cron_expressions=crons,
                custom_cron=" | ".join(crons),
            )
        parsed.append((int(hour), int(minute), dom, month, dow))

    dows = {item[4] for item in parsed}
    if len(dows) != 1:
        return ScheduleConfig(
            mode="custom",
            time_slots=[],
            weekday="1",
            cron_expressions=crons,
            custom_cron=" | ".join(crons),
        )

    dow = dows.pop()
    if dow == "*":
        mode = "daily"
        weekday = "1"
    elif dow in {"1-5", APSCHEDULER_WEEKDAYS}:
        # "1-5" is accepted from GitHub Actions workflows (POSIX cron), while
        # local APScheduler schedules use "0-4" to include Monday.
        mode = "weekdays"
        weekday = "1"
    elif dow.isdigit() and 0 <= int(dow) <= 6:
        mode = "weekly"
        weekday = dow
    else:
        return ScheduleConfig(
            mode="custom",
            time_slots=[],
            weekday="1",
            cron_expressions=crons,
            custom_cron=" | ".join(crons),
        )

    time_slots = [f"{hour:02d}:{minute:02d}" for hour, minute, _dom, _month, _dow in sorted(parsed)]
    return ScheduleConfig(
        mode=mode,
        time_slots=time_slots,
        weekday=weekday,
        cron_expressions=crons,
        custom_cron="",
    )
