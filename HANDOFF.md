# HANDOFF — ระบบ Smart Classroom Support (สถานะ 26 พ.ย. 2026)

เอกสารนี้สำหรับผู้ที่จะรับช่วงดูแลระบบต่อ อ่านจบแล้วแก้ต่อได้เลย

**เริ่มที่นี่:**
1. [`docs/SYSTEM_MAP.md`](docs/SYSTEM_MAP.md) — ส่วนไหนอยู่ที่ไหน เชื่อมกับอะไร ข้อมูลไหลทางไหน ตัวแปร env ทั้งหมด
2. [`frontend/README.md`](frontend/README.md) — URL → หน้า → API
3. [`backend/chatbot_prompts/README.md`](backend/chatbot_prompts/README.md) — prompt AI ทั้งหมด และวิธีแก้
4. [`backend/scripts/README.md`](backend/scripts/README.md) — สคริปต์ดูแลระบบ ตัวไหนเขียนข้อมูลจริง
5. ทุกไฟล์ใน `backend/app/` มีหัว "แผนที่ไฟล์" บอกหน้าที่ / ใครเรียก / เชื่อมไปไหน / env ที่อ่าน

---

## 1. สถาปัตยกรรมที่ใช้จริง

| ส่วน | ที่อยู่ | หมายเหตุ |
|---|---|---|
| Frontend | Vercel — `https://iwasmart-service.vercel.app` | React + Vite (static) |
| Backend | Render — `https://smart-classroom-backend-3tv7.onrender.com` | FastAPI, free tier **หลับหลังไม่มีคนใช้ ~15 นาที** |
| Database | **Supabase** — โปรเจกต์ `smart-classroom-support` (Singapore, ฟรี) | ย้ายจาก Neon เมื่อ 26 พ.ย. 2026 — ต่อผ่าน `DATABASE_URL` ใน Render env |
| n8n | Render ฟรี (บัญชีของสมาชิกอีกคน) — n8n 1.123 ข้อมูลเก็บใน Supabase schema `n8n` | วิธีตั้ง: [`n8n/README.md`](n8n/README.md) (Railway เดิมล่มตั้งแต่ 26 พ.ย. 2026) |
| ไฟล์อัปโหลด | Cloudflare R2 (`STORAGE_BACKEND=cloud`) | Render free ไม่มี disk ถาวร |
| ไลน์ | LINE OA → backend `/api/line/webhook` (ตรง ตั้งแต่ 1 ธ.ค. 2026) | backend เป็นเจ้าของบทสนทนา, n8n ทำ แจ้งเตือนกลุ่ม + SLA cron + keep-alive |

LINE OA Webhook ตอนนี้ชี้ไปที่ `https://smart-classroom-backend-3tv7.onrender.com/api/line/webhook`
(backend ตรวจ `X-Line-Signature` ด้วย `LINE_CHANNEL_SECRET`) — ตั้งค่า 1 ธ.ค. 2026 **ยังรอทดสอบด้วยมือถือจริง**
ถ้าต้องให้ LINE ผ่าน n8n ตาม blueprint ให้เปลี่ยนเป็น `https://<n8n>/webhook/line-webhook` (ดู `n8n/README.md` ข้อ 6)

---

## 2. ฐานข้อมูล Supabase

- **ต้องใช้ “Session pooler”** (Supabase → Connect → Direct → Session pooler, port 5432, ผู้ใช้ `postgres.<project-ref>`)
  ห้ามใช้ Direct connection (`db.<ref>.supabase.co`) เพราะเป็น IPv6 อย่างเดียว Render และ Docker ต่อไม่ได้
  ต่อท้าย URL ด้วย `?sslmode=require`
- **Data API ปิดอยู่** และ **เปิด RLS ทุกตาราง** — backend ต่อเป็น `postgres` จึงไม่ติด RLS แต่คนนอกอ่านตารางผ่าน API ของ Supabase ไม่ได้
  ถ้าเพิ่มตารางใหม่ Supabase เปิด RLS ให้อัตโนมัติ (ตั้งไว้ตอนสร้างโปรเจกต์) รัน `migrate_to_supabase.sh lock` ซ้ำได้ถ้าไม่แน่ใจ
