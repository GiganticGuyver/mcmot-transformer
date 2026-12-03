"""음성 → 텍스트 변환. faster-whisper 로 로컬에서 처리하여 음성 원본이 외부로 나가지 않는다."""

from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

SUPPORTED_EXT = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".webm", ".mp4"}


class TranscriptionError(RuntimeError):
    pass


def transcribe(audio_path: str | Path, model_size: str = "small",
               device: str = "auto", language: str = "ko") -> str:
    path = Path(audio_path)
    if not path.is_file():
        raise TranscriptionError(f"오디오 파일을 찾을 수 없습니다: {path}")
    if path.suffix.lower() not in SUPPORTED_EXT:
        raise TranscriptionError(f"지원하지 않는 형식입니다: {path.suffix} (지원: {sorted(SUPPORTED_EXT)})")

    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise TranscriptionError("faster-whisper 가 필요합니다: pip install faster-whisper") from exc

    logger.info("STT 시작: model=%s device=%s file=%s", model_size, device, path.name)
    try:
        model = WhisperModel(model_size, device=device, compute_type="auto")
        segments, info = model.transcribe(str(path), language=language, vad_filter=True)
        text = " ".join(seg.text.strip() for seg in segments).strip()
    except Exception as exc:  # 모델 로딩/디코딩 오류를 단일 예외로 정규화
        raise TranscriptionError(f"음성 인식 실패: {exc}") from exc

    if not text:
        raise TranscriptionError("인식된 음성이 없습니다. 녹음 상태를 확인하세요.")
    logger.info("STT 완료: 길이 %.1f초, %d자", info.duration, len(text))
    return text
