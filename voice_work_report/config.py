"""환경변수 기반 설정 로딩. 비밀값은 코드/로그에 절대 남기지 않는다."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from email.utils import parseaddr

logger = logging.getLogger(__name__)


class ConfigError(ValueError):
    """필수 설정 누락 또는 잘못된 값."""


def _require(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ConfigError(f"환경변수 {name} 가 설정되지 않았습니다 (.env.example 참고).")
    return value


def parse_recipients(raw: str) -> list[str]:
    """쉼표 구분 주소 목록을 검증한다. 헤더 인젝션 방지를 위해 개행 문자를 거부한다."""
    if "\r" in raw or "\n" in raw:
        raise ConfigError("수신자 주소에 개행 문자를 포함할 수 없습니다.")
    recipients = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        _, addr = parseaddr(item)
        if not addr or "@" not in addr or addr.count("@") != 1:
            raise ConfigError(f"잘못된 이메일 주소: {item!r}")
        recipients.append(addr)
    if not recipients:
        raise ConfigError("수신자 주소가 비어 있습니다.")
    return recipients


@dataclass(frozen=True)
class MailConfig:
    host: str
    port: int
    user: str
    password: str = field(repr=False)  # repr/log 노출 방지
    sender: str
    recipients: list[str]
    use_ssl: bool  # True: SMTPS(465), False: STARTTLS(587)
    timeout: float = 30.0

    @classmethod
    def from_env(cls, recipients_override: str | None = None) -> "MailConfig":
        port = int(os.environ.get("SMTP_PORT", "587"))
        user = _require("SMTP_USER")
        sender = os.environ.get("MAIL_FROM", user).strip()
        parse_recipients(sender)  # 발신자 형식 검증
        return cls(
            host=_require("SMTP_HOST"),
            port=port,
            user=user,
            password=_require("SMTP_PASSWORD"),
            sender=sender,
            recipients=parse_recipients(recipients_override or _require("MAIL_TO")),
            use_ssl=port == 465,
        )


@dataclass(frozen=True)
class AppConfig:
    claude_model: str = "claude-opus-5-5"
    claude_effort: str = "medium"
    whisper_model: str = "small"
    whisper_device: str = "auto"
    language: str = "ko"
    archive_dir: str = "reports"
    subject_prefix: str = "[업무보고]"

    @classmethod
    def from_env(cls) -> "AppConfig":
        effort = os.environ.get("CLAUDE_EFFORT", cls.claude_effort)
        if effort not in {"low", "medium", "high", "xhigh", "max"}:
            raise ConfigError(f"CLAUDE_EFFORT 값이 잘못되었습니다: {effort}")
        return cls(
            claude_model=os.environ.get("CLAUDE_MODEL", cls.claude_model),
            claude_effort=effort,
            whisper_model=os.environ.get("WHISPER_MODEL", cls.whisper_model),
            whisper_device=os.environ.get("WHISPER_DEVICE", cls.whisper_device),
            language=os.environ.get("REPORT_LANGUAGE", cls.language),
            archive_dir=os.environ.get("REPORT_ARCHIVE_DIR", cls.archive_dir),
            subject_prefix=os.environ.get("MAIL_SUBJECT_PREFIX", cls.subject_prefix),
        )
