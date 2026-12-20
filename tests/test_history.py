"""HSR 多轮历史只给最后一次失败附加回放。"""

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from hsr_adapter import history


@pytest.mark.asyncio
@pytest.mark.parametrize("final_status", ["HSR 账号任务完成", "HSR 账号未完成"])
async def test_replay_only_for_terminal_failure(monkeypatch, tmp_path, final_status):
    started = datetime.now().astimezone()
    user = SimpleNamespace(
        info=SimpleNamespace(name="A"),
        iter_history_logs=lambda: [
            (started, SimpleNamespace(status=status, content=[status]))
            for status in ("首次失败", final_status)
        ],
    )
    expander = SimpleNamespace(
        script_info=SimpleNamespace(info=SimpleNamespace(name="HSR"))
    )
    replay = AsyncMock(
        return_value=SimpleNamespace(path=tmp_path / "test.mp4", archive_mode="copy")
    )
    monkeypatch.setattr(history.Plugin.services, "get", lambda key: replay)
    save = AsyncMock(side_effect=[OSError("storage"), None])
    monkeypatch.setattr(history.History, "record", save)

    await history.save_hsr_user_history(
        expander=expander, user_item=user, cancelled=False
    )

    first, last = [call.args[0] for call in save.await_args_list]
    assert first.status == "error" and not first.attachments
    if final_status == "HSR 账号未完成":
        replay.assert_awaited_once()
        [attachment] = last.attachments
        assert attachment.archive_mode == "copy"
        assert attachment.path == tmp_path / "test.mp4"
    else:
        replay.assert_not_awaited()
        assert last.status == "success" and not last.attachments
