"""HSR 托管和原生账号的单轮历史结论。"""

from auto_mas_core import History, Plugin
from auto_mas_core.execution_session import is_worker
from auto_mas_core.host.models_schema import HistoryAttachmentInput, HistoryWrite
from auto_mas_core.host.utils import UTC4, get_logger

logger = get_logger("HSR 历史记录")


async def attach_replay(record: HistoryWrite) -> None:
    try:
        save = Plugin.services.get("obs.save_replay")
        if save is None:
            return
        replay = await save()
        if replay is not None:
            record.attachments.append(
                HistoryAttachmentInput(
                    path=replay.path,
                    archive_mode=replay.archive_mode,
                    kind="video",
                    role="failure_replay",
                    display_name="失败回放",
                )
            )
    except Exception as error:  # noqa: BLE001 - 可选服务异常不能阻断归档
        logger.warning(f"失败回放不可用，继续保存历史：{error}")


async def record_history(record: HistoryWrite, *, expander, user) -> None:
    try:
        if is_worker():
            # 自定义批量调度未进入宿主的单账号上下文，分身需显式携带当前租约。
            await expander.history.save_user_history(
                [record],
                script=expander.script_info,
                user=user,
                collect_attachments=False,
            )
        else:
            await History.record(record)
    except Exception as error:  # noqa: BLE001 - 不重试部分成功的写入，继续保存下一条
        logger.warning(f"HSR 历史保存失败：{error}")


async def save_hsr_user_history(*, expander, user_item, cancelled: bool) -> None:
    records = []
    for started_at, log_item in user_item.iter_history_logs():
        if log_item.status in {
            "HSR 正常运行中",
            "HSR 脚本原生来源运行中",
            "未开始监看日志",
        }:
            await log_item.set_state(
                status="任务被用户手动中止" if cancelled else "HSR 账号未完成"
            )
        status = (
            "success"
            if log_item.status
            in {"HSR 账号任务完成", "HSR 失败任务补跑完成", "HSR 脚本原生来源完成"}
            else "skipped"
            if log_item.status == "HSR 本轮无需执行，已跳过"
            else "cancelled"
            if log_item.status == "任务被用户手动中止"
            else "error"
        )
        records.append(
            HistoryWrite(
                time=started_at.astimezone(UTC4),
                username=user_item.info.name,
                script_name=expander.script_info.info.name,
                status=status,
                message=log_item.status,
                logs="".join(log_item.content),
            )
        )
    if not records:
        return
    if not cancelled and records[-1].status == "error" and not is_worker():
        await attach_replay(records[-1])
    for record in records:
        await record_history(record, expander=expander, user=user_item)
