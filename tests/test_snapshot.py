"""fetch_snapshot: what the coordinator does on each refresh, minus HA."""
import pytest

import api

from .test_api import FakeTransport

NOT_RUNNING = (400, {"error": "Driver not running"})


def client(responses):
    t = FakeTransport(responses)
    return api.VidaClient("http://gw", "u", "p", transport=t, token="t1"), t


async def test_driver_stopped_skips_nodes():
    c, t = client([NOT_RUNNING])
    s = await api.fetch_snapshot(c)
    assert s.driver_running is False and s.nodes is None
    assert len(t.calls) == 1  # did not try /api/zwave/nodes


async def test_driver_running_fetches_every_node():
    c, t = client([(200, {"ownNodeId": 1}), (200, [{"id": 3}]), (200, {"id": 3, "values": []})])
    s = await api.fetch_snapshot(c)
    assert s.driver_running is True
    assert s.nodes == {3: {"id": 3, "values": []}}


async def test_unknown_controller_state_still_fetches_nodes():
    c, t = client([(500, "oops"), (200, [{"id": 3}]), (200, {"id": 3, "values": []})])
    s = await api.fetch_snapshot(c)
    assert s.driver_running is True and 3 in s.nodes


async def test_driver_stops_between_calls():
    c, t = client([(200, {"ownNodeId": 1}), NOT_RUNNING])
    s = await api.fetch_snapshot(c)
    assert s.driver_running is False and s.nodes is None


async def test_nodes_server_error_propagates():
    c, t = client([(200, {"ownNodeId": 1}), (500, "boom")])
    with pytest.raises(api.VidaApiError):
        await api.fetch_snapshot(c)


async def test_auth_error_propagates():
    c, t = client([(401, None), (401, {"error": "bad credentials"})])
    with pytest.raises(api.VidaAuthError):
        await api.fetch_snapshot(c)


async def test_wrapped_payloads_are_unwrapped():
    c, t = client([(200, {}), (200, {"nodes": [{"id": 3}]}), (200, {"data": {"id": 3, "values": []}})])
    s = await api.fetch_snapshot(c)
    assert s.nodes == {3: {"id": 3, "values": []}}
