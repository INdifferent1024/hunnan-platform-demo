from __future__ import annotations

import logging
import threading

from app.core.config import settings
from app.db.session import SessionLocal
from app.services import dispatch_engine

logger = logging.getLogger("hunnan.scheduler")

_stop_event = threading.Event()
_thread: threading.Thread | None = None


def tick() -> dict:
    """一次调度：过期派送推进轮次 + AI 池定时推送。"""
    db = SessionLocal()
    try:
        expired = dispatch_engine.expire_pending_dispatches(db)
        ai_result = dispatch_engine.run_ai_pool(db)
        db.commit()
        result = {"expired": expired, **ai_result}
        if expired or ai_result["dispatched"]:
            logger.info("调度完成: %s", result)
        return result
    except Exception:
        db.rollback()
        logger.exception("调度任务失败")
        raise
    finally:
        db.close()


def _loop() -> None:
    while not _stop_event.wait(settings.SCHEDULER_INTERVAL_SECONDS):
        try:
            tick()
        except Exception:
            continue


def start() -> None:
    global _thread
    if _thread and _thread.is_alive():
        return
    _stop_event.clear()
    _thread = threading.Thread(target=_loop, name="hunnan-scheduler", daemon=True)
    _thread.start()
    logger.info("派送定时任务已启动，间隔 %s 秒", settings.SCHEDULER_INTERVAL_SECONDS)


def stop() -> None:
    global _thread
    _stop_event.set()
    if _thread:
        _thread.join(timeout=2)
        _thread = None


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(tick())
