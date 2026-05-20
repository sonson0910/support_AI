#!/usr/bin/env python3
"""
MCP CRM Server — Mock CRM Integration for GoClaw Pre-sales System
Implements the Model Context Protocol (MCP) to expose CRM tools
for the Presales Architect Agent.

Tools exposed:
  - create_qualified_lead: Create a new qualified lead in CRM
  - get_lead: Retrieve a lead by ID
  - list_leads: List recent leads

Security: All sensitive data loaded from environment variables.
"""

import json
import os
import re
import uuid
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mcp.server import Server
from mcp.server.sse import SseServerTransport
from mcp.types import (
    Tool,
    TextContent,
    ImageContent,
    EmbeddedResource,
)
from starlette.applications import Starlette
from starlette.routing import Route, Mount
from starlette.requests import Request
from starlette.responses import Response
import uvicorn

# ────────────────────────────────────────────────────────────
# Configuration
# ────────────────────────────────────────────────────────────

LOG_LEVEL = os.getenv("MCP_LOG_LEVEL", "info").upper()
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("mcp-crm-server")

CRM_API_KEY = os.getenv("CRM_API_KEY", "")  # Required - no default
CRM_BASE_URL = os.getenv("CRM_BASE_URL", "https://mock-crm.example.com")
LEADS_LOG_FILE = os.getenv("LEADS_LOG_FILE", "/app/logs/leads.jsonl")
HTTP_PORT = int(os.getenv("MCP_CRM_PORT", "8100"))

# ────────────────────────────────────────────────────────────
# Input Validation Functions
# ────────────────────────────────────────────────────────────

def validate_email(email: str) -> bool:
    """Validate email format."""
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return bool(re.match(pattern, email))

def validate_interest_level(level: str) -> bool:
    """Validate interest level enum."""
    return level in ["low", "medium", "high", "urgent"]

def sanitize_string(value: str, max_length: int = 1000) -> str:
    """Sanitize string input - remove potential injection characters."""
    if not value:
        return ""
    # Remove control characters and limit length
    sanitized = re.sub(r'[\x00-\x1f\x7f-\x9f]', '', value)
    return sanitized[:max_length]

# ────────────────────────────────────────────────────────────
# In-memory lead storage (mock CRM database)
# ────────────────────────────────────────────────────────────

import asyncpg

# ────────────────────────────────────────────────────────────
# Database Lead Storage (PostgreSQL)
# ────────────────────────────────────────────────────────────

class PostgresCRMDatabase:
    """PostgreSQL CRM database implementation."""

    def __init__(self):
        self.pool = None
        self.db_params = {
            "host": os.getenv("DB_HOST", "postgres"),
            "port": os.getenv("DB_PORT", "5432"),
            "database": os.getenv("DB_NAME", "goclaw"),
            "user": os.getenv("DB_USER", "goclaw_admin"),
            "password": os.getenv("DB_PASSWORD", "goclaw_secret_2024"),
        }

    async def connect(self):
        """Initialize connection pool and ensure table exists."""
        if not self.pool:
            self.pool = await asyncpg.create_pool(**self.db_params)
            async with self.pool.acquire() as conn:
                await conn.execute("""
                    CREATE TABLE IF NOT EXISTS leads (
                        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                        company_name TEXT NOT NULL,
                        contact_name TEXT,
                        contact_email TEXT,
                        current_erp TEXT,
                        industry TEXT,
                        team_size INTEGER,
                        pain_points TEXT[],
                        budget_range TEXT,
                        timeline TEXT,
                        proposed_solution TEXT NOT NULL,
                        discovery_summary TEXT,
                        interest_level TEXT,
                        status TEXT DEFAULT 'qualified',
                        source TEXT DEFAULT 'presales_agent',
                        created_at TIMESTAMPTZ DEFAULT NOW(),
                        updated_at TIMESTAMPTZ DEFAULT NOW()
                    );
                """)
                logger.info("✅ PostgreSQL leads table ready")

    async def create_lead(self, lead_data: dict) -> dict:
        """Create a new lead record in PostgreSQL."""
        await self.connect()
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow("""
                INSERT INTO leads (
                    company_name, contact_name, contact_email, current_erp,
                    industry, team_size, pain_points, budget_range,
                    timeline, proposed_solution, discovery_summary, interest_level
                ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
                RETURNING *
            """, 
            lead_data["company_name"], lead_data["contact_name"], lead_data["contact_email"],
            lead_data["current_erp"], lead_data["industry"], lead_data["team_size"],
            lead_data["pain_points"], lead_data["budget_range"], lead_data["timeline"],
            lead_data["proposed_solution"], lead_data["discovery_summary"], lead_data["interest_level"])
            
            lead = dict(row)
            # Convert UUID to string for JSON compatibility
            lead["id"] = str(lead["id"])
            lead["created_at"] = lead["created_at"].isoformat()
            lead["updated_at"] = lead["updated_at"].isoformat()
            return lead

    async def get_lead(self, lead_id: str) -> dict | None:
        """Retrieve a lead by ID."""
        await self.connect()
        async with self.pool.acquire() as conn:
            try:
                row = await conn.fetchrow("SELECT * FROM leads WHERE id = $1", lead_id)
                if row:
                    lead = dict(row)
                    lead["id"] = str(lead["id"])
                    lead["created_at"] = lead["created_at"].isoformat()
                    lead["updated_at"] = lead["updated_at"].isoformat()
                    return lead
            except Exception:
                return None
        return None

    async def list_leads(self, limit: int = 50) -> list[dict]:
        """List recent leads."""
        await self.connect()
        async with self.pool.acquire() as conn:
            rows = await conn.fetch("SELECT * FROM leads ORDER BY created_at DESC LIMIT $1", limit)
            leads = []
            for row in rows:
                lead = dict(row)
                lead["id"] = str(lead["id"])
                lead["created_at"] = lead["created_at"].isoformat()
                lead["updated_at"] = lead["updated_at"].isoformat()
                leads.append(lead)
            return leads


