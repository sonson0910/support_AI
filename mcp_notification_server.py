#!/usr/bin/env python3
"""
MCP Notification Server — Multi-channel notifications
Channels: Telegram, Zalo OA, Email (SMTP), SMS (Twilio)

Tools:
  - send_notification: Send to any channel
  - send_reminder: Send appointment reminder
  - send_booking_confirm: Send booking confirmation
  - send_cancellation: Send cancellation notice
"""

import json
import os
import sys
import logging
import asyncio
import httpx
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Any, Optional

from mcp.server import Server
from mcp.server.sse import SseServerTransport
from mcp.types import Tool, TextContent
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route, Mount
from starlette.applications import Starlette
import uvicorn

# ────────────────────────────────────────────────────────────
# Configuration (from environment variables)
# ────────────────────────────────────────────────────────────

LOG_LEVEL = os.getenv("MCP_LOG_LEVEL", "info").upper()
logging.basicConfig(level=getattr(logging, LOG_LEVEL, logging.INFO),
                    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("mcp-notification-server")

# Telegram - REQUIRED from environment
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# Zalo OA - Optional
ZALO_ACCESS_TOKEN = os.getenv("ZALO_ACCESS_TOKEN", "")
ZALO_OA_ID = os.getenv("ZALO_OA_ID", "")

# Email SMTP - REQUIRED from environment
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "noreply@htlabs.xyz")

# Twilio SMS - Optional
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
TWILIO_FROM_NUMBER = os.getenv("TWILIO_FROM_NUMBER", "")

# HTTP Port
HTTP_PORT = int(os.getenv("MCP_NOTIFICATION_PORT", "8300"))

# ────────────────────────────────────────────────────────────
# Notification Senders
# ────────────────────────────────────────────────────────────

class TelegramSender:
    def __init__(self, bot_token: str, chat_id: str):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.enabled = bool(bot_token and chat_id)

    async def send(self, text: str, parse_mode: str = "Markdown") -> dict:
        if not self.enabled:
            return {"success": False, "error": "Telegram not configured"}

        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        payload = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": parse_mode,
            "disable_web_page_preview": True,
        }
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(url, json=payload)
            result = resp.json()

        if result.get("ok"):
            return {"success": True, "message_id": result["result"].get("message_id")}
        return {"success": False, "error": result.get("description", "Unknown error")}


class ZaloSender:
    def __init__(self, access_token: str, oa_id: str):
        self.access_token = access_token
        self.oa_id = oa_id
        self.enabled = bool(access_token and oa_id)

    async def send(self, phone: str, text: str) -> dict:
        if not self.enabled:
            return {"success": False, "error": "Zalo not configured"}

        url = "https://openapi.zalo.me/message/oa/send"
        headers = {"access_token": self.access_token}
        payload = {
            "phone": phone,
            "message": text,
            "oid": self.oa_id,
        }
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(url, json=payload, headers=headers)
            result = resp.json()

        if result.get("error") == 0:
            return {"success": True}
        return {"success": False, "error": result.get("message", "Unknown error")}


class EmailSender:
    def __init__(self, host: str, port: int, user: str, password: str, from_addr: str):
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.from_addr = from_addr
        self.enabled = bool(user and password)

    async def send(self, to: str, subject: str, body: str, html: bool = False) -> dict:
        if not self.enabled:
            return {"success": False, "error": "Email not configured"}

        try:
            msg = MIMEMultipart("alternative")
            msg["From"] = self.from_addr
            msg["To"] = to
            msg["Subject"] = subject

            content_type = "html" if html else "plain"
            msg.attach(MIMEText(body, content_type, "utf-8"))

            # Run SMTP in thread pool
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(
                None,
                lambda: self._send_sync(msg)
            )
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _send_sync(self, msg: MIMEMultipart):
        with smtplib.SMTP(self.host, self.port) as server:
            server.starttls()
            server.login(self.user, self.password)
            server.send_message(msg)


