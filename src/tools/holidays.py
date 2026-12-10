"""UAE public holidays from the Nager.Date API, with a cached fallback.

The API is asked first. If the request fails, the answer comes from
holidays_cache.json (saved real responses). The result always says which
of the two it came from.

When the cache was built (2026-12-10) the API answered "204 No Content"
for AE, i.e. it had no UAE data. An empty list therefore means "unknown",
not "no holidays", and the result says so in `note`.
"""

import json
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen

URL = "https://date.nager.at/api/v3/PublicHolidays/{year}/AE"
CACHE_FILE = Path(__file__).with_name("holidays_cache.json")
TIMEOUT_SECONDS = 5
NO_DATA = "Nager.Date has no AE holiday data for this year; this does not mean there are no holidays."


def _fetch(year):
    """The live list of holidays, empty if the API has none."""
    with urlopen(URL.format(year=year), timeout=TIMEOUT_SECONDS) as response:
        if response.status == 204:
            return []
        return [{"date": h["date"], "name": h["name"]} for h in json.load(response)]


def _cached(year):
    return json.loads(CACHE_FILE.read_text())["years"].get(str(year))


def holidays(year):
    """{year, source: "live" or "cache", holidays: [{date, name}], note}."""
    try:
        found, source = _fetch(year), "live"
    except (OSError, HTTPException, ValueError, KeyError, TypeError) as exc:
        entry = _cached(year)
        if entry is None:
            raise RuntimeError(f"holiday API failed ({exc}) and {year} is not cached") from exc
        found, source = entry["holidays"], "cache"
    return {"year": year, "source": source, "holidays": found, "note": "" if found else NO_DATA}
