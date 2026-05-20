# GoClaw Debugging & Troubleshooting Guide
*Tài liệu tổng hợp các kinh nghiệm xương máu khi debug và cấu hình GoClaw Agent*

Trong quá trình triển khai và tinh chỉnh Agent (cụ thể là Presales Architect cho HTLabs), chúng ta đã gặp một số lỗi "ẩn" liên quan đến kiến trúc của GoClaw. Dưới đây là các nguyên nhân gốc rễ và cách khắc phục triệt để.

---

## 1. Lỗi "Ghost Persona" (Agent tự ý dùng Emoji, nói chuyện sai kịch bản dù đã sửa Prompt)

**Triệu chứng:**
Dù đã xóa hoặc sửa file `IDENTITY.md` để cấm tuyệt đối việc dùng emoji, Agent vẫn tiếp tục chat có emoji hoặc giữ thái độ "chit-chat" chung chung ở các tin nhắn tiếp theo.

**Nguyên nhân gốc:**
1. **In-Memory Cache:** GoClaw Gateway lưu trữ `sessions` (lịch sử hội thoại) trên RAM để tăng tốc độ. Nếu bạn chỉ vào PostgreSQL để `DELETE FROM sessions;`, dữ liệu trong RAM vẫn còn. Khi có tin nhắn mới, LLM sẽ được nạp lại toàn bộ lịch sử từ RAM (chứa các tin nhắn lỗi cũ), khiến nó bắt chước lại văn phong lỗi đó.
2. **Auto-Seeder:** Khi một phiên chat mới tinh được tạo ra (không có context file nào), GoClaw tự động kích hoạt `SeedUserFiles` và bơm file `BOOTSTRAP_PREDEFINED.md` mặc định (chứa lời chào có emoji) vào DB.

**Cách giải quyết triệt để (Nuclear Clean):**
1. Vào PostgreSQL xóa toàn bộ session và memory:
   ```sql
   DELETE FROM sessions;
   DELETE FROM episodic_summaries;
   DELETE FROM memory_chunks;
   ```
2. **BẮT BUỘC:** Chạy `docker restart goclaw-gateway` để xóa sạch In-Memory Cache.
3. Pre-populate (bơm trước) một file `USER.md` vào bảng `user_context_files` của DB. Việc này khiến biến `isNew=false` và hệ thống GoClaw sẽ bỏ qua bước tự động seed `BOOTSTRAP_PREDEFINED.md`. Xem script `update-all.bat` để biết câu lệnh INSERT cụ thể.

---

## 2. Lỗi mất dấu Tiếng Việt (LLM Quirks)

**Triệu chứng:**
Bot trả lời bằng tiếng Việt nhưng hoàn toàn không có dấu (Ví dụ: "Chao anh chi, em la tu van vien...").

**Nguyên nhân gốc:**
Một số model (như dòng Qwen hoặc Llama) thỉnh thoảng gặp vấn đề về tokenizer hoặc cơ chế attention, dẫn đến việc bỏ dấu tiếng Việt nếu không bị ép buộc bằng các constraint cực mạnh trong System Prompt.

**Cách giải quyết:**
Không dùng các câu nhắc nhở nhẹ nhàng (ví dụ: "Vui lòng dùng tiếng Việt có dấu"). Phải sử dụng các từ ngữ "đe dọa" mạnh nhất, viết hoa toàn bộ trong `IDENTITY.md` và `AGENTS.md`:
> `LỖI CHẾT NGƯỜI: VIẾT TIẾNG VIỆT KHÔNG DẤU (Ví dụ viết "Chao anh chi" thay vì "Chào anh/chị"). BẮT BUỘC PHẢI CÓ DẤU ĐẦY ĐỦ.`

---

## 3. Lỗi Tool `read_file` không đọc được Skill References

**Triệu chứng:**
Trong Agent log hoặc API response báo lỗi:
`failed to read file: open /app/agents/presales_architect/HTLabs Telegram/group_HTLabs_Telegram_.../skills/htlabs_customer_consultant/SKILL.md: no such file or directory`

**Nguyên nhân gốc:**
1. Mặc định Skill có thể chưa được cấp quyền cho Agent. Bạn phải map `skill_id` và `agent_id` trong bảng `skill_agent_grants`.
2. Dù đã được cấp quyền, khi nội dung của Skill yêu cầu LLM "Hãy đọc file `references/faq.md`", LLM sẽ gọi tool `read_file`. Tuy nhiên, tool `read_file` của GoClaw bị **sandbox** (giới hạn) tuyệt đối trong thư mục workspace của chính user đó (VD: `/app/agents/presales_architect/.../group_.../`). Do đó, nó không thể nhảy ra ngoài để đọc thư mục `/app/skills/` của hệ thống.

**Cách giải quyết:**
**Hạn chế để LLM gọi tool đọc file nội bộ tĩnh.** Thay vào đó:
1. Mở các file reference của Skill (như `faq.md`, `services.md`, `objection-handling.md`).
2. Copy toàn bộ nội dung "tinh túy" của chúng.
3. Paste trực tiếp vào cuối file `AGENTS.md` (hoặc `CAPABILITIES.md` nằm trong thư mục gốc của Agent).
=> Điều này giúp toàn bộ kiến thức được nạp ngay vào lõi System Prompt. LLM sẽ trả lời ngay lập tức mà không tốn thời gian gọi tool, đồng thời né được lỗi sandbox path.

---
*Lưu ý: Bất cứ khi nào cấu trúc Agent bị loạn nhịp, hãy chạy lại script `update-all.bat` và nhớ Restart Gateway!*
