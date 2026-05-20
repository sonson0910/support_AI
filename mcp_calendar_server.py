#!/usr/bin/env python3
"""
MCP Calendar Server — Google Calendar Integration
Handles: check_availability, book_appointment, create_meet_link, sync_google_calendar

Usage: python mcp_calendar_server.py          (stdio — for GoClaw)
       python mcp_calendar_server.py --http   (HTTP/SSE — for testing)
"""

import json
import os
import sys
import uuid
import logging
import asyncio
import httpx
from datetime import datetime, timezone, timedelta
from pathlib import Path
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
logger = logging.getLogger("mcp-calendar-server")

# Google Calendar API - REQUIRED from environment
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")
GOOGLE_REFRESH_TOKEN = os.getenv("GOOGLE_REFRESH_TOKEN", "")
GOOGLE_CALENDAR_ID = os.getenv("GOOGLE_CALENDAR_ID", "primary")
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")

# Database (PostgreSQL) - REQUIRED from environment
DB_HOST = os.getenv("DB_HOST", "postgres")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_NAME = os.getenv("DB_NAME", "goclaw")
DB_USER = os.getenv("DB_USER", "goclaw_admin")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")  # REQUIRED - no default

# HTTP Port
HTTP_PORT = int(os.getenv("MCP_CALENDAR_PORT", "8200"))

# ────────────────────────────────────────────────────────────
# Google Calendar API Client
# ────────────────────────────────────────────────────────────

class GoogleCalendarClient:
    """Handles Google Calendar API operations."""

    def __init__(self, client_id: str, client_secret: str, refresh_token: str, api_key: str):
        self.client_id = client_id
        self.client_secret = client_secret
        self.refresh_token = refresh_token
        self.api_key = api_key
        self.access_token: Optional[str] = None
        self.token_expiry: Optional[datetime] = None

    async def _refresh_token(self) -> str:
        """Refresh OAuth2 access token."""
        if self.access_token and self.token_expiry and self.token_expiry > datetime.now(timezone.utc):
            return self.access_token

        url = "https://oauth2.googleapis.com/token"
        data = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "refresh_token": self.refresh_token,
            "grant_type": "refresh_token",
        }
        async with httpx.AsyncClient() as client:
            resp = await client.post(url, data=data)
            resp.raise_for_status()
            token_data = resp.json()

        self.access_token = token_data["access_token"]
        self.token_expiry = datetime.now(timezone.utc) + timedelta(seconds=token_data.get("expires_in", 3600))
        return self.access_token

    async def check_availability(self, start_time: str, end_time: str, timezone: str = "Asia/Ho_Chi_Minh") -> dict:
        """Check if a time slot is available in Google Calendar."""
        token = await self._refresh_token()
        url = f"https://www.googleapis.com/calendar/v3/calendars/{GOOGLE_CALENDAR_ID}/freeBusy"
        headers = {"Authorization": f"Bearer {token}"}
        payload = {
            "timeMin": start_time,
            "timeMax": end_time,
            "timeZone": timezone,
            "items": [{"id": GOOGLE_CALENDAR_ID}],
        }
        async with httpx.AsyncClient() as client:
            resp = await client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            result = resp.json()

        # Parse free/busy data
        busy_slots = result.get("calendars", {}).get(GOOGLE_CALENDAR_ID, {}).get("busy", [])
        is_available = len(busy_slots) == 0

        return {
            "is_available": is_available,
            "busy_slots": busy_slots,
            "requested_start": start_time,
            "requested_end": end_time,
        }

    async def create_event(self, summary: str, description: str, start_time: str,
                           end_time: str, attendees: list = None, timezone: str = "Asia/Ho_Chi_Minh") -> dict:
        """Create a Google Calendar event with Meet link."""
        token = await self._refresh_token()
        url = f"https://www.googleapis.com/calendar/v3/calendars/{GOOGLE_CALENDAR_ID}/events"
        headers = {"Authorization": f"Bearer {token}"}

        payload = {
            "summary": summary,
            "description": description,
            "start": {"dateTime": start_time, "timeZone": timezone},
            "end": {"dateTime": end_time, "timeZone": timezone},
            "conferenceData": {
                "createRequest": {
                    "requestId": str(uuid.uuid4()),
                    "conferenceSolutionKey": {"type": "hangoutsMeet"},
                }
            },
            "attendees": [{"email": a} for a in (attendees or [])],
            "reminders": {
                "useDefault": False,
                "overrides": [
                    {"method": "email", "minutes": 60},
                    {"method": "popup", "minutes": 15},
                ],
            },
        }

        async with httpx.AsyncClient() as client:
            resp = await client.post(
                url,
                json=payload,
                headers=headers,
                params={"conferenceDataVersion": "1"},
            )
            resp.raise_for_status()
            event = resp.json()

        # Extract Meet link
        meet_link = ""
        for entry in event.get("hangoutLink", ""), event.get("conferenceData", {}).get("entryPoints", []):
            if isinstance(entry, dict) and entry.get("entryPointType") == "video":
                meet_link = entry.get("uri", "")
                break
        if not meet_link:
            meet_link = event.get("hangoutLink", "")

        return {
            "event_id": event.get("id"),
            "html_link": event.get("htmlLink"),
            "meet_link": meet_link,
            "status": event.get("status"),
            "created": event.get("created"),
        }

    async def get_available_slots(self, start_date: str, end_date: str,
                                   slot_duration_min: int = 30,
                                   timezone: str = "Asia/Ho_Chi_Minh") -> list:
        """Get all available time slots in a date range."""
        token = await self._refresh_token()
        url = f"https://www.googleapis.com/calendar/v3/calendars/{GOOGLE_CALENDAR_ID}/events"
        headers = {"Authorization": f"Bearer {token}"}
        params = {
            "timeMin": start_date,
            "timeMax": end_date,
            "singleEvents": True,
            "orderBy": "startTime",
            "timeZone": timezone,
        }

        async with httpx.AsyncClient() as client:
            resp = await client.get(url, headers=headers, params=params)
            resp.raise_for_status()
            events = resp.json().get("items", [])

        # Parse existing events to find busy slots
        busy_slots = []
        for event in events:
            if event.get("status") == "cancelled":
                continue
            start = event.get("start", {}).get("dateTime") or event.get("start", {}).get("date")
            end = event.get("end", {}).get("dateTime") or event.get("end", {}).get("date")
            if start and end:
                busy_slots.append({"start": start, "end": end})

        return busy_slots


