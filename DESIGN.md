# SoundBoard — Design & Technical Spec

> โปรแกรม Sound Board สำหรับใช้เองบน Windows เขียนด้วย Python ทั้งหมด ติดตั้งด้วย `SoundBoard-Setup.exe`
> เอกสารนี้คือ "สเปกหลัก" สำหรับให้ Claude (VS Code) ใช้สร้างโปรแกรม
> UI mockup ดูได้ที่โฟลเดอร์ `design/` และ canvas ออนไลน์: https://claude.ai/artifact/RRpkjyLxCrrJDxYVHze66G

---

## 1. ความต้องการ (Requirements)

| # | ความต้องการ | สรุปวิธีทำ |
|---|---|---|
| R1 | เขียนด้วย Python ทั้งหมด | Python 3.11+, GUI = PySide6 |
| R2 | ติดตั้ง/ใช้บน Windows ด้วย `.exe` | PyInstaller (onedir) + Inno Setup → `SoundBoard-Setup.exe` |
| R3 | อ่านเสียงจากโฟลเดอร์ที่เลือก (1 โฟลเดอร์) | สแกนไฟล์ `.wav .mp3 .ogg .flac` ระดับบนสุดของโฟลเดอร์ + watchdog คอยอัปเดต |
| R4 | ยิงเสียงเข้าไมค์ที่ใช้อยู่ | ผสมเสียงแล้วส่งออก **VB-CABLE** (`CABLE Input`) → แอปอื่นเลือกไมค์ `CABLE Output` |
| R5 | ยิงเสียงที่ได้ยินจากหูฟังเข้าไมค์ | WASAPI loopback ของอุปกรณ์หูฟัง → ผสมเข้า mixer ของไมค์เสมือน |
| R6 | ปุ่มอัดเสียงพูด (ไมค์จริง) → ไฟล์ในโฟลเดอร์ที่เลือก | tap สตรีมไมค์จริง → เขียนไฟล์ |
| R7 | ปุ่มอัดเสียงจากหูฟัง → ไฟล์ในโฟลเดอร์ที่เลือก | tap สตรีม loopback → เขียนไฟล์ |
| R8 | ตัดช่วงเสียงในโปรแกรม | Trim dialog: waveform + เลือกช่วง + fade + normalize + บันทึก |
| R9 | ธีม Light/Dark + ปุ่มสลับ | QSS 2 ชุดจาก `design/theme.json`, ปุ่มบน header, จำค่าใน config |

### ค่าเริ่มต้นที่เลือกไว้ (เปลี่ยนได้ใน Settings)
- เล่นซ้อนได้หลายเสียงพร้อมกัน (option: ทีละเสียง = เล่นใหม่แล้วตัดเสียงเก่า)
- ไฟล์ที่อัด = **WAV 48 kHz 16-bit** (option: MP3 192 kbps ผ่าน `lameenc`, OGG ผ่าน soundfile)
- Trim: ปุ่ม "บันทึกเป็นไฟล์ใหม่" และ "บันทึกทับไฟล์เดิม" (ทับ = ถามยืนยัน + เก็บสำรองไว้ใน `.soundboard_backup/`)

---

## 2. ข้อจำกัดสำคัญของ Windows (อ่านก่อนเขียนโค้ด)

1. **Python สร้างอุปกรณ์ไมค์เองไม่ได้** (ต้องเป็น kernel driver) → ใช้ **VB-CABLE** (VB-Audio Virtual Cable, ฟรีสำหรับใช้ส่วนตัว)
   - โปรแกรมส่งเสียงออกไปที่ playback device `CABLE Input (VB-Audio Virtual Cable)`
   - ใน Discord / Zoom / OBS / เกม ผู้ใช้เลือก Input device = `CABLE Output (VB-Audio Virtual Cable)`
   - **ห้าม bundle ตัวติดตั้ง VB-CABLE ไปกับ installer** (license ไม่อนุญาต redistribute) → ถ้ายังไม่มี installer จะ **ดาวน์โหลด driver pack ทางการจาก vb-audio.com ตอนติดตั้ง** (ตรวจลายเซ็นดิจิทัลของ VB-Audio ก่อนรัน) แล้วเปิดตัวติดตั้ง VB-CABLE ด้วยสิทธิ์ admin ให้ผู้ใช้กด Install Driver; ถ้าล้มเหลว แอปยังแจ้งเตือน + ปุ่มเปิดหน้า https://vb-audio.com/Cable/
