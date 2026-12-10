import asyncio
import atexit
import logging
import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import Literal

logger = logging.getLogger(__name__)

_BACKEND_DIR = Path(__file__).resolve().parents[2]


class VoiceWorkerProcessManager:
    """Manages the LiveKit voice worker subprocess lifecycle alongside FastAPI."""

    def __init__(
        self,
        mode: Literal["start", "dev"] = "start",
        shutdown_timeout_sec: float = 10.0,
    ) -> None:
        self._mode = mode
        self._shutdown_timeout_sec = shutdown_timeout_sec
        self._process: subprocess.Popen[bytes] | None = None
        self._atexit_registered = False

    @property
    def is_running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    @property
    def pid(self) -> int | None:
        if self._process is None or self._process.poll() is not None:
            return None
        return self._process.pid

    def start(self) -> None:
        """Spawn the LiveKit voice worker in its own process group."""
        if self.is_running:
            return

        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"

        popen_kwargs: dict[str, object] = {
            "cwd": str(_BACKEND_DIR),
            "env": env,
        }
        if os.name == "nt":
            popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
        else:
            popen_kwargs["start_new_session"] = True

        self._process = subprocess.Popen(
            [sys.executable, "-m", "app.voice.worker", self._mode],
            **popen_kwargs,  # type: ignore[arg-type]
        )
        logger.info(
            "Started LiveKit voice worker (pid=%s, mode=%s).",
            self._process.pid,
            self._mode,
        )

        if not self._atexit_registered:
            atexit.register(self._cleanup_sync)
            self._atexit_registered = True

    def _cleanup_sync(self) -> None:
        proc = self._process
        if proc is None or proc.poll() is not None:
            return

        try:
            if os.name == "nt":
                try:
                    proc.send_signal(signal.CTRL_BREAK_EVENT)  # type: ignore[attr-defined]
                except Exception:
                    proc.terminate()
            else:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)

            proc.wait(timeout=self._shutdown_timeout_sec)
        except subprocess.TimeoutExpired:
            logger.warning(
                "Voice worker (pid=%s) did not exit within %.1fs; force killing.",
                proc.pid,
                self._shutdown_timeout_sec,
            )
            try:
                if os.name == "nt":
                    proc.kill()
                else:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                proc.wait(timeout=5.0)
            except Exception as exc:
                logger.warning("Error force killing voice worker: %s", exc)
        except ProcessLookupError:
            pass
        except Exception as exc:
            logger.warning("Error stopping voice worker: %s", exc)
        finally:
            self._process = None

    async def stop(self) -> None:
        """Gracefully terminate the voice worker subprocess without blocking the event loop."""
        if self._process is None:
            return
        await asyncio.to_thread(self._cleanup_sync)