- **โปรเจกต์ฟรีถูกหยุดถ้าไม่มีการใช้งาน 7 วัน** — n8n เรียก SLA check ทุก 15 นาทีซึ่งแตะฐานข้อมูลอยู่แล้ว (และ n8n เองก็เก็บข้อมูลใน Supabase)
  ถ้าโดนหยุด: เข้า Supabase dashboard → กด Restore (ควรเช็คก่อนวันนำเสนองาน)
- เครื่องมือ: `bash backend/scripts/migrate_to_supabase.sh check|dump|restore|verify|lock|backup`
  อ่าน URL จาก `.env.migrate` (ไม่ขึ้น git) ต้องมี Docker (ใช้ image `postgres:18` เพราะ Neon เดิมเป็น PG18, Supabase เป็น PG17)
- **ถอยกลับ Neon**: เปลี่ยน `DATABASE_URL` ใน Render กลับเป็นของ Neon (ฐานข้อมูล Neon ยังอยู่ ไม่ได้ลบ แต่ข้อมูลหยุดที่ 26 พ.ย. 2026)

---

## 3. n8n — workflow ที่ติดตั้งอยู่ (active ทั้งหมด)

| ชื่อ | ทำงานอะไร |
|---|---|
| `LINE → Backend (Smart Classroom)` | รับ LINE webhook → ส่งต่อ backend `/api/line/webhook` (แนบ secret) |
| `Notification Dispatcher (จาก backend)` | รับ event จาก backend (`/webhook/notify`) → push ข้อความเข้ากลุ่ม LINE เจ้าหน้าที่ |
| `SLA Check (ทุก 15 นาที)` | เรียก `/api/internal/sla/check` เพื่อยกระดับงานเกินกำหนด |
| `Keep-alive backend (ทุก 10 นาที)` | ยิง `/health` กัน Render หลับ (ไม่งั้น LINE ตอบช้า/error) |
| `Smart Classroom - All-in-One (WF1-WF5)` | webhook เสริม: `qr-scan`, `web-report`, `ticket-status`, `ticket-update` (สาขา LINE ตัดออกแล้ว) |

ไฟล์ต้นฉบับอยู่ใน `n8n_workflows/` — workflow หลัก 4 ตัวอ่าน `BACKEND_URL`, `N8N_SHARED_SECRET`, `LINE_CHANNEL_TOKEN`, `LINE_GROUP_ID`
จาก env ของ n8n (ไม่มีค่าลับในไฟล์) ใส่เข้า n8n ด้วยคำสั่งเดียว:
```bash
cd n8n_workflows
N8N_URL=https://<n8n>.onrender.com N8N_API_KEY=<key> python import_to_n8n.py
```
All-in-One ต้องใส่ credential Postgres/Google ใน n8n เอง (`--with-allinone`, import แบบปิดไว้) — ขั้นตอนเต็มดู [`n8n/README.md`](n8n/README.md)

---

### แจ้งผู้แจ้งซ่อมทาง LINE (Blueprint §25) + ยืนยันผลซ่อม (Workflow C, §26.3) — เพิ่ม 1 ธ.ค. 2026
- เฉพาะใบงานที่มาจากแชต LINE (มี `line_user_id`) — ใบงานจาก QR/เว็บไม่มี LINE ของผู้แจ้ง จึงไม่ถูก push
- ทุกครั้งที่สถานะเปลี่ยน (`_notify_n8n("ticket.status_changed")`) backend push หาผู้แจ้งเองตรง ๆ (`backend/app/reporter_notify.py`)
  ข้อความ: มอบหมายแล้ว / เริ่มดำเนินการ / รออะไหล่ / ต้องการข้อมูลจากผู้ใช้ (แนบหมายเหตุช่าง) / ยกเลิก (แนบเหตุผล)