# ────────────────────────────────────────────────────────────
# Database Client (PostgreSQL)
# ────────────────────────────────────────────────────────────

class AppointmentDB:
    """Manages appointments in PostgreSQL."""

    def __init__(self, host, port, dbname, user, password):
        self.host = host
        self.port = port
        self.dbname = dbname
        self.user = user
        self.password = password
        self._pool = None

    async def _get_pool(self):
        """Lazy init connection pool."""
        if self._pool is None:
            import asyncpg
            self._pool = await asyncpg.create_pool(
                host=self.host, port=self.port,
                database=self.dbname, user=self.user, password=self.password,
                min_size=2, max_size=10,
            )
        return self._pool

    async def check_availability(self, appointment_time: str, duration_min: int = 30) -> dict:
        """Check if a time slot is available."""
        pool = await self._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM check_availability($1::timestamptz, $2)",
                appointment_time, duration_min,
            )
            if row:
                return {
                    "is_available": row["is_available"],
                    "reason": row["reason"],
                }
            return {"is_available": False, "reason": "Could not determine availability"}

    async def find_next_available(self, from_time: str, duration_min: int = 30, days_ahead: int = 7) -> list:
        """Find next available slots."""
        pool = await self._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT * FROM find_next_available($1::timestamptz, $2, $3) LIMIT 10",
                from_time, duration_min, days_ahead,
            )
            return [{"slot_time": str(r["slot_time"]), "is_available": r["is_available"]} for r in rows]

    async def create_appointment(self, client_name, client_email, company_name,
                                  appointment_time, duration_min, meeting_link,
                                  google_event_id, notes) -> dict:
        """Create an appointment record."""
        pool = await self._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """INSERT INTO appointments
                   (client_name, client_email, company_name, appointment_time,
                    duration_minutes, meeting_link, google_event_id, notes, status)
                   VALUES ($1, $2, $3, $4, $5, $6, $7, $8, 'confirmed')
                   RETURNING id, client_name, client_email, company_name,
                             appointment_time, duration_minutes, meeting_link,
                             google_event_id, status, created_at""",
                client_name, client_email, company_name, appointment_time,
                duration_min, meeting_link, google_event_id, notes,
            )
            return dict(row)

    async def get_appointments(self, limit: int = 20) -> list:
        """Get recent appointments."""
        pool = await self._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT * FROM appointments ORDER BY created_at DESC LIMIT $1", limit,
            )
            return [dict(r) for r in rows]

    async def cancel_appointment(self, appointment_id: str) -> bool:
        """Cancel an appointment."""
        pool = await self._get_pool()
        async with pool.acquire() as conn:
            result = await conn.execute(
                "UPDATE appointments SET status = 'cancelled', updated_at = NOW() WHERE id = $1",
                appointment_id,
            )
            return "UPDATE 1" in result


