from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QTextBrowser, QVBoxLayout, QWidget,
)

from .. import __version__, updater
from . import theme


class UpdateChecker(QObject):
    """Runs updater.fetch_latest() off the GUI thread."""

    finished = Signal(object, str)  # ReleaseInfo | None, error message

    def __init__(self, parent=None):
        super().__init__(parent)
        self.busy = False

    def start(self) -> None:
        if self.busy:
            return
        self.busy = True

        def run():
            try:
                info, err = updater.fetch_latest(), ""
            except updater.UpdateError as exc:
                info, err = None, str(exc)
            except Exception as exc:  # never let a network oddity crash the app
                info, err = None, f"ตรวจอัพเดทไม่สำเร็จ: {exc}"
            self.busy = False
            self.finished.emit(info, err)

        threading.Thread(target=run, name="update-check", daemon=True).start()


class _Downloader(QObject):
    progress = Signal(int, int)
    done = Signal(object, str)  # Path | None, error

    def __init__(self, info: updater.ReleaseInfo):
        super().__init__()
        self.info = info
        self.cancel = threading.Event()

    def start(self) -> None:
        def run():
            try:
                path = updater.download(self.info, lambda d, t: self.progress.emit(d, t), self.cancel)
                self.done.emit(path, "")
            except updater.UpdateError as exc:
                self.done.emit(None, str(exc))
            except Exception as exc:
                self.done.emit(None, f"ดาวน์โหลดไม่สำเร็จ: {exc}")

        threading.Thread(target=run, name="update-download", daemon=True).start()