- **ซ่อมเสร็จ (resolved)** → ส่ง confirm template ปุ่ม [ใช้งานได้แล้ว] / [ยังมีปัญหา] (postback `action=confirm_fix`, กดย้อนหลังในแชตได้)
  - ใช้งานได้แล้ว → ปิดงาน (closed) แล้วชวนประเมินเจ้าหน้าที่
  - ยังมีปัญหา → กลับไป in_progress ให้ช่างทำต่อ + push หาช่างที่รับผิดชอบ (ถ้าผูก LINE ไว้)
  - ตรวจว่า LINE คนกดเป็นเจ้าของใบงาน และใบงานยังเป็น resolved
- ชวนประเมิน (`ticket_rating_invite`) ย้ายจาก "resolved" ไปเป็น "closed" (ผู้แจ้งต้องยืนยันก่อน)
- ไม่ push หาผู้แจ้งเมื่อผู้แจ้งเป็นคนเปลี่ยนสถานะเอง และไม่ push ตอนระบบ "เสนองาน" ให้ช่าง (แจ้งเมื่อช่างกดรับ)
- ยังไม่มีงานปิดอัตโนมัติ: ค่า `auto_close_days` มีในตั้งค่าแต่ไม่มีโค้ดใช้ — ถ้าผู้แจ้งไม่กด ใบงานค้าง resolved
- ใบงาน LINE 1 ใบใช้ push ราว 4-6 ข้อความ (นับโควตา LINE OA ต่อเดือน) — เทสต์: `backend/tests/test_reporter_notify.py`

### AI พนักงานใน LINE OA (`backend/app/line_agent.py`) — เพิ่ม 1 ธ.ค. 2026
- เปิดด้วย env `ENABLE_LINE_AGENT=1` บน Render (ปิด = บอทกฎเดิมล้วน) ใช้ `GEMINI_API_KEY`/`GEMINI_MODEL` ตัวเดิม
- ข้อความอิสระ (ทักทาย บ่น เล่าอาการ ถามเรื่องบริษัท) → Gemini ตอบแบบพนักงานบริษัท: คิดก่อนตอบ (ช่อง `think` ไม่ส่งให้ลูกค้า)
  แก้ปัญหาจาก KB เท่านั้น ไม่แต่งราคา/สถานะ แล้วแนบปุ่ม quick reply (แจ้งซ่อม / งานของฉัน / ติดต่อเจ้าหน้าที่ / สินค้า)
- คำสั่งที่ต้องแม่นยำยังใช้กฎเดิมเสมอ: ปุ่ม Rich Menu (สินค้า / ขอแจ้งซ่อม / ติดต่อเรา), ฟอร์มแจ้งซ่อม, ชื่อสินค้า (มีรูป+ราคา),
  เลขใบงาน, ประกัน, ชำระเงิน, ประเมิน, `ผูก 123456` — รายการอยู่ที่ `_line_agent_eligible()` ใน `chatbot_core.py`
- เร็ว/เสถียร: เรียก AI 1 ครั้งต่อข้อความ timeout 8 วิ retry 1 ครั้งเฉพาะ 429/503, แคช KB 5 นาที, ล้ม 3 ครั้งติดพัก 2 นาที แล้วใช้กฎเดิม;
  แชตส่วนตัวแสดง "กำลังพิมพ์..." (`start_loading`) ระหว่างรอ — ทดสอบจริง 11 คำถาม p50 1.8 วิ สูงสุด 4.9 วิ
- กลุ่ม LINE (เมื่อเปิด `ENABLE_LINE_AGENT` เท่านั้น): ตอบเมื่อ @แท็ก OA หรือขึ้นต้นด้วย "บอท" / "น้องบอท" โดยใช้ AI อย่างเดียว
  (`_reply_in_group` ใน main.py: ไม่เข้าฟอร์ม ไม่มีปุ่ม AI ล่มตอบข้อความชวนทักแชตส่วนตัว) แต่ละคนมีบทสนทนาแยก (`grp-<group>-<user>`)
  ไม่ถามข้อมูลส่วนตัวและไม่พูดถึงใบงานในกลุ่ม ชวนไปแชตส่วนตัวแทน
- แก้บุคลิก/กฎของ AI: `_system_prompt()` ใน `line_agent.py` — เทสต์: `backend/tests/test_line_agent.py`

