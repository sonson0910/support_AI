@echo off
chcp 65001 > nul
setlocal

echo ============================================================
echo   GoClaw HTLabs Presales - Reset va Cap nhat
echo ============================================================
echo.
echo === Lich su debug ===
echo 1. user_context_files (7 templates GoClaw)  <- NGUON GOC noise
echo 2. BOOTSTRAP_PREDEFINED.md embedded binary  <- Seed emoji greeting
echo 3. Fix: user_agent_profiles.isNew=false     <- Skip re-seeding
echo ============================================================
echo.

set AGENT_ID=019e0647-9db9-77ae-a144-2a9621289f52
set USER_ID=group:HTLabs Telegram:-1003829217632
set TENANT_ID=0193a5b0-7000-7000-8000-000000000001

echo [1/4] Kiem tra container...
docker ps --filter "name=goclaw-gateway" --format "{{.Names}}" | findstr "goclaw-gateway" > nul 2>&1
if errorlevel 1 (
    echo   [LOI] Container goclaw-gateway khong chay.
    pause & exit /b 1
)
echo   OK.
echo.

echo [2/4] Xoa sessions (reset hoi thoai)...
docker exec goclaw-postgres psql -U goclaw_admin -d goclaw -c "DELETE FROM sessions;"
echo.

echo [3/4] Xoa user_context_files - tranh GoClaw seed lai BOOTSTRAP_PREDEFINED...
docker exec goclaw-postgres psql -U goclaw_admin -d goclaw -c ^
  "DELETE FROM user_context_files WHERE agent_id = '%AGENT_ID%' AND user_id = '%USER_ID%';"
echo.

echo [3b] Insert lai USER.md voi content day du de isNew=false skip seeding...
docker exec goclaw-postgres psql -U goclaw_admin -d goclaw -c ^
  "INSERT INTO user_context_files (agent_id, user_id, file_name, content, tenant_id) VALUES ('%AGENT_ID%', '%USER_ID%', 'USER.md', 'Khach hang Telegram group HTLabs. Thuc hien ngay kich ban tu van theo AGENTS.md.', '%TENANT_ID%') ON CONFLICT (agent_id, user_id, file_name) DO UPDATE SET content = EXCLUDED.content, updated_at = NOW();"
echo.

echo [4/4] Restart gateway...
docker restart goclaw-gateway > nul 2>&1
echo   OK - Doi 10 giay...
ping -n 11 127.0.0.1 > nul

echo.
echo ============================================================
echo   XONG! Test API:
echo.
echo   PowerShell:
echo   $b='{"model":"presales_architect","messages":[{"role":"user","content":"Xin chao"}],"stream":false}'
echo   Invoke-RestMethod -Method POST -Uri http://localhost:18790/v1/chat/completions ^
echo     -Headers @{"Authorization"="Bearer gateway_secret_6784";"X-GoClaw-Agent-Id"="presales_architect";"X-GoClaw-User-Id"="group:HTLabs Telegram:-1003829217632"} ^
echo     -Body $b
echo.
echo   Files thuc te:
echo   agents\presales_architect\AGENTS.md    <- Kich ban tu van
echo   agents\presales_architect\IDENTITY.md  <- No-emoji rule
echo   agents\presales_architect\BOOTSTRAP.md <- Override template
echo ============================================================
echo.
pause