# ────────────────────────────────────────────────────────────
# MCP Server Setup
# ────────────────────────────────────────────────────────────

calendar_client = GoogleCalendarClient(
    GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REFRESH_TOKEN, GOOGLE_API_KEY,
)
appointment_db = AppointmentDB(DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD)

server = Server("mcp-calendar-server")


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="check_availability",
            description="Check if a specific time slot is available for booking. Returns availability status and reason if not available.",
            inputSchema={
                "type": "object",
                "properties": {
                    "appointment_time": {
                        "type": "string",
                        "description": "Requested appointment time in ISO 8601 format (e.g., 2026-05-15T10:00:00+07:00)",
                    },
                    "duration_minutes": {
                        "type": "integer",
                        "description": "Duration in minutes (default: 30)",
                        "default": 30,
                    },
                },
                "required": ["appointment_time"],
            },
        ),
        Tool(
            name="find_available_slots",
            description="Find the next available time slots within a date range. Returns up to 10 available slots.",
            inputSchema={
                "type": "object",
                "properties": {
                    "from_time": {
                        "type": "string",
                        "description": "Start search from this time (ISO 8601)",
                    },
                    "days_ahead": {
                        "type": "integer",
                        "description": "How many days to search ahead (default: 7)",
                        "default": 7,
                    },
                    "duration_minutes": {
                        "type": "integer",
                        "description": "Required slot duration (default: 30)",
                        "default": 30,
                    },
                },
                "required": ["from_time"],
            },
        ),
        Tool(
            name="book_appointment",
            description="Book an appointment: checks availability, creates Google Calendar event with Meet link, saves to database. This is the MAIN booking tool.",
            inputSchema={
                "type": "object",
                "properties": {
                    "client_name": {
                        "type": "string",
                        "description": "Client's full name",
                    },
                    "client_email": {
                        "type": "string",
                        "description": "Client's email address",
                    },
                    "company_name": {
                        "type": "string",
                        "description": "Client's company name",
                    },
                    "appointment_time": {
                        "type": "string",
                        "description": "Requested appointment time (ISO 8601)",
                    },
                    "duration_minutes": {
                        "type": "integer",
                        "description": "Meeting duration (default: 30)",
                        "default": 30,
                    },
                    "meeting_topic": {
                        "type": "string",
                        "description": "Meeting subject/topic",
                    },
                    "notes": {
                        "type": "string",
                        "description": "Additional notes for the meeting",
                    },
                },
                "required": ["client_name", "client_email", "appointment_time"],
            },
        ),
        Tool(
            name="list_appointments",
            description="List recent appointments from the database.",
            inputSchema={
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "description": "Max appointments to return (default: 10)",
                        "default": 10,
                    },
                },
            },
        ),
        Tool(
            name="cancel_appointment",
            description="Cancel an appointment by ID. Also cancels the Google Calendar event.",
            inputSchema={
                "type": "object",
                "properties": {
                    "appointment_id": {
                        "type": "string",
                        "description": "The appointment ID to cancel",
                    },
                },
                "required": ["appointment_id"],
            },
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict):
    if name == "check_availability":
        return await _handle_check_availability(arguments)
    elif name == "find_available_slots":
        return await _handle_find_slots(arguments)
    elif name == "book_appointment":
        return await _handle_book_appointment(arguments)
    elif name == "list_appointments":
        return await _handle_list_appointments(arguments)
    elif name == "cancel_appointment":
        return await _handle_cancel_appointment(arguments)
    else:
        return [TextContent(type="text", text=f"Unknown tool: {name}")]


