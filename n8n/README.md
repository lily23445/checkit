# CheckIt email through n8n (Brevo)

Two workflows, both importable (n8n → **Workflows → Import from file**). Use **A**. B is for later, once CheckIt
has a public address.

| File | Starts with | Use when |
|---|---|---|
| `checkit-email-sender.json` (A) | Webhook | Now. CheckIt decides when to send and posts each email to n8n. Works from a laptop: CheckIt only makes outgoing calls. |
| `checkit-scheduled-outbox.json` (B) | Schedule (every 15 min) | CheckIt is on a public https address (deployed, or a working tunnel). n8n asks CheckIt what is due. |

Either way CheckIt keeps the rules (daily digest at the hour set in Reports, last month's wrap-up on the 1st) and
records each send in the audit log, so nothing goes out twice.

## A. Email sender (in use)
Live copy: `https://checkit.app.n8n.cloud/workflow/R0LYXy0vc6nTLodB`.

1. Create two credentials in n8n:
   - **CheckIt secret (header)**: type *Header Auth*, name `X-CheckIt-Secret`, value = `MAIL_WEBHOOK_SECRET` from
     CheckIt's `.env`. Select it on the **Email from CheckIt** node.
   - **Brevo SMTP**: type *SMTP*, host `smtp-relay.brevo.com`, port `587`, SSL/TLS off, user = your Brevo SMTP login
     (`…@smtp-brevo.com`), password = the **SMTP key** from Brevo → *SMTP & API* (not your account password).
     Select it on **Send via Brevo**.
2. Activate the workflow.
3. In CheckIt's `.env`:
   ```
   MAIL_WEBHOOK_URL=https://checkit.app.n8n.cloud/webhook/checkit-mail
   MAIL_WEBHOOK_SECRET=<same value as the n8n credential>
   SMTP_FROM=<a sender address verified in Brevo → Senders>
   ```
   Restart the backend.
4. In CheckIt → Reports, turn on the daily digest and/or monthly wrap-up and add recipients, or press *Send now*.

Request CheckIt sends (header `X-CheckIt-Secret`):
```json
{"from": "CheckIt <attendance@college.edu>", "to": ["hod@college.edu"], "subject": "…", "html": "…", "text": "…",
 "attachments": [{"filename": "report.csv", "mime": "text/csv", "content_base64": "…"}]}
```
Reply: `{"ok": true}`, or HTTP 502 `{"ok": false, "error": "…"}`, which CheckIt shows to whoever pressed Send.

## B. Scheduled outbox (needs a public CheckIt)
Same two credentials. The CheckIt one is attached to the three HTTP nodes. Fill the **Config** node with CheckIt's
public address and the Brevo sender, then activate. It calls:
- `GET /api/automation/outbox`: emails due now (`?test_to=you@x.com` returns a test digest)
- `POST /api/automation/outbox/ack` `{key, ok, error}`: records the send

Turn off CheckIt's own sending (`MAIL_WEBHOOK_URL` empty) when using B, so only n8n sends.

Note: on PCs with Avast Web Shield, tunnels such as ngrok fail with "certificate signed by unknown authority" until
`connect.ngrok-agent.com` is added to Web Shield exceptions.
