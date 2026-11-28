"""Tests for the gateway's native /ws/zwave event format: {"event": ..., "data": ...}.

Messages below are real captures from the gateway's native WebSocket.
"""
import api


def ev(event, **data):
    return {"event": event, "data": data}


# ---- parse_event: value updates --------------------------------------------

def test_parses_value_updated_with_ccid():
    msg = {"event": "value_updated",
           "data": {"ccId": 38, "endpoint": 0, "nodeId": 3,
                    "property": "currentValue", "value": 0,
                    "metadata": {"type": "integer", "writeable": False}}}
    u = api.parse_event(msg)
    assert (u.node_id, u.cc, u.endpoint, u.property, u.property_key, u.value) == (3, 38, 0, "currentValue", None, 0)


def test_parses_value_updated_with_property_key():
    msg = {"event": "value_updated",
           "data": {"ccId": 49, "endpoint": 0, "nodeId": 2,
                    "property": "value", "propertyKey": "3_1", "value": 86.0}}
    u = api.parse_event(msg)
    assert (u.node_id, u.cc, u.property, u.property_key, u.value) == (2, 49, "value", "3_1", 86.0)


def test_also_accepts_commandclass_key():
    # cloud-style payloads use commandClass instead of ccId
    msg = {"event": "value_updated",
           "data": {"commandClass": 48, "nodeId": 3, "property": "state",
                    "propertyKey": "Motion", "value": True}}
    u = api.parse_event(msg)
    assert (u.cc, u.property, u.value) == (48, "state", True)


def test_ignores_non_value_events():
    assert api.parse_event(ev("node_added", id=3)) is None
    assert api.parse_event(ev("node_status", id=3, status="alive")) is None
    assert api.parse_event(ev("node_ready", id=3, values=[])) is None


def test_ignores_response_messages():
    assert api.parse_event({"type": "response", "id": "1", "success": True, "data": {"nodeId": 3}}) is None


def test_ignores_value_updated_without_value():
    assert api.parse_event({"event": "value_updated", "data": {"ccId": 49, "nodeId": 2, "property": "value"}}) is None


# ---- needs_refresh ----------------------------------------------------------

def test_lifecycle_events_need_refresh():
    for name in ("node_added", "node_removed", "node_ready", "driver_status"):
        assert api.needs_refresh(ev(name, id=3)) is True


def test_connected_needs_refresh():
    # synthesized by VidaWsClient on every (re)connect; events missed while
    # disconnected must be caught by a resync
    assert api.needs_refresh({"event": "_connected"}) is True


def test_conditional_events_need_refresh_only_on_success():
    assert api.needs_refresh(ev("node_replaced", success=True)) is True
    assert api.needs_refresh(ev("node_replaced", success=False)) is False
    assert api.needs_refresh(ev("remove_failed_node_result", success=True)) is True
    assert api.needs_refresh(ev("remove_failed_node_result", success=False)) is False


def test_value_and_status_events_do_not_need_refresh():
    assert api.needs_refresh(ev("value_updated", ccId=38, nodeId=3, property="currentValue", value=0)) is False
    assert api.needs_refresh(ev("node_status", id=3, status="alive")) is False
    assert api.needs_refresh({"type": "response", "id": "1", "success": True}) is False