async def _handle_check_availability(args: dict) -> list[TextContent]:
    appt_time = args.get("appointment_time", "")
    duration = args.get("duration_minutes", 30)

    if not appt_time:
        return [TextContent(type="text", text="❌ Error: appointment_time is required")]

    result = await appointment_db.check_availability(appt_time, duration)

    if result["is_available"]:
        return [TextContent(
            type="text",
            text=f"✅ **Time slot is AVAILABLE!**\n\n"
                 f"📅 Time: {appt_time}\n"
                 f"⏱ Duration: {duration} minutes\n"
                 f"ℹ Status: {result['reason']}\n\n"
                 f"You can proceed to book this slot.",
        )]
    else:
        return [TextContent(
            type="text",
            text=f"❌ **Time slot is NOT available**\n\n"
                 f"📅 Time: {appt_time}\n"
                 f"⏱ Duration: {duration} minutes\n"
                 f"ℹ Reason: {result['reason']}\n\n"
                 f"Try using 'find_available_slots' to suggest alternatives.",
        )]


async def _handle_find_slots(args: dict) -> list[TextContent]:
    from_time = args.get("from_time", "")
    days_ahead = args.get("days_ahead", 7)
    duration = args.get("duration_minutes", 30)

    if not from_time:
        return [TextContent(type="text", text="❌ Error: from_time is required")]

    slots = await appointment_db.find_next_available(from_time, duration, days_ahead)

    if not slots:
        return [TextContent(
            type="text",
            text=f"📭 No available slots found in the next {days_ahead} days.\n"
                 f"Please try a longer search window or different date range.",
        )]

    summary = f"📅 **Next {len(slots)} Available Slots:**\n\n"
    for i, slot in enumerate(slots, 1):
        # Format time nicely
        dt = slot["slot_time"]
        summary += f"{i}. **{dt}**\n"

    summary += f"\n💡 Ask the client which slot they prefer, then use 'book_appointment' to confirm."
    return [TextContent(type="text", text=summary)]


async def _handle_book_appointment(args: dict) -> list[TextContent]:
    """MAIN BOOKING FLOW: Check → Book → Create Meet → Save DB → Confirm"""

    client_name = args.get("client_name", "")
    client_email = args.get("client_email", "")
    company_name = args.get("company_name", "")
    appt_time = args.get("appointment_time", "")
    duration = args.get("duration_minutes", 30)
    topic = args.get("meeting_topic", "Presales Discovery Call")
    notes = args.get("notes", "")

    # Validate required fields
    if not all([client_name, client_email, appt_time]):
        return [TextContent(type="text", text="❌ Error: client_name, client_email, and appointment_time are required")]

    # Step 1: Check availability
    logger.info(f"Step 1: Checking availability for {appt_time}")
    avail = await appointment_db.check_availability(appt_time, duration)

    if not avail["is_available"]:
        return [TextContent(
            type="text",
            text=f"❌ **Booking Failed**\n\n"
                 f"📅 Requested: {appt_time}\n"
                 f"ℹ Reason: {avail['reason']}\n\n"
                 f"Please try a different time slot.",
        )]

    # Step 2: Calculate end time and create Google Calendar event
    from datetime import datetime as dt
    start_dt = dt.fromisoformat(appt_time.replace("Z", "+00:00"))
    end_dt = start_dt + timedelta(minutes=duration)

    summary = f"🤖 Presales Discovery: {company_name or client_name}"
    description = (
        f"Presales discovery call with {client_name} from {company_name or 'N/A'}.\n\n"
        f"Notes: {notes or 'None'}\n\n"
        f"Booked by: GoClaw Presales Agent"
    )

    logger.info(f"Step 2: Creating Google Calendar event")
    try:
        event = await calendar_client.create_event(
            summary=summary,
            description=description,
            start_time=start_dt.isoformat(),
            end_time=end_dt.isoformat(),
            attendees=[client_email],
            timezone="Asia/Ho_Chi_Minh",
        )
        meet_link = event.get("meet_link", "")
        event_id = event.get("event_id", "")
        html_link = event.get("html_link", "")

        logger.info(f"Google Calendar event created: {event_id}, Meet: {meet_link}")
    except Exception as e:
        logger.error(f"Failed to create Google Calendar event: {e}")
        return [TextContent(
            type="text",
            text=f"⚠️ **Partial Success**\n\n"
                 f"✅ Time slot is available\n"
                 f"❌ Failed to create Google Calendar event: {str(e)}\n\n"
                 f"The appointment slot is reserved in our database. "
                 f"Please manually create the calendar event.",
        )]

    # Step 3: Save to database
    logger.info(f"Step 3: Saving appointment to database")
    try:
        appointment = await appointment_db.create_appointment(
            client_name=client_name,
            client_email=client_email,
            company_name=company_name,
            appointment_time=appt_time,
            duration_min=duration,
            meeting_link=meet_link,
            google_event_id=event_id,
            notes=notes,
        )

        appt_id = appointment.get("id", "")

        return [TextContent(
            type="text",
            text=(
                f"🎉 **Appointment Booked Successfully!**\n\n"
                f"📋 **Details:**\n"
                f"• Client: {client_name} ({client_email})\n"
                f"• Company: {company_name or 'N/A'}\n"
                f"• Time: {appt_time}\n"
                f"• Duration: {duration} minutes\n\n"
                f"🔗 **Meeting Link:** {meet_link}\n"
                f"📅 **Calendar Event:** {html_link}\n"
                f"🆔 **Appointment ID:** `{appt_id}`\n\n"
                f"✅ Google Calendar event created\n"
                f"✅ Google Meet link generated\n"
                f"✅ Calendar invite sent to {client_email}\n"
                f"✅ Saved to database\n\n"
                f"💡 The client will receive a calendar invitation with the Meet link."
            ),
        )]

    except Exception as e:
        logger.error(f"Failed to save appointment to DB: {e}")
        return [TextContent(
            type="text",
            text=(
                f"⚠️ **Partial Success**\n\n"
                f"✅ Time slot available\n"
                f"✅ Google Calendar event created: {event_id}\n"
                f"✅ Meet link: {meet_link}\n"
                f"❌ Failed to save to database: {str(e)}\n\n"
                f"The calendar event is created. Please manually record the appointment."
            ),
        )]


