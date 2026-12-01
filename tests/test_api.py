"""Tests for the Klimosz cloud protocol client (no Home Assistant needed)."""
import importlib.util
import json
from pathlib import Path

import pytest

# Load api.py directly: the package __init__ imports Home Assistant.
_API = Path(__file__).parents[1] / "custom_components" / "klimosz_cloud" / "api.py"
_spec = importlib.util.spec_from_file_location("klimosz_api", _API)
api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(api)

# Real /radixMultiStatus reply captured 2026-11-29 (WINTER, burner on, weather control off).
STATUS = json.loads("""{"list":[{"status":[16,40,15,0,0,15], "reply":{ "msghead":{ "uid":1, "type":"response" },
 "teZew":-66, "class15":{ "statMain":1, "tagMain":270, "typ":2, "teKotla":478, "teCWU":297, "tePodaj":265,
 "tekotlaWyl":570, "values":[0,0,1028,0,478,420,-32768,297,570,420,-32768,-66,695,14919,-26143,8019,265,0,0,0,0,0,
 384,-32768,25,1054,0,0,0,0], "params":{ "lastread":0, "schemat":0, "last":0, "blocked":0, "from":30,
 "data16":[0,0,0,0] } }, "params":{ "vector":[0,0,0,0], "lastread":9, "last":9, "ofclass":15, "from":0, "to":15,
 "index":0, "values":[0,42,20,11,0,20,0,20,2,-1,0,0,0,0,0,0] } }}]}""")


def test_decode_matches_website_values():
    data = api.decode(STATUS)
    assert data["boiler_temperature"] == 47.8
    assert data["boiler_target"] == 57.0
    assert data["co1_temperature"] == 42.0
    assert data["co2_temperature"] is None
    assert data["outside_temperature"] == -6.6
    assert data["burner_state"] == "work"
    assert data["operating_mode"] == "winter"
    assert data["enabled"] is True
    assert (data["fan_output"], data["feeder_on_time"], data["feeder_pause_time"]) == (25, 4, 30)
    assert data["fuel_counter"] == 695


def test_decode_statistics_are_unsigned():
    data = api.decode(STATUS)
    assert data["heater_cycles"] == 14919
    assert data["heater_work_time"] == 39393  # -26143 as unsigned 16-bit, minutes
    assert data["burner_work_time"] == 8019


def test_decode_parameters():
    data = api.decode(STATUS)
    assert (data["co1_setpoint"], data["dhw_setpoint"], data["co1_curve"], data["co1_shift"]) == (42, 11, 0, 20)
    assert data["params"][8] == 2


class FakeClient(api.KlimoszClient):
    """Simulates the controller: commands change params, reads reflect them."""

    def __init__(self, accept=True):
        super().__init__("user", "secret")
        self.params = list(STATUS["list"][0]["reply"]["params"]["values"])
        self.commands = []
        self.accept = accept

    def fetch(self):
        payload = json.loads(json.dumps(STATUS))
        payload["list"][0]["reply"]["params"]["values"] = list(self.params)
        return api.decode(payload)

    def _request(self, method, url, **kwargs):
        assert url.startswith(api.PANEL + "/radixCmd?cmd=21&params=15,0,")
        self.commands.append(url.removeprefix(api.PANEL))
        _cls, _zero, address, value, _end = url.rsplit("=", 1)[1].split(",")
        if self.accept:
            self.params[int(address)] = int(value) if int(value) < 32768 else int(value) - 65536

        class Response:
            text = '{"msghead":{"cmdresult":"ok"}}'
            url = api.PANEL + "/radixCmd"
            status_code = 200
        return Response()


@pytest.fixture(autouse=True)
def fake_clock(monkeypatch):
    now = [0.0]

    def sleep(seconds):
        now[0] += seconds

    monkeypatch.setattr(api.time, "sleep", sleep)
    monkeypatch.setattr(api.time, "monotonic", lambda: now[0])


@pytest.mark.parametrize(("address", "value", "command"), [
    (1, 43, "/radixCmd?cmd=21&params=15,0,1,43,0"),   # captured: circuit 1 setpoint
    (3, 12, "/radixCmd?cmd=21&params=15,0,3,12,0"),   # captured: DHW setpoint
    (4, 2, "/radixCmd?cmd=21&params=15,0,4,2,0"),     # captured: weather curve no. 2
    (5, 21, "/radixCmd?cmd=21&params=15,0,5,21,0"),
    (8, 1, "/radixCmd?cmd=21&params=15,0,8,1,0"),     # captured: AUTUMN
])
def test_set_param_sends_captured_format_and_confirms(address, value, command):
    client = FakeClient()
    data = client.set_param(address, value)
    assert client.commands == [command]
    assert data["params"][address] == value


def test_set_param_same_value_sends_nothing():
    client = FakeClient()
    client.set_param(1, 42)
    assert client.commands == []


@pytest.mark.parametrize(("address", "value"), [(2, 30), (9, 0), (6, 1), (1, 96), (1, 19), (3, -1), (5, 9), (8, 6), (1, 42.5)])
def test_set_param_rejects_unverified_or_out_of_range(address, value):
    client = FakeClient()
    with pytest.raises(api.ApiError):
        client.set_param(address, value)
    assert client.commands == []


def test_set_param_not_confirmed_raises_command_error():
    client = FakeClient(accept=False)
    with pytest.raises(api.CommandError):
        client.set_param(3, 12)
    assert len(client.commands) == 1  # sent once, never retried


def test_burner_uses_captured_command():
    client = FakeClient()
    client.set_enabled(False)
    assert client.commands == ["/radixCmd?cmd=21&params=15,0,9,0,0"]


def test_circuit1_setpoint_accepts_95():
    client = FakeClient()
    client.set_param(1, 95)
    assert client.commands == ["/radixCmd?cmd=21&params=15,0,1,95,0"]


def _status(burner_code, fan):
    payload = json.loads(json.dumps(STATUS))
    values = payload["list"][0]["reply"]["class15"]["values"]
    values[2] = (burner_code << 8) | (values[2] & 0xFF)
    values[24] = fan
    return api.decode(payload)


def test_support_with_fan_off_is_economy():
    data = _status(5, 0)
    assert (data["burner_state"], data["controller_burner_state"]) == ("economy", "support")


def test_support_with_fan_running_stays_support():
    data = _status(5, 30)
    assert (data["burner_state"], data["controller_burner_state"]) == ("support", "support")


def test_work_with_fan_off_is_not_economy():
    assert _status(4, 0)["burner_state"] == "work"
