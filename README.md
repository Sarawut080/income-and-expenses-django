# ระบบบันทึกรายรับ-รายจ่าย (Personal & Household Expense Tracker)

เว็บแอปพลิเคชันบันทึกรายรับ-รายจ่ายที่รองรับทั้งโหมด **ส่วนตัว (Personal)** และ **ครัวเรือน (Household)** พัฒนาด้วย **Django 5.2+** และ **PostgreSQL** รองรับการใช้งานทั้งบนคอมพิวเตอร์และโทรศัพท์มือถือ

## ฟีเจอร์หลัก

- **Workspace Switcher:** สลับโหมดระหว่างกระเป๋าส่วนตัวกับกองกลางครัวเรือนได้ในคลิกเดียว แยกข้อมูลและสิทธิ์ชัดเจน
- **1-Tap Quick Add:** ปุ่มลัดรายการประจำวัน (เช่น กาแฟ ข้าวเที่ยง) กดครั้งเดียวบันทึกเข้าวันนี้ทันที
- **Numpad-First Calculator:** แป้นตัวเลขพร้อมเครื่องคิดเลขในตัว (`+`, `-`, `*`, `/`) เช่น พิมพ์ `480/3` แล้วบันทึกได้ทันที
- **ปฏิทินรายเดือน (Calendar View):** ตาราง 7 วัน (อา.–ส.) แสดงยอดรับ/จ่ายรายวัน คลิกดูหรือเพิ่มรายการย้อนหลังผ่าน Drawer พร้อมปุ่ม `วันนี้ไม่ใช้เงิน`
- **แดชบอร์ดและงบประมาณ:** การ์ดสรุปยอด, กราฟวงกลมสัดส่วนรายจ่าย, กราฟแท่ง 6 เดือน, แถบงบประมาณแจ้งเตือนอัตโนมัติเมื่อใช้ถึง 80% และ 100%, และตารางสรุปยอดจ่ายรายบุคคลในโหมดครัวเรือน
- **รายการประจำอัตโนมัติ (Recurring Rules):** ตั้งค่ารายการเกิดซ้ำ (รายวัน/รายสัปดาห์/รายเดือน) แล้วสั่งประมวลผลผ่านคำสั่ง `run_recurring`

## เทคโนโลยีที่ใช้

| ส่วน | เทคโนโลยี |
| :--- | :--- |
| Backend | Django 5.2+, Python 3.12+, `psycopg` v3 (`server_side_binding`) |
| Database | PostgreSQL 16/17 |
| Frontend | Django Templates, HTMX (`django-htmx`), Alpine.js, Tailwind CSS, Chart.js, Lucide Icons |
| Package Manager | `uv` |
| Testing & Lint | `pytest`, `pytest-django`, `ruff` |

## สิ่งที่ต้องมีก่อนติดตั้ง