2. เพราะไมค์ในแอปปลายทางกลายเป็น CABLE Output → **ต้องผสมเสียงไมค์จริงเข้าไปด้วย** ไม่งั้นคนอื่นไม่ได้ยินเราพูด (สวิตช์ "ผสมเสียงพูดจริง")
3. **ปัญหาเสียงวน (feedback/echo)**: ถ้าเปิด "ส่งเสียงจากหูฟังเข้าไมค์" ระหว่างคุย Discord เสียงเพื่อนที่ออกหูฟังจะถูกส่งกลับไปหาเพื่อน และถ้าเปิด monitor ซาวด์ไว้ ซาวด์จะเข้าไมค์ซ้ำ 2 รอบ
   - กฎ: เมื่อเปิด `loopback_to_mic` → **ปิด `monitor_sfx` อัตโนมัติ** และแสดง banner เตือน (เปิดกลับได้เองถ้าผู้ใช้ต้องการ)
4. อุปกรณ์มีหลาย host API (MME / DirectSound / WASAPI / WDM-KS) ชื่อซ้ำกัน → **ใช้เฉพาะ WASAPI** (shared mode) และเก็บอุปกรณ์ใน config ด้วยชื่อ (ไม่ใช่ index เพราะ index เปลี่ยนได้)
5. Sample rate ของอุปกรณ์อาจไม่ตรงกัน (44.1k/48k) → ภายในใช้ **48 kHz float32 stereo** ทั้งหมด แล้ว resample ด้วย `soxr` ที่ขอบ
6. ต่างอุปกรณ์ต่างนาฬิกา (clock drift) → ใช้ ring buffer ระหว่างสตรีม พร้อมกลยุทธ์ drop/pad เมื่อ buffer สูง/ต่ำเกิน
7. แจ้งผู้ใช้ใน Settings: ถ้า Discord เปิด Krisp / noise suppression อาจกรองซาวด์ทิ้ง ควรปิด; Windows Privacy → Microphone ต้องอนุญาต desktop apps

---

## 3. Tech stack

| งาน | Library | หมายเหตุ |
|---|---|---|
| GUI | `PySide6` | QSS theme, QSystemTrayIcon |
| Audio I/O (ไมค์, ส่งออก CABLE, หูฟัง) | `sounddevice` (PortAudio) | ใช้ WASAPI host API |
| Loopback หูฟัง | `PyAudioWPatch` | `get_loopback_device_info_generator()` |
| อ่าน/เขียนไฟล์ | `soundfile` (libsndfile ≥1.1 รองรับ mp3) | |
| MP3 encode (option) | `lameenc` | |
| Resample | `soxr` | |
| คำนวณเสียง | `numpy` | |
| Waveform | custom `QWidget` + `QPainter` (min/max peaks) | ไม่ต้องใช้ pyqtgraph |
| Global hotkeys | `pynput` | |
| Watch โฟลเดอร์ | `watchdog` | |
| Build | `pyinstaller`, Inno Setup 6 | |
| Test | `pytest` | |

`requirements.txt`:
```
PySide6>=6.7
sounddevice>=0.4.7
PyAudioWPatch>=0.2.12
soundfile>=0.12
soxr>=0.3
numpy>=1.26
lameenc>=1.7
pynput>=1.7
watchdog>=4.0
pyinstaller>=6.6
pytest>=8
```

---

## 4. สถาปัตยกรรม

