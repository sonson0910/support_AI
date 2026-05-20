-- ────────────────────────────────────────────────────────────
-- init-db.sql — PostgreSQL schema for GoClaw Pre-sales System
-- ────────────────────────────────────────────────────────────

-- Enable pgvector extension
CREATE EXTENSION IF NOT EXISTS vector;

-- ─── Episodic Memory Table ─────────────────────────────────
CREATE TABLE IF NOT EXISTS episodic_memories (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id      TEXT NOT NULL,
    tenant_id       TEXT NOT NULL DEFAULT 'default',
    summary         TEXT NOT NULL,
    embedding       vector(1536),
    metadata        JSONB DEFAULT '{}',
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    updated_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_episodic_session ON episodic_memories(session_id);
CREATE INDEX idx_episodic_tenant ON episodic_memories(tenant_id);
CREATE INDEX idx_episodic_embedding ON episodic_memories USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

-- ─── Semantic Knowledge Table ──────────────────────────────
CREATE TABLE IF NOT EXISTS semantic_knowledge (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    entity_type     TEXT NOT NULL,
    entity_name     TEXT NOT NULL,
    content         TEXT NOT NULL,
    embedding       vector(1536),
    metadata        JSONB DEFAULT '{}',
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    updated_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_semantic_name ON semantic_knowledge(entity_name);
CREATE INDEX idx_semantic_type ON semantic_knowledge(entity_type);
CREATE INDEX idx_semantic_embedding ON semantic_knowledge USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

-- Enable full-text search on semantic_knowledge
ALTER TABLE semantic_knowledge ADD COLUMN IF NOT EXISTS content_tsv tsvector
    GENERATED ALWAYS AS (to_tsvector('english', content || ' ' || entity_name)) STORED;
CREATE INDEX IF NOT EXISTS idx_semantic_fts ON semantic_knowledge USING gin(content_tsv);

-- ─── Knowledge Graph (Entity Relationships) ────────────────
CREATE TABLE IF NOT EXISTS entity_relationships (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_entity   UUID NOT NULL REFERENCES semantic_knowledge(id),
    target_entity   UUID NOT NULL REFERENCES semantic_knowledge(id),
    relation_type   TEXT NOT NULL,
    confidence      FLOAT DEFAULT 1.0,
    metadata        JSONB DEFAULT '{}',
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_graph_source ON entity_relationships(source_entity);
CREATE INDEX idx_graph_target ON entity_relationships(target_entity);
CREATE INDEX idx_graph_type ON entity_relationships(relation_type);

-- ─── Vault Documents Table ─────────────────────────────────
CREATE TABLE IF NOT EXISTS vault_documents (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title           TEXT NOT NULL,
    content         TEXT NOT NULL,
    category        TEXT NOT NULL DEFAULT 'general',
    tags            TEXT[] DEFAULT '{}',
    embedding       vector(1536),
    metadata        JSONB DEFAULT '{}',
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    updated_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_vault_category ON vault_documents(category);
CREATE INDEX idx_vault_tags ON vault_documents USING gin(tags);
CREATE INDEX idx_vault_embedding ON vault_documents USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

-- Full-text search on vault
ALTER TABLE vault_documents ADD COLUMN IF NOT EXISTS content_tsv tsvector
    GENERATED ALWAYS AS (to_tsvector('english', content || ' ' || title)) STORED;
CREATE INDEX IF NOT EXISTS idx_vault_fts ON vault_documents USING gin(content_tsv);

-- ─── Agent Evaluations Table ───────────────────────────────
CREATE TABLE IF NOT EXISTS agent_evaluations (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id      TEXT NOT NULL,
    turn_id         TEXT NOT NULL,
    evaluation_type TEXT NOT NULL,
    score           FLOAT,
    feedback        TEXT,
    metadata        JSONB DEFAULT '{}',
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_eval_session ON agent_evaluations(session_id);

-- ─── Seed Data: Sample Case Studies for Knowledge Vault ─────
INSERT INTO vault_documents (title, content, category, tags) VALUES
('Retail SMB: Inventory Automation Case Study',
 'Client: Mid-size retail chain (15 locations). Problem: Manual inventory counting consumed 40+ hours/week. Solution: Deployed Agentic AI agents with computer vision integration for real-time inventory tracking. Result: 45% reduction in inventory management time, 25% decrease in stockouts, $120K annual savings. Timeline: 8 weeks. Tech stack: GoClaw gateway + MCP integration with existing POS system.',
 'case_study', ARRAY['retail', 'inventory', 'automation', 'smb']),

('Manufacturing: Order Processing Case Study',
 'Client: Small manufacturing firm (80 employees). Problem: Manual order entry and tracking took 6+ hours daily. Solution: Implemented AI agents for order processing with MCP-connected ERP integration. Result: 50% reduction in order processing time, 90% decrease in data entry errors, 3-day faster fulfillment. Timeline: 10 weeks. Tech stack: GoClaw + MCP + existing SAP Business One.',
 'case_study', ARRAY['manufacturing', 'orders', 'erp', 'smb']),

('Service Business: Customer Support Case Study',
 'Client: B2B SaaS company (50 employees). Problem: Support team overwhelmed with tier-1 tickets (200+/day). Solution: Deployed Agentic AI support agents with knowledge base integration via MCP. Result: 60% of tickets resolved autonomously, 35% reduction in avg response time, CSAT increased from 3.8 to 4.5. Timeline: 6 weeks. Tech stack: GoClaw + MCP + Zendesk integration.',
 'case_study', ARRAY['support', 'saas', 'customer-service', 'smb']),

('Logistics: Route Optimization Case Study',
 'Client: Regional delivery company (30 drivers). Problem: Manual route planning took 3+ hours daily, suboptimal routes cost ~15% in fuel. Solution: AI agents with real-time traffic data and MCP-connected dispatch system. Result: 40% reduction in planning time, 18% fuel savings, 22% improvement in on-time delivery. Timeline: 9 weeks. Tech stack: GoClaw + MCP + custom dispatch API.',
 'case_study', ARRAY['logistics', 'route-optimization', 'delivery', 'smb']);

-- ─── Seed Data: Sample Knowledge Graph Entities ────────────
INSERT INTO semantic_knowledge (entity_type, entity_name, content, metadata) VALUES
('technology', 'GoClaw', 'Multi-tenant Go-based AI agent gateway with 8-stage pipeline, 3-tier memory, and MCP integration', '{"category": "framework"}'),
('technology', 'Model Context Protocol', 'Open standard for connecting AI models to external tools and data sources', '{"category": "protocol"}'),
('technology', 'PostgreSQL pgvector', 'Vector extension for PostgreSQL enabling hybrid BM25 + semantic search', '{"category": "database"}'),
('concept', 'Agentic AI', 'AI systems that can autonomously plan, execute, and observe tasks with minimal human intervention', '{"category": "concept"}'),
('concept', 'ROI of Agentic AI', 'Typical ROI ranges from 30-50% process time reduction for SMB implementations', '{"category": "metric"}');
