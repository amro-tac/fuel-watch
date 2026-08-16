"""Getting a flag in front of a person.

A control nobody reads is not a control. When the pump is on manual
entry there is no other moment that forces attention, so an
investigate-level flag has to travel out of the app on its own.

Every channel is optional and inert until configured, and every failure
is swallowed with a log line: an unreachable Telegram must never be able
to fail the request that recorded a fill.
"""

import asyncio
import logging
import smtplib
from email.message import EmailMessage

import httpx

from app.config import settings
from app.models.fuel import Anomaly, AnomalySeverity

log = logging.getLogger("fuelwatch.notify")


def _lines(anomalies: list[Anomaly]) -> str:
    out = []
    for a in anomalies:
        where = a.truck.plate if a.truck else "yard tank"
        excess = f" · {float(a.excess_liters):.0f} L" if a.excess_liters else ""
        out.append(f"• [{a.severity.value}] {where}{excess} — {a.detail}")
    return "\n".join(out)


async def _telegram(text: str) -> None:
    if not (settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID):
        return
    url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage"
    async with httpx.AsyncClient(timeout=10) as client:
        await client.post(
            url,
            json={
                "chat_id": settings.TELEGRAM_CHAT_ID,
                "text": text,
                "disable_web_page_preview": True,
            },
        )


async def _webhook(subject: str, text: str, anomalies: list[Anomaly]) -> None:
    """Generic JSON POST — a WhatsApp Business relay, Slack, n8n, whatever
    the yard already runs. Structured payload so the receiver can format."""
    if not settings.ALERT_WEBHOOK_URL:
        return
    async with httpx.AsyncClient(timeout=10) as client:
        await client.post(
            settings.ALERT_WEBHOOK_URL,
            json={
                "subject": subject,
                "text": text,
                "url": settings.PUBLIC_URL,
                "flags": [
                    {
                        "kind": a.kind.value,
                        "severity": a.severity.value,
                        "truck": a.truck.plate if a.truck else None,
                        "driver": a.driver.full_name if a.driver else None,
                        "excess_liters": float(a.excess_liters) if a.excess_liters else None,
                        "detail": a.detail,
                        "occurred_at": a.occurred_at.isoformat(),
                    }
                    for a in anomalies
                ],
            },
        )


def _send_email_blocking(subject: str, body: str) -> None:
    recipients = [e.strip() for e in settings.ALERT_EMAIL_TO.split(",") if e.strip()]
    if not (settings.SMTP_HOST and recipients):
        return
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.SMTP_FROM or settings.SMTP_USERNAME
    msg["To"] = ", ".join(recipients)
    msg.set_content(body)

    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as smtp:
        smtp.starttls()
        if settings.SMTP_USERNAME:
            smtp.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
        smtp.send_message(msg)


async def send(subject: str, body: str, anomalies: list[Anomaly]) -> None:
    """Fan out to every configured channel; never raise."""
    text = f"{subject}\n\n{body}\n\n{settings.PUBLIC_URL}/flags"
    tasks = [
        _telegram(text),
        _webhook(subject, body, anomalies),
        asyncio.to_thread(_send_email_blocking, subject, text),
    ]
    for result in await asyncio.gather(*tasks, return_exceptions=True):
        if isinstance(result, Exception):
            log.warning("alert channel failed: %s", result)


async def alert_new_flags(anomalies: list[Anomaly]) -> None:
    """Called after a recompute with whatever was raised for the first time.

    Only investigate-level flags interrupt anyone by default. Review-level
    ones are real but not urgent, and a channel that pings for everything
    gets muted within a week — at which point the urgent ones are lost too.
    """
    if not anomalies:
        return
    try:
        await _alert_new_flags(anomalies)
    except Exception as exc:
        # Alerting is downstream of work that has already been committed.
        # A fill that reached the ledger must never be reported as failed
        # because a notification couldn't be composed or delivered.
        log.warning("could not raise alert: %s", exc)


async def _alert_new_flags(anomalies: list[Anomaly]) -> None:
    threshold = (
        {AnomalySeverity.investigate, AnomalySeverity.review}
        if settings.ALERT_ON_REVIEW
        else {AnomalySeverity.investigate}
    )
    urgent = [a for a in anomalies if a.severity in threshold]
    if not urgent:
        return

    total = sum(float(a.excess_liters or 0) for a in urgent)
    subject = (
        f"Fuel Watch: {len(urgent)} new flag{'s' if len(urgent) > 1 else ''}"
        + (f" · {total:.0f} L unexplained" if total else "")
    )
    await send(subject, _lines(urgent), urgent)