```
                         ┌──────────────── AudioEngine (thread แยกจาก GUI) ────────────────┐
 Real Mic ──InputStream──► mic_ring ──┬──────────────► [× mic_gain] ──┐                       │
 (sounddevice WASAPI)     │           └─► MicRecorder (ถ้ากำลังอัด)    │                       │
                          │                                           ▼                       │
 Headphones loopback ─────► loop_ring ─┬─► [× loop_gain if loopback_to_mic] ─► MIX_MIC ─► soft-clip ─► OutputStream ─► CABLE Input ─► (แอปอื่นเห็นเป็นไมค์ CABLE Output)
 (PyAudioWPatch)          │            └─► LoopRecorder (ถ้ากำลังอัด)          ▲                       │
                          │                                                    │                       │
 Sound pads (Voices) ─────► voice mixer ──[× sfx_gain if sfx_to_mic]───────────┘                       │
                          │              └─[× monitor_gain if monitor_sfx]─► OutputStream ─► Headphones │
                          └─────────────────────────────────────────────────────────────────────────────┘
 GUI ──(command queue)──► Engine        Engine ──(Qt signal / poll 30 Hz)──► GUI (progress, levels, rec time)
```

### 4.1 Streams
- **mic_in**: `sd.InputStream` บนไมค์จริง (WASAPI) → push เข้า `mic_ring`
- **loop_in**: PyAudioWPatch stream บน loopback ของหูฟังที่เลือก → resample → `loop_ring`
- **cable_out**: `sd.OutputStream` บน `CABLE Input` → callback ดึง mic + loop + voices มาผสม
- **monitor_out**: `sd.OutputStream` บนหูฟัง → เล่นเฉพาะ voices (ให้เราได้ยินซาวด์)
- blocksize 480 frames (10 ms ที่ 48 kHz), ring buffer เป้าหมาย 2–4 block

### 4.2 Voices (เสียงที่กำลังเล่น)
- ไฟล์ถูก decode ทั้งไฟล์เป็น `np.ndarray float32 (N, 2)` 48 kHz และ cache ไว้ (LRU, จำกัด ~500 MB)
- `Voice` มี cursor แยกต่อ sink (`cable`, `monitor`) เพราะสองสตรีมนาฬิกาไม่ตรงกัน
- คำสั่ง: `play(sound_id)`, `stop(sound_id)`, `stop_all()`; กดปุ่มเดิมขณะเล่น = หยุด
- โหมด "ทีละเสียง": play ใหม่ → stop_all ก่อน

### 4.3 Mixer
- `out = mic*mic_gain*[mix_mic] + loop*loop_gain*[loopback_to_mic] + voices*sfx_gain*[sfx_to_mic]`
- master limiter แบบง่าย: `np.tanh` soft clip หรือ peak limiter
- คำนวณ peak level ต่อช่องให้ GUI แสดง meter (option)

### 4.4 Recorder
- `Recorder(source='mic'|'loop')` รับ block จาก ring tap ผ่าน `queue.Queue` → writer thread เขียนด้วย `soundfile.SoundFile`
- ชื่อไฟล์: `mic_YYYY-MM-DD_HHMMSS.wav` / `loopback_YYYY-MM-DD_HHMMSS.wav` ใน **โฟลเดอร์ที่เลือก**
- อัดทั้งสองแบบพร้อมกันได้
- เมื่อหยุด → ไฟล์ปรากฏเป็น pad ใหม่ (ผ่าน watchdog หรือ refresh ตรง) พร้อมป้าย "อัดจากไมค์"/"อัดจากหูฟัง"
- MP3: เขียน WAV ชั่วคราวก่อน แล้ว encode ด้วย lameenc ตอนหยุด

### 4.5 Device detection
- `devices.py`: list อุปกรณ์ WASAPI แยก input/output, หา `CABLE Input` อัตโนมัติ (ชื่อขึ้นต้น "CABLE Input")
- เปลี่ยนอุปกรณ์ / อุปกรณ์หลุด → restart stream ที่เกี่ยวข้อง, แสดงสถานะแดงที่ footer

---

## 5. โครงสร้างโปรเจกต์

