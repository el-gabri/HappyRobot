"""Tool Call Result samples: one response per tool that carries every field the agent may see.

The HappyRobot editor builds a tool's visible fields from a single sampled response of its
webhook. Real answers carry either a result or an error, and most tools only answer after the
call is verified, so the editor samples /samples instead (happyrobot/README.md).
"""

from tests.conftest import make_test_app, post
from tests.unit.test_happyrobot_specs import ERROR_FIELDS, ROUTES, TOOLS

# The editor's test runs reuse one run id; any well-formed id works.
SAMPLES = "/samples/v1/calls/8e8a80b0-72f6-4fc7-8dda-1fe6214c2b78"


def leaves(value, prefix: str = "") -> dict[str, object]:
    """Leaf paths in tools.json's notation (dots, list items flattened) mapped to their values."""
    if isinstance(value, dict):
        found: dict[str, object] = {}
        for key, item in value.items():
            found.update(leaves(item, f"{prefix}{key}."))
        return found
    if isinstance(value, list):
        found = {}
        for item in value:
            found.update(leaves(item, prefix))
        return found
    return {prefix.rstrip("."): value}


async def test_each_sample_carries_every_field_its_tool_exposes():
    app, _, _ = make_test_app()
    for tool in TOOLS:
        r = await post(app, f"{SAMPLES}/{tool['route']}", {})
        assert r.status_code == 200, tool["name"]
        assert set(tool["exposed_fields"]) <= set(leaves(r.json())), tool["name"]


async def test_sample_leaves_are_never_null():
    # A null leaf tells the editor nothing about the field's type, so every sample value is real.
    app, _, _ = make_test_app()
    for route in ROUTES:
        r = await post(app, f"{SAMPLES}/{route}", {})
        assert r.status_code == 200, route
        assert None not in leaves(r.json()).values(), route


async def test_samples_are_real_outputs_plus_the_error_block():
    app, _, _ = make_test_app()
    for route, (_, out) in ROUTES.items():
        body = (await post(app, f"{SAMPLES}/{route}", {})).json()
        assert set(body.pop("error")) == ERROR_FIELDS, route
        assert set(body) == set(out.model_fields), route
        out.model_validate(body)


async def test_samples_need_a_workflow_key():
    app, _, _ = make_test_app()
    assert (await post(app, f"{SAMPLES}/verify-carrier", {}, key=None)).status_code == 401


async def test_samples_touch_no_call_and_send_nothing():
    app, deps, fakes = make_test_app()
    body = {"mc_number": "765432", "channel": "email", "code": "123456", "load_id": "LD00001"}
    for route in ROUTES:
        assert (await post(app, f"{SAMPLES}/{route}", body)).status_code == 200, route
    assert fakes.verifier.calls == []
    assert fakes.sender.calls == []
    assert fakes.writer.ops == [] and fakes.writer.critical == []


async def test_unknown_sample_route_is_404():
    app, _, _ = make_test_app()
    assert (await post(app, f"{SAMPLES}/verify-carrier", {})).status_code == 200
    assert (await post(app, f"{SAMPLES}/complete", {})).status_code == 404