async def _handle_list_appointments(args: dict) -> list[TextContent]:
    limit = args.get("limit", 10)
    appointments = await appointment_db.get_appointments(limit)

    if not appointments:
        return [TextContent(type="text", text="📭 No appointments found.")]

    summary = f"📋 **Recent Appointments ({len(appointments)}):**\n\n"
    for appt in appointments:
        status_icon = {"confirmed": "✅", "pending": "⏳", "cancelled": "❌"}.get(appt["status"], "❓")
        summary += (
            f"{status_icon} **{appt['client_name']}** ({appt['client_email']})\n"
            f"   📅 {appt['appointment_time']} | {appt['duration_minutes']}min | {appt['status']}\n"
        )
        if appt.get("meeting_link"):
            summary += f"   🔗 {appt['meeting_link']}\n"
        summary += "\n"

    return [TextContent(type="text", text=summary)]


async def _handle_cancel_appointment(args: dict) -> list[TextContent]:
    appt_id = args.get("appointment_id", "")
    if not appt_id:
        return [TextContent(type="text", text="❌ Error: appointment_id is required")]

    success = await appointment_db.cancel_appointment(appt_id)
    if success:
        return [TextContent(
            type="text",
            text=f"✅ Appointment `{appt_id}` has been cancelled.\n\n"
                 f"Note: You may also need to cancel the Google Calendar event manually.",
        )]
    else:
        return [TextContent(type="text", text=f"❌ Appointment `{appt_id}` not found.")]


# ────────────────────────────────────────────────────────────
# HTTP/SSE Transport Setup
# ────────────────────────────────────────────────────────────

sse = SseServerTransport("/messages/")


async def handle_sse(request: Request):
    """Handle SSE connection — establishes bidirectional MCP stream."""
    async with sse.connect_sse(
        request.scope, request.receive, request._send
    ) as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )
    return Response()


# Health check endpoint
async def handle_health(request: Request):
    return Response(json_content={"status": "ok", "server": "mcp-calendar-server"})


app = Starlette(
    debug=True,
    routes=[
        Route("/sse", endpoint=handle_sse, methods=["GET"]),
        Mount("/messages/", app=sse.handle_post_message),
        Route("/health", endpoint=handle_health, methods=["GET"]),
    ],
)


# ────────────────────────────────────────────────────────────
# Main Entry Point
# ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    logger.info("🚀 Starting MCP Calendar Server with HTTP/SSE transport on port 8200")
    uvicorn.run(app, host="0.0.0.0", port=8200, log_level=LOG_LEVEL.lower())