```
SoundBoard/
├─ CLAUDE.md
├─ DESIGN.md                ← ไฟล์นี้
├─ design/                  ← UI mockup (อ้างอิงเลย์เอาต์/สี/ข้อความ)
│  ├─ Main.dc.html
│  ├─ Trim.dc.html
│  ├─ Settings.dc.html
│  └─ theme.json            ← design tokens Light/Dark
├─ requirements.txt
├─ src/soundboard/
│  ├─ __main__.py           ← entry: python -m soundboard
│  ├─ app.py                ← สร้าง QApplication, โหลด config, theme, engine
│  ├─ config.py             ← %APPDATA%\SoundBoard\config.json (dataclass + load/save)
│  ├─ library.py            ← สแกนโฟลเดอร์, metadata (ชื่อ, ความยาว, ประเภท), watchdog
│  ├─ hotkeys.py            ← pynput global hotkeys → Qt signal
│  ├─ audio/
│  │  ├─ devices.py
│  │  ├─ engine.py          ← AudioEngine: streams, mixer, command queue
│  │  ├─ voice.py
│  │  ├─ ringbuffer.py
│  │  ├─ loopback.py        ← PyAudioWPatch wrapper
│  │  ├─ recorder.py
│  │  ├─ fileio.py          ← load/decode/resample/cache, save
│  │  └─ dsp.py             ← trim, fade, normalize, peaks สำหรับ waveform
│  └─ ui/
│     ├─ theme.py           ← สร้าง QSS จาก theme.json
│     ├─ main_window.py
│     ├─ widgets/
│     │  ├─ sound_pad.py
│     │  ├─ toggle_switch.py
│     │  ├─ routing_panel.py
│     │  ├─ record_panel.py
│     │  └─ waveform_view.py
│     ├─ trim_dialog.py
│     └─ settings_dialog.py
├─ assets/
│  ├─ app.ico
│  ├─ icons/*.svg           ← stroke icons (currentColor) ตาม mockup
│  └─ fonts/                ← IBM Plex Sans Thai, JetBrains Mono (OFL)
├─ build/
│  ├─ soundboard.spec       ← PyInstaller
│  ├─ installer.iss         ← Inno Setup
│  └─ build.ps1             ← สร้าง exe + installer คำสั่งเดียว
└─ tests/
   ├─ test_dsp.py
   ├─ test_ringbuffer.py
   ├─ test_library.py
   └─ test_config.py
```

---

## 6. UI Spec (ดู `design/*.dc.html` ประกอบ)

> ไฟล์ `.dc.html` เป็นซอร์สของ mockup (HTML + inline style) ใช้อ่านเลย์เอาต์ ขนาด สี และข้อความ
> ไม่ต้องแปลงเป็นเว็บ ให้สร้างด้วย PySide6 widgets ให้หน้าตาใกล้เคียง

### 6.1 Main window (`design/Main.dc.html`) — ขนาดเริ่มต้น 1280×820, ปรับขนาดได้
**Header** (สูง ~68px, พื้น `panel`, เส้นล่าง `border`)
- โลโก้สี่เหลี่ยมมุมมน 34px สี `accent` + ไอคอนคลื่นเสียง + ชื่อ "SoundBoard"
- กล่องโฟลเดอร์: ไอคอนโฟลเดอร์, "โฟลเดอร์:", path (ฟอนต์ mono, ตัดด้วย …), ปุ่ม "เปลี่ยนโฟลเดอร์…" (QFileDialog.getExistingDirectory)
- ช่องค้นหา "ค้นหาเสียง…" (filter pads แบบ real-time)
- ปุ่มสลับธีม (ไอคอนพระจันทร์/พระอาทิตย์ + "Dark"/"Light")
- ปุ่มเฟือง → เปิด Settings

