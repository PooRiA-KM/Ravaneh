import sys
import time
from datetime import datetime

from PySide6.QtCore import QLockFile, QLocale, QTimer, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QComboBox, QFormLayout, QFrame, QHBoxLayout,
    QHeaderView, QLabel, QMainWindow, QMessageBox, QPushButton, QStackedWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from engine import DATA, ROOT, Store, channel_title, deliver, next_time, safe_error, validate_settings
from forms import RTL, PlanDialog, actions, background, button, line, number


def fa(value):
    return str(value).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


def stamp(seconds):
    return fa(datetime.fromtimestamp(seconds).strftime("%Y/%m/%d   %H:%M"))


def label(text, style):
    w = QLabel(text)
    w.setObjectName(style)
    w.setTextFormat(Qt.TextFormat.PlainText)
    return w


def table(headers):
    w = QTableWidget(0, len(headers))
    w.setHorizontalHeaderLabels(headers)
    w.verticalHeader().hide()
    w.verticalHeader().setDefaultSectionSize(47)
    w.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    w.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    w.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    w.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    w.setShowGrid(False)
    w.setAlternatingRowColors(True)
    return w


def fill(w, rows):
    w.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            item = QTableWidgetItem(str(value))
            item.setToolTip(str(value))
            if value in ("ارسال شد", "فعال"):
                item.setForeground(QColor("#17734e"))
            elif value == "خطا":
                item.setForeground(QColor("#aa4040"))
            w.setItem(r, c, item)


