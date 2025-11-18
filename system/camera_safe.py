import threading
import time
import logging
from typing import Optional, Iterator, Tuple

try:
    import cv2
except Exception:
    cv2 = None

logger = logging.getLogger(__name__)

class CameraError(RuntimeError):
    pass

class SafeCamera:
    def __init__(
        self,
        index: int = 0,
        backend: int = cv2.CAP_V4L2 if cv2 is not None else 0,
        width: Optional[int] = None,
        height: Optional[int] = None,
        open_timeout: float = 5.0,
        retry_delay: float = 0.2,
    ):
        self.index = index
        self.backend = backend
        self.width = width
        self.height = height
        self.open_timeout = open_timeout
        self.retry_delay = retry_delay

        self._lock = threading.Lock()
        self._cap = None

    def _configure_capture(self) -> None:
        if not self._cap:
            return
        try:
            if self.width:
                self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, int(self.width))
            if self.height:
                self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, int(self.height))
        except Exception:
            logger.debug("Failed to set capture properties", exc_info=True)

    def open(self, timeout: Optional[float] = None) -> None:
        timeout = timeout if timeout is not None else self.open_timeout
        deadline = time.time() + timeout
        attempt = 0

        while time.time() < deadline:
            attempt += 1
            with self._lock:
                # already opened?
                if self._cap and hasattr(self._cap, 'isOpened') and self._cap.isOpened():
                    return
                try:
                    if cv2 is None:
                        raise CameraError('cv2 not available')
                    self._cap = cv2.VideoCapture(self.index, self.backend)
                except Exception as exc:
                    logger.warning("cv2.VideoCapture raised: %s", exc)
                    self._cap = None

                if self._cap and self._cap.isOpened():
                    self._configure_capture()
                    logger.info("Opened camera index=%s after %d attempts", self.index, attempt)
                    return

                if self._cap:
                    try:
                        self._cap.release()
                    except Exception:
                        pass
                    self._cap = None

            sleep = min(self.retry_delay * (2 ** (attempt - 1)), 1.0)
            time.sleep(sleep)

        raise CameraError(f"Could not open camera index={self.index} after {attempt} attempts (timeout={timeout}s)")

    def read(self, ensure_open: bool = True, read_timeout: float = 2.0) -> Tuple[bool, Optional[object]]:
        if ensure_open:
            if not self.isOpened():
                try:
                    self.open(timeout=read_timeout)
                except Exception:
                    return False, None

        with self._lock:
            if not self._cap or not self._cap.isOpened():
                return False, None
            try:
                ret, frame = self._cap.read()
            except Exception:
                ret, frame = False, None

            if not ret or frame is None:
                # try one quick reopen
                try:
                    self.release()
                    self.open(timeout=1.0)
                    with self._lock:
                        ret, frame = self._cap.read() if self._cap else (False, None)
                except Exception:
                    return False, None

            return (bool(ret), frame)

    def isOpened(self) -> bool:
        with self._lock:
            return bool(self._cap and getattr(self._cap, 'isOpened', lambda: False)())

    def release(self) -> None:
        with self._lock:
            if self._cap:
                try:
                    self._cap.release()
                except Exception:
                    logger.exception('Error releasing camera')
                finally:
                    self._cap = None

    def frames(self, jpeg_quality: int = 80) -> Iterator[bytes]:
        encode_params = [int(cv2.IMWRITE_JPEG_QUALITY), int(jpeg_quality)] if cv2 is not None else []
        boundary = b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"
        while True:
            ok, frame = self.read()
            if not ok or frame is None:
                time.sleep(0.2)
                continue
            try:
                ok2, jpg = cv2.imencode('.jpg', frame, encode_params)
                if not ok2:
                    continue
                data = jpg.tobytes()
                yield boundary + data + b"\r\n"
            except Exception:
                logger.exception('Failed to encode frame')
                time.sleep(0.1)
                continue

    # context manager support
    def __enter__(self):
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.release()
