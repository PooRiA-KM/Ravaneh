from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import posixpath
from urllib.parse import urlsplit

from PySide6.QtCore import Qt, QTimer, QTime
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
    QSpinBox, QStackedWidget, QTextEdit, QTimeEdit, QVBoxLayout, QWidget,
)
from engine import listing, safe_error

POOL = ThreadPoolExecutor(max_workers=3)
RTL = Qt.LayoutDirection.RightToLeft
LTR = Qt.LayoutDirection.LeftToRight
ROLE = Qt.ItemDataRole.UserRole


def background(owner, function, done):
    future = POOL.submit(function)
    timer = QTimer(owner)
    def poll():
        if future.done():
            timer.stop()
            timer.deleteLater()
            try:
                value = future.result()
            except Exception as exc:
                done(None, exc)
            else:
                done(value, None)
    timer.timeout.connect(poll)
    timer.start(120)


def button(label, action, primary=False):
    b = QPushButton(label)
    b.setObjectName("primary" if primary else "secondary")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.clicked.connect(action)
    return b


def line(secret=False):
    field = QLineEdit()
    field.setLayoutDirection(LTR)
    field.setAlignment(Qt.AlignmentFlag.AlignLeft)
    if secret:
        field.setEchoMode(QLineEdit.EchoMode.Password)
    return field


def number(low, high, initial):
    box = QSpinBox()
    box.setRange(low, high)
    box.setValue(initial)
    return box


def actions(*widgets):
    row = QHBoxLayout()
    for widget in widgets:
        row.addWidget(widget)
    row.addStretch()
    return row


class RemoteDialog(QDialog):
    ports = {"SMB": 445, "FTP": 21, "FTPS": 21, "SFTP": 22}
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("فایل‌های راه دور")
        self.resize(550, 570)
        layout = QVBoxLayout(self)
        self.form = QFormLayout()
        layout.addLayout(self.form)
        self.kind = QComboBox()
        self.kind.addItems([*self.ports, "HTTPS", "HTTP"])
        self.host, self.user, self.password, self.domain = line(), line(), line(True), line()
        self.port = number(1, 65535, 445)
        for label, field in [("پروتکل", self.kind), ("میزبان", self.host), ("پورت", self.port),
                             ("نام کاربری", self.user), ("گذرواژه", self.password), ("دامین", self.domain)]:
            self.form.addRow(label, field)
        layout.addWidget(QLabel("مسیر فایل‌ها (هر مسیر در یک سطر)"))
        self.paths = QTextEdit()
        self.paths.setAcceptRichText(False)
        self.paths.setLayoutDirection(LTR)
        layout.addWidget(self.paths)
        self.browse = button("مرور پوشه", self.browse_folder)
        layout.addLayout(actions(self.browse, button("افزودن فایل‌ها", self.accept_paths, True)))
        self.kind.currentTextChanged.connect(self.change_kind)
        self.change_kind(self.kind.currentText())

    def change_kind(self, kind):
        for field in (self.host, self.port):
            self.form.setRowVisible(field, kind in self.ports)
        self.form.setRowVisible(self.domain, kind == "SMB")
        self.browse.setVisible(kind in self.ports)
        self.port.setValue(self.ports.get(kind, 443))
        self.paths.setPlaceholderText({"SMB": "share/folder/file.zip", "HTTP": "http://server/file.zip",
                                      "HTTPS": "https://server/file.zip"}.get(kind, "/folder/file.zip"))

    def source(self):
        return dict(kind=self.kind.currentText(), host=self.host.text().strip(), port=self.port.value(),
                    user=self.user.text().strip(), password=self.password.text(), domain=self.domain.text().strip())

    def browse_folder(self):
        from PySide6.QtWidgets import QInputDialog
        s = self.source()
        if not s["host"]:
            QMessageBox.warning(self, "میزبان", "نام یا نشانی میزبان را وارد کنید.")
            return
        path, ok = QInputDialog.getText(self, "مرور پوشه", "مسیر پوشه یا نام اشتراک شبکه", text="/" if s["kind"] != "SMB" else "")
        if not ok or not path.strip():
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("انتخاب فایل از سرور")
        dlg.resize(540, 420)
        layout = QVBoxLayout(dlg)
        title = QLabel()
        layout.addWidget(title)
        items = QListWidget()
        items.setLayoutDirection(LTR)
        items.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        layout.addWidget(items)
        def load(folder):
            s["path"] = folder
            items.clear()
            title.setText("در حال خواندن پوشه…")
            def ready(entries, error):
                if error:
                    title.setText(safe_error(error, [s["password"]]))
                    return
                title.setText(folder)
                for n, directory in entries:
                    item = QListWidgetItem(("[+] " if directory else "") + n)
                    item.setData(ROLE, (n, directory))
                    items.addItem(item)
            background(dlg, lambda: listing(dict(s)), ready)
        def enter(item):
            name, directory = item.data(ROLE)
            if directory:
                load(posixpath.join(s["path"], name))
        def select():
            selected = [posixpath.join(s["path"], i.data(ROLE)[0]) for i in items.selectedItems() if not i.data(ROLE)[1]]
            if selected:
                self.paths.setPlainText("\n".join(filter(None, [self.paths.toPlainText(), *selected])))
                dlg.accept()
        items.itemDoubleClicked.connect(enter)
        layout.addLayout(actions(button("افزودن انتخاب‌ها", select, True), button("بستن", dlg.reject)))
        load(path.strip().replace("\\", "/"))
        dlg.exec()

    def accept_paths(self):
        s = self.source()
        paths = list(dict.fromkeys(p.strip() for p in self.paths.toPlainText().splitlines() if p.strip()))
        if not paths or (s["kind"] in self.ports and not s["host"]):
            QMessageBox.warning(self, "اطلاعات ناقص", "مسیر فایل و میزبان مورد نیاز است.")
            return
        if s["kind"] in ("HTTP", "HTTPS"):
            for path in paths:
                u = urlsplit(path)
                if u.scheme != s["kind"].lower() or not u.hostname or u.username is not None:
                    QMessageBox.warning(self, "نشانی فایل", "نشانی کامل فایل را با پروتکل انتخاب‌شده وارد کنید. اطلاعات ورود را در فیلدهای جدا بنویسید.")
                    return
        self.sources = [dict(s, path=p) for p in paths]
        self.accept()


