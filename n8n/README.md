# ตั้ง n8n ฟรีบน Render (ทำครั้งเดียว ใครในกลุ่มก็ทำได้)

n8n ของระบบนี้ทำ 4 อย่าง (ตามที่ออกแบบไว้ใน `System_Blueprint` §26 และ HANDOFF §3):

| workflow | หน้าที่ |
|---|---|
| Notification Dispatcher | backend ส่ง event มา (`/webhook/notify`) → push ข้อความเข้ากลุ่ม LINE เจ้าหน้าที่ |
| SLA Check (ทุก 15 นาที) | เรียก backend `/api/internal/sla/check` ยกระดับงานเกินกำหนด |
| Keep-alive (ทุก 10 นาที) | ยิง backend `/health` กัน Render หลับ |
| LINE → Backend | รับ LINE webhook (`/webhook/line-webhook`) → ส่งต่อ backend (ใช้เมื่อ LINE ชี้มาที่ n8n) |

ข้อมูล n8n เก็บใน **Supabase เดียวกับระบบ** (schema `n8n`) จึงไม่หายเวลา Render รีสตาร์ท

## ทำไมต้องเป็นบัญชี Render ของอีกคน
Render ฟรีให้ 750 ชั่วโมง/เดือน **ต่อบัญชี** — backend เปิดทั้งเดือนใช้ ~744 ชม. แล้ว
ถ้าเอา n8n ไว้บัญชีเดียวกันจะเกิน ให้เพื่อนในกลุ่มอีกคนสมัคร Render (ฟรี ไม่ต้องใช้บัตร) แล้วสร้าง n8n ที่นั่น

## ทำไมต้องเป็น n8n 1.123
n8n 2.x / 3.x ใช้ RAM เกิน 512 MB ของ Render ฟรีจนล่ม (ทดสอบ 1 ธ.ค. 2026) — 1.123 ใช้ ~250-270 MB
`render.yaml` ในโฟลเดอร์นี้ล็อกเวอร์ชันไว้แล้ว **อย่าเปลี่ยนเป็น latest**

## ขั้นตอน

> ต้อง push โฟลเดอร์ `n8n/` และ `.github/workflows/keepalive.yml` ขึ้น GitHub ก่อน Render ถึงจะเห็น
> ทางเลือกที่ปลอดภัยกว่า: สร้าง role ใน Supabase ที่ใช้ได้แค่ schema `n8n` แทนการให้รหัส `postgres` กับบัญชี Render ของเพื่อน

### 1. สร้าง service (บัญชี Render ของเพื่อน)
1. Render → **New → Blueprint** → เชื่อม GitHub repo นี้
2. ช่อง **Blueprint Path** ใส่ `n8n/render.yaml`
3. Render จะถามค่าที่เป็นความลับ ใส่ตามนี้ (ค่าทั้งหมดเอาจากเจ้าของ Render ของ backend / Supabase — **อย่าเขียนลง git หรือแชทกลุ่มสาธารณะ**):

| key | เอามาจากไหน |
|---|---|
| `DB_POSTGRESDB_HOST` | Supabase → Connect → Session pooler → host (เช่น `aws-1-ap-southeast-1.pooler.supabase.com`) |
| `DB_POSTGRESDB_USER` | Session pooler → user (`postgres.<project-ref>`) |
| `DB_POSTGRESDB_PASSWORD` | รหัสฐานข้อมูล Supabase |
| `WEBHOOK_URL` | URL ของ n8n เอง + `/` ท้าย เช่น `https://smart-classroom-n8n.onrender.com/` (ถ้ายังไม่รู้ ใส่ทีหลังได้ แล้ว Manual Deploy ใหม่) |
| `N8N_SHARED_SECRET` | ค่าเดียวกับ `N8N_SHARED_SECRET` ใน Render ของ backend |
| `LINE_CHANNEL_TOKEN` | ค่าเดียวกับใน Render ของ backend |
| `LINE_GROUP_ID` | ค่าเดียวกับใน Render ของ backend |

4. กด Apply รอ deploy (ครั้งแรกนาน 3-5 นาที เพราะสร้างตารางใน Supabase)
   เปิด `https://<n8n>.onrender.com/healthz` ต้องได้ `{"status":"ok"}`

### 2. สร้างบัญชี n8n + API key
1. เปิด `https://<n8n>.onrender.com` → สร้างบัญชี owner (คนแรกที่เปิดได้เป็น owner — ทำทันทีหลัง deploy)
2. Settings → **n8n API** → Create API key (ตั้งชื่อ `import`)

### 3. ใส่ workflow (สคริปต์เดียว)
```bash
cd n8n_workflows
# macOS / Linux / Git Bash
N8N_URL=https://<n8n>.onrender.com N8N_API_KEY=<key> python import_to_n8n.py
# PowerShell
$env:N8N_URL="https://<n8n>.onrender.com"; $env:N8N_API_KEY="<key>"; python import_to_n8n.py
```
รันซ้ำได้ (อัปเดต ไม่ซ้ำ) — ต้องได้ 4 บรรทัด `active`

### 4. ต่อ backend กับ n8n (บัญชี Render ของ backend)
Render (backend) → Environment → `N8N_WEBHOOK_URL` = `https://<n8n>.onrender.com/webhook/` → Save, rebuild and deploy

### 5. กัน n8n หลับ
GitHub repo → Settings → Secrets and variables → Actions → **Variables** → New variable
`N8N_URL` = `https://<n8n>.onrender.com` (ต้องเป็นคนที่มีสิทธิ์ admin ของ repo)
(ไฟล์ `.github/workflows/keepalive.yml` จะปลุก backend + n8n ทุก 10 นาที — ถ้า repo ไม่มี commit 60 วัน GitHub จะปิด ต้องกดเปิดในแท็บ Actions)

### 6. (เลือก) ให้ LINE วิ่งผ่าน n8n ตาม blueprint
ตอนนี้ LINE OA ชี้ไปที่ backend ตรง: `https://smart-classroom-backend-3tv7.onrender.com/api/line/webhook`
ถ้าต้องการให้ผ่าน n8n: LINE OA Manager → ตั้งค่า → Messaging API → Webhook =
`https://<n8n>.onrender.com/webhook/line-webhook` → บันทึก
(ข้อเสีย: ถ้า n8n หลับหรือล่ม บอทจะไม่ตอบ)

## ทดสอบ
- สร้างใบงานจากหน้าเว็บ → ต้องมีข้อความ "🆕 Ticket ใหม่" เข้ากลุ่ม LINE เจ้าหน้าที่
- n8n → Executions ต้องเห็น SLA Check ทุก 15 นาที และ Keep-alive ทุก 10 นาที เป็นสีเขียว