# ────────────────────────────────────────────────────────────
# MCP Server Setup
# ────────────────────────────────────────────────────────────

crm_db = PostgresCRMDatabase()
server = Server("mcp-crm-server")


@server.list_tools()
async def list_tools() -> list[Tool]:
    """List all available CRM tools."""
    return [
        Tool(
            name="create_qualified_lead",
            description=(
                "Create a new qualified lead in the CRM system. "
                "This tool is called after the presales discovery phase is complete. "
                "It captures the client's company info, pain points, current tech stack, "
                "and the proposed AI solution blueprint."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "company_name": {
                        "type": "string",
                        "description": "The client's company name",
                    },
                    "contact_name": {
                        "type": "string",
                        "description": "Primary contact person name",
                    },
                    "contact_email": {
                        "type": "string",
                        "description": "Contact email address",
                    },
                    "current_erp": {
                        "type": "string",
                        "description": "Current ERP/CRM system in use (e.g., SAP, QuickBooks, Excel)",
                    },
                    "industry": {
                        "type": "string",
                        "description": "Client's industry (e.g., retail, manufacturing, logistics)",
                    },
                    "team_size": {
                        "type": "integer",
                        "description": "Number of employees",
                    },
                    "pain_points": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of identified pain points",
                    },
                    "budget_range": {
                        "type": "string",
                        "description": "Estimated budget range (e.g., '$10K-$25K', '$50K+')",
                    },
                    "timeline": {
                        "type": "string",
                        "description": "Implementation timeline preference (e.g., 'Q3 2024', 'asap')",
                    },
                    "proposed_solution": {
                        "type": "string",
                        "description": "Summary of the proposed AI solution and implementation roadmap",
                    },
                    "discovery_summary": {
                        "type": "string",
                        "description": "Full summary of the discovery conversation",
                    },
                    "interest_level": {
                        "type": "string",
                        "enum": ["low", "medium", "high", "urgent"],
                        "description": "Assessed interest level from the conversation",
                    },
                },
                "required": ["company_name", "pain_points", "proposed_solution"],
            },
        ),
        Tool(
            name="get_lead",
            description="Retrieve a lead from CRM by its ID.",
            inputSchema={
                "type": "object",
                "properties": {
                    "lead_id": {
                        "type": "string",
                        "description": "The unique lead ID",
                    },
                },
                "required": ["lead_id"],
            },
        ),
        Tool(
            name="list_leads",
            description="List recent leads from CRM.",
            inputSchema={
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of leads to return (default: 10)",
                    },
                },
            },
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent | ImageContent | EmbeddedResource]:
    """Handle tool execution requests."""

    if name == "create_qualified_lead":
        return await _handle_create_lead(arguments)

    elif name == "get_lead":
        return await _handle_get_lead(arguments)

    elif name == "list_leads":
        return await _handle_list_leads(arguments)

    else:
        return [TextContent(
            type="text",
            text=f"[ERROR] Unknown tool: {name}. Available tools: create_qualified_lead, get_lead, list_leads",
        )]


