import api
import pytest


class FakeTransport:
    """Scripts (status, body) responses; records (method, url, headers, json)."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def __call__(self, method, url, headers, json):
        self.calls.append((method, url, headers, json))
        return self.responses.pop(0)


async def test_login_caches_token_and_posts_credentials():
    t = FakeTransport([(200, {"token": "t1"})])
    c = api.VidaClient("http://gw", "u", "p", transport=t)
    assert await c.login() == "t1"
    method, url, _headers, body = t.calls[0]
    assert method == "POST" and url.endswith("/api/login")
    assert body == {"username": "u", "password": "p"}


async def test_login_failure_raises_auth_error():
    t = FakeTransport([(401, None)])
    c = api.VidaClient("http://gw", "u", "p", transport=t)
    with pytest.raises(api.VidaAuthError):
        await c.login()


async def test_get_node_sends_bearer_token():
    t = FakeTransport([(200, {"id": 3})])
    c = api.VidaClient("http://gw", "u", "p", transport=t, token="t1")
    assert await c.get_node(3) == {"id": 3}
    _m, url, headers, _j = t.calls[0]
    assert url.endswith("/api/zwave/nodes/3")
    assert headers["Authorization"] == "Bearer t1"


async def test_relogin_on_401_then_retries():
    t = FakeTransport([(401, None), (200, {"token": "t2"}), (200, {"ok": True})])
    c = api.VidaClient("http://gw", "u", "p", transport=t, token="stale")
    assert await c.get_nodes() == {"ok": True}
    assert t.calls[0][0] == "GET"
    assert t.calls[1][1].endswith("/api/login")
    assert t.calls[2][0] == "GET"
    assert t.calls[2][2]["Authorization"] == "Bearer t2"


async def test_persistent_401_raises():
    t = FakeTransport([(401, None), (200, {"token": "t2"}), (401, None)])
    c = api.VidaClient("http://gw", "u", "p", transport=t, token="stale")
    with pytest.raises(api.VidaAuthError):
        await c.get_nodes()


async def test_send_command_body_shape():
    t = FakeTransport([(200, {"success": True})])
    c = api.VidaClient("http://gw", "u", "p", transport=t, token="t1")
    await c.send_command(3, 112, "set", [1, 5], endpoint=0)
    method, url, _h, body = t.calls[0]
    assert method == "POST" and url.endswith("/api/zwave/nodes/3/command")
    assert body == {"cc": 112, "command": "set", "args": [1, 5], "endpoint": 0}


async def test_server_error_raises_api_error():
    t = FakeTransport([(500, None)])
    c = api.VidaClient("http://gw", "u", "p", transport=t, token="t1")
    with pytest.raises(api.VidaApiError):
        await c.get_nodes()


async def test_interview_node_posts_empty_body():
    t = FakeTransport([(200, {"success": True})])
    c = api.VidaClient("http://gw", "u", "p", transport=t, token="t1")
    await c.interview_node(3)
    method, url, _h, body = t.calls[0]
    assert method == "POST" and url.endswith("/api/zwave/nodes/3/interview")
    assert body == {}


async def test_success_false_body_raises_with_gateway_error():
    t = FakeTransport([(200, {"success": False, "error": "Node 3 is not ready"})])
    c = api.VidaClient("http://gw", "u", "p", transport=t, token="t1")
    with pytest.raises(api.VidaApiError, match="Node 3 is not ready"):
        await c.interview_node(3)


async def test_success_true_body_is_returned():
    t = FakeTransport([(200, {"success": True})])
    c = api.VidaClient("http://gw", "u", "p", transport=t, token="t1")
    assert await c.interview_node(3) == {"success": True}


async def test_http_error_includes_gateway_text():
    t = FakeTransport([(500, "Driver not running")])
    c = api.VidaClient("http://gw", "u", "p", transport=t, token="t1")
    with pytest.raises(api.VidaApiError, match="Driver not running"):
        await c.get_nodes()


async def test_version_and_system_endpoints():
    t = FakeTransport([(200, {"version": "1.2.2", "with_zwave": True}), (200, {"cpu": 4})])
    c = api.VidaClient("http://gw", "u", "p", transport=t, token="t1")
    assert (await c.version())["version"] == "1.2.2"
    assert (await c.system()) == {"cpu": 4}
    assert t.calls[0][1].endswith("/api/version") and t.calls[1][1].endswith("/api/system")


async def test_login_server_error_is_not_an_auth_error():
    # a 5xx while the gateway restarts must stay transient (keep polling),
    # not "wrong password" (which stops polling and needs reauth)
    t = FakeTransport([(503, "Service Unavailable")])
    c = api.VidaClient("http://gw", "u", "p", transport=t)
    with pytest.raises(api.VidaApiError) as exc:
        await c.login()
    assert not isinstance(exc.value, api.VidaAuthError)


async def test_login_forbidden_is_auth_error():
    t = FakeTransport([(403, {"error": "forbidden"})])
    c = api.VidaClient("http://gw", "u", "p", transport=t)
    with pytest.raises(api.VidaAuthError):
        await c.login()


async def test_driver_not_running_has_its_own_error():
    t = FakeTransport([(400, {"error": "Driver not running"})])
    c = api.VidaClient("http://gw", "u", "p", transport=t, token="t1")
    with pytest.raises(api.VidaDriverNotRunning):
        await c.send_command(3, 112, "set", [{"param_15": 5}])


async def test_zwave_driver_running_true_and_false():
    t = FakeTransport([(200, {"ownNodeId": 1}), (400, {"error": "Driver not running"})])
    c = api.VidaClient("http://gw", "u", "p", transport=t, token="t1")
    assert await c.zwave_driver_running() is True
    assert await c.zwave_driver_running() is False
    assert t.calls[0][1].endswith("/api/zwave/controller")


async def test_driver_start_and_restart_endpoints():
    t = FakeTransport([(200, {"success": True}), (200, {"success": True})])
    c = api.VidaClient("http://gw", "u", "p", transport=t, token="t1")
    await c.start_driver()
    await c.restart_driver()
    assert [(m, u.rsplit("/api", 1)[1], b) for m, u, _h, b in t.calls] == [
        ("POST", "/zwave/driver/start", {}),
        ("POST", "/zwave/driver/restart", {}),
    ]


async def test_api_error_carries_http_status():
    t = FakeTransport([(502, {"error": "Gateway unreachable"})])
    c = api.VidaClient("http://gw", "u", "p", transport=t, token="t1")
    with pytest.raises(api.VidaApiError, match="Gateway unreachable") as exc:
        await c.get_nodes()
    assert exc.value.status == 502


async def test_driver_not_running_carries_status_too():
    t = FakeTransport([(400, {"error": "Driver not running"})])
    c = api.VidaClient("http://gw", "u", "p", transport=t, token="t1")
    with pytest.raises(api.VidaDriverNotRunning) as exc:
        await c.get_nodes()
    assert exc.value.status == 400


async def test_restart_502_means_restarting_not_failure():
    # the gateway restarts the Z-Wave service mid-request, so the proxied
    # request drops and the web server answers 502 "Gateway unreachable"
    t = FakeTransport([(502, {"error": "Gateway unreachable"}), (502, {"error": "Gateway unreachable"})])
    c = api.VidaClient("http://gw", "u", "p", transport=t, token="t1")
    await c.restart_driver()
    await c.start_driver()


async def test_restart_other_errors_still_raise():
    t = FakeTransport([(500, "boom")])
    c = api.VidaClient("http://gw", "u", "p", transport=t, token="t1")
    with pytest.raises(api.VidaApiError):
        await c.restart_driver()


async def test_driver_not_running_message_shows_status_and_gateway_text():
    t = FakeTransport([(400, {"error": "Driver not running"})])
    c = api.VidaClient("http://gw", "u", "p", transport=t, token="t1")
    with pytest.raises(api.VidaDriverNotRunning) as exc:
        await c.send_command(3, 112, "set", [{"param_15": 5}])
    msg = str(exc.value)
    assert "400" in msg and "Driver not running" in msg
    assert "is stopped" not in msg  # don't assert more than the gateway said


async def test_send_command_forwards_object_args_verbatim():
    # verified against the gateway web UI: CC38 set wants args as an OBJECT
    t = FakeTransport([(200, {"success": True})])
    c = api.VidaClient("http://gw", "u", "p", transport=t, token="t1")
    await c.send_command(3, 38, "set", {"value": 78, "duration": 0})
    _m, url, _h, body = t.calls[0]
    assert url.endswith("/api/zwave/nodes/3/command")
    assert body == {"cc": 38, "command": "set", "args": {"value": 78, "duration": 0}, "endpoint": 0}


async def test_inclusion_exclusion_endpoints():
    t = FakeTransport([(200, {"success": True})] * 4)
    c = api.VidaClient("http://gw", "u", "p", transport=t, token="t1")
    await c.start_inclusion()
    await c.stop_inclusion()
    await c.start_exclusion()
    await c.stop_exclusion()
    paths = [(m, u.rsplit("/api", 1)[1], b) for m, u, _h, b in t.calls]
    assert paths == [
        ("POST", "/zwave/inclusion/start", {}),
        ("POST", "/zwave/inclusion/stop", {}),
        ("POST", "/zwave/exclusion/start", {}),
        ("POST", "/zwave/exclusion/stop", {}),
    ]
