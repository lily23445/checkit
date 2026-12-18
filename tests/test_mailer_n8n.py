import base64

import pytest

from backend.services import mailer


class Cfg:
    mail_webhook_url = "http://n8n.local/webhook/checkit-mail"
    mail_webhook_secret = "s3cret"
    smtp_host = ""
    smtp_from = "attendance@college.edu"
    smtp_user = ""


class Resp:
    def __init__(self, code, body):
        self.status_code, self._b, self.text = code, body, str(body)

    def json(self):
        return self._b


def test_posts_email_to_n8n(monkeypatch):
    monkeypatch.setattr(mailer, "get_settings", lambda: Cfg)
    sent = {}

    def fake_post(url, json, headers, timeout, verify):
        sent.update(url=url, body=json, headers=headers)
        return Resp(200, {"ok": True})
    import httpx
    monkeypatch.setattr(httpx, "post", fake_post)
    mailer.send(["hod@college.edu", " "], "Monthly", "<b>hi</b>", "hi", [("r.csv", b"a,b\n", "text/csv")])
    assert sent["url"] == Cfg.mail_webhook_url and sent["headers"] == {"X-CheckIt-Secret": "s3cret"}
    b = sent["body"]
    assert b["to"] == ["hod@college.edu"] and b["from"] == "CheckIt <attendance@college.edu>"
    assert base64.b64decode(b["attachments"][0]["content_base64"]) == b"a,b\n"
    assert mailer.status()["via"] == "n8n"


@pytest.mark.parametrize("code,body,msg", [(403, {}, "secret"), (404, {}, "Activate"),
                                           (502, {"ok": False, "error": "Invalid sender"}, "Invalid sender")])
def test_explains_n8n_failures(monkeypatch, code, body, msg):
    monkeypatch.setattr(mailer, "get_settings", lambda: Cfg)
    import httpx
    monkeypatch.setattr(httpx, "post", lambda *a, **k: Resp(code, body))
    with pytest.raises(RuntimeError, match=msg):
        mailer.send(["a@b.c"], "s", "h", "t")