- [Python 3.12 ขึ้นไป](https://www.python.org/downloads/)
- [uv](https://docs.astral.sh/uv/getting-started/installation/) (ตัวจัดการแพ็กเกจ Python)
- [PostgreSQL 16 หรือ 17](https://www.postgresql.org/download/) (ต้องเปิดบริการให้ทำงานอยู่)
- [Git](https://git-scm.com/downloads)

---

## ขั้นตอนการติดตั้งและรันเซิร์ฟเวอร์

### ขั้นที่ 1: ดาวน์โหลดโปรเจกต์

เปิด Terminal / PowerShell แล้วรัน:

```bash
git clone https://github.com/Sarawut080/income-and-expenses-django.git
cd income-and-expenses-django
```

### ขั้นที่ 2: สร้างฐานข้อมูลและผู้ใช้ใน PostgreSQL

เปิด **pgAdmin** หรือ **SQL Shell (`psql`)** ล็อกอินด้วยผู้ใช้ `postgres` แล้วรันคำสั่งนี้ (เปลี่ยนรหัสผ่าน `change_me_strong_password` เป็นรหัสผ่านของคุณเอง):

```sql
CREATE ROLE expense_user WITH LOGIN PASSWORD 'change_me_strong_password' CREATEDB;
CREATE DATABASE expense_tracker OWNER expense_user;
```

> หมายเหตุ: สิทธิ์ `CREATEDB` ใช้เพื่อให้ `pytest` สามารถสร้างฐานข้อมูลทดสอบชั่วคราวได้

### ขั้นที่ 3: สร้างไฟล์ตั้งค่า `.env`

คัดลอกจากไฟล์ตัวอย่าง `.env.example` เป็น `.env`:

**Windows (PowerShell):**
```powershell
Copy-Item .env.example .env
```

**macOS / Linux:**
```bash
cp .env.example .env
```

เปิดไฟล์ `.env` แล้วแก้ไขค่าให้ตรงกับเครื่องของคุณ:

```ini
DJANGO_SECRET_KEY=ใส่คีย์สุ่มยาวๆสำหรับโปรเจกต์ของคุณ
DJANGO_DEBUG=True
DJANGO_SETTINGS_MODULE=config.settings.development
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1

DB_NAME=expense_tracker
DB_USER=expense_user
DB_PASSWORD=รหัสผ่านเดียวกับที่ตั้งในขั้นที่ 2
DB_HOST=127.0.0.1
DB_PORT=5432
```

> หมายเหตุ: ค่าเริ่มต้นของ PostgreSQL คือพอร์ต `5432` หากเครื่องของคุณติดตั้งหลายเวอร์ชันอาจเป็น `5433` ให้แก้ `DB_PORT` ให้ตรงกัน

### ขั้นที่ 4: ติดตั้งแพ็กเกจทั้งหมด

```bash
uv sync
```

### ขั้นที่ 5: สร้างตารางฐานข้อมูล

```bash
uv run python manage.py migrate
```

### ขั้นที่ 6: รันเซิร์ฟเวอร์

```bash
uv run python manage.py runserver
```

เปิดเว็บเบราว์เซอร์ไปที่: **http://127.0.0.1:8000/**

กด **สมัครสมาชิก** เพื่อสร้างบัญชีแรก ระบบจะสร้างกระเป๋าเงินเริ่มต้น (`เงินสด`, `บัญชีธนาคาร`), หมวดหมู่ และปุ่มลัด 1-Tap ให้อัตโนมัติ

---

## การใช้งานเพิ่มเติม

### สร้างบัญชีผู้ดูแลระบบ (Django Admin)

```bash
uv run python manage.py createsuperuser
```

เข้าใช้งานหน้าจัดการฐานข้อมูลได้ที่ `http://127.0.0.1:8000/admin/`

### รันรายการประจำอัตโนมัติ (Recurring Transactions)

```bash
uv run python manage.py run_recurring
```

สามารถนำไปตั้งเวลาให้รันทุกวันด้วย **Windows Task Scheduler** หรือ **cron** (Linux/macOS)

### เปิดใช้งานจากโทรศัพท์มือถือ

- **ผ่าน Wi-Fi วงเดียวกัน:** รันเซิร์ฟเวอร์ด้วย `uv run python manage.py runserver 0.0.0.0:8000` และเพิ่ม IP เครื่องคอมพิวเตอร์ลงใน `ALLOWED_HOSTS` ของ `config/settings/development.py`
- **ผ่าน Cloudflare Quick Tunnel (HTTPS ชั่วคราว):**
  1. รัน Django server ตามปกติบน `127.0.0.1:8000`
  2. เปิดอีกหน้าต่าง Terminal แล้วรัน:
     ```bash
     cloudflared tunnel --url http://127.0.0.1:8000 --no-autoupdate
     ```
  3. นำลิงก์ `https://*.trycloudflare.com` ที่แสดงขึ้นไปเปิดบนมือถือได้ทันที (โปรเจกต์รองรับ `.trycloudflare.com` ใน `development.py` แล้ว)
- **ผ่าน ngrok Static Domain (HTTPS ถาวร):**
  1. ติดตั้ง `ngrok`:
     ```powershell
     winget install --id Ngrok.Ngrok --exact
     ```
  2. สมัคร/เข้าสู่ระบบที่ [dashboard.ngrok.com](https://dashboard.ngrok.com/) แล้วผูก Authtoken (ทำครั้งเดียว):
     ```powershell
     ngrok config add-authtoken <YOUR_AUTHTOKEN>
     ```
  3. ใส่ชื่อ Static Domain ที่ได้จากเมนู *Domains* (และพอร์ตที่รัน Django หากไม่ใช่ `8002`) ลงในไฟล์ `.env`:
     ```ini
     NGROK_DOMAIN=your-domain.ngrok-free.dev
     NGROK_PORT=8002
     ```
  4. รันสคริปต์เปิด Django + ลิงก์ถาวรพร้อมกัน:
     ```powershell
     .\scripts\start_permanent_link.ps1
     ```
  5. เปิดใช้งานได้ทันทีที่ `https://<NGROK_DOMAIN>` (ต้องเปิดคอมพิวเตอร์และรันสคริปต์ทิ้งไว้ขณะใช้งาน)

### รันชุดทดสอบและตรวจสอบโค้ด

```bash
uv run ruff check .
uv run pytest -v
```

---

## โครงสร้างโปรเจกต์

```text
income-and-expenses-django/
├── config/                  # ตั้งค่า Django (base, development, production, test)
├── apps/
│   ├── accounts/            # สมัครสมาชิก, เข้าสู่ระบบ, ตั้งค่า และ seed ข้อมูลเริ่มต้น
│   ├── households/          # ครัวเรือน, สมาชิก, Invite Code และ Workspace Middleware
│   ├── transactions/        # รายรับ-รายจ่าย-โอน, Quick Add, งบประมาณ, รายการประจำ
│   └── analytics/           # แดชบอร์ด, กราฟ Chart.js และปฏิทินรายเดือน
├── templates/               # Django Templates + HTMX Partials
├── static/                  # CSS และ JS (Alpine.js Numpad Calculator, Chart.js)
├── tests/                   # ชุดทดสอบ pytest-django
├── .env.example             # ตัวอย่างไฟล์ตั้งค่า
└── pyproject.toml           # รายการแพ็กเกจ (จัดการด้วย uv)
```

---

## แก้ปัญหาที่พบบ่อย

| อาการ | สาเหตุและวิธีแก้ |
| :--- | :--- |
| `connection to server at "127.0.0.1", port 5432 failed` | PostgreSQL ยังไม่เปิดบริการ หรือใช้พอร์ตอื่น (เช่น `5433`) — ตรวจสอบ Services และแก้ `DB_PORT` ใน `.env` |
| `password authentication failed for user "expense_user"` | `DB_PASSWORD` ใน `.env` ไม่ตรงกับที่ตั้งใน PostgreSQL — ตรวจสอบและแก้ให้ตรงกัน |
| `DisallowedHost` | เข้าผ่าน IP หรือโดเมนที่ไม่อยู่ใน `ALLOWED_HOSTS` — เพิ่มโดเมน/IP ลงใน `config/settings/development.py` |
| `CSRF verification failed` เมื่อเข้าผ่าน HTTPS Proxy | ตรวจสอบว่าโดเมนอยู่ใน `CSRF_TRUSTED_ORIGINS` และตั้งค่า `SECURE_PROXY_SSL_HEADER` แล้ว |
| รหัสผ่านสั้นเกินไปตอนสมัครสมาชิก | ระบบตั้งขั้นต่ำไว้ที่ 4 ตัวอักษร สามารถปรับได้ที่ `AUTH_PASSWORD_VALIDATORS` ใน `config/settings/base.py` |
