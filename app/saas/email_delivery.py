from __future__ import annotations

import hashlib
import html
import json
import os
from copy import deepcopy
from dataclasses import dataclass
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen


class EmailDeliveryError(RuntimeError):
    pass


class VerificationEmailSender(Protocol):
    def send_verification_email(
        self,
        *,
        email: str,
        display_name: str,
        token: str,
        expires_in_seconds: int,
    ) -> dict[str, str]: ...

    def send_password_reset_email(
        self, *, email: str, display_name: str, token: str, expires_in_seconds: int
    ) -> dict[str, str]: ...


def _verification_url(token: str) -> str:
    base_url = (os.getenv("PUBLIC_APP_URL") or "").strip().rstrip("/")
    parsed = urlsplit(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise EmailDeliveryError("PUBLIC_APP_URL must be an absolute http(s) URL")
    return f"{base_url}/verify-email?{urlencode({'token': token})}"


def _password_reset_url(token: str) -> str:
    base_url = (os.getenv("PUBLIC_APP_URL") or "").strip().rstrip("/")
    parsed = urlsplit(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise EmailDeliveryError("PUBLIC_APP_URL must be an absolute http(s) URL")
    return f"{base_url}/reset-password?{urlencode({'token': token})}"


class ResendVerificationEmailSender:
    endpoint = "https://api.resend.com/emails"

    def send_verification_email(
        self,
        *,
        email: str,
        display_name: str,
        token: str,
        expires_in_seconds: int,
    ) -> dict[str, str]:
        api_key = (os.getenv("RESEND_API_KEY") or "").strip()
        email_from = (os.getenv("EMAIL_FROM") or "").strip()
        if not api_key:
            raise EmailDeliveryError("RESEND_API_KEY is not configured")
        if not email_from:
            raise EmailDeliveryError("EMAIL_FROM is not configured")

        verification_url = _verification_url(token)
        safe_name = html.escape(display_name or "AITable 用户")
        minutes = max(1, expires_in_seconds // 60)
        plain_text = (
            f"{display_name or '你好'}，\n\n"
            "请打开下面的链接验证你的 AITable 邮箱：\n"
            f"{verification_url}\n\n"
            f"链接将在 {minutes} 分钟后失效，且只能使用一次。"
            "如果不是你发起的注册，请忽略本邮件。"
        )
        html_body = f"""
        <div style="font-family:Arial,'Microsoft YaHei',sans-serif;color:#182230;line-height:1.7;max-width:560px;margin:auto">
          <h1 style="font-size:24px;color:#0b2545">验证你的 AITable 邮箱</h1>
          <p>{safe_name}，你好！</p>
          <p>请点击下面的按钮完成邮箱验证。验证成功后才会创建正式工作区并登录。</p>
          <p style="margin:28px 0">
            <a href="{html.escape(verification_url, quote=True)}" style="display:inline-block;padding:12px 22px;border-radius:8px;background:#2d6cdf;color:#fff;text-decoration:none;font-weight:700">验证邮箱</a>
          </p>
          <p style="font-size:13px;color:#5f6f86">链接将在 {minutes} 分钟后失效，且只能使用一次。</p>
          <p style="font-size:12px;color:#7b8797;word-break:break-all">如果按钮无法打开，请复制此链接：<br>{html.escape(verification_url)}</p>
          <hr style="border:0;border-top:1px solid #e5eaf1;margin:28px 0">
          <p style="font-size:12px;color:#7b8797">如果不是你发起的注册，请忽略本邮件。</p>
        </div>
        """.strip()
        payload = json.dumps(
            {
                "from": email_from,
                "to": [email],
                "subject": "验证你的 AITable 邮箱",
                "text": plain_text,
                "html": html_body,
            }
        ).encode("utf-8")
        request = Request(
            self.endpoint,
            data=payload,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                # Resend's edge security rejects urllib's default User-Agent
                # with Cloudflare error 1010. Identify this application explicitly.
                "User-Agent": "AITable-Community-Mailer/1.0",
                "Idempotency-Key": (
                    "verify-" + hashlib.sha256(token.encode("utf-8")).hexdigest()
                ),
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=20) as response:  # noqa: S310
                body = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            message = "Resend rejected the verification email"
            try:
                error_body = json.loads(exc.read().decode("utf-8"))
                message = str(error_body.get("message") or message)
            except (UnicodeDecodeError, json.JSONDecodeError):
                pass
            raise EmailDeliveryError(message) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise EmailDeliveryError("Resend is temporarily unavailable") from exc

        message_id = str(body.get("id") or "")
        if not message_id:
            raise EmailDeliveryError("Resend did not return a message id")
        return {"id": message_id}

    def send_password_reset_email(
        self, *, email: str, display_name: str, token: str, expires_in_seconds: int
    ) -> dict[str, str]:
        api_key = (os.getenv("RESEND_API_KEY") or "").strip()
        email_from = (os.getenv("EMAIL_FROM") or "").strip()
        if not api_key or not email_from:
            raise EmailDeliveryError("email delivery is not configured")
        reset_url = _password_reset_url(token)
        minutes = max(1, expires_in_seconds // 60)
        safe_name = html.escape(display_name or "AITable 用户")
        payload = json.dumps({
            "from": email_from, "to": [email], "subject": "重置你的 AITable 密码",
            "text": f"{display_name or '你好'}，\n\n请打开下面的链接重置你的 AITable 密码：\n{reset_url}\n\n链接将在 {minutes} 分钟后失效，且只能使用一次。如果不是你发起的操作，请忽略本邮件。",
            "html": f"<div style=\"font-family:Arial,'Microsoft YaHei',sans-serif;color:#182230;line-height:1.7;max-width:560px;margin:auto\"><h1 style=\"font-size:24px;color:#0b2545\">重置你的 AITable 密码</h1><p>{safe_name}，你好！</p><p>请点击下方按钮设置新密码。完成后，你在其他设备上的登录会失效。</p><p style=\"margin:28px 0\"><a href=\"{html.escape(reset_url, quote=True)}\" style=\"display:inline-block;padding:12px 22px;border-radius:8px;background:#2d6cdf;color:#fff;text-decoration:none;font-weight:700\">重置密码</a></p><p style=\"font-size:13px;color:#5f6f86\">链接将在 {minutes} 分钟后失效，且只能使用一次。</p><p style=\"font-size:12px;color:#7b8797;word-break:break-all\">如果按钮无法打开，请复制此链接：<br>{html.escape(reset_url)}</p><hr style=\"border:0;border-top:1px solid #e5eaf1;margin:28px 0\"><p style=\"font-size:12px;color:#7b8797\">如果不是你发起的操作，请忽略本邮件。</p></div>",
        }).encode("utf-8")
        request = Request(self.endpoint, data=payload, headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", "User-Agent": "AITable-Community-Mailer/1.0", "Idempotency-Key": "reset-" + hashlib.sha256(token.encode("utf-8")).hexdigest()}, method="POST")
        try:
            with urlopen(request, timeout=20) as response:  # noqa: S310
                body = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise EmailDeliveryError("Resend is temporarily unavailable") from exc
        if not str(body.get("id") or ""):
            raise EmailDeliveryError("Resend did not return a message id")
        return {"id": str(body["id"])}


@dataclass
class InMemoryVerificationEmailSender:
    messages: list[dict[str, object]]

    def __init__(self) -> None:
        self.messages = []

    def send_verification_email(
        self,
        *,
        email: str,
        display_name: str,
        token: str,
        expires_in_seconds: int,
    ) -> dict[str, str]:
        message_id = f"test_email_{len(self.messages) + 1}"
        self.messages.append(
            {
                "id": message_id,
                "email": email,
                "displayName": display_name,
                "token": token,
                "expiresIn": expires_in_seconds,
            }
        )
        return {"id": message_id}

    def send_password_reset_email(
        self, *, email: str, display_name: str, token: str, expires_in_seconds: int
    ) -> dict[str, str]:
        message_id = f"test_email_{len(self.messages) + 1}"
        self.messages.append({"id": message_id, "kind": "password_reset", "email": email, "displayName": display_name, "token": token, "expiresIn": expires_in_seconds})
        return {"id": message_id}

    def last_message(self) -> dict[str, object] | None:
        return deepcopy(self.messages[-1]) if self.messages else None


_verification_email_sender: VerificationEmailSender | None = None


def _default_verification_email_sender() -> VerificationEmailSender:
    environment = (os.getenv("AITABLE_ENV") or "development").strip().lower()
    if environment in {"production", "prod"}:
        return ResendVerificationEmailSender()
    return InMemoryVerificationEmailSender()


def get_verification_email_sender() -> VerificationEmailSender:
    global _verification_email_sender
    if _verification_email_sender is None:
        _verification_email_sender = _default_verification_email_sender()
    return _verification_email_sender


def reset_verification_email_sender(
    sender: VerificationEmailSender | None = None,
) -> VerificationEmailSender:
    global _verification_email_sender
    _verification_email_sender = sender or _default_verification_email_sender()
    return _verification_email_sender