class PlanDialog(QDialog):
    def __init__(self, parent, plan=None, channels=None):
        super().__init__(parent)
        self.setWindowTitle("ویرایش برنامه" if plan else "برنامهٔ پشتیبان جدید")
        self.resize(610, 510)
        plan = plan or {}
        self.sources = list(plan.get("sources", []))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)
        title = QLabel(self.windowTitle())
        title.setObjectName("section")
        layout.addWidget(title)
        form = QFormLayout()
        self.name = QLineEdit(plan.get("name", ""))
        self.name.setPlaceholderText("مثلاً اسناد مالی")
        self.destination = QComboBox()
        for ident, title in (channels or {}).items():
            self.destination.addItem(f"{title}  ·  {ident}", ident)
        if not self.destination.count():
            self.destination.addItem("اولین کانالی که در تنظیمات ذخیره شود", None)
        if plan.get("channel"):
            self.destination.setCurrentIndex(self.destination.findData(plan["channel"]))
        self.mode = QComboBox()
        self.mode.addItems(["روزانه در ساعت مشخص", "تکرار در فاصلهٔ زمانی"])
        self.when = QStackedWidget()
        self.clock = QTimeEdit(QTime.fromString(plan.get("clock", "09:00"), "HH:mm"))
        self.clock.setDisplayFormat("HH:mm")
        self.minutes = number(1, 525600, plan.get("minutes", 60))
        self.minutes.setSuffix(" دقیقه")
        for w in (self.clock, self.minutes):
            self.when.addWidget(w)
        self.mode.currentIndexChanged.connect(self.when.setCurrentIndex)
        self.mode.setCurrentIndex(int(plan.get("mode") == "interval"))
        for label, w in [("نام برنامه", self.name), ("کانال مقصد", self.destination),
                         ("زمان‌بندی", self.mode), ("زمان اجرا", self.when)]:
            form.addRow(label, w)
        layout.addLayout(form)
        self.source_count = QLabel()
        self.source_count.setObjectName("section")
        layout.addWidget(self.source_count)
        self.files = QListWidget()
        self.files.setLayoutDirection(LTR)
        self.files.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        layout.addWidget(self.files)
        self.remove_files = button("حذف انتخاب‌ها", self.remove)
        self.files.itemSelectionChanged.connect(lambda: self.remove_files.setEnabled(bool(self.files.selectedItems())))
        layout.addLayout(actions(button("افزودن فایل محلی", self.local), button("افزودن منبع راه دور", self.remote),
                                 self.remove_files))
        layout.addLayout(actions(button("ذخیره برنامه", self.save, True), button("انصراف", self.reject)))
        self.refresh()

    def refresh(self):
        self.files.clear()
        self.remove_files.setEnabled(False)
        count = str(len(self.sources)).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
        self.source_count.setText(f"فایل‌های انتخاب‌شده   ·   {count}")
        for s in self.sources:
            prefix = s["kind"] + " · " + s.get("host", "") + "  " if s["kind"] != "local" else ""
            self.files.addItem(prefix + s["path"])

    def add(self, sources):
        for s in sources:
            if s not in self.sources:
                self.sources.append(s)
        self.refresh()

    def local(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "انتخاب فایل‌های پشتیبان")
        self.add([dict(kind="local", path=str(Path(p).absolute())) for p in paths])

    def remote(self):
        dlg = RemoteDialog(self)
        if dlg.exec():
            self.add(dlg.sources)

    def remove(self):
        for index in sorted((self.files.row(i) for i in self.files.selectedItems()), reverse=True):
            self.sources.pop(index)
        self.refresh()

    def save(self):
        if not self.name.text().strip() or not self.sources:
            QMessageBox.warning(self, "اطلاعات ناقص", "نام برنامه و دست‌کم یک فایل را انتخاب کنید.")
            return
        self.plan = dict(name=self.name.text().strip(), sources=self.sources, channel=self.destination.currentData(),
                         mode="interval" if self.mode.currentIndex() else "daily",
                         minutes=self.minutes.value(), clock=self.clock.time().toString("HH:mm"))
        self.accept()

