"""Offline integration check through Qt, the scheduler and the Telegram HTTP boundary."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication
from requests import Response

from engine import ROOT, Store
from forms import PlanDialog
from ravaneh import Window


class DeliveryTest(unittest.TestCase):
    def test_scheduled_and_manual_send(self):
        app = QApplication.instance() or QApplication([])
        self.assertGreaterEqual(QFontDatabase.addApplicationFont(str(ROOT / "assets/Vazirmatn-Regular.ttf")), 0)

        def wait(predicate):
            deadline = time.monotonic() + 10
            while not predicate():
                self.assertLess(time.monotonic(), deadline)
                app.processEvents()
                time.sleep(0.02)

        sent = []
        def respond(session, request, **kwargs):
            self.assertEqual(kwargs["proxies"]["https"], "socks5h://localhost:1080")
            response = Response()
            response.status_code = 200
            if request.url.endswith("/getChat"):
                response._content = b'{"ok":true,"result":{"type":"channel","title":"Test"}}'
            else:
                self.assertTrue(request.url.endswith("/sendDocument"))
                self.assertIn(b"payload", request.body)
                sent.append(request.body)
                response._content = b'{"ok":true,"result":{"message_id":100}}'
            response._content_consumed = True
            return response

        with TemporaryDirectory(dir=ROOT) as tmp, patch("requests.Session.send", respond):
            store = Store(Path(tmp))
            window = Window(store)
            editor = PlanDialog(window)
            for name in ("one", "two"):
                file = Path(tmp, name)
                file.write_bytes(b"payload")
                editor.add([dict(kind="local", path=str(file))])
            editor.name.setText("test")
            editor.save()
            store.save_plan(editor.plan)
            window.token.setText("123:test")
            window.channel.setText("-100123")
            window.proxy.setCurrentIndex(2)
            window.host.setText("localhost")
            wait(lambda: window.channel_name.text() == "Test")
            window.save_settings()
            self.assertEqual(store.settings()["title"], "Test")
            with store.db() as db:
                db.execute("UPDATE plans SET due=0")
            window.reload()
            window.tick()
            wait(lambda: not window.running)
            self.assertEqual(len(sent), 2, store.history())
            self.assertEqual({r[2] for r in store.history()}, {"one", "two"})
            window.toggle()
            self.assertEqual(store.plans()[0][3], 0)
            window.manual()
            wait(lambda: not window.running)
            self.assertEqual(len(sent), 4, store.history())
            self.assertTrue(all(r[3] == "ارسال شد" for r in store.history()))
            self.assertNotIn(b"123:test", store.path.read_bytes())
            window.close()


if __name__ == "__main__":
    unittest.main()

