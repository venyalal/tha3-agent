"""The network is always faked here. The holiday names and dates used in
these tests are made up; they are not real UAE holidays."""

import io
import json
from urllib.error import URLError

import pytest

from src import analyst
from src.faults import FaultInjector
from src.schemas import AnalystChoice
from src.tool_calls import BadToolOutput, MalformedToolCall, check_call, check_output
from src.tools import holidays as tool

FAKE = [{"date": "2030-01-02", "name": "Test Holiday", "localName": "x"}]


class Response(io.BytesIO):
    def __init__(self, body=b"", status=200):
        super().__init__(body)
        self.status = status


def fake_network(monkeypatch, reply):
    def urlopen(url, timeout):
        assert url.endswith("/AE") and timeout > 0
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(tool, "urlopen", urlopen)


def test_live(monkeypatch):
    fake_network(monkeypatch, Response(json.dumps(FAKE).encode()))
    result = tool.holidays(2030)
    assert result == {
        "year": 2030, "source": "live", "note": "",
        "holidays": [{"date": "2030-01-02", "name": "Test Holiday"}],
    }
    check_output("holidays", result)


def test_live_with_no_data(monkeypatch):
    fake_network(monkeypatch, Response(status=204))
    result = tool.holidays(2026)
    assert (result["source"], result["holidays"], result["note"]) == ("live", [], tool.NO_DATA)


@pytest.mark.parametrize("reply", [URLError("down"), TimeoutError(), Response(b"<html>")])
def test_falls_back_to_the_cache(monkeypatch, reply):
    fake_network(monkeypatch, reply)
    result = tool.holidays(2027)
    assert (result["source"], result["holidays"], result["note"]) == ("cache", [], tool.NO_DATA)
    check_output("holidays", result)


def test_cached_holidays_are_returned(monkeypatch, tmp_path):
    cache = tmp_path / "cache.json"
    cache.write_text(json.dumps({"years": {"2030": {"holidays": [{"date": "2030-01-02", "name": "Test Holiday"}]}}}))
    monkeypatch.setattr(tool, "CACHE_FILE", cache)
    fake_network(monkeypatch, URLError("down"))
    assert tool.holidays(2030)["holidays"][0]["name"] == "Test Holiday"


def test_fails_when_the_year_is_not_cached(monkeypatch):
    fake_network(monkeypatch, URLError("down"))
    with pytest.raises(RuntimeError, match="not cached"):
        tool.holidays(1999)


def test_analyst_can_run_it(monkeypatch):
    fake_network(monkeypatch, URLError("down"))
    assert AnalystChoice(tool="holidays", arguments={"year": 2026}, reason="r").tool == "holidays"
    result, citations = analyst.run_tool("holidays", {"year": 2026}, {}, {}, FaultInjector())
    assert result["source"] == "cache" and citations == []


@pytest.mark.parametrize("args", [{}, {"year": "2026"}, {"year": 2026, "country": "AE"}])
def test_bad_arguments(args):
    with pytest.raises(MalformedToolCall):
        check_call("holidays", args)


def test_bad_output():
    with pytest.raises(BadToolOutput):
        check_output("holidays", {"year": 2026, "source": "memory", "holidays": [], "note": ""})