**Sound grid** (ซ้าย, กินพื้นที่ส่วนใหญ่)
- หัวข้อ "เสียงในโฟลเดอร์ · N ไฟล์ (wav, mp3, ogg, flac)" + hint "คลิกเพื่อเล่น · คลิกขวา = เปลี่ยนชื่อ / ตั้งปุ่มลัด / ลบ"
- Grid auto-fill, การ์ดกว้างขั้นต่ำ 190px, gap 12, การ์ดมุมโค้ง 12
- การ์ด (pad): ป้ายประเภท (ไฟล์ / อัดจากไมค์ / อัดจากหูฟัง — ป้ายอัดใช้สี `rec`), ปุ่มลัด (F1…), ชื่อเสียง, ปุ่มเล่นกลม 40px (▶ / ■), ความยาว (mono), ปุ่มกรรไกร → Trim dialog, แถบ progress 3px ล่างสุดสี `accent`
- สถานะกำลังเล่น: พื้น `accentSoft`, ขอบ `accent`, ปุ่มเล่นสี `accent`
- คลิกขวา: เปลี่ยนชื่อ (rename ไฟล์จริง), ตั้งปุ่มลัด, ตัดเสียง, เปิดใน Explorer, ลบ (ส่งไป Recycle Bin ด้วย `send2trash` หรือ `QFile.moveToTrash`)
- ลากไฟล์เสียงจาก Explorer มาวาง = copy เข้าโฟลเดอร์

**แผงขวา** (กว้าง 320–380px)
- กล่อง "ส่งเสียงเข้าไมค์ (ROUTING)" — toggle switch 4 ตัว:
  1. `sfx_to_mic` ยิงซาวด์เข้าไมค์ — เสียงจาก pad ส่งเข้า Virtual Mic (default ON)
  2. `mix_mic` ผสมเสียงพูดจริง — ไมค์จริงผ่านไปด้วย (default ON)
  3. `loopback_to_mic` ส่งเสียงจากหูฟังเข้าไมค์ — สิ่งที่กำลังได้ยิน (default OFF, ดูกฎ feedback §2.3)
  4. `monitor_sfx` ให้ฉันได้ยินซาวด์ด้วย — เล่นออกหูฟังของเรา (default ON)
  - slider "ระดับเข้าไมค์" (sfx_gain) และ "ระดับหูฟัง" (monitor_gain), แสดง %
- กล่อง "อัดเสียง (บันทึกลงโฟลเดอร์ที่เลือก)" — ปุ่มใหญ่ 2 ปุ่ม (สูง ≥60):
  - "อัดเสียงไมค์ / เสียงที่เราพูด" และ "อัดเสียงจากหูฟัง / เสียงที่ได้ยินตอนนี้"
  - ขณะอัด: พื้น `recSoft`, ขอบ `rec`, จุดแดงเปลี่ยนเป็นสี่เหลี่ยม, ข้อความ "หยุดอัด · …" + "กำลังอัด… คลิกเพื่อหยุดและบันทึก", ตัวนับเวลา mm:ss สี `rec`
  - บรรทัดล่าง: ชื่อไฟล์ที่จะได้ (ตัวอย่าง)

**Footer**
- ปุ่มแดง "หยุดทั้งหมด  Esc"
- "กำลังเล่น: <ชื่อ>"
- สถานะไมค์เสมือน: จุดเขียว `live` + "Virtual Mic: CABLE Input (VB-Audio) · เชื่อมต่อแล้ว" (ไม่พบ = จุดแดง + "ไม่พบ VB-CABLE · ติดตั้ง")

### 6.2 Trim dialog (`design/Trim.dc.html`) — 960×620, modal
- Header: ไอคอนกรรไกร, "ตัดเสียง — <ไฟล์>", ข้อมูล (ความยาว, sample rate, ช่อง), ปุ่มธีม, ปุ่มปิด
- Waveform 210px: แท่ง min/max peaks; ช่วงที่เลือกสี `accent` นอกช่วงสีเทา; พื้นที่เลือกมีพื้นโปร่ง + ขอบ `accent` 2px + handle สี่เหลี่ยมด้านบนสำหรับลาก; เส้น playhead
- ไม้บรรทัดเวลาใต้ waveform
- ช่องกรอก "เริ่ม" / "จบ" (รูปแบบ `m:ss.cc`) sync กับ handle, "ความยาว x.xx s"
- ปุ่ม "เล่นช่วงที่เลือก" (เล่นออก monitor เท่านั้น ไม่เข้าไมค์), ซูม − / + (ล้อเมาส์ + Ctrl ก็ได้)
- ตัวเลือก: Fade in (ms), Fade out (ms), Normalize ความดัง (peak −1 dBFS)
- คีย์ลัด: Space เล่น/หยุด, I/O ตั้งจุดเริ่ม/จบที่ playhead
- ปุ่ม: ยกเลิก / บันทึกเป็นไฟล์ใหม่ (`<ชื่อ>_trim.wav`, ไม่ซ้ำ) / บันทึกทับไฟล์เดิม (ยืนยัน + backup, เขียน temp แล้ว `os.replace`)

