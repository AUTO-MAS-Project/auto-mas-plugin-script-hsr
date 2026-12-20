"""通过公开 HTTP 与 MCP 操作声明验证 HSR 插件工具。"""

from unittest.mock import AsyncMock

import pytest
from app.plugin.calls import CallGate
from app.plugin.http import HttpRegistry
from auto_mas_core import Config, ConfigCollection, Plugin
from fastapi import FastAPI
from hsr_adapter.adapter import HSRAdapter
from hsr_adapter.api_models import HSRUpdateData
from hsr_adapter.api_service import HSRApiReply
from hsr_adapter.config import HSRConfig, HSRUserConfig
from httpx import ASGITransport, AsyncClient


@pytest.mark.asyncio
async def test_hsr_tools_follow_plugin_lifecycle_without_panel_session(
    monkeypatch, tmp_path, engine_services
):
    stages = tmp_path / "SRA" / "tasks" / "config" / "trailblaze_power.toml"
    stages.parent.mkdir(parents=True)
    stages.write_text(
        '[subtasks.echo_of_war]\nmax_count = 0\nlevels = [{ id = 3, name = "Boss" }]\n',
        encoding="utf-8",
    )
    scripts = ConfigCollection.build([HSRConfig])
    await scripts.activate()
    sid = scripts.add(HSRConfig, payload={"Info": {"SRAPath": str(tmp_path / "SRA")}})
    await scripts.commit()
    script = scripts[sid]
    uid = script.users.add(HSRUserConfig)
    await script.users.commit()
    monkeypatch.setattr(Config, "ScriptConfig", scripts)

    app = FastAPI()
    registry = HttpRegistry()
    registry.bind_app(app)
    monkeypatch.setattr(Plugin, "http", registry)

    plugin = "hsr_adapter"
    stage_url = "/api/plugin/hsr_adapter/tools/stage-options"
    arguments = {
        "scriptId": str(sid),
        "userId": str(uid),
        "engine": "SRA",
        "slot": "eow",
    }
    expected_tools = {
        "hsr_capabilities",
        "hsr_cloud_login",
        "hsr_managed_config",
        "hsr_sra_profiles",
        "hsr_stage_options",
        "hsr_update",
    }

    def tools():
        return {
            operation["operationId"]
            for path in app.openapi()["paths"].values()
            for operation in path.values()
            if operation.get("x-auto-mas-mcp")
        }

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://localhost"
    ) as http:
        assert expected_tools.isdisjoint(tools())
        assert (await http.get(stage_url, params=arguments)).status_code == 404

        gate = CallGate()
        registry.mount(plugin, [], router=HSRAdapter.api_router, gate=gate)
        services = Plugin.services
        try:
            assert expected_tools <= tools()
            missing = (await http.get(stage_url, params=arguments)).json()
            assert (missing["code"], missing["message"]) == (
                503,
                "请安装并启用 HSR 托管插件",
            )

            services.register(
                "hsr.adapter.v1.stage_options",
                gate.wrap(HSRAdapter.stage_options),
                owner=plugin,
            )
            response = await http.get(stage_url, params=arguments)
            response.raise_for_status()
            body = response.json()
            assert body["code"] == 200
            [category] = body["data"]["categories"]
            [option] = category["options"]
            assert option["value"] == "SRA::echo_of_war::3"
            assert category["maxCount"] == option["maxCount"] == 0

            update = AsyncMock(
                return_value=HSRApiReply(data=HSRUpdateData(engine="SRA", checked=True))
            )
            services.register("hsr.adapter.v1.update", gate.wrap(update), owner=plugin)
            for payload, action in (({}, "check"), ({"action": "apply"}, "apply")):
                result = await http.post(
                    "/api/plugin/hsr_adapter/tools/update",
                    json={"scriptId": str(sid), "engine": "SRA", **payload},
                )
                assert result.json()["code"] == 200
                update.assert_awaited_with(str(sid), "SRA", action)
        finally:
            services.unregister_owner(plugin)
            registry.unmount(plugin)
        assert expected_tools.isdisjoint(tools())
        assert (await http.get(stage_url, params=arguments)).status_code == 404