class UpdateDialog(QDialog):
    """"ตรวจหาอัพเดท" → shows result; "อัพเดทเลย" downloads + runs the installer."""

    install_requested = Signal(object)  # Path of the downloaded installer

    def __init__(self, checker: UpdateChecker, parent=None, cached: tuple | None = None):
        super().__init__(parent)
        self.checker = checker
        self.info: updater.ReleaseInfo | None = None
        self._dl: _Downloader | None = None
        self.setWindowTitle("อัพเดทโปรแกรม")
        self.setMinimumSize(520, 380)
        self.resize(560, 420)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        body = QWidget(objectName="DialogBody")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(20, 20, 20, 20)
        bl.setSpacing(12)
        head = QHBoxLayout()
        self.icon = QLabel()
        head.addWidget(self.icon)
        self.title = QLabel(objectName="DialogTitle")
        head.addWidget(self.title, 1)
        bl.addLayout(head)
        self.current = QLabel(f"เวอร์ชันที่ใช้อยู่: {__version__}", objectName="Muted")
        bl.addWidget(self.current)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.RichText)
        self.message.setOpenExternalLinks(True)
        bl.addWidget(self.message)

        self.notes = QTextBrowser()
        self.notes.setOpenExternalLinks(True)
        self.notes.setObjectName("Notes")
        bl.addWidget(self.notes, 1)

        self.bar = QProgressBar()
        self.bar.setTextVisible(True)
        self.bar.setFixedHeight(18)
        bl.addWidget(self.bar)
        root.addWidget(body, 1)

        foot = QFrame(objectName="DialogFooter")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(20, 14, 20, 14)
        fl.setSpacing(10)
        fl.addStretch(1)
        self.close_btn = QPushButton("ปิด", objectName="Ghost")
        self.close_btn.clicked.connect(self.reject)
        self.check_btn = QPushButton("ตรวจหาอัพเดท", objectName="Outline")
        self.check_btn.clicked.connect(self.check)
        self.update_btn = QPushButton("อัพเดทเลย", objectName="Primary")
        self.update_btn.clicked.connect(self.start_update)
        for b in (self.close_btn, self.check_btn, self.update_btn):
            b.setCursor(Qt.PointingHandCursor)
            b.setAutoDefault(False)
            fl.addWidget(b)
        root.addWidget(foot)

        checker.finished.connect(self._on_checked)
        theme.manager().changed.connect(self._on_theme)
        self._on_theme()
        if cached is not None:
            self._on_checked(*cached)
        else:
            self.check()

    # ---------------------------------------------------------------- states
    def _on_theme(self, *_):
        self.icon.setPixmap(theme.pixmap("update", theme.manager().t["accent"], 20))

    def _set_state(self, title: str, message: str = "", notes: str = "", can_update: bool = False,
                   progress: bool = False, checking: bool = False) -> None:
        self.title.setText(title)
        self.message.setText(message)
        self.message.setVisible(bool(message))
        self.notes.setVisible(bool(notes))
        if notes:
            self.notes.setMarkdown(notes)
        self.bar.setVisible(progress or checking)
        if checking:
            self.bar.setRange(0, 0)
        self.update_btn.setVisible(can_update)
        self.update_btn.setEnabled(can_update)
        self.check_btn.setEnabled(not checking and not progress)

    def check(self) -> None:
        self._set_state("กำลังตรวจหาอัพเดท…", checking=True)
        self.checker.start()

    def _on_checked(self, info, err: str) -> None:
        if self._dl is not None:
            return
        self.info = info
        page = f'<a href="{updater.RELEASES_PAGE}" style="color:{theme.manager().t["accent"]}">หน้า Releases</a>'
        if err:
            self._set_state("ตรวจหาอัพเดทไม่สำเร็จ", err)
        elif info is None or not updater.is_newer(info.version):
            latest = f" (ล่าสุดบนเซิร์ฟเวอร์: {info.version})" if info else ""
            self._set_state("คุณใช้เวอร์ชันล่าสุดแล้ว", f"ไม่มีอัพเดทใหม่{latest}")
        elif not info.installable:
            self._set_state(f"มีเวอร์ชันใหม่ {info.version}",
                            f"แต่รุ่นนี้ยังไม่มีไฟล์ติดตั้ง ดูรายละเอียดที่ {page}", info.notes)
        elif not updater.can_self_update():
            self._set_state(f"มีเวอร์ชันใหม่ {info.version}",
                            "กำลังรันจากซอร์สโค้ด — อัพเดทด้วย <code>git pull</code> "
                            f"หรือดาวน์โหลดตัวติดตั้งจาก {page}", info.notes)
        else:
            size = f" · {info.asset_size / 1e6:.0f} MB" if info.asset_size else ""
            self._set_state(f"มีเวอร์ชันใหม่ {info.version}",
                            f"กด “อัพเดทเลย” เพื่อดาวน์โหลดและติดตั้ง{size} — โปรแกรมจะปิดแล้วเปิดใหม่เอง",
                            info.notes or "", can_update=True)

    # ---------------------------------------------------------------- update
    def start_update(self) -> None:
        if self.info is None or not self.info.installable:
            return
        self._dl = _Downloader(self.info)
        self._dl.progress.connect(self._on_progress)
        self._dl.done.connect(self._on_downloaded)
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self._set_state(f"กำลังดาวน์โหลดเวอร์ชัน {self.info.version}…", notes=self.info.notes, progress=True)
        self.close_btn.setText("ยกเลิก")
        self._dl.start()

    def _on_progress(self, done: int, total: int) -> None:
        if total > 0:
            self.bar.setRange(0, 100)
            self.bar.setValue(int(done * 100 / total))
            self.bar.setFormat(f"{done / 1e6:.1f} / {total / 1e6:.1f} MB")
        else:
            self.bar.setRange(0, 0)

    def _on_downloaded(self, path, err: str) -> None:
        self._dl = None
        self.close_btn.setText("ปิด")
        if err:
            self._set_state("อัพเดทไม่สำเร็จ", err, can_update=self.info is not None and self.info.installable)
            self.update_btn.setText("ลองอีกครั้ง")
            return
        self._set_state("กำลังติดตั้ง…", "ตัวติดตั้งจะปิดโปรแกรมนี้ อัพเดท แล้วเปิดให้ใหม่")
        self.install_requested.emit(path)
        self.accept()

    def reject(self) -> None:
        if self._dl is not None:
            self._dl.cancel.set()
            self._dl = None
        super().reject()


def open_releases_page() -> None:
    QDesktopServices.openUrl(QUrl(updater.RELEASES_PAGE))
