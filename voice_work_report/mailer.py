"""업무보고 메일 작성 및 SMTP 발송. 모든 본문은 HTML 이스케이프하여 주입을 막는다."""

from __future__ import annotations

import html
import logging
import smtplib
import ssl
from datetime import date
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from .config import MailConfig
from .summarizer import WorkReport

logger = logging.getLogger(__name__)


class MailError(RuntimeError):
    pass


def _one_line(text: str) -> str:
    return " ".join(text.split())  # CR/LF 제거 → 헤더 인젝션 방지


def build_subject(report: WorkReport, prefix: str, report_date: date) -> str:
    return _one_line(f"{prefix} {report_date:%Y-%m-%d} {report.title}")[:200]


def render_text(report: WorkReport, report_date: date) -> str:
    lines = [f"■ 제목: {report.title}", f"■ 보고일: {report_date:%Y-%m-%d}", "", "■ 요점"]
    lines += [f"  {i}. {p}" for i, p in enumerate(report.key_points, 1)]
    lines += ["", "■ 상세 업무 내역"]
    for i, d in enumerate(report.details, 1):
        lines += [f"  {i}. [{d.status}] {d.task}", f"     - {d.description}"]
    lines += ["", "※ 본 메일은 음성 업무보고를 AI가 자동 정리하여 발송한 것입니다."]
    return "\n".join(lines)


def render_html(report: WorkReport, report_date: date) -> str:
    e = html.escape
    points = "".join(f"<li>{e(p)}</li>" for p in report.key_points)
    rows = "".join(
        f"<tr><td style='padding:6px;border:1px solid #ddd'>{i}</td>"
        f"<td style='padding:6px;border:1px solid #ddd'><b>{e(d.task)}</b></td>"
        f"<td style='padding:6px;border:1px solid #ddd'>{e(d.description)}</td>"
        f"<td style='padding:6px;border:1px solid #ddd;white-space:nowrap'>{e(d.status)}</td></tr>"
        for i, d in enumerate(report.details, 1)
    )
    return f"""<html><body style="font-family:'Malgun Gothic',sans-serif;font-size:14px;color:#222">
<h2 style="margin-bottom:4px">{e(report.title)}</h2>
<div style="color:#666">보고일: {report_date:%Y-%m-%d}</div>
<h3>요점</h3><ol>{points}</ol>
<h3>상세 업무 내역</h3>
<table style="border-collapse:collapse;width:100%">
<tr style="background:#f3f3f3"><th style="padding:6px;border:1px solid #ddd">#</th>
<th style="padding:6px;border:1px solid #ddd">업무</th><th style="padding:6px;border:1px solid #ddd">내용</th>
<th style="padding:6px;border:1px solid #ddd">상태</th></tr>{rows}</table>
<p style="color:#999;font-size:12px">※ 본 메일은 음성 업무보고를 AI가 자동 정리하여 발송한 것입니다.</p>
</body></html>"""


def build_message(report: WorkReport, cfg: MailConfig, subject_prefix: str,
                  report_date: date) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = build_subject(report, subject_prefix, report_date)
    msg["From"] = cfg.sender
    msg["To"] = ", ".join(cfg.recipients)
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid()
    msg.set_content(render_text(report, report_date))
    msg.add_alternative(render_html(report, report_date), subtype="html")
    return msg


def send(msg: EmailMessage, cfg: MailConfig) -> None:
    context = ssl.create_default_context()  # 인증서 검증 활성화
    try:
        if cfg.use_ssl:
            server = smtplib.SMTP_SSL(cfg.host, cfg.port, timeout=cfg.timeout, context=context)
        else:
            server = smtplib.SMTP(cfg.host, cfg.port, timeout=cfg.timeout)
        with server:
            if not cfg.use_ssl:
                server.starttls(context=context)
            server.login(cfg.user, cfg.password)
            refused = server.send_message(msg)
    except smtplib.SMTPAuthenticationError as exc:
        raise MailError("SMTP 인증 실패: SMTP_USER / SMTP_PASSWORD(앱 비밀번호)를 확인하세요.") from exc
    except (smtplib.SMTPException, OSError) as exc:
        raise MailError(f"메일 발송 실패: {exc}") from exc

    if refused:
        raise MailError(f"일부 수신자에게 발송 실패: {list(refused)}")
    logger.info("메일 발송 완료: %d명", len(cfg.recipients))