async def _handle_create_lead(args: dict) -> list[TextContent]:
    """Create a new qualified lead in the mock CRM."""
    company_name = sanitize_string(args.get("company_name", "")).strip()
    pain_points = args.get("pain_points", [])
    proposed_solution = sanitize_string(args.get("proposed_solution", "")).strip()

    if not company_name:
        return [TextContent(
            type="text",
            text="[ERROR] 'company_name' is required.",
        )]

    if not pain_points or len(pain_points) == 0:
        return [TextContent(
            type="text",
            text="[ERROR] 'pain_points' must contain at least one item.",
        )]

    if not proposed_solution:
        return [TextContent(
            type="text",
            text="[ERROR] 'proposed_solution' is required.",
        )]

    # Validate email if provided
    contact_email = sanitize_string(args.get("contact_email", "")).strip()
    if contact_email and not validate_email(contact_email):
        return [TextContent(
            type="text",
            text="[ERROR] Invalid email format for 'contact_email'.",
        )]

    # Validate interest level if provided
    interest_level = args.get("interest_level", "medium")
    if not validate_interest_level(interest_level):
        interest_level = "medium"

    # Sanitize pain points array
    sanitized_pain_points = [sanitize_string(p, 500) for p in pain_points if p]

    # Validate team size if provided
    team_size = args.get("team_size", 0)
    if team_size and (not isinstance(team_size, int) or team_size < 0 or team_size > 1000000):
        team_size = 0

    lead_data = {
        "company_name": company_name,
        "contact_name": sanitize_string(args.get("contact_name", ""), 200),
        "contact_email": contact_email,
        "current_erp": sanitize_string(args.get("current_erp", ""), 200),
        "industry": sanitize_string(args.get("industry", ""), 200),
        "team_size": team_size,
        "pain_points": sanitized_pain_points,
        "budget_range": sanitize_string(args.get("budget_range", "not_specified"), 100),
        "timeline": sanitize_string(args.get("timeline", "not_specified"), 100),
        "proposed_solution": proposed_solution,
        "discovery_summary": sanitize_string(args.get("discovery_summary", ""), 5000),
        "interest_level": interest_level,
    }

    lead = await crm_db.create_lead(lead_data)
    logger.info(f"[INFO] Lead created: {lead['id']} for {lead['company_name']}")

    return [
        TextContent(
            type="text",
            text=(
                f"[SUCCESS] Lead created in CRM\n\n"
                f"Lead ID: {lead['id']}\n"
                f"Company: {lead['company_name']}\n"
                f"Status: {lead['status']}\n"
                f"Interest Level: {lead.get('interest_level', 'medium')}\n"
                f"Created: {lead['created_at']}\n\n"
                f"The sales team will follow up within 24 hours."
            ),
        )
    ]


async def _handle_get_lead(args: dict) -> list[TextContent]:
    """Retrieve a lead by ID."""
    lead_id = args.get("lead_id", "")
    if not lead_id:
        return [TextContent(type="text", text="[ERROR] 'lead_id' is required.")]

    # Validate UUID format
    if not re.match(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', lead_id, re.I):
        return [TextContent(type="text", text=f"[ERROR] Invalid lead_id format.")]

    lead = await crm_db.get_lead(lead_id)
    if not lead:
        return [TextContent(type="text", text=f"[ERROR] Lead not found: {lead_id}")]

    return [TextContent(
        type="text",
        text=f"[INFO] Lead Details:\n```json\n{json.dumps(lead, indent=2)}\n```",
    )]


async def _handle_list_leads(args: dict) -> list[TextContent]:
    """List recent leads."""
    limit = args.get("limit", 10)
    # Validate limit
    if not isinstance(limit, int) or limit < 1 or limit > 100:
        limit = 10

    leads = await crm_db.list_leads(limit)

    if not leads:
        return [TextContent(type="text", text="[INFO] No leads found in CRM.")]

    summary = "[INFO] Recent Leads:\n\n"
    for lead in leads:
        summary += (
            f"- {lead['id'][:8]}... | {lead['company_name']} "
            f"| {lead.get('interest_level', 'N/A')} interest "
            f"| {lead['status']}\n"
        )

    return [TextContent(type="text", text=summary)]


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
    return Response(json_content={"status": "ok", "server": "mcp-crm-server"})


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
    logger.info(f"🚀 Starting MCP CRM Server with HTTP/SSE transport on port {HTTP_PORT}")
    uvicorn.run(app, host="0.0.0.0", port=HTTP_PORT)
