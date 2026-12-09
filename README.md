# SoundBoard

โปรแกรม Sound Board สำหรับ **Windows 11** เขียนด้วย Python (PySide6) — กดเล่นเสียงจากโฟลเดอร์, ยิงเสียงเข้าไมค์ (ผ่าน VB-CABLE), ส่งเสียงที่ได้ยินจากหูฟังเข้าไมค์, อัดเสียงไมค์/หูฟัง และตัดเสียงในตัว

สเปกทั้งหมดอยู่ใน [DESIGN.md](DESIGN.md) · mockup อยู่ใน [design/](design/)

## ดาวน์โหลด
ไปที่ [Releases](https://github.com/MarkKrisadakorn/Sound-Board/releases/latest) → ดาวน์โหลด **SoundBoard-Setup.exe** → ดับเบิลคลิกติดตั้ง
ตัวติดตั้งลงทุกอย่างให้ (ตัวโปรแกรม + ไมค์เสมือน VB-CABLE) ไม่ต้องลง Python หรือโปรแกรมอื่นเพิ่ม

## สิ่งที่ต้องมี
- Windows 11 (64-bit)
- **VB-CABLE** (ไมค์เสมือน ฟรี) — ตัวติดตั้ง `SoundBoard-Setup.exe` ดาวน์โหลดจาก vb-audio.com และติดตั้งให้อัตโนมัติ
  (กด “Yes” ที่หน้าต่างขอสิทธิ์ แล้วกด “Install Driver” จากนั้นรีสตาร์ทเครื่อง)
  ในแอปปลายทาง (Discord / Zoom / OBS / เกม) ให้เลือกไมค์เป็น `CABLE Output`
  (ไม่มี VB-CABLE ก็ยังเล่นซาวด์ออกหูฟังและอัดเสียงได้)

## รันจากซอร์ส
```powershell
pip install -r requirements.txt
pip install -e .
python -m soundboard
```

## ทดสอบ
```powershell
python -m pytest
```

## สร้างตัวติดตั้ง
ต้องมี [Inno Setup 6](https://jrsoftware.org/isdl.php) (`winget install JRSoftware.InnoSetup`)
```powershell
powershell -ExecutionPolicy Bypass -File build\build.ps1
```
ผลลัพธ์: `dist\SoundBoard\SoundBoard.exe` และ `dist\SoundBoard-Setup.exe` (ติดตั้งแบบ per-user ไม่ต้องใช้สิทธิ์ admin)

## อัพเดทโปรแกรม
ปุ่ม **ตรวจหาอัพเดท** (ไอคอนลูกศรลง ข้างปุ่มเฟือง) ตรวจเวอร์ชันล่าสุดจาก GitHub Releases ของ repo นี้
ถ้ามีเวอร์ชันใหม่ ปุ่มจะเป็นสีส้ม → กด **อัพเดทเลย** โปรแกรมจะดาวน์โหลด `SoundBoard-Setup.exe` (ตรวจ SHA-256),
ติดตั้งทับ แล้วเปิดใหม่เอง (ค่าตั้งและไฟล์เสียงยังอยู่ครบ) · ปิดการตรวจอัตโนมัติตอนเปิดโปรแกรมได้ในหน้าตั้งค่า

**ออกเวอร์ชันใหม่ (สำหรับผู้พัฒนา):**
1. แก้เลขเวอร์ชันใน `src/soundboard/__init__.py` เช่น `__version__ = "1.0.1"` แล้ว commit
2. `git tag v1.0.1` และ `git push origin main --tags`
3. GitHub Actions (`.github/workflows/release.yml`) จะ build ตัวติดตั้งและสร้าง Release ให้อัตโนมัติ —
   เครื่องที่ติดตั้งไว้จะเห็นอัพเดททันที

## การใช้งานย่อ
| ทำอะไร | วิธี |
|---|---|
| เล่น / หยุดเสียง | คลิกการ์ด หรือปุ่มลัด (F1–F12 ตั้งให้อัตโนมัติ) · กดซ้ำ = หยุด |
| หยุดทั้งหมด | ปุ่มแดงด้านล่าง หรือ `Esc` |
| เปลี่ยนชื่อ / ตั้งปุ่มลัด / ลบ | คลิกขวาที่การ์ด |
| ปรับระดับเสียงแต่ละเสียง (บันทึกถาวร) | คลิกขวาที่การ์ด → ปรับระดับเสียง… (0–200%) · การ์ดที่ไม่ใช่ 100% จะมีป้ายบอกระดับ |
| เพิ่มไฟล์ | ลากไฟล์เสียงจาก Explorer มาวาง |
| ตัดเสียง | ปุ่มกรรไกร → ลากเลือกช่วง, Space เล่น, I/O ตั้งจุด, Ctrl+ล้อเมาส์ ซูม |
| อัดเสียง | ปุ่ม “อัดเสียงไมค์” / “อัดเสียงจากหูฟัง” (อัดพร้อมกันได้) → ไฟล์ลงโฟลเดอร์ที่เลือก |

> เปิด “ส่งเสียงจากหูฟังเข้าไมค์” แล้ว โปรแกรมจะปิด “ให้ฉันได้ยินซาวด์” ให้อัตโนมัติเพื่อกันเสียงซ้ำ/เสียงวน
> ถ้า Discord เปิด Krisp / Noise Suppression อาจกรองซาวด์ทิ้ง ควรปิด

ค่าตั้งเก็บที่ `%APPDATA%\SoundBoard\config.json`
ฟอนต์ IBM Plex Sans Thai และ JetBrains Mono ใช้สัญญาอนุญาต SIL OFL (ดู `assets/fonts/`)