class SMSSender:
    def __init__(self, account_sid: str, auth_token: str, from_number: str):
        self.account_sid = account_sid
        self.auth_token = auth_token
        self.from_number = from_number
        self.enabled = bool(account_sid and auth_token and from_number)

    async def send(self, to_phone: str, text: str) -> dict:
        if not self.enabled:
            return {"success": False, "error": "SMS not configured"}

        url = f"https://api.twilio.com/2010-04-01/Accounts/{self.account_sid}/Messages.json"
        auth = (self.account_sid, self.auth_token)
        payload = {
            "From": self.from_number,
            "To": to_phone,
            "Body": text,
        }
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(url, data=payload, auth=auth)
            result = resp.json()

        if result.get("sid"):
            return {"success": True, "sid": result["sid"]}
        return {"success": False, "error": result.get("message", "Unknown error")}


# ────────────────────────────────────────────────────────────
# MCP Server Setup
# ────────────────────────────────────────────────────────────

telegram = TelegramSender(TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID)
zalo = ZaloSender(ZALO_ACCESS_TOKEN, ZALO_OA_ID)
email = EmailSender(SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM)
sms = SMSSender(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER)

server = Server("mcp-notification-server")


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="send_notification",
            description="Send a notification via Telegram, Zalo, Email, or SMS.",
            inputSchema={
                "type": "object",
                "properties": {
                    "channel": {
                        "type": "string",
                        "enum": ["telegram", "zalo", "email", "sms"],
                        "description": "Notification channel",
                    },
                    "recipient": {
                        "type": "string",
                        "description": "Recipient: email, phone, or chat_id",
                    },
                    "message": {
                        "type": "string",
                        "description": "Message text (supports Markdown)",
                    },
                    "subject": {
                        "type": "string",
                        "description": "Email subject (required for email channel)",
                    },
                },
                "required": ["channel", "recipient", "message"],
            },
        ),
        Tool(
            name="send_reminder",
            description="Send an appointment reminder to a client via multiple channels.",
            inputSchema={
                "type": "object",
                "properties": {
                    "client_name": {"type": "string"},
                    "client_email": {"type": "string"},
                    "client_phone": {"type": "string"},
                    "appointment_time": {"type": "string"},
                    "duration_minutes": {"type": "integer", "default": 30},
                    "meeting_link": {"type": "string"},
                    "channels": {
                        "type": "array",
                        "items": {"type": "string", "enum": ["telegram", "zalo", "email", "sms"]},
                        "description": "Channels to send reminder through",
                    },
                },
                "required": ["client_name", "appointment_time", "meeting_link"],
            },
        ),
        Tool(
            name="send_booking_confirm",
            description="Send booking confirmation with Meet link and calendar details.",
            inputSchema={
                "type": "object",
                "properties": {
                    "client_name": {"type": "string"},
                    "client_email": {"type": "string"},
                    "client_phone": {"type": "string"},
                    "appointment_time": {"type": "string"},
                    "duration_minutes": {"type": "integer", "default": 30},
                    "meeting_link": {"type": "string"},
                    "calendar_link": {"type": "string"},
                    "company_name": {"type": "string"},
                    "channels": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
                "required": ["client_name", "client_email", "appointment_time", "meeting_link"],
            },
        ),
        Tool(
            name="send_cancellation",
            description="Send cancellation notification to the client.",
            inputSchema={
                "type": "object",
                "properties": {
                    "client_name": {"type": "string"},
                    "client_email": {"type": "string"},
                    "client_phone": {"type": "string"},
                    "appointment_time": {"type": "string"},
                    "reason": {"type": "string"},
                    "offer_reschedule": {"type": "boolean", "default": True},
                    "channels": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
                "required": ["client_name", "client_email", "appointment_time"],
            },
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict):
    if name == "send_notification":
        return await _handle_send(arguments)
    elif name == "send_reminder":
        return await _handle_reminder(arguments)
    elif name == "send_booking_confirm":
        return await _handle_booking_confirm(arguments)
    elif name == "send_cancellation":
        return await _handle_cancellation(arguments)
    else:
        return [TextContent(type="text", text=f"Unknown tool: {name}")]


async def _handle_send(args: dict) -> list[TextContent]:
    channel = args.get("channel", "")
    recipient = args.get("recipient", "")
    message = args.get("message", "")
    subject = args.get("subject", "")

    if not all([channel, recipient, message]):
        return [TextContent(type="text", text="❌ Error: channel, recipient, and message are required")]

    result = {"channel": channel, "recipient": recipient, "sent": []}

    if channel == "telegram":
        r = await telegram.send(message)
        result["telegram"] = r
    elif channel == "zalo":
        r = await zalo.send(recipient, message)
        result["zalo"] = r
    elif channel == "email":
        r = await email.send(recipient, subject or "Notification", message)
        result["email"] = r
    elif channel == "sms":
        r = await sms.send(recipient, message)
        result["sms"] = r
    else:
        return [TextContent(type="text", text=f"❌ Unknown channel: {channel}")]

    success = any(r.get("success", False) for r in [result.get(channel, {})] if isinstance(r, dict))
    status = "✅ Sent" if success else "❌ Failed"

    return [TextContent(
        type="text",
        text=f"{status} via {channel} to {recipient}\n\nResult: {json.dumps(result, indent=2)}",
    )]


async def _handle_reminder(args: dict) -> list[TextContent]:
    client_name = args.get("client_name", "")
    appt_time = args.get("appointment_time", "")
    meeting_link = args.get("meeting_link", "")
    duration = args.get("duration_minutes", 30)
    channels = args.get("channels", ["email"])

    # Format message
    message = (
        f"🔔 **Nhắc lịch họp — 1 giờ nữa**\n\n"
        f"👋 Chào {client_name},\n\n"
        f"Lịch họp của bạn sắp bắt đầu:\n"
        f"📅 Thời gian: {appt_time}\n"
        f"⏱ Thời lượng: {duration} phút\n"
        f"🔗 Google Meet: {meeting_link}\n\n"
        f"💡 Hãy click vào link Meet trước 5 phút để chuẩn bị.\n\n"
        f"— GoClaw AI Presales Team 🦊"
    )

    results = {}
    for ch in channels:
        if ch == "email" and args.get("client_email"):
            r = await email.send(
                args["client_email"],
                "🔔 Nhắc lịch họp — 1 giờ nữa",
                message,
            )
            results["email"] = r
        elif ch == "zalo" and args.get("client_phone"):
            r = await zalo.send(args["client_phone"], message)
            results["zalo"] = r
        elif ch == "telegram":
            r = await telegram.send(message)
            results["telegram"] = r
        elif ch == "sms" and args.get("client_phone"):
            r = await sms.send(args["client_phone"], message.replace("**", "").replace("\n", " "))
            results["sms"] = r

    sent_count = sum(1 for r in results.values() if r.get("success"))
    failed = [k for k, v in results.items() if not v.get("success")]

    summary = f"🔔 **Reminder sent to {client_name}**\n\n"
    summary += f"✅ Channels: {', '.join(results.keys())}\n"
    summary += f"✅ Successful: {sent_count}/{len(results)}\n"
    if failed:
        summary += f"❌ Failed: {', '.join(failed)}\n"
    summary += f"\n📅 Time: {appt_time}\n🔗 Meet: {meeting_link}"

    return [TextContent(type="text", text=summary)]


async def _handle_booking_confirm(args: dict) -> list[TextContent]:
    client_name = args.get("client_name", "")
    client_email = args.get("client_email", "")
    appt_time = args.get("appointment_time", "")
    meeting_link = args.get("meeting_link", "")
    duration = args.get("duration_minutes", 30)
    calendar_link = args.get("calendar_link", "")
    company = args.get("company_name", "")
    channels = args.get("channels", ["email"])

    message = (
        f"🎉 **Xác nhận đặt lịch thành công!**\n\n"
        f"👋 Chào {client_name}" + (f" từ {company}" if company else "") + ",\n\n"
        f"Lịch họp của bạn đã được xác nhận:\n\n"
        f"📅 **Ngày/Giờ:** {appt_time}\n"
        f"⏱ **Thời lượng:** {duration} phút\n"
        f"🔗 **Google Meet:** {meeting_link}\n"
    )
    if calendar_link:
        message += f"📅 **Calendar:** {calendar_link}\n"

    message += (
        f"\n💡 **Lưu ý:**\n"
        f"• Click vào link Meet 5 phút trước giờ họp\n"
        f"• Calendar invite đã được gửi đến email của bạn\n"
        f"• Chúng tôi sẽ chuẩn bị demo tailored cho {company or 'business'} của bạn\n\n"
        f"Hẹn gặp bạn! 🚀\n\n"
        f"— GoClaw AI Presales Team 🦊"
    )

    results = {}
    for ch in channels:
        if ch == "email" and client_email:
            r = await email.send(
                client_email,
                f"🎉 Xác nhận lịch họp — Presales Discovery",
                message,
            )
            results["email"] = r
        elif ch == "zalo" and args.get("client_phone"):
            r = await zalo.send(args["client_phone"], message)
            results["zalo"] = r
        elif ch == "telegram":
            r = await telegram.send(message)
            results["telegram"] = r

    sent_count = sum(1 for r in results.values() if r.get("success"))

    summary = f"🎉 **Booking confirmation sent to {client_name}**\n\n"
    summary += f"✅ Channels: {', '.join(results.keys())}\n"
    summary += f"✅ Successful: {sent_count}/{len(results)}\n"
    summary += f"📅 Time: {appt_time}\n🔗 Meet: {meeting_link}"

    return [TextContent(type="text", text=summary)]


async def _handle_cancellation(args: dict) -> list[TextContent]:
    client_name = args.get("client_name", "")
    client_email = args.get("client_email", "")
    appt_time = args.get("appointment_time", "")
    reason = args.get("reason", "Not specified")
    offer_reschedule = args.get("offer_reschedule", True)
    channels = args.get("channels", ["email"])

    message = (
        f"❌ **Thông báo hủy lịch họp**\n\n"
        f"👋 Chào {client_name},\n\n"
        f"Lịch họp sau đã được hủy:\n\n"
        f"📅 **Thời gian:** {appt_time}\n"
        f"ℹ️ **Lý do:** {reason}\n\n"
    )

    if offer_reschedule:
        message += (
            f"💡 Bạn có muốn đặt lại lịch không? "
            f"Hãy phản hồi email này hoặc nhắn qua Zalo để chúng tôi hỗ trợ.\n\n"
        )

    message += (
        f"Xin lỗi vì sự bất tiện này.\n\n"
        f"— GoClaw AI Presales Team 🦊"
    )

    results = {}
    for ch in channels:
        if ch == "email" and client_email:
            r = await email.send(
                client_email,
                f"❌ Thông báo hủy lịch họp",
                message,
            )
            results["email"] = r
        elif ch == "zalo" and args.get("client_phone"):
            r = await zalo.send(args["client_phone"], message)
            results["zalo"] = r
        elif ch == "telegram":
            r = await telegram.send(message)
            results["telegram"] = r

    sent_count = sum(1 for r in results.values() if r.get("success"))

    summary = f"❌ **Cancellation sent to {client_name}**\n\n"
    summary += f"✅ Channels: {', '.join(results.keys())}\n"
    summary += f"✅ Successful: {sent_count}/{len(results)}\n"
    summary += f"📅 Cancelled: {appt_time}\n"
    if offer_reschedule:
        summary += f"💡 Reschedule offer included"

    return [TextContent(type="text", text=summary)]


# ────────────────────────────────────────────────────────────
# HTTP/SSE Transport Setup
# ────────────────────────────────────────────────────────────

sse = SseServerTransport("/messages/")


async def handle_sse(request: Request):
    async with sse.connect_sse(
        request.scope, request.receive, request._send
    ) as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )
    return Response()


async def handle_health(request: Request):
    return Response(json_content={"status": "ok", "server": "mcp-notification-server"})


app = Starlette(
    debug=True,
    routes=[
        Route("/sse", endpoint=handle_sse, methods=["GET"]),
        Mount("/messages/", app=sse.handle_post_message),
        Route("/health", endpoint=handle_health, methods=["GET"]),
    ],
)


# ────────────────────────────────────────────────────────────
# Main
# ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    logger.info("🚀 Starting MCP Notification Server with HTTP/SSE transport on port 8300")
    uvicorn.run(app, host="0.0.0.0", port=8300, log_level=LOG_LEVEL.lower())