### 6.3 Settings dialog (`design/Settings.dc.html`) — 960×720
- ซ้าย: dropdown 3 ตัว + สถานะ + คำอธิบาย
  - ไมค์จริง (เสียงพูดของเรา)
  - หูฟัง / ลำโพง (สิ่งที่เราได้ยิน) — ใช้เป็น monitor output และ loopback source
  - ไมค์เสมือน (ปลายทางส่งเสียง) — default = อุปกรณ์ที่ชื่อขึ้นต้น "CABLE Input"
- ขวา: กล่องอธิบาย 3 ขั้นตอน (ติดตั้ง VB-CABLE → โปรแกรมผสมเสียงส่งไป CABLE Input → แอปอื่นเลือก CABLE Output) + ปุ่ม "ทดสอบเสียงเข้าไมค์" (เล่น tone สั้นๆ เข้า CABLE)
- ล่าง: รูปแบบไฟล์ที่อัด, เล่นซ้อน (หลายเสียง / ทีละเสียง), checkbox: ปุ่มลัดทำงานแม้ไม่อยู่หน้าสุด, เปิดพร้อม Windows (registry `HKCU\...\Run`), ปิดแล้วย่อไป System Tray
- ปุ่ม ยกเลิก / บันทึก

### 6.4 Theme (`design/theme.json`)
- โทนสี: กราไฟต์ + ส้ม (accent) + เขียว (live) + แดง (rec)
- ฟอนต์: **IBM Plex Sans Thai** (UI), **JetBrains Mono** (เวลา, path, ปุ่มลัด) — bundle ใน `assets/fonts` และโหลดด้วย `QFontDatabase.addApplicationFont`
- มุมโค้ง: การ์ด 12, กล่อง 14, ปุ่ม 8–10, pill 99
- ไอคอน: stroke SVG 2px ใช้ `currentColor` → ระบายสีตามธีมตอนโหลด
- `theme.py` อ่าน `theme.json` แล้ว format QSS template, สลับธีมด้วย `app.setStyleSheet()` ทันทีไม่ต้อง restart

---

## 7. Config (`%APPDATA%\SoundBoard\config.json`)

```json
{
  "folder": "D:\\Sounds\\MyBoard",
  "theme": "dark",
  "devices": { "mic": "Microphone (Realtek ...)", "headphones": "Headphones (USB ...)", "cable": "CABLE Input (VB-Audio Virtual Cable)" },
  "routing": { "sfx_to_mic": true, "mix_mic": true, "loopback_to_mic": false, "monitor_sfx": true },
  "gains": { "sfx": 0.72, "monitor": 0.45, "mic": 1.0, "loop": 0.8 },
  "playback_mode": "multi",
  "record_format": "wav",
  "hotkeys": { "Airhorn.wav": "F1", "__stop_all__": "Esc" },
  "global_hotkeys": true,
  "start_with_windows": false,
  "minimize_to_tray": true,
  "window": { "w": 1280, "h": 820 }
}
```
- ปุ่มลัด default: ไฟล์ 12 ไฟล์แรกได้ F1–F12 ถ้ายังไม่ได้ตั้ง; ผูกด้วยชื่อไฟล์ (rename แล้วอัปเดต key)

---

## 8. Build & Installer

