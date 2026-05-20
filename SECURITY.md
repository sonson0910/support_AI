# Security Hardening Guide — GoClaw Presales

> Comprehensive security checklist for production deployment.

---

## 1. Credentials Rotation (CRITICAL)

**Before any deployment, ROTATE all credentials:**

### API Keys

```bash
# Generate new API keys
openssl rand -hex 32  # For tokens
openssl rand -base64 32  # For passwords
```

### Required Rotations:

- `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`
- `TELEGRAM_BOT_TOKEN`
- `CRM_API_KEY`
- `GOCLAW_GATEWAY_TOKEN`
- `DB_PASSWORD`

### Google OAuth (if using Calendar)

- `GOOGLE_CLIENT_ID` + `GOOGLE_CLIENT_SECRET`
- `GOOGLE_REFRESH_TOKEN`

### SMTP Password

- `SMTP_PASSWORD` (use App Password for Gmail)

---

## 2. Environment Variables Setup

### Step 1: Create `.env.local`

```bash
cp .env.example .env.local
```

### Step 2: Fill in all values

```bash
# Generate secure values
DB_PASSWORD=$(openssl rand -base64 24)
GOCLAW_GATEWAY_TOKEN=$(openssl rand -hex 32)
CRM_API_KEY=$(openssl rand -hex 32)
```

### Step 3: Verify `.gitignore`

Ensure `.env.local` is NOT committed:

```bash
git check-ignore .env.local  # Should return ".env.local"
```

---

## 3. Docker Security

### Enable Docker Secrets (Production)

For production, use Docker Swarm secrets:

```yaml
# docker-compose.prod.yml
services:
  postgres:
    secrets:
      - db_password
    environment:
      POSTGRES_PASSWORD_FILE: /run/secrets/db_password

secrets:
  db_password:
    external: true
```

### Network Isolation

- Use internal Docker network only
- Expose only necessary ports externally
- Enable TLS for all external connections

### Image Security

```bash
# Scan for vulnerabilities
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock \
  aquasec/trivy:latest image ghcr.io/nextlevelbuilder/goclaw:latest

# Use specific version tags, not :latest
image: ghcr.io/nextlevelbuilder/goclaw:v1.2.3
```

---

## 4. Database Security

### PostgreSQL Hardening

```sql
-- Create dedicated app user (not postgres superuser)
CREATE USER goclaw_app WITH PASSWORD 'secure_password';
GRANT CONNECT ON DATABASE goclaw TO goclaw_app;
GRANT USAGE ON SCHEMA public TO goclaw_app;

-- Restrict access
ALTER USER goclaw_app SET search_path TO public;
```

### Connection Security

```bash
# Use SSL connections
POSTGRES_DSN="postgresql://user:pass@host:5432/db?sslmode=require"
```

### Backup Encryption

```bash
# Encrypt backups
pg_dump -h localhost -U goclaw_admin goclaw | \
  openssl enc -aes-256-cbc -salt -out backup.sql.enc
```

---

## 5. API Security

### Rate Limiting

```json
// config.json
{
  "gateway": {
    "rate_limit_rpm": 20,
    "max_message_chars": 32000
  }
}
```

### Request Validation

```python
# All user inputs are sanitized in MCP servers
# Additional validation can be added at gateway level
def validate_request(request):
    if len(request.body) > 32000:
        raise ValueError("Request too large")
    # Check for prompt injection patterns
    if contains_injection_patterns(request.body):
        raise ValueError("Potential injection detected")
```

### Prompt Injection Defense

- Boundary markers for user input (configured)
- Custom patterns for your domain
- Input length enforcement (configured)
- Logging of suspicious inputs

---

## 6. MCP Server Security

### Tool Access Control

```python
# Implement RBAC for tools
async def call_tool(name: str, arguments: dict):
    if not has_permission(user, name):
        return [TextContent(
            type="text",
            text="[ERROR] Insufficient permissions"
        )]
    # ... handle tool
```

### Audit Logging

All tool calls should be logged:

```python
logger.info(f"[AUDIT] Tool: {name} | User: {user_id} | Args: {sanitized_args}")
```

### Input Sanitization

All inputs are sanitized:

- Email format validation
- String length limits
- Control character removal
- UUID format validation

---

## 7. Monitoring & Alerts

### Security Monitoring

```yaml
# docker-compose.yml addition
services:
  prometheus:
    image: prom/prometheus
    ports:
      - "9090:9090"
    volumes:
      - ./prometheus.yml:/etc/prometheus/prometheus.yml
```

### Alert on Suspicious Activity

- Multiple failed authentication attempts
- Unusual API call patterns
- Large data exports
- New admin users

---

## 8. Production Checklist

### Before Going Live

- All credentials rotated
- `.env.local` not committed to git
- SSL/TLS enabled for all endpoints
- Rate limiting configured
- Monitoring and alerts set up
- Backup strategy implemented
- Incident response plan ready
- Security scan completed

### Quick Security Test

```bash
# Check for exposed secrets
grep -r "sk-" . --include="*.py" --include="*.json" --include="*.yml"
grep -r "password\s*=" . --include="*.py" --include="*.json"
grep -r "token\s*=" . --include="*.py" --include="*.json"

# Verify .gitignore works
git status  # Should NOT show .env.local
```

---

## 9. Incident Response

### If Credentials Are Compromised:

1. **IMMEDIATELY** rotate the credential
2. Check logs for unauthorized usage
3. Review access patterns
4. Notify affected parties
5. Update documentation

### Emergency Rotation Script

```bash
#!/bin/bash
# emergency_rotate.sh
echo "Generating new credentials..."
NEW_DB_PASS=$(openssl rand -base64 24)
NEW_API_TOKEN=$(openssl rand -hex 32)

# Update .env.local
sed -i "s/DB_PASSWORD=.*/DB_PASSWORD=$NEW_DB_PASS/" .env.local
sed -i "s/GOCLAW_GATEWAY_TOKEN=.*/GOCLAW_GATEWAY_TOKEN=$NEW_API_TOKEN/" .env.local

echo "Credentials rotated. Restart services with: docker compose restart"
```

---

## 10. Security Resources

- [OWASP Top 10](https://owasp.org/Top10/)
- [Docker Security Best Practices](https://docs.docker.com/develop/security-best-practices/)
- [PostgreSQL Security](https://www.postgresql.org/docs/current/security.html)
- [MCP Security Considerations](https://modelcontextprotocol.io/docs/security)

---

## Quick Start

```bash
# 1. Copy and fill environment
cp .env.example .env.local
nano .env.local

# 2. Generate secure tokens
openssl rand -hex 32  # Copy output for tokens

# 3. Verify setup
docker compose config  # Should show no hardcoded secrets

# 4. Start services
docker compose up -d

# 5. Check logs for errors
docker compose logs -f
```

