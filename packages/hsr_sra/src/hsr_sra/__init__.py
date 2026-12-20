"""仍内置 HSR 的旧宿主只加载升级提示，避免接管其账号。"""

from auto_mas_core import ScriptTypeDecl

PLUGIN_API_VERSION = "6"
__all__ = ["PLUGIN", "PLUGIN_API_VERSION"]

if not hasattr(ScriptTypeDecl, "new_user_defaults"):
    from auto_mas_core import ExtensionPlugin, PluginPrecheckError

    class HostUpgradeRequired(ExtensionPlugin):
        async def pre_enable(self):
            raise PluginPrecheckError(
                "请先升级 AUTO-MAS 主程序至支持星铁托管插件的版本，再启用此插件。"
            )

    _PLUGIN = HostUpgradeRequired
else:
    from .plugin import EnginePlugin as _PLUGIN

PLUGIN = _PLUGIN