class Window(QMainWindow):
    def __init__(self, store):
        super().__init__()
        self.store = store
        self.cfg = store.settings()
        self.running = False
        self.revision = 0
        self.setWindowTitle("روانه | پشتیبان‌گیری")
        self.resize(1060, 700)
        self.setMinimumSize(830, 585)
        root = QWidget()
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        rail = QFrame()
        rail.setObjectName("rail")
        rail.setFixedWidth(185)
        side = QVBoxLayout(rail)
        side.setContentsMargins(16, 32, 16, 22)
        side.addWidget(label("روانه", "brand"))
        side.addWidget(label("مرکز پشتیبان‌گیری", "railHint"))
        side.addSpacing(38)
        self.stack = QStackedWidget()
        group = QButtonGroup(self)
        for index, title in enumerate(["برنامه‌های پشتیبان", "وضعیت ارسال‌ها", "تنظیمات اتصال"]):
            nav = QPushButton(title)
            nav.setObjectName("nav")
            nav.setCheckable(True)
            nav.setChecked(index == 0)
            group.addButton(nav, index)
            side.addWidget(nav)
        group.idClicked.connect(self.stack.setCurrentIndex)
        side.addStretch()
        side.addWidget(label("RAVANEH", "wordmark"))
        outer.addWidget(rail)
        outer.addWidget(self.stack, 1)
        p = self.page("برنامه‌های پشتیبان", "فایل‌ها و زمان ارسال هر برنامه را تعیین کنید.")
        self.summary = label("", "banner")
        p.addWidget(self.summary)
        p.addLayout(actions(button("＋  برنامهٔ جدید", self.new_plan, True), button("ویرایش", self.edit),
                            button("ارسال اکنون", self.manual), button("توقف / ادامه", self.toggle),
                            button("حذف", self.remove)))
        self.plans = table(["نام برنامه", "فایل‌ها", "زمان‌بندی", "ارسال بعدی", "وضعیت"])
        self.plans.doubleClicked.connect(self.edit)
        p.addWidget(self.plans)
        self.empty = label("برای انتخاب فایل‌ها، «برنامهٔ جدید» را بزنید.", "hint")
        p.addWidget(self.empty)
        h = self.page("وضعیت ارسال‌ها", "نتیجهٔ هر فایل و پیام دریافتی از تلگرام")
        self.activity = label("", "banner")
        h.addWidget(self.activity)
        self.logs = table(["زمان", "برنامه", "فایل", "وضعیت", "جزئیات"])
        h.addWidget(self.logs)
        self.previous_logs = None
        self.settings_page()
        self.reload()
        self.refresh_logs()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)

    def page(self, title, subtitle):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(26, 24, 26, 24)
        layout.setSpacing(12)
        layout.addWidget(label(title, "title"))
        layout.addWidget(label(subtitle, "hint"))
        self.stack.addWidget(widget)
        return layout

    def settings_page(self):
        page = self.page("تنظیمات اتصال", "ربات و کانال مقصد را برای همهٔ برنامه‌ها تعیین کنید.")
        card = QFrame()
        card.setObjectName("card")
        page.addWidget(card)
        form = QFormLayout(card)
        form.setContentsMargins(20, 16, 20, 16)
        form.setVerticalSpacing(8)
        self.token, self.channel = line(True), line()
        self.channel.setPlaceholderText("-1001234567890")
        self.proxy = QComboBox()
        for title, key in [("اتصال مستقیم", ""), ("HTTP", "http"), ("SOCKS5", "socks5h")]:
            self.proxy.addItem(title, key)
        self.host, self.port, self.user, self.password = line(), number(1, 65535, 1080), line(), line(True)
        self.proxy.setCurrentIndex(max(0, self.proxy.findData(self.cfg.get("proxy", ""))))
        self.port.setValue(self.cfg.get("port", 1080))
        for key in ("token", "channel", "host", "user", "password"):
            getattr(self, key).setText(self.cfg.get(key, ""))
        self.channel_name = label(self.cfg.get("title", "نام کانال پس از وارد کردن شناسه نمایش داده می‌شود."), "hint")
        self.channel_name.setWordWrap(True)
        for title, widget in [("توکن ربات", self.token), ("شناسهٔ عددی کانال", self.channel),
                              ("نام کانال", self.channel_name), ("پروکسی تلگرام", self.proxy),
                              ("میزبان پروکسی", self.host), ("پورت", self.port),
                              ("نام کاربری پروکسی", self.user), ("گذرواژهٔ پروکسی", self.password)]:
            form.addRow(title, widget)
        def proxy_fields():
            for field in (self.host, self.port, self.user, self.password):
                form.setRowVisible(field, bool(self.proxy.currentData()))
        proxy_fields()
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.timeout.connect(self.lookup)
        for field in (self.token, self.channel, self.host, self.user, self.password):
            field.textChanged.connect(self.changed)
        self.proxy.currentIndexChanged.connect(proxy_fields)
        self.proxy.currentIndexChanged.connect(self.changed)
        self.port.valueChanged.connect(self.changed)
        self.verified = self.cfg.copy() if self.cfg.get("title") else {}
        page.addLayout(actions(button("ذخیره تنظیمات", self.save_settings, True), button("بررسی اتصال", self.lookup)))
        page.addStretch()

    def config(self):
        return dict(token=self.token.text().strip(), channel=self.channel.text().strip(),
                    proxy=self.proxy.currentData(), host=self.host.text().strip(), port=self.port.value(),
                    user=self.user.text(), password=self.password.text())

    def changed(self):
        self.revision += 1
        self.verified = {}
        self.channel_name.setText("در انتظار بررسی شناسه…")
        self.debounce.start(800)

    def lookup(self, checked=False, save=False):
        self.debounce.stop()
        cfg = self.config()
        try:
            validate_settings(cfg)
        except ValueError as exc:
            self.channel_name.setText(str(exc))
            return
        revision = self.revision
        self.channel_name.setText("در حال دریافت نام کانال…")
        def done(title, error):
            if revision != self.revision:
                return
            if error:
                self.channel_name.setText(safe_error(error, [cfg["token"], cfg["password"]]))
            else:
                cfg["title"] = title
                self.verified = cfg
                self.channel_name.setText(title)
                if save:
                    self.persist(cfg)
        background(self, lambda: channel_title(cfg), done)

    def persist(self, cfg):
        self.store.save_settings(cfg)
        self.cfg = cfg
        self.reload()
        self.statusBar().showMessage("تنظیمات اتصال ذخیره شد.", 5000)

    def save_settings(self):
        if self.verified:
            self.persist(self.verified)
        else:
            self.lookup(save=True)

    def reload(self):
        index = self.plans.currentRow()
        self.rows = self.store.plans()
        rows = []
        for ident, plan, due, active in self.rows:
            schedule = ("هر " + fa(plan["minutes"]) + " دقیقه" if plan["mode"] == "interval"
                        else "روزانه " + fa(plan["clock"]))
            rows.append((plan["name"], fa(len(plan["sources"])), schedule, stamp(due) if active else "—",
                         "فعال" if active else "متوقف"))
        fill(self.plans, rows)
        if rows:
            self.plans.selectRow(min(max(0, index), len(rows)-1))
        self.empty.setVisible(not rows)
        target = self.cfg.get("title", "در تنظیمات اتصال انتخاب کنید")
        self.summary.setText(f"کانال مقصد   ·   {target}       |       {fa(sum(r[3] for r in self.rows))} برنامهٔ فعال")

    def selected(self):
        idx = self.plans.currentRow()
        if idx >= 0:
            return self.rows[idx]
        self.statusBar().showMessage("ابتدا یک برنامه را انتخاب کنید.", 4000)

    def new_plan(self):
        dlg = PlanDialog(self)
        if dlg.exec():
            self.store.save_plan(dlg.plan)
            self.reload()

    def edit(self):
        row = self.selected()
        if row:
            dlg = PlanDialog(self, row[1])
            if dlg.exec():
                self.store.save_plan(dlg.plan, row[0])
                self.reload()

    def toggle(self):
        row = self.selected()
        if row:
            with self.store.db() as db:
                db.execute("UPDATE plans SET enabled=?,due=? WHERE id=?",
                           (int(not row[3]), next_time(row[1], time.time()), row[0]))
            self.reload()

    def remove(self):
        row = self.selected()
        if row and QMessageBox.question(self, "حذف برنامه", f"برنامهٔ «{row[1]['name']}» حذف شود؟") == QMessageBox.StandardButton.Yes:
            with self.store.db() as db:
                db.execute("DELETE FROM plans WHERE id=?", (row[0],))
            self.reload()

    def manual(self):
        row = self.selected()
        if not row:
            return
        if not self.cfg or self.running:
            self.statusBar().showMessage("ابتدا اتصال را ذخیره کنید یا تا پایان ارسال جاری صبر کنید.", 5000)
            return
        self.start(row[1])

    def refresh_logs(self):
        rows = self.store.history()
        if rows != self.previous_logs:
            fill(self.logs, [(stamp(t), *rest) for t, *rest in rows])
            self.previous_logs = rows
        self.activity.setText("در حال پشتیبان‌گیری…" if self.running else
                              ("ارسالی در حال اجرا نیست." if rows else "هنوز ارسالی ثبت نشده است."))

    def start(self, plan):
        self.running = True
        cfg = self.cfg.copy()
        self.refresh_logs()
        def done(_, error):
            self.running = False
            self.refresh_logs()
            if error:
                QMessageBox.warning(self, "خطای ثبت ارسال", safe_error(error))
        background(self, lambda: deliver(self.store, plan, cfg), done)

    def tick(self):
        if self.running or self.stack.currentIndex() == 1:
            self.refresh_logs()
        now = time.time()
        if self.running or not self.cfg:
            return
        for ident, plan, due, enabled in sorted(self.rows, key=lambda r: r[2]):
            if enabled and due <= now:
                with self.store.db() as db:
                    db.execute("UPDATE plans SET due=? WHERE id=?", (next_time(plan, now), ident))
                self.reload()
                self.start(plan)
                break

    def closeEvent(self, event):
        if self.running:
            QMessageBox.information(self, "ارسال در حال اجرا", "پس از پایان ارسال جاری می‌توانید روانه را ببندید.")
            event.ignore()
        else:
            event.accept()


