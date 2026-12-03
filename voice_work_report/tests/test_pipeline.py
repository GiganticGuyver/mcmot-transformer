from datetime import date
from types import SimpleNamespace
from unittest import mock

import pytest

from voice_work_report.config import ConfigError, MailConfig, parse_recipients
from voice_work_report.mailer import build_message, build_subject, render_html, send
from voice_work_report.summarizer import DetailItem, SummarizationError, WorkReport, summarize

REPORT = WorkReport(
    title="A사 제안서 마감 및 서버 이전 진행",
    key_points=["A사 제안서 제출 완료", "서버 이전 70% 진행"],
    details=[DetailItem(task="A사 제안서", description="<script>x</script> 최종본 제출", status="완료")],
)
D = date(2026, 12, 3)


@pytest.fixture
def mail_env(monkeypatch):
    for k, v in {"SMTP_HOST": "smtp.example.com", "SMTP_PORT": "587", "SMTP_USER": "me@example.com",
                 "SMTP_PASSWORD": "secret", "MAIL_TO": "boss@example.com, team@example.com"}.items():
        monkeypatch.setenv(k, v)


def test_parse_recipients_rejects_header_injection():
    with pytest.raises(ConfigError):
        parse_recipients("a@example.com\nBcc: evil@example.com")
    with pytest.raises(ConfigError):
        parse_recipients("not-an-email")
    assert parse_recipients("A <a@x.com>, b@y.com") == ["a@x.com", "b@y.com"]


def test_mail_config_hides_password(mail_env):
    cfg = MailConfig.from_env()
    assert "secret" not in repr(cfg)
    assert cfg.recipients == ["boss@example.com", "team@example.com"]
    assert cfg.use_ssl is False


def test_missing_env_raises(monkeypatch):
    monkeypatch.delenv("SMTP_HOST", raising=False)
    with pytest.raises(ConfigError):
        MailConfig.from_env()


def test_subject_is_single_line():
    r = REPORT.model_copy(update={"title": "제목\r\nBcc: x@y.com"})
    assert "\n" not in build_subject(r, "[업무보고]", D)


def test_html_is_escaped():
    out = render_html(REPORT, D)
    assert "<script>" not in out and "&lt;script&gt;" in out


def test_send_uses_starttls(mail_env):
    cfg = MailConfig.from_env()
    msg = build_message(REPORT, cfg, "[업무보고]", D)
    with mock.patch("smtplib.SMTP") as smtp:
        server = smtp.return_value
        server.send_message.return_value = {}
        send(msg, cfg)
    server.starttls.assert_called_once()
    server.login.assert_called_once_with("me@example.com", "secret")


def _fake_client(stop_reason="end_turn", parsed=REPORT):
    resp = SimpleNamespace(stop_reason=stop_reason, parsed_output=parsed, _request_id="req_1",
                           usage=SimpleNamespace(input_tokens=10, output_tokens=20))
    client = mock.MagicMock()
    client.beta.messages.parse.return_value = resp
    return client


def test_summarize_returns_report_and_sends_expected_params():
    client = _fake_client()
    assert summarize("오늘 A사 제안서 냈고요...", client=client, report_date=D) == REPORT
    kwargs = client.beta.messages.parse.call_args.kwargs
    assert kwargs["output_format"] is WorkReport
    assert kwargs["fallbacks"] == "default"
    assert "<transcript>" in kwargs["messages"][0]["content"]


@pytest.mark.parametrize("reason", ["refusal", "max_tokens"])
def test_summarize_handles_bad_stop_reasons(reason):
    with pytest.raises(SummarizationError):
        summarize("내용", client=_fake_client(stop_reason=reason))


def test_summarize_rejects_empty():
    with pytest.raises(SummarizationError):
        summarize("   ", client=_fake_client())