`build/build.ps1`:
1. `pyinstaller build/soundboard.spec --noconfirm` → `dist/SoundBoard/SoundBoard.exe` (onedir, windowed, icon, รวม `assets/` + `design/theme.json`)
2. `ISCC build/installer.iss` → `dist/SoundBoard-Setup.exe`

`installer.iss`:
- ติดตั้งไป `{autopf}\SoundBoard`, Start Menu shortcut, Desktop shortcut (option), uninstaller
- ตรวจ VB-CABLE (เช็กชื่ออุปกรณ์ผ่าน registry `HKLM\SOFTWARE\...\MMDevices\Audio\Render`) → ถ้าไม่พบ มี task "ติดตั้ง VB-CABLE" (ติ๊กไว้) ที่ดาวน์โหลด `VBCABLE_Driver_Pack46.zip` (สำรอง Pack45) จาก vb-audio.com, แตกไฟล์, ตรวจ Authenticode (signer "BUREL VINCENT") แล้วรัน `VBCABLE_Setup_x64.exe` แบบ runas และแนะนำให้รีสตาร์ท · โหมด `/SILENT` (อัพเดทในแอป) ข้ามขั้นนี้
- ไม่ต้องขอสิทธิ์ admin ถ้าติดตั้งแบบ per-user (`PrivilegesRequired=lowest`, `{localappdata}\Programs`)

---

## 9. ลำดับการพัฒนา (Milestones)

| M | งาน | เสร็จเมื่อ |
|---|---|---|
| M1 | โครง UI + ธีม Light/Dark + เลือกโฟลเดอร์ + แสดง pads | สลับธีมได้ทันที, pads ตรงกับไฟล์ในโฟลเดอร์, ค้นหาได้, จำค่าใน config |
| M2 | AudioEngine: เล่น pad ออกหูฟัง (monitor) | กดเล่น/หยุด/หยุดทั้งหมด, progress bar, เล่นซ้อนได้ |
| M3 | ส่งเข้า CABLE + ผสมไมค์จริง | ใน Discord เลือก CABLE Output แล้วได้ยินทั้งเสียงพูดและซาวด์, latency < 50 ms |
| M4 | Loopback หูฟัง → ไมค์ + กฎ feedback | เปิด YouTube แล้วอีกฝั่งได้ยิน; เปิด loopback แล้ว monitor ปิดเอง + เตือน |
| M5 | Recorder ไมค์ / หูฟัง | ได้ไฟล์ในโฟลเดอร์ ชื่อถูก, pad ใหม่โผล่พร้อมป้าย, อัดพร้อมกันได้ |
| M6 | Trim dialog | ลากเลือกช่วง, เล่นช่วง, fade/normalize, บันทึกใหม่/ทับ (มี backup) |
| M7 | Settings + hotkeys + tray + start with Windows | เปลี่ยนอุปกรณ์แล้ว stream restart ถูก, F1… ใช้ได้แม้อยู่ในเกม |
| M8 | Build exe + installer | ติดตั้งบนเครื่องสะอาดได้, เปิดครั้งแรกแนะนำ VB-CABLE ถ้าไม่มี |

---

## 10. Testing & Edge cases
- Unit test: `dsp.trim/fade/normalize/peaks`, ring buffer overflow/underflow, config load/save/migrate, library scan (ไฟล์เสีย, นามสกุลตัวใหญ่, ชื่อไทย)
- ไฟล์เสีย/รูปแบบไม่รองรับ → pad สีเทา + tooltip error, ไม่ crash
- โฟลเดอร์ถูกลบ/ย้าย → แจ้งและให้เลือกใหม่
- ถอดหูฟัง/ไมค์ระหว่างใช้ → footer สถานะแดง, retry ทุก 2 วินาที
- Audio callback ห้าม allocate หนัก/ห้ามแตะ Qt; สื่อสารผ่าน queue/atomic เท่านั้น
- ชื่อไฟล์ภาษาไทย/ช่องว่าง ต้องใช้ได้ทุกจุด (pathlib, UTF-8)
- ปิดโปรแกรมระหว่างอัด → ปิดไฟล์ให้สมบูรณ์ก่อนออก
