"""Portable storage, source adapters and Telegram delivery for Ravaneh."""
import ftplib
import json
import re
import sqlite3
import ssl
import time
from contextlib import contextmanager, closing
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryFile
from urllib.parse import quote, unquote, urlsplit

import paramiko
import requests
import smbclient
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
LIMIT = 50 * 1024 * 1024
CHUNK = 128 * 1024


def next_time(plan, now):
    if plan["mode"] == "interval":
        return now + plan["minutes"] * 60
    hour, minute = map(int, plan["clock"].split(":"))
    today = datetime.fromtimestamp(now).replace(hour=hour, minute=minute, second=0, microsecond=0)
    if today.timestamp() <= now:
        today += timedelta(days=1)
    return today.timestamp()


class Store:
    def __init__(self, directory=DATA):
        directory.mkdir(exist_ok=True)
        key = directory / "vault.key"
        if not key.exists():
            with key.open("xb") as out:
                out.write(Fernet.generate_key())
        self.cipher = Fernet(key.read_bytes())
        self.path = directory / "ravaneh.sqlite"
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY, payload BLOB);
                CREATE TABLE IF NOT EXISTS plans(id INTEGER PRIMARY KEY, payload BLOB, due REAL, enabled INTEGER);
                CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, stamp REAL, plan TEXT,
                    name TEXT, state TEXT, detail TEXT);
                UPDATE history SET state='نامشخص', detail='برنامه پیش از ثبت نتیجه بسته شد.'
                    WHERE state='در حال ارسال';
            """)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            yield db

    def pack(self, obj):
        return self.cipher.encrypt(json.dumps(obj, ensure_ascii=False).encode())

    def unpack(self, data):
        return json.loads(self.cipher.decrypt(data))

    def settings(self):
        with self.db() as db:
            row = db.execute("SELECT payload FROM settings WHERE id=1").fetchone()
        return self.unpack(row[0]) if row else {}

    def save_settings(self, obj):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES(1,?)", (self.pack(obj),))

    def plans(self):
        with self.db() as db:
            return [(i, self.unpack(blob), due, active) for i, blob, due, active in
                    db.execute("SELECT * FROM plans ORDER BY id DESC")]

    def save_plan(self, obj, ident=None):
        with self.db() as db:
            if ident is None:
                db.execute("INSERT INTO plans(payload,due,enabled) VALUES(?,?,1)",
                           (self.pack(obj), next_time(obj, time.time())))
            else:
                db.execute("UPDATE plans SET payload=?,due=? WHERE id=?",
                           (self.pack(obj), next_time(obj, time.time()), ident))

    def history(self):
        with self.db() as db:
            return list(db.execute("SELECT stamp,plan,name,state,detail FROM history ORDER BY id DESC LIMIT 500"))


def validate_settings(cfg):
    if not re.fullmatch(r"\d+:[\w-]+", cfg["token"], re.ASCII):
        raise ValueError("توکن ربات را بررسی کنید.")
    if not re.fullmatch(r"-[0-9]+", cfg["channel"]):
        raise ValueError("شناسهٔ عددی کانال را همراه علامت منفی وارد کنید.")
    if cfg["proxy"] and (not cfg["host"] or any(c in cfg["host"] for c in "/@?# ") or not cfg["port"]):
        raise ValueError("میزبان و پورت پروکسی را بررسی کنید.")


def telegram(cfg, method, files=None):
    validate_settings(cfg)
    with requests.Session() as session:
        session.trust_env = False
        if cfg["proxy"]:
            auth = ""
            if cfg["user"]:
                auth = quote(cfg["user"], safe="") + ":" + quote(cfg["password"], safe="") + "@"
            session.proxies["https"] = f"{cfg['proxy']}://{auth}{cfg['host']}:{cfg['port']}"
        try:
            with session.post(f"https://api.telegram.org/bot{cfg['token']}/{method}",
                              data={"chat_id": cfg["channel"]}, files=files,
                              timeout=(15, 150), allow_redirects=False) as response:
                result = response.json()
        except (requests.RequestException, ValueError):
            raise ValueError("پاسخ تلگرام دریافت نشد. اتصال اینترنت و پروکسی را بررسی کنید.") from None
    if not result.get("ok"):
        raise ValueError("تلگرام — " + str(result.get("description", "درخواست ناموفق بود.")))
    return result["result"]


def channel_title(cfg):
    chat = telegram(cfg, "getChat")
    if chat.get("type") != "channel":
        raise ValueError("شناسه واردشده متعلق به کانال نیست.")
    return chat["title"]


def filename(source):
    path = source["path"]
    if source["kind"] in ("HTTP", "HTTPS"):
        path = unquote(urlsplit(path).path)
    return path.replace("\\", "/").rstrip("/").split("/")[-1] or "backup"


@contextmanager
def connection(s):
    kind = s["kind"]
    if kind in ("FTP", "FTPS"):
        cli = ftplib.FTP_TLS(context=ssl.create_default_context()) if kind == "FTPS" else ftplib.FTP()
        with closing(cli):
            cli.connect(s["host"], s["port"], timeout=25)
            cli.login(s["user"] or "anonymous", s["password"])
            if kind == "FTPS":
                cli.prot_p()
            yield cli
    elif kind == "SFTP":
        with paramiko.SSHClient() as ssh:
            ssh.load_system_host_keys()
            known = DATA / "known_hosts"
            if known.exists():
                ssh.load_host_keys(str(known))
            ssh.connect(s["host"], port=s["port"], username=s["user"] or None,
                        password=s["password"] or None, timeout=25, banner_timeout=25, auth_timeout=25)
            with ssh.open_sftp() as cli:
                cli.get_channel().settimeout(45)
                yield cli
    elif kind == "SMB":
        cache = {}
        user = s["user"]
        if user and s["domain"]:
            user = s["domain"] + "\\" + user
        options = dict(username=user or None, password=s["password"] or None,
                       port=s["port"], connection_cache=cache, connection_timeout=25)
        try:
            yield options
        finally:
            smbclient.reset_connection_cache(connection_cache=cache)


def unc(s):
    return "\\\\" + s["host"] + "\\" + s["path"].replace("/", "\\").strip("\\")


def listing(s):
    import stat
    with connection(s) as cli:
        if s["kind"] in ("FTP", "FTPS"):
            entries = [(n, facts.get("type") == "dir") for n, facts in cli.mlsd(s["path"])
                       if facts.get("type") in ("file", "dir")]
        elif s["kind"] == "SFTP":
            entries = [(e.filename, stat.S_ISDIR(e.st_mode)) for e in cli.listdir_attr(s["path"])]
        else:
            entries = [(e.name, e.is_dir()) for e in smbclient.scandir(unc(s), **cli)]
    return sorted(entries, key=lambda e: (not e[1], e[0].casefold()))


def fetch(s, out):
    def write(chunk):
        if out.tell() + len(chunk) > LIMIT:
            raise ValueError("حجم فایل از سقف ۵۰ مگابایت تلگرام بیشتر است.")
        out.write(chunk)

    def copy(stream):
        while chunk := stream.read(CHUNK):
            write(chunk)

    kind = s["kind"]
    if kind == "local":
        with open(s["path"], "rb") as src:
            copy(src)
    elif kind in ("HTTP", "HTTPS"):
        auth = (s["user"], s["password"]) if s["user"] else None
        with requests.get(s["path"], stream=True, auth=auth, timeout=(15, 45)) as response:
            if not response.ok:
                raise ValueError(f"دریافت فایل ناموفق بود (HTTP {response.status_code}).")
            for chunk in response.iter_content(CHUNK):
                write(chunk)
    else:
        with connection(s) as cli:
            if kind in ("FTP", "FTPS"):
                cli.retrbinary("RETR " + s["path"], write, blocksize=CHUNK)
            elif kind == "SFTP":
                with cli.open(s["path"], "rb") as src:
                    copy(src)
            else:
                with smbclient.open_file(unc(s), "rb", **cli) as src:
                    copy(src)
    if not out.tell():
        raise ValueError("تلگرام فایل خالی را نمی‌پذیرد.")
    out.seek(0)


def safe_error(exc, secrets=()):
    if isinstance(exc, requests.RequestException):
        return "ارتباط با منبع فایل برقرار نشد."
    msg = str(exc) or type(exc).__name__
    for value in secrets:
        if value:
            msg = msg.replace(value, "•••")
    return msg[:350]


def deliver(store, plan, cfg):
    for src in plan["sources"]:
        name = filename(src)
        with store.db() as db:
            row = db.execute("INSERT INTO history(stamp,plan,name,state,detail) VALUES(?,?,?,?,?)",
                             (time.time(), plan["name"], name, "در حال ارسال", "")).lastrowid
        try:
            with TemporaryFile(dir=store.path.parent) as buffer:
                fetch(src, buffer)
                message = telegram(cfg, "sendDocument", {"document": (name, buffer.read())})
            state, detail = "ارسال شد", f"شماره پیام {message['message_id']}"
        except Exception as exc:
            state = "خطا"
            detail = safe_error(exc, [src.get("password"), cfg.get("token"), cfg.get("password")])
        with store.db() as db:
            db.execute("UPDATE history SET state=?,detail=? WHERE id=?", (state, detail, row))

