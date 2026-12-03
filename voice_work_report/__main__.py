"""CLI 진입점.

사용 예:
  python -m voice_work_report --record            # 마이크로 바로 녹음
  python -m voice_work_report --audio memo.m4a    # 녹음 파일
  python -m voice_work_report --text memo.txt     # 텍스트(또는 - 로 stdin)
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import date, datetime
from pathlib import Path

from .config import AppConfig, ConfigError, MailConfig
from .mailer import MailError, build_message, render_text, send
from .summarizer import SummarizationError, summarize
from .transcriber import TranscriptionError, transcribe

logger = logging.getLogger("voice_work_report")


def _load_dotenv() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv()


def _archive(report, transcript: str, archive_dir: str) -> Path:
    """발송 실패에 대비해 결과를 로컬에 보관한다."""
    out = Path(archive_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"report_{datetime.now():%Y%m%d_%H%M%S}.json"
    path.write_text(json.dumps({"report": report.model_dump(), "transcript": transcript},
                               ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(path, 0o600)  # 업무 내용이므로 소유자만 읽기
    return path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="voice_work_report", description="음성 업무보고 → 요약 → 메일 발송")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--record", action="store_true", help="마이크로 녹음 (Enter 로 종료)")
    src.add_argument("--audio", metavar="FILE", help="오디오 파일 (wav/mp3/m4a 등)")
    src.add_argument("--text", metavar="FILE", help="텍스트 파일, '-' 이면 표준입력")
    p.add_argument("--to", help="수신자 (쉼표 구분). 미지정 시 MAIL_TO 사용")
    p.add_argument("--dry-run", action="store_true", help="메일을 보내지 않고 결과만 출력")
    p.add_argument("--yes", "-y", action="store_true", help="발송 전 확인 생략")
    p.add_argument("--keep-audio", action="store_true", help="녹음 파일 삭제하지 않음")
    return p.parse_args(argv)


def run(args: argparse.Namespace) -> int:
    app = AppConfig.from_env()
    mail_cfg = None if args.dry_run else MailConfig.from_env(args.to)  # 녹음 전 설정 오류를 먼저 검출

    recorded = None
    if args.text:
        transcript = sys.stdin.read() if args.text == "-" else Path(args.text).read_text(encoding="utf-8")
    else:
        if args.record:
            from .recorder import record_until_enter
            recorded = record_until_enter()
        audio = recorded or args.audio
        try:
            transcript = transcribe(audio, app.whisper_model, app.whisper_device, app.language)
        finally:
            if recorded and not args.keep_audio:
                Path(recorded).unlink(missing_ok=True)

    today = date.today()
    report = summarize(transcript, app.claude_model, app.claude_effort, today)
    archived = _archive(report, transcript, app.archive_dir)
    logger.info("결과 보관: %s", archived)

    print("\n" + "=" * 60 + "\n" + render_text(report, today) + "\n" + "=" * 60)
    if args.dry_run:
        print("(dry-run: 메일을 발송하지 않았습니다)")
        return 0

    msg = build_message(report, mail_cfg, app.subject_prefix, today)
    if not args.yes:
        answer = input(f"\n'{msg['Subject']}' → {msg['To']} 로 발송할까요? [y/N] ").strip().lower()
        if answer not in {"y", "yes", "ㅛ"}:
            print("발송을 취소했습니다. 결과는 보관 파일에 저장되어 있습니다:", archived)
            return 1
    send(msg, mail_cfg)
    print("✔ 메일 발송 완료:", msg["To"])
    return 0


def main(argv: list[str] | None = None) -> int:
    _load_dotenv()
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO").upper(),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    args = parse_args(argv)
    try:
        return run(args)
    except (ConfigError, TranscriptionError, SummarizationError, MailError, OSError) as exc:
        logger.error("%s", exc)
        return 2
    except KeyboardInterrupt:
        logger.warning("사용자에 의해 중단되었습니다.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
