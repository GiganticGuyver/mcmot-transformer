"""마이크 녹음 (선택 기능). Enter 키를 누르면 녹음을 종료한다."""

from __future__ import annotations

import logging
import os
import queue
import tempfile
import threading

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16_000  # Whisper 권장 샘플레이트


def record_until_enter(max_seconds: int = 1800) -> str:
    """녹음 후 임시 WAV 파일 경로를 반환한다. 호출자가 파일을 삭제할 책임을 진다."""
    try:
        import sounddevice as sd
        import soundfile as sf
    except ImportError as exc:
        raise RuntimeError(
            "마이크 녹음에는 sounddevice, soundfile 패키지가 필요합니다: "
            "pip install sounddevice soundfile"
        ) from exc

    frames: queue.Queue = queue.Queue()
    stop = threading.Event()

    def _callback(indata, _frames, _time, status):
        if status:
            logger.warning("오디오 입력 상태: %s", status)
        frames.put(indata.copy())

    fd, path = tempfile.mkstemp(prefix="work_report_", suffix=".wav")
    os.close(fd)

    timer = threading.Timer(max_seconds, stop.set)
    timer.daemon = True
    with sf.SoundFile(path, mode="w", samplerate=SAMPLE_RATE, channels=1) as wav, \
            sd.InputStream(samplerate=SAMPLE_RATE, channels=1, callback=_callback):
        print(f"● 녹음 중... 말씀을 마치면 Enter 키를 누르세요. (최대 {max_seconds // 60}분)")
        threading.Thread(target=lambda: (input(), stop.set()), daemon=True).start()
        timer.start()
        while not stop.is_set() or not frames.empty():
            try:
                wav.write(frames.get(timeout=0.2))
            except queue.Empty:
                continue
    timer.cancel()
    logger.info("녹음 완료: %s", path)
    return path
