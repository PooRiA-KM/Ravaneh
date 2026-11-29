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
            store = Store(Path(tmp), "test-only secret phrase")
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
            window.channel_list.setCurrentIndex(window.channel_list.findData(""))
            window.channel.setText("-100456")
            wait(lambda: window.channel_name.text() == "Test")
            window.save_settings()
            window.save_settings()
            self.assertEqual(list(store.settings()["channels"]), ["-100123", "-100456"])
            with store.db() as db:
                db.execute("UPDATE plans SET due=0")
            window.reload()
            window.tick()
            wait(lambda: not window.running)
            self.assertEqual(len(sent), 2, store.history())
            self.assertTrue(all(b"-100123" in body for body in sent))
            self.assertEqual({r[2] for r in store.history()}, {"one", "two"})
            window.toggle()
            self.assertEqual(store.plans()[0][3], 0)
            ident, plan, _, _ = store.plans()[0]
            editor = PlanDialog(window, plan, store.settings()["channels"])
            editor.destination.setCurrentIndex(editor.destination.findData("-100456"))
            editor.save()
            store.save_plan(editor.plan, ident)
            window.reload()
            window.manual()
            wait(lambda: not window.running)
            self.assertEqual(len(sent), 4, store.history())
            self.assertTrue(all(b"-100456" in body for body in sent[2:]))
            reopened = Store(Path(tmp), "test-only secret phrase")
            self.assertEqual(reopened.settings()["channels"], store.settings()["channels"])
            self.assertEqual(reopened.plans()[0][1]["channel"], "-100456")
            self.assertTrue(all(r[3] == "ارسال شد" for r in store.history()))
            self.assertNotIn(b"123:test", store.path.read_bytes())
            window.close()


class SharedFileTest(unittest.TestCase):
    def test_temporary_and_persistent_sharing_violation(self):
        from io import BytesIO
        from engine import NtStatus, SMBOSError, open_shared_source
        path = r"\\server\share\database.db"
        busy = SMBOSError(NtStatus.STATUS_SHARING_VIOLATION, path)
        with patch("engine.time.sleep") as sleep, patch("engine.smbclient.open_file") as opener:
            opener.side_effect = [busy, BytesIO(b"example")]
            with open_shared_source(path, {}) as stream:
                self.assertEqual(stream.read(), b"example")
            opener.assert_called_with(path, "rb", share_access="r")
            sleep.assert_called_once_with(1)
            opener.reset_mock()
            opener.side_effect = busy
            with self.assertRaisesRegex(ValueError, "سه تلاش"):
                open_shared_source(path, {})
            self.assertEqual(opener.call_count, 3)
            opener.reset_mock()
            opener.side_effect = SMBOSError(NtStatus.STATUS_ACCESS_DENIED, path)
            with self.assertRaises(SMBOSError):
                open_shared_source(path, {})
            self.assertEqual(opener.call_count, 1)


class VaultTest(unittest.TestCase):
    def test_upgrade_and_unlock(self):
        import json
        import sqlite3
        from contextlib import closing
        from cryptography.fernet import Fernet, InvalidToken
        with TemporaryDirectory(dir=ROOT) as tmp:
            folder = Path(tmp)
            old_key = folder / "vault.key"
            old_key.write_bytes(Fernet.generate_key())
            legacy = Fernet(old_key.read_bytes())
            path = folder / "ravaneh.sqlite"
            cfg = {"token":"private-token"}
            plan = {"name":"private-plan"}
            with closing(sqlite3.connect(path)) as db, db:
                db.executescript("""
                    CREATE TABLE settings(id INTEGER PRIMARY KEY,payload BLOB);
                    CREATE TABLE plans(id INTEGER PRIMARY KEY,payload BLOB,due REAL,enabled INTEGER);
                    CREATE TABLE history(id INTEGER PRIMARY KEY,stamp REAL,plan TEXT,name TEXT,state TEXT,detail TEXT);
                    INSERT INTO history VALUES(9,10,'private-plan','private-file','در حال ارسال','');
                """)
                db.execute("INSERT INTO settings VALUES(1,?)", (legacy.encrypt(json.dumps(cfg).encode()),))
                db.execute("INSERT INTO plans VALUES(3,?,42,0)", (legacy.encrypt(json.dumps(plan).encode()),))
            with self.assertRaises(ValueError):
                Store(folder, "short")
            self.assertTrue(old_key.exists())
            self.assertFalse(Store.initialized(folder))
            store = Store(folder, "correct passphrase")
            self.assertFalse(old_key.exists())
            self.assertTrue(Store.initialized(folder))
            self.assertEqual(store.plans(), [(3,plan,42,0)])
            self.assertEqual(store.history()[0][2:4], ["private-file","نامشخص"])
            self.assertNotIn(b"private-file", path.read_bytes())
            with self.assertRaises(InvalidToken):
                Store(folder, "incorrect passphrase")
            self.assertEqual(Store(folder,"correct passphrase").settings(), cfg)


if __name__ == "__main__":
    unittest.main()

