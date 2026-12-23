from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Signal


class DaemonWorkerBase(QObject):
    """基于 Python daemon 线程的后台执行器基类：避免阻塞 I/O 在退出时触发 QThread 析构报错。"""

    finished = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._cancel_event = threading.Event()
        self._shutdown_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._active = False

    def isRunning(self) -> bool:
        return self._active

    def start(self) -> None:
        if self._active:
            return
        self._active = True
        self._thread = threading.Thread(target=self._run_wrapper, daemon=True)
        self._thread.start()

    def cancel(self) -> None:
        self._cancel_event.set()

    def shutdown(self) -> None:
        self._shutdown_event.set()
        self._cancel_event.set()
        self._active = False
        try:
            self.disconnect()
        except Exception:
            pass

    def _safe_emit(self, sig, *args) -> None:
        if self._shutdown_event.is_set():
            return
        try:
            sig.emit(*args)
        except RuntimeError:
            pass

    def _run(self) -> None:
        raise NotImplementedError

    def _run_wrapper(self) -> None:
        try:
            self._run()
        finally:
            self._active = False
            self._safe_emit(self.finished)