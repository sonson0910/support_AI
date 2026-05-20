-- Fix vĩnh viễn: Pre-populate user_context_files cho group Telegram
-- Khi user_context_files đã có rows, GoClaw skipIfAnyExist=true → không seed BOOTSTRAP_PREDEFINED.md nữa

\set AGENT_ID '019e0647-9db9-77ae-a144-2a9621289f52'
\set TENANT_ID '0193a5b0-7000-7000-8000-000000000001'
\set USER_ID 'group:HTLabs Telegram:-1003829217632'

-- Xóa rows cũ cho user này nếu có
DELETE FROM user_context_files
WHERE agent_id = :'AGENT_ID'
  AND user_id = :'USER_ID';

-- Insert BOOTSTRAP.md với nội dung empty → báo hiệu onboarding đã done
INSERT INTO user_context_files (agent_id, user_id, file_name, content, tenant_id, created_at, updated_at)
VALUES (:'AGENT_ID', :'USER_ID', 'BOOTSTRAP.md', '', :'TENANT_ID', NOW(), NOW());

-- Insert USER.md với context phù hợp cho Telegram group
INSERT INTO user_context_files (agent_id, user_id, file_name, content, tenant_id, created_at, updated_at)
VALUES (
  :'AGENT_ID',
  :'USER_ID',
  'USER.md',
  E'# USER.md\n\nNguoi dung la khach hang tiem nang cua HTLabs trong Telegram group.\nAgent khong can thuc hien onboarding. Thuc hien ngay kich ban tu van theo AGENTS.md.',
  :'TENANT_ID',
  NOW(),
  NOW()
);

SELECT user_id, file_name, LENGTH(content) as chars FROM user_context_files WHERE agent_id = :'AGENT_ID';