## 4. กับดักที่ต้องรู้ (เจอจริงมาแล้ว)

1. **Render `PUT /v1/services/{id}/env-vars` = ลบตัวแปรอื่นทั้งหมด** — ใช้ `PUT /v1/services/{id}/env-vars/{KEY}` ทีละตัว
2. **Railway redeploy = ข้อมูล service หาย ถ้าไม่มี volume** (n8n เคยหายมาแล้วครั้งหนึ่ง)
3. **Render free หลับ** → request แรกอาจช้า 30-60 วิ (มี workflow keep-alive แก้ไว้แล้ว)
4. **n8n re-serialize body ของ LINE** → `X-Line-Signature` ใช้ไม่ได้ จึงใช้ shared secret ระหว่าง n8n กับ backend
   (header `X-N8N-Secret` หรือ query `?k=`) ค่าอยู่ใน env ของ Render (`N8N_SHARED_SECRET`) + workflow ใน n8n
5. **`create_all()` ไม่ ALTER ตารางเดิม** — เพิ่มคอลัมน์ต้องเขียน migration (ดู `backend/scripts/migrate_*.py`)
6. **ย้ายฐานข้อมูลด้วยการ INSERT เอง ต้อง `setval` sequence** — ใช้ `migrate_to_supabase.sh` (pg_dump) จะถูกต้องเอง
7. **prompt AI ที่บันทึกบนเว็บชนะไฟล์** — แก้ไฟล์ `chatbot_prompts/*.txt` แล้วไม่เห็นผล ให้กด “กลับไปใช้ค่าจากไฟล์” บนเว็บ
8. **repo เป็น PUBLIC** — ห้าม commit ค่าลับเด็ดขาด (`.env`, `.env.migrate`, token, API key)

---

## 5. สิทธิ์การเข้าถึง (RBAC) ที่ใช้อยู่

| บทบาท | เห็นข้อมูล |
|---|---|
| `owner` | ทุกโรงเรียน (สูงสุด, role อื่นแก้ไม่ได้) |
| `super_admin`, `admin` | ทุกโรงเรียน |
| `admin_school` | เฉพาะโรงเรียนตัวเอง (จัดการอุปกรณ์/user/KB เฉพาะของตัวเอง) |
| `it_support` (ไม่มีสังกัด) | ทุกโรงเรียน |
| `it_support` (มีสังกัด) | เฉพาะโรงเรียนตัวเอง + ไม่มีปุ่มแก้ไข KB |

ผู้แจ้งซ่อม (ครู/นักเรียน) ไม่มีบัญชี — แจ้งผ่านฟอร์ม QR สาธารณะ (บทบาท teacher/student ยกเลิกแล้ว)

---

## 6. รันในเครื่อง และทดสอบ

```bash
docker compose up -d postgres redis backend frontend   # ห้าม `up` เฉย ๆ (image minio หายจาก Docker Hub)
# เว็บ http://127.0.0.1:5173   API http://127.0.0.1:8000/docs
```

**เทสต์อัตโนมัติ** (ทุกไฟล์อยู่ใน `backend/tests/`; ชี้ฐานข้อมูลในเครื่องเท่านั้น):
```bash
docker run --rm --network smart-classroom-support_default -v "$PWD/backend:/app" -w /app \
  -e DATABASE_URL=postgresql+psycopg2://postgres:postgres@postgres:5432/smart_classroom \
  -e JWT_SECRET=test -e DISPATCH_SWEEP_DISABLED=1 smart-classroom-support-backend \
  sh -c "pip install -q pytest==8.3.4 && python -m pytest -q"
docker exec smart_classroom_frontend npx tsc --noEmit
docker exec smart_classroom_frontend npx vitest run
```
ผลล่าสุด (26 พ.ย. 2026): backend 198 passed / 15 skipped, vitest 27 passed, tsc ผ่าน

**Smoke test กับระบบจริง** (เขียนข้อมูลจริง อ่าน `backend/scripts/README.md` ก่อน):
```bash
cd backend
DATABASE_URL='<production-url>' JWT_SECRET=x PYTHONPATH=. python scripts/smoke_chatbot.py
DATABASE_URL='<production-url>' JWT_SECRET=x PYTHONPATH=. python scripts/cleanup_test_data.py
```

