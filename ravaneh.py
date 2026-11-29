import sys
import time
from datetime import datetime

from PySide6.QtCore import QLockFile, QLocale, QTimer, Qt
from PySide6.QtGui import QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QComboBox, QFormLayout, QFrame, QHBoxLayout,
    QHeaderView, QLabel, QMainWindow, QMessageBox, QPushButton, QStackedWidget, QTableWidget,
    QStyledItemDelegate, QTableWidgetItem, QVBoxLayout, QWidget,
)

from cryptography.fernet import InvalidToken
from theme import follow_system_theme
from interface import ArchiveArt, UnlockDialog, heading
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


class StatusDelegate(QStyledItemDelegate):
    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        role = {"فعال": QPalette.ColorRole.Link, "ارسال شد": QPalette.ColorRole.Link,
                "خطا": QPalette.ColorRole.BrightText}.get(index.data())
        if role:
            option.palette.setColor(QPalette.ColorRole.Text, option.palette.color(role))


def table(headers):
    w = QTableWidget(0, len(headers))
    w.setItemDelegateForColumn(headers.index("وضعیت"), StatusDelegate(w))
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
            w.setItem(r, c, item)


class Window(QMainWindow):
    def __init__(self, store):
        super().__init__()
        self.store = store
        self.cfg = store.settings()
        self.running = False
        self.revision = 0
        self.setWindowTitle("روانه | پشتیبان‌گیری")
        self.resize(1040, 740)
        self.setMinimumSize(830, 585)
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("bar")
        side = QHBoxLayout(bar)
        side.setContentsMargins(28, 9, 28, 9)
        side.setSpacing(10)
        side.addWidget(label("روانه", "brand"))
        side.addSpacing(24)
        self.stack = QStackedWidget()
        self.nav = QButtonGroup(self)
        for index, title in enumerate(["برنامه‌ها", "گزارش ارسال", "تنظیمات"]):
            nav = QPushButton(title)
            nav.setObjectName("nav")
            nav.setCheckable(True)
            nav.setChecked(index == 0)
            self.nav.addButton(nav, index)
            side.addWidget(nav)
        self.nav.idClicked.connect(self.stack.setCurrentIndex)
        side.addStretch()
        self.channel_button = button("", lambda: self.nav.button(2).click())
        side.addWidget(self.channel_button)
        outer.addWidget(bar)
        outer.addWidget(self.stack, 1)
        p = self.page("برنامه‌های پشتیبان")
        hero = QFrame()
        hero.setObjectName("hero")
        hero_row = QHBoxLayout(hero)
        hero_row.setContentsMargins(26, 4, 18, 4)
        overview = QVBoxLayout()
        overview.addStretch()
        self.summary = label("", "heroTitle")
        self.upcoming = label("", "heroHint")
        overview.addWidget(self.summary)
        overview.addWidget(self.upcoming)
        overview.addStretch()
        hero_row.addLayout(overview, 1)
        hero_row.addWidget(ArchiveArt())
        p.addWidget(hero)
        tools = QHBoxLayout()
        tools.addWidget(heading("فهرست برنامه‌ها"))
        tools.addStretch()
        tools.addWidget(button("＋  برنامهٔ جدید", self.new_plan, True))
        p.addLayout(tools)
        self.plans = table(["نام برنامه", "کانال مقصد", "فایل‌ها", "زمان‌بندی", "ارسال بعدی", "وضعیت"])
        self.plans.doubleClicked.connect(self.edit)
        p.addWidget(self.plans, 1)
        self.empty = QFrame()
        self.empty.setObjectName("empty")
        empty_layout = QVBoxLayout(self.empty)
        empty_layout.addStretch()
        for text, style in [("هنوز برنامه‌ای نساخته‌اید", "section"),
                            ("با «برنامهٔ جدید»، فایل‌ها و ساعت اولین پشتیبان‌گیری را انتخاب کنید.", "hint")]:
            element = label(text, style)
            element.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_layout.addWidget(element)
        empty_layout.addStretch()
        p.addWidget(self.empty, 1)
        self.commands = QWidget()
        self.pause = button("", self.toggle)
        self.plans.itemSelectionChanged.connect(self.update_pause)
        self.commands.setLayout(actions(button("ارسال اکنون", self.manual), button("ویرایش برنامه", self.edit),
                                        self.pause, button("حذف برنامه", self.remove)))
        p.addWidget(self.commands)
        h = self.page("گزارش ارسال‌ها")
        filters = QHBoxLayout()
        self.activity = label("", "hint")
        filters.addWidget(self.activity, 1)
        self.filter = QComboBox()
        self.filter.addItems(["همهٔ وضعیت‌ها", "ارسال شد", "خطا", "در حال ارسال", "نامشخص"])
        filters.addWidget(self.filter)
        h.addLayout(filters)
        self.logs = table(["زمان", "برنامه", "فایل", "وضعیت", "جزئیات"])
        self.logs.setWordWrap(False)
        self.logs.setToolTip("برای دیدن جزئیات کامل، روی ردیف دوبار کلیک کنید.")
        self.logs.cellDoubleClicked.connect(self.show_log_detail)
        h.addWidget(self.logs)
        self.log_empty = label("", "emptyNote")
        self.log_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h.addWidget(self.log_empty, 1)
        self.filter.currentIndexChanged.connect(self.filter_logs)
        self.previous_logs = None
        self.settings_page()
        self.reload()
        self.refresh_logs()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)

    def page(self, title, subtitle=None):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(26, 24, 26, 24)
        layout.setSpacing(12)
        layout.addWidget(label(title, "title"))
        if subtitle:
            layout.addWidget(label(subtitle, "hint"))
        self.stack.addWidget(widget)
        return layout

    def settings_page(self):
        page = self.page("تنظیمات اتصال")
        columns = QHBoxLayout()
        page.addLayout(columns)
        columns.setSpacing(16)
        def section(title):
            card = QFrame()
            card.setObjectName("card")
            columns.addWidget(card, 1)
            inner = QVBoxLayout(card)
            inner.setContentsMargins(20, 16, 20, 16)
            inner.addWidget(heading(title))
            grid = QFormLayout()
            grid.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
            grid.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            inner.addLayout(grid)
            inner.addStretch()
            return grid
        bot = section("ربات و کانال‌ها")
        form = section("اتصال به تلگرام")
        self.token, self.channel = line(True), line()
        self.channel.setPlaceholderText("-1001234567890")
        self.channel_list = QComboBox()
        bot.addRow("کانال‌های ذخیره‌شده", self.channel_list)
        self.refresh_channel_list()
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
            (bot if widget in (self.token, self.channel, self.channel_name) else form).addRow(title, widget)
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
        self.channel_list.currentIndexChanged.connect(self.select_channel)
        page.addLayout(actions(button("ذخیره کانال و تنظیمات", self.save_settings, True), button("بررسی اتصال", self.lookup)))
        page.addStretch()

    def refresh_channel_list(self):
        self.channel_list.blockSignals(True)
        self.channel_list.clear()
        for ident, title in self.cfg.get("channels", {}).items():
            self.channel_list.addItem(f"{title}  ·  {ident}", ident)
        self.channel_list.addItem("＋  افزودن کانال جدید", "")
        self.channel_list.setCurrentIndex(self.channel_list.findData(self.cfg.get("channel", "")))
        self.channel_list.blockSignals(False)

    def select_channel(self):
        ident = self.channel_list.currentData()
        self.channel.setText(ident)
        if not ident:
            self.debounce.stop()
            self.channel_name.setText("شناسهٔ عددی کانال جدید را وارد کنید.")
            self.channel.setFocus()

    def destination(self, plan):
        channels = self.cfg.get("channels", {})
        # Plans created before channel selection keep the first saved destination.
        return plan.get("channel") or next(iter(channels), None)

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
        channels = dict(self.cfg.get("channels", {}))
        channels[cfg["channel"]] = cfg["title"]
        cfg = dict(cfg, channels=channels)
        self.store.save_settings(cfg)
        self.cfg = cfg
        self.refresh_channel_list()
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
            target = self.cfg.get("channels", {}).get(self.destination(plan), "در انتظار تنظیم کانال")
            rows.append((plan["name"], target, fa(len(plan["sources"])), schedule, stamp(due) if active else "—",
                         "فعال" if active else "متوقف"))
        fill(self.plans, rows)
        if rows:
            self.plans.selectRow(min(max(0, index), len(rows)-1))
        self.empty.setVisible(not rows)
        self.plans.setVisible(bool(rows))
        self.commands.setVisible(bool(rows))
        self.update_pause()
        active = [r for r in self.rows if r[3]]
        self.summary.setText(f"{fa(len(active))} برنامهٔ فعال")
        if active:
            upcoming = min(active, key=lambda r: r[2])
            self.upcoming.setText(f"نوبت بعدی    {upcoming[1]['name']}    ·    {stamp(upcoming[2])}")
        else:
            self.upcoming.setText("ارسالی زمان‌بندی نشده است.")
        count = len(self.cfg.get("channels", {}))
        self.channel_button.setText(f"{fa(count)} کانال ذخیره‌شده" if count else "اتصال کانال")

    def update_pause(self):
        index = self.plans.currentRow()
        if 0 <= index < len(self.rows):
            self.pause.setText("توقف زمان‌بندی" if self.rows[index][3] else "ادامهٔ زمان‌بندی")

    def selected(self):
        idx = self.plans.currentRow()
        if idx >= 0:
            return self.rows[idx]
        self.statusBar().showMessage("ابتدا یک برنامه را انتخاب کنید.", 4000)

    def new_plan(self):
        dlg = PlanDialog(self, channels=self.cfg.get("channels"))
        if dlg.exec():
            self.store.save_plan(dlg.plan)
            self.reload()

    def edit(self):
        row = self.selected()
        if row:
            dlg = PlanDialog(self, row[1], self.cfg.get("channels"))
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
            self.previous_logs = rows
            self.filter_logs()
        self.activity.setText("در حال پشتیبان‌گیری…" if self.running else
                              ("ارسالی در حال اجرا نیست." if rows else "هنوز ارسالی ثبت نشده است."))

    def show_log_detail(self, row, column):
        message = QMessageBox(self)
        message.setWindowTitle("جزئیات ارسال")
        message.setTextFormat(Qt.TextFormat.PlainText)
        message.setText(self.logs.item(row, 2).text())
        message.setInformativeText(self.logs.item(row, 4).text())
        message.exec()

    def filter_logs(self):
        rows = self.previous_logs or []
        if self.filter.currentIndex():
            rows = [r for r in rows if r[3] == self.filter.currentText()]
        fill(self.logs, [(stamp(t), *rest) for t, *rest in rows])
        self.logs.setVisible(bool(rows))
        self.log_empty.setVisible(not rows)
        self.log_empty.setText("هنوز سابقه‌ای برای نمایش وجود ندارد." if not self.previous_logs
                               else "ارسالی با این وضعیت پیدا نشد.")

    def start(self, plan):
        target = self.destination(plan)
        channels = self.cfg.get("channels", {})
        if target not in channels:
            self.statusBar().showMessage("کانال مقصد را در تنظیمات ثبت و در برنامه انتخاب کنید.", 5000)
            return
        self.running = True
        cfg = dict(self.cfg, channel=target, title=channels[target])
        self.refresh_logs()
        def done(_, error):
            self.running = False
            self.refresh_logs()
            if error:
                QMessageBox.warning(self, "خطای ثبت ارسال", safe_error(error))
        background(self, lambda: deliver(self.store, plan, cfg), done)

    def tick(self):
        if self.running and self.stack.currentIndex() == 1:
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


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Ravaneh")
    app.setLayoutDirection(RTL)
    QLocale.setDefault(QLocale("fa_IR"))
    font_id = QFontDatabase.addApplicationFont(str(ROOT / "assets" / "Vazirmatn-Regular.ttf"))
    if font_id >= 0:
        app.setFont(QFont(QFontDatabase.applicationFontFamilies(font_id)[0], 11))
    follow_system_theme(app)
    try:
        DATA.mkdir(exist_ok=True)
        lock = QLockFile(str(DATA / "instance.lock"))
        if not lock.tryLock(0):
            QMessageBox.warning(None, "روانه", "نمونهٔ دیگری از روانه باز است یا پوشهٔ داده قابل نوشتن نیست.")
            return 1
        create = not Store.initialized()
        dlg = UnlockDialog(create, (DATA / "vault.key").exists())
        while dlg.exec():
            try:
                store = Store(DATA, dlg.password.text())
                break
            except InvalidToken:
                if create:
                    raise ValueError("کلید قبلی با داده‌های ذخیره‌شده سازگار نیست.") from None
                dlg.password.clear()
                dlg.error.setText("گذرواژه اشتباه است یا خزانه آسیب دیده است.")
                dlg.password.setFocus()
        else:
            return 0
        dlg.password.clear()
        dlg.confirm.clear()
        dlg.deleteLater()
        window = Window(store)
    except Exception as exc:
        QMessageBox.critical(None, "روانه", "باز کردن داده‌های کنار برنامه ممکن نشد.\n" + safe_error(exc))
        return 1
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

