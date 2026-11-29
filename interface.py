from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget

from forms import line


class ArchiveArt(QWidget):
    """Isometric archive drawers for the schedule overview."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(188, 123)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        def face(points, fill):
            p.setPen(QPen(QColor("#174f3d"), 1.4))
            p.setBrush(QColor(fill))
            p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))
        p.setPen(QPen(QColor("#398066"), 1))
        for x in range(-80, 300, 19):
            p.drawLine(x, 122, x+94, 75)
        for y in (82, 59, 36):
            face([(32,y),(99,y+22),(154,y-4),(88,y-24)], "#c7ef96")
            face([(32,y),(99,y+22),(99,y+39),(32,y+17)], "#81be87")
            face([(99,y+22),(154,y-4),(154,y+13),(99,y+39)], "#4f9c77")
            p.setPen(QPen(QColor("#295f49"), 3))
            p.drawLine(57,y+16,74,y+22)
        p.end()


def heading(text):
    w = QLabel(text)
    w.setObjectName("section")
    return w


class UnlockDialog(QDialog):
    def __init__(self, create, upgrading=False):
        super().__init__()
        self.setWindowTitle("خزانهٔ روانه")
        self.setMinimumWidth(470)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(14)
        layout.addWidget(heading("ساخت گذرواژهٔ اصلی" if create else "باز کردن خزانهٔ روانه"))
        if create:
            note = "گذرواژه‌ای با حداقل ۱۲ نویسه انتخاب کنید و در جای امن نگه دارید. بازیابی آن ممکن نیست."
            if upgrading:
                note += " پس از تأیید، داده‌های نسخهٔ قبلی به خزانه منتقل می‌شوند."
        else:
            note = "برای دسترسی به برنامه‌های پشتیبان و شروع زمان‌بندی، گذرواژهٔ اصلی را وارد کنید."
        info = QLabel(note)
        info.setWordWrap(True)
        layout.addWidget(info)
        form = QFormLayout()
        self.password = line(True)
        self.confirm = line(True)
        form.addRow("گذرواژهٔ اصلی", self.password)
        if create:
            form.addRow("تکرار گذرواژه", self.confirm)
        else:
            self.confirm.setParent(self)
            self.confirm.hide()
        layout.addLayout(form)
        self.error = QLabel()
        self.error.setObjectName("error")
        layout.addWidget(self.error)
        buttons = QDialogButtonBox()
        submit = buttons.addButton("ساخت خزانه" if create else "باز کردن", QDialogButtonBox.ButtonRole.AcceptRole)
        submit.setObjectName("primary")
        buttons.addButton("انصراف", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.rejected.connect(self.reject)
        def validate():
            if create and len(self.password.text()) < 12:
                self.error.setText("حداقل ۱۲ نویسه وارد کنید.")
            elif create and self.password.text() != self.confirm.text():
                self.error.setText("دو گذرواژه یکسان نیستند.")
            else:
                self.accept()
        buttons.accepted.connect(validate)
        submit.setDefault(True)
        layout.addWidget(buttons)
        self.password.setFocus()