STYLE = """
QWidget { color:#203d32; font-size:14px; }
QMainWindow, QStackedWidget { background:#f5f8f5; }
QFrame#rail { background:#133e32; }
QLabel#brand { color:#e6ffdf; font-size:43px; font-weight:bold; }
QLabel#railHint, QLabel#wordmark { color:#bad7bd; }
QLabel#wordmark { font-size:12px; letter-spacing:3px; }
QLabel#title { font-size:27px; font-weight:bold; color:#163c30; }
QLabel#hint { color:#51695e; }
QLabel#banner { background:#dceee0; border-radius:12px; padding:17px; color:#194e36; }
QFrame#card, QTableWidget, QListWidget { background:white; border:1px solid #d1dfd5; border-radius:9px; }
QTableWidget { alternate-background-color:#f7faf7; selection-background-color:#d3ead9; selection-color:#163c30; }
QHeaderView::section { background:#e8efe9; color:#3a5646; border:none; padding:8px 2px; }
QPushButton { padding:6px 10px; border-radius:7px; min-height:24px; }
QPushButton#secondary { background:white; border:1px solid #b9cfc0; }
QPushButton#secondary:hover { background:#ebf5ec; }
QPushButton#primary { background:#24774d; color:white; font-weight:bold; }
QPushButton#primary:hover { background:#195e3b; }
QPushButton#nav { color:#d2e6d8; background:transparent; text-align:right; padding:10px; }
QPushButton#nav:checked, QPushButton#nav:hover { color:white; background:#2a5e47; }
QLineEdit, QComboBox, QSpinBox, QTimeEdit, QTextEdit { border:1px solid #b8cec0; border-radius:6px; padding:4px 7px; background:white; }
QLineEdit:focus, QTextEdit:focus { border:1px solid #217643; }
QStatusBar { background:#eff5ef; }
"""


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Ravaneh")
    app.setLayoutDirection(RTL)
    QLocale.setDefault(QLocale("fa_IR"))
    font_id = QFontDatabase.addApplicationFont(str(ROOT / "assets" / "Vazirmatn-Regular.ttf"))
    if font_id >= 0:
        app.setFont(QFont(QFontDatabase.applicationFontFamilies(font_id)[0], 11))
    app.setStyleSheet(STYLE)
    try:
        DATA.mkdir(exist_ok=True)
        lock = QLockFile(str(DATA / "instance.lock"))
        if not lock.tryLock(0):
            QMessageBox.warning(None, "روانه", "نمونهٔ دیگری از روانه باز است یا پوشهٔ داده قابل نوشتن نیست.")
            return 1
        store = Store()
        window = Window(store)
    except Exception as exc:
        QMessageBox.critical(None, "روانه", "باز کردن داده‌های کنار برنامه ممکن نشد.\n" + safe_error(exc))
        return 1
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