---

## 7. ลำดับการ deploy

- **Backend (Render)**: push ขึ้น `main` แล้ว Render deploy อัตโนมัติ (startCommand รัน migration ที่จำเป็นให้ก่อน)
- **Frontend (Vercel)**: deploy จาก GitHub หรือ `cd frontend && npm run build && vercel --prod`
- **n8n**: import + publish + restart (ดูข้อ 3)

---

## 8. การสำรองข้อมูล (สำคัญ — ทำก่อนแก้อะไรใหญ่ ๆ)

| ต้องสำรอง | ที่เก็บ | วิธี |
|---|---|---|
| ฐานข้อมูล (แนะนำ) | `backups/supabase_<วันเวลา>.dump` + `.counts.txt` | `bash backend/scripts/migrate_to_supabase.sh backup` (ใช้ `SUPABASE_URL` ใน `.env.migrate`) |
| ฐานข้อมูล (แบบ SQL อ่านง่าย) | `backups/db_<วันเวลา>.sql/.json` | `cd backend && DATABASE_URL='<url>' PYTHONPATH=. python scripts/backup_db.py` |
| n8n workflows | `n8n_workflows/` (ใน git) | ดึงจาก n8n แล้วบันทึกทับ (ดู README ในโฟลเดอร์) |
| โค้ด | GitHub | `git push` |
| ค่าตั้งค่า/ความลับ | `.env`, `.env.migrate` ในเครื่อง + env ของ Render/Railway | ไม่ขึ้น git — เก็บสำเนาไว้ในที่ปลอดภัย |

**บทเรียน**: ก่อน redeploy service ที่ไม่มี volume (เช่น n8n) ต้องสำรองก่อนทุกครั้ง

---

## 9. งานค้าง / สิ่งที่ต้องทำต่อ

| # | รายการ |
|---|---|
| 1 | 🟡 **n8n ย้ายจาก Railway (ล่ม 26 พ.ย.) ไป Render ฟรี** — ไฟล์พร้อมแล้ว (`n8n/render.yaml`, `import_to_n8n.py`, keep-alive ใน GitHub Actions) เหลือทำตาม [`n8n/README.md`](n8n/README.md): สมาชิกอีกคนสร้าง service บน Render ของตัวเอง → import workflow → ตั้ง `N8N_WEBHOOK_URL` ใน Render backend → ตั้งตัวแปร `N8N_URL` ใน GitHub ระหว่างนี้: LINE ชี้ backend ตรงแล้ว (1 ธ.ค. 2026, รอทดสอบด้วยมือถือ) แต่ยังไม่มีแจ้งเตือนเข้ากลุ่ม / SLA cron |
| 2 | **n8n API key เก่าหลุด** ในประวัติ git ของ repo สาธารณะ — n8n ตัวใหม่สร้าง key ใหม่ จึงไม่มีผล แต่ห้าม commit key ใหม่ — ตรวจแล้ว LINE token ที่หลุด (`NcoCcY…`) เป็นตัวเก่า ไม่ใช่ตัวที่ใช้บน Render ตอนนี้ และไม่พบ `N8N_SHARED_SECRET`/Gemini key ในประวัติ |
| 3 | รัน index ใบงานบน Supabase หนึ่งครั้ง (ช่วยให้หน้ารายการใบงานเร็วเมื่อข้อมูลเยอะ): `cd backend && DATABASE_URL='<supabase-url>' PYTHONPATH=. python scripts/migrate_ticket_indexes.py` |
| 4 | Gemini บน Render ใช้ `gemini-flash-lite-latest` (เปลี่ยน 26 พ.ย. 2026 เพราะ `gemini-flash-latest` ตอบ 503/429) ถ้ายังติดโควตา ให้ใช้ key แบบเสียเงิน |
| 5 | ทดสอบด้วย LINE จริงจากมือถือ และข้อความแจ้งเตือนเข้ากลุ่ม LINE เจ้าหน้าที่ (หลังแก้ข้อ 1) |
