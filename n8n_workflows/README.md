# n8n workflows (สำเนาสำหรับกู้คืน)

ไฟล์ในโฟลเดอร์นี้คือ workflow ของ n8n ที่ระบบใช้ (เดิมรันบน Railway, ตั้งแต่ ธ.ค. 2026 ย้ายไป Render ฟรี — ดู [`../n8n/README.md`](../n8n/README.md))

## วิธีนำเข้า n8n (คำสั่งเดียว รันซ้ำได้)

```bash
cd n8n_workflows
N8N_URL=https://<n8n>.onrender.com N8N_API_KEY=<key> python import_to_n8n.py
```
- API key สร้างใน n8n → Settings → n8n API
- workflow หลัก 4 ตัว (notify / SLA / keep-alive / LINE forward) อ่านค่าจาก env ของ n8n:
  `BACKEND_URL`, `N8N_SHARED_SECRET`, `LINE_CHANNEL_TOKEN`, `LINE_GROUP_ID` — ไม่มีค่าลับในไฟล์
- `--with-allinone` นำเข้า All-in-One แบบปิดไว้ (ต้องตั้ง credential Postgres/Google ใน n8n เอง และต้องมี env `N8N_SHARED_SECRET` ตอนรันสคริปต์ เพราะไฟล์นี้ยังมี `<N8N_SHARED_SECRET>`)
- `prepare_import.py` + คำสั่ง `railway ssh` เป็นวิธีเก่าสำหรับ Railway เก็บไว้อ้างอิง

## รายการ workflow
| ไฟล์ | ชื่อใน n8n | หน้าที่ |
|---|---|---|
| wf_line_forward.json | LINE → Backend (Smart Classroom) | รับ LINE webhook → ส่งต่อ backend |
| wf_notify.json | Notification Dispatcher (จาก backend) | รับ event จาก backend → push กลุ่ม LINE |
| wf_sla_check.json | SLA Check (ทุก 15 นาที) | เรียก /api/internal/sla/check |
| wf_keepalive.json | Keep-alive backend (ทุก 10 นาที) | ยิง /health กัน Render หลับ |
| wf_allinone.json | Smart Classroom - All-in-One (WF1-WF5) | webhook เสริม: qr-scan / web-report / ticket-status / ticket-update |

> หมายเหตุ: workflow ชุดนี้ตั้งใจให้ **backend เป็นเจ้าของบทสนทนา LINE** (n8n ทำหน้าที่ส่งต่อ + cron + แจ้งเตือน)
> ไม่ใช่ All-in-One 72 โหนดเดิม — ดู HANDOFF.md หัวข้อ 3

## All-in-One (wf_allinone.json)
- **สาขา LINE ถูกตัดออกแล้ว** (`Webhook - LINE OA` ถูกลบ) — บทสนทนา LINE เป็นของ backend ผ่าน workflow `LINE → Backend`
- webhook ที่ใช้ได้: 
  - `GET  /webhook/qr-scan?deviceId=xxx` → คืนข้อมูลอุปกรณ์ที่ต้องเติมในฟอร์ม
  - `GET  /webhook/ticket-status?ticketNo=TK-YYYYMM-XXXX` → สถานะงาน
  - `POST /webhook/web-report` → สร้าง ticket จากฟอร์มเว็บ (เรียก backend)
- `POST /webhook/ticket-update` → เจ้าหน้าที่อัปเดตสถานะ (เรียก backend ด้วย X-N8N-Secret)
  - ต้องแนบ header `X-N8N-Secret` ที่ตรงกับ Render ด้วย มิฉะนั้นได้ `401`
- **หมายเหตุ n8n 2.38**: webhook path ที่มี `:param` **ไม่ถูกลงทะเบียน** จึงเปลี่ยนมาใช้ query string แทน
- โหนดที่เหลือของสาขา LINE (Postgres/Gemini เดิม) เป็นโหนดที่ไม่มีทางถูกเรียก — เก็บไว้เป็นข้อมูลอ้างอิง
