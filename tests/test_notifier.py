"""Unit tests for switch_report.notifier (design 2.5, NFR-4).

GOWA WhatsApp delivery is mocked at the HTTP boundary (`requests.post`);
the console-fallback path is captured with `capsys`. No network in tests.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from switch_report import notifier

AUTH = ("user", "secret")


def _enabled(monkeypatch, *, credentials: bool = True,
             base_url: str = "http://gowa.local:8080",
             target_jid: str = "628123456789@s.whatsapp.net",
             device_id: str | None = None,
             ok: bool = True):
    fake = _mk_gowa(monkeypatch, ok=ok)
    n = notifier.Notifier(
        base_url=base_url,
        target_jid=target_jid,
        device_id=device_id,
        auth=(AUTH if credentials else None),
        mode="daily", target_date_str="2026-10-08",
    )
    return fake, n


def _mk_gowa(monkeypatch: pytest.MonkeyPatch, ok: bool = True) -> MagicMock:
    """Patch requests.post and return the mock recording (url, json, kw)."""
    resp = MagicMock()
    resp.status_code = 200 if ok else 400
    resp.json.return_value = {"ok": ok, "description": "done" if ok else "gowa error"}
    fake = MagicMock()
    fake.calls = []
    def fake_post(url, json=None, timeout=None, **kw):
        fake.calls.append((url, json, {"timeout": timeout, **kw}))
        return resp
    monkeypatch.setattr(notifier.requests, "post", fake_post)
    return fake


# ---------------------------------------------------------------------------
# Notifier.send
# ---------------------------------------------------------------------------


def test_send_whatsapp_when_configured(monkeypatch, capsys):
    fake = _mk_gowa(monkeypatch, ok=True)
    n = notifier.Notifier(
        base_url="http://gowa.local:8080",
        target_jid="628123456789@s.whatsapp.net",
        auth=AUTH,
        mode="daily", target_date_str="2026-10-08",
    )
    ok = n.send(success=True, duration_sec=12.5,
                files_written=["a.xlsx", "b.xlsx"], error=None)
    assert ok is True
    # Exactly one HTTP call, to GOWA /send/message, phone JID, message set.
    assert len(fake.calls) == 1
    url, payload, kw = fake.calls[0]
    assert url == "http://gowa.local:8080/send/message"
    assert payload["phone"] == "628123456789@s.whatsapp.net"
    text = payload["message"]
    assert "2026-10-08" in text
    assert "SUCCESS" in text
    assert "mode=daily" in text
    assert "elapsed=12s" in text or "elapsed=13s" in text  # rounding
    assert "workbooks=2" in text
    # No X-Device-Id header when unset.
    assert kw.get("headers", {}) == {}


def test_send_whatsapp_includes_device_id_header(monkeypatch):
    fake, n = _enabled(monkeypatch, device_id="dev-1",
                       base_url="http://gowa.local:8080/")
    n.send(success=True, duration_sec=1.0, files_written=[], error=None)
    _, _, kw = fake.calls[0]
    assert kw["headers"] == {"X-Device-Id": "dev-1"}
    assert kw["auth"] == AUTH


def test_send_whatsapp_failure_returns_false(monkeypatch):
    fake = _mk_gowa(monkeypatch, ok=False)
    n = notifier.Notifier(
        base_url="http://gowa.local:8080",
        target_jid="628123456789@s.whatsapp.net",
        auth=AUTH,
        mode="daily", target_date_str="2026-10-08",
    )
    ok = n.send(success=False, duration_sec=3.0,
                files_written=[], error="poll timeout")
    assert ok is False
    _, payload, _ = fake.calls[0]
    assert "FAILED" in payload["message"]
    assert "mode=daily" in payload["message"]
    assert "error=poll timeout" in payload["message"]


def test_send_whatsapp_failure_returns_false_on_network_error(monkeypatch):
    import requests as real_requests

    def boom(url, json=None, timeout=None, **kw):
        raise real_requests.ConnectionError("no route")

    monkeypatch.setattr(notifier.requests, "post", boom)
    n = notifier.Notifier(
        base_url="http://gowa.local:8080",
        target_jid="628123456789@s.whatsapp.net",
        auth=AUTH,
        mode="daily", target_date_str="2026-10-08",
    )
    ok = n.send(success=True, duration_sec=1.0, files_written=["x.xlsx"], error=None)
    assert ok is False


# ---------------------------------------------------------------------------
# Basic auth
# ---------------------------------------------------------------------------


def test_send_whatsapp_includes_basic_auth(monkeypatch, capsys):
    fake, n = _enabled(monkeypatch)
    assert n.send(success=True, duration_sec=1.0, files_written=[], error=None) is True
    url, payload, kw = fake.calls[0]
    assert url == "http://gowa.local:8080/send/message"
    assert kw["auth"] == AUTH
    assert payload == {"phone": "628123456789@s.whatsapp.net",
                       "message": payload["message"]}
    assert set(payload) == {"phone", "message"}
    assert kw["headers"] == {}


def test_send_whatsapp_preserves_payload_device_and_timeout(monkeypatch):
    fake, n = _enabled(monkeypatch, device_id="dev-1")
    n.send(success=False, duration_sec=3.0, files_written=[], error="poll timeout")
    url, payload, kw = fake.calls[0]
    assert url == "http://gowa.local:8080/send/message"
    assert kw["headers"] == {"X-Device-Id": "dev-1"}
    assert kw["timeout"] == 5.0
    assert "FAILED" in payload["message"]
    assert "mode=daily" in payload["message"]
    assert "error=poll timeout" in payload["message"]


def test_send_start_includes_basic_auth(monkeypatch):
    fake, n = _enabled(monkeypatch)
    assert n.send_start() is True
    _, payload, kw = fake.calls[0]
    assert kw["auth"] == AUTH
    assert "START" in payload["message"]
    assert "mode=daily" in payload["message"]


def test_send_start_includes_auth_with_device_id(monkeypatch):
    fake, n = _enabled(monkeypatch, device_id="dev-1")
    assert n.send_start() is True
    assert fake.calls[0][2] == {"timeout": 5.0, "headers": {"X-Device-Id": "dev-1"}, "auth": AUTH}


def test_missing_credentials_send_no_request(monkeypatch, capsys):
    fake, n = _enabled(monkeypatch, credentials=False)
    assert n.send(success=True, duration_sec=1.0, files_written=[], error=None) is False
    assert len(fake.calls) == 0
    err = capsys.readouterr().err
    assert "GOWA_AUTH_USERNAME" in err
    assert "GOWA_AUTH_PASSWORD" in err
    assert "secret" not in err
    assert "Basic" not in err


def test_missing_credentials_start_send_no_request(monkeypatch, capsys):
    fake, n = _enabled(monkeypatch, credentials=False)
    assert n.send_start() is False
    assert len(fake.calls) == 0
    assert "GOWA_AUTH_USERNAME" in capsys.readouterr().err


def test_none_credentials_send_no_request(monkeypatch, capsys):
    fake, n = _enabled(monkeypatch, credentials=False)
    n._auth = None
    ok = n.send(success=True, duration_sec=1.0, files_written=[], error=None)
    assert ok is False
    assert len(fake.calls) == 0
    err = capsys.readouterr().err
    assert "GOWA_AUTH_USERNAME" in err
    assert "GOWA_AUTH_PASSWORD" in err
    assert "secret" not in err
    assert "Basic" not in err


def test_empty_password_send_no_request(monkeypatch, capsys):
    fake, n = _enabled(monkeypatch, credentials=False)
    n._auth = ("user", "")
    ok = n.send(success=True, duration_sec=1.0, files_written=[], error=None)
    assert ok is False
    assert len(fake.calls) == 0


def test_whitespace_only_credentials_send_no_request(monkeypatch, capsys):
    fake, n = _enabled(monkeypatch, credentials=False)
    n._auth = ("  ", "\t\n")
    ok = n.send(success=True, duration_sec=1.0, files_written=[], error=None)
    assert ok is False
    assert len(fake.calls) == 0


def test_valid_credentials_send_request(monkeypatch):
    fake, n = _enabled(monkeypatch, credentials=False)
    n._auth = ("user", "secret")
    assert n.send(success=True, duration_sec=1.0, files_written=[], error=None) is True
    assert len(fake.calls) == 1
    assert fake.calls[0][2]["auth"] == ("user", "secret")


def test_gowa_failure_log_has_no_response_body(monkeypatch, capsys):
    fake = _mk_gowa(monkeypatch, ok=False)
    n = notifier.Notifier(
        base_url="http://gowa.local:8080",
        target_jid="628123456789@s.whatsapp.net",
        auth=AUTH,
        mode="daily", target_date_str="2026-10-08",
    )
    n.send(success=False, duration_sec=1.0, files_written=[], error="x")
    err = capsys.readouterr().err
    assert len(fake.calls) == 1
    assert "description" not in err
    assert "gowa error" not in err
    assert "400" in err


class _BlankCredsSettings:
    """Minimal settings object mimicking `Settings` for the notify() path."""
    GOWA_BASE_URL = "http://gowa.local:8080"
    GOWA_TARGET_JID = "628123456789@s.whatsapp.net"
    GOWA_DEVICE_ID = None
    GOWA_TIMEOUT_SECONDS = 5.0

    @property
    def whatsapp_notifications_enabled(self) -> bool:
        return bool(self.GOWA_BASE_URL and self.GOWA_TARGET_JID)


def test_notify_empty_credentials_send_no_request(monkeypatch, capsys):
    fake = _mk_gowa(monkeypatch, ok=True)
    s = _BlankCredsSettings()
    s.GOWA_AUTH_USERNAME = ""
    s.GOWA_AUTH_PASSWORD = ""
    ok = notifier.notify(settings=s, success=True, mode="daily",
                        target_date_str="2026-10-08",
                        duration_sec=1.0, files_written=[], error=None)
    assert ok is False
    assert len(fake.calls) == 0


def test_notify_whitespace_credentials_send_no_request(monkeypatch, capsys):
    fake = _mk_gowa(monkeypatch, ok=True)
    s = _BlankCredsSettings()
    s.GOWA_AUTH_USERNAME = "   "
    s.GOWA_AUTH_PASSWORD = "\t"
    ok = notifier.notify(settings=s, success=True, mode="daily",
                        target_date_str="2026-10-08",
                        duration_sec=1.0, files_written=[], error=None)
    assert ok is False
    assert len(fake.calls) == 0


def test_notify_empty_username_with_valid_password_send_no_request(monkeypatch, capsys):
    fake = _mk_gowa(monkeypatch, ok=True)
    s = _BlankCredsSettings()
    s.GOWA_AUTH_USERNAME = ""
    s.GOWA_AUTH_PASSWORD = "secret"
    ok = notifier.notify(settings=s, success=True, mode="daily",
                        target_date_str="2026-10-08",
                        duration_sec=1.0, files_written=[], error=None)
    assert ok is False
    assert len(fake.calls) == 0


# ---------------------------------------------------------------------------
# Notifier.send_start
# ---------------------------------------------------------------------------


def test_send_start_whatsapp_when_configured(monkeypatch, capsys):
    fake = _mk_gowa(monkeypatch, ok=True)
    n = notifier.Notifier(
        base_url="http://gowa.local:8080",
        target_jid="628123456789@s.whatsapp.net",
        auth=AUTH,
        mode="daily", target_date_str="2026-10-08",
    )
    ok = n.send_start()
    assert ok is True
    assert len(fake.calls) == 1
    _, payload, _ = fake.calls[0]
    assert fake.calls[0][0] == "http://gowa.local:8080/send/message"
    assert payload["phone"] == "628123456789@s.whatsapp.net"
    text = payload["message"]
    assert "2026-10-08" in text
    assert "START" in text
    assert "mode=daily" in text


def test_send_start_console_fallback(capsys):
    n = notifier.Notifier(base_url=None, target_jid=None,
                          mode="monthly", target_date_str="2026-09")
    ok = n.send_start()
    assert ok is True
    out = capsys.readouterr().out
    assert "2026-09" in out
    assert "START" in out
    assert "mode=monthly" in out


# ---------------------------------------------------------------------------
# Console fallback
# ---------------------------------------------------------------------------


def test_send_without_gowa_falls_back_to_console(monkeypatch, capsys):
    fake = _mk_gowa(monkeypatch)  # set up but not called
    n = notifier.Notifier(base_url=None, target_jid=None,
                          mode="monthly", target_date_str="2026-09")
    ok = n.send(success=True, duration_sec=99.0,
                files_written=["a.xlsx"], error=None)
    assert ok is True
    assert len(fake.calls) == 0  # no GOWA call
    captured = capsys.readouterr()
    out = captured.out
    assert "2026-09" in out
    assert "SUCCESS" in out
    assert "mode=monthly" in out
    assert "elapsed=1m 39s" in out or "elapsed=99s" in out
    assert "workbooks=1" in out


def test_send_failure_console_fallback_includes_error(capsys):
    n = notifier.Notifier(base_url=None, target_jid=None,
                          mode="daily", target_date_str="2026-10-08")
    ok = n.send(success=False, duration_sec=5.0, files_written=[],
                error="AirWave poll timed out")
    assert ok is True  # console fallback never fails
    out = capsys.readouterr().out
    assert "AirWave poll timed out" in out
    assert "FAILED" in out
    assert "mode=daily" in out


# ---------------------------------------------------------------------------
# Message formatting
# ---------------------------------------------------------------------------


def test_format_success_message_single_line():
    msg = notifier._format_message(
        success=True, mode="daily", target_date_str="2026-10-08",
        duration_sec=12.5, files_written=["a.xlsx", "b.xlsx", "c.xlsx"],
        error=None,
    )
    assert msg == ("[GMF Switch Report Automation] SUCCESS | mode=daily | "
                   "date=2026-10-08 | elapsed=12s | workbooks=3")


def test_format_failure_message_single_line():
    msg = notifier._format_message(
        success=False, mode="monthly", target_date_str="2026-09",
        duration_sec=2.0, files_written=[], error="boom",
    )
    assert msg == ("[GMF Switch Report Automation] FAILED | mode=monthly | "
                   "date=2026-09 | error=boom")


def test_format_start_message_single_line():
    msg = notifier._format_start_message(mode="daily", target_date_str="2026-10-08")
    assert msg == ("[GMF Switch Report Automation] START | mode=daily | "
                   "date=2026-10-08")


def test_format_duration():
    assert notifier.format_duration(0) == "0s"
    assert notifier.format_duration(30) == "30s"
    assert notifier.format_duration(59) == "59s"
    assert notifier.format_duration(60) == "1m 0s"
    assert notifier.format_duration(61) == "1m 1s"
    assert notifier.format_duration(90) == "1m 30s"
    assert notifier.format_duration(3599) == "59m 59s"
    assert notifier.format_duration(3600) == "1h"
    assert notifier.format_duration(3661) == "1h 1m 1s"
    assert notifier.format_duration(7200) == "2h"
    assert notifier.format_duration(7260) == "2h 1m"
    assert notifier.format_duration(7320) == "2h 2m"