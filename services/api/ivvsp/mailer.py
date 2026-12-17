"""Outgoing email over SMTP: verification and password-reset codes.

Any SMTP account works. The free choice used for this project is a Gmail account with an
App Password (Google account > Security > 2-Step Verification > App passwords):

    IVVSP_SMTP_HOST=smtp.gmail.com
    IVVSP_SMTP_PORT=587
    IVVSP_SMTP_USER=<the gmail address>
    IVVSP_SMTP_PASSWORD=<16-character app password>
    IVVSP_SMTP_FROM=IVVSP <the gmail address>

Without IVVSP_SMTP_HOST, development mode only logs the message (the code is also returned
by the API while IVVSP_OTP_DEV_MODE is true); production refuses to start without it.
"""
from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import make_msgid

from .config import get_settings

log = logging.getLogger("ivvsp.mail")


class MailError(RuntimeError):
    pass


def mail_configured() -> bool:
    return bool(get_settings().smtp_host)


def send_mail(to: str, subject: str, text: str, html: str | None = None) -> None:
    s = get_settings()
    if not s.smtp_host:
        if s.otp_dev_mode:
            log.info("email not sent (no SMTP configured): to=%s subject=%r", to, subject)
            return
        raise MailError("Email is not configured on this server")
    msg = EmailMessage()
    msg["From"] = s.smtp_from or s.smtp_user
    msg["To"] = to
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=(s.smtp_from or s.smtp_user or "ivvsp.local").split("@")[-1].strip(">"))
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    ctx = ssl.create_default_context()
    try:
        if s.smtp_ssl:
            server = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout, context=ctx)
        else:
            server = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout)
        with server:
            if not s.smtp_ssl and s.smtp_starttls:
                server.starttls(context=ctx)
            if s.smtp_user:
                server.login(s.smtp_user, s.smtp_password)
            server.send_message(msg)
    except (OSError, smtplib.SMTPException) as e:
        log.warning("email to %s failed: %s", to, e)
        raise MailError("Could not send email") from e
    log.info("email sent: to=%s subject=%r", to, subject)


def _code_html(title: str, lead: str, code: str, minutes: int) -> str:
    return f"""<div style="font-family:Segoe UI,Arial,sans-serif;max-width:480px;margin:auto;color:#1f2937">
<h2 style="color:#0f3d75;margin-bottom:4px">{title}</h2>
<p>{lead}</p>
<p style="font-size:30px;letter-spacing:8px;font-weight:700;background:#f3f4f6;padding:14px;text-align:center;border-radius:8px">{code}</p>
<p style="color:#6b7280;font-size:13px">The code expires in {minutes} minutes. If you did not ask for it, ignore this email;
nobody can use it without access to your inbox.</p>
<p style="color:#9ca3af;font-size:12px">IVVSP: Intelligent Vehicle Verification, Surveillance &amp; Public Safety Platform</p></div>"""


def send_verification_code(to: str, name: str, code: str) -> None:
    minutes = get_settings().otp_ttl_minutes
    send_mail(to, f"{code} is your IVVSP verification code",
              f"Hello {name},\n\nYour IVVSP verification code is {code}.\nIt expires in {minutes} minutes.\n\n"
              "If you did not create an IVVSP account, ignore this email.",
              _code_html("Verify your account", f"Hello {name}, enter this code in the IVVSP app to finish registering.",
                         code, minutes))


def send_reset_code(to: str, name: str, code: str) -> None:
    minutes = get_settings().otp_ttl_minutes
    send_mail(to, f"{code} is your IVVSP password reset code",
              f"Hello {name},\n\nYour IVVSP password reset code is {code}.\nIt expires in {minutes} minutes.\n\n"
              "If you did not ask to reset your password, ignore this email; your password is unchanged.",
              _code_html("Reset your password", f"Hello {name}, use this code to choose a new password.", code, minutes))


def send_login_code(to: str, name: str, code: str) -> None:
    minutes = get_settings().otp_ttl_minutes
    send_mail(to, f"{code} is your IVVSP sign-in code",
              f"Hello {name},\n\nYour IVVSP sign-in code is {code}.\nIt expires in {minutes} minutes.\n\n"
              "If you did not try to sign in, change your password: someone knows it.",
              _code_html("Sign-in code", f"Hello {name}, enter this code in the IVVSP app to finish signing in.",
                         code, minutes))
