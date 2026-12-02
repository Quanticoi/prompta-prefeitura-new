from datetime import datetime
from zoneinfo import ZoneInfo


def format_iso_to_tz(iso_text: str, timezone_name: str) -> str:
    dt = datetime.fromisoformat(iso_text)
    return dt.astimezone(ZoneInfo(timezone_name)).strftime("%d/%m/%Y %H:%M:%S")
