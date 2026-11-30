"""Kunlik zaxira: baza + yuklangan fayllar bitta zip faylda. Oxirgi 14 kunlik nusxa saqlanadi.

    python manage.py backup                 # standart papkaga
    python manage.py backup --dir E:\\zaxira --keep 30

Papka: --dir, bo'lmasa BACKUP_DIR (.env), bo'lmasa loyiha yonidagi "<loyiha>_zaxira/kunlik".
Nusxa avval vaqtinchalik faylga yoziladi va tekshiriladi; eski nusxalar faqat shundan keyin o'chiriladi.
Nusxada mijozlar ma'lumoti bor — papkani begonalarga ochmang. Tiklash tartibi: DEPLOY.md.
"""
import os
import shutil
import sqlite3
import subprocess
import tempfile
import zipfile
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.utils import timezone

PATTERN = "akfa-[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9].zip"


def _tool(name):
    """pg_dump / pg_restore / mysqldump: PG_BIN papkasi, PATH yoki Windows'dagi PostgreSQL."""
    exe = name + (".exe" if os.name == "nt" else "")
    if os.environ.get("PG_BIN") and (Path(os.environ["PG_BIN"]) / exe).exists():
        return str(Path(os.environ["PG_BIN"]) / exe)
    found = shutil.which(name)
    if found:
        return found
    versions = sorted(Path(r"C:\Program Files\PostgreSQL").glob(f"*/bin/{exe}"),
                      key=lambda p: int(p.parts[-3]) if p.parts[-3].isdigit() else 0) if os.name == "nt" else []
    if versions:
        return str(versions[-1])
    raise CommandError(f"{name} topilmadi — PG_BIN o'zgaruvchisida papkasini ko'rsating")


def _run(args, env=None):
    r = subprocess.run(args, env={**os.environ, **(env or {})}, capture_output=True)
    if r.returncode:
        raise CommandError(f"{Path(args[0]).name}: {r.stderr.decode(errors='replace').strip()[:400]}")


class Command(BaseCommand):
    help = "Baza va yuklangan fayllarning kunlik zaxira nusxasi"

    def add_arguments(self, parser):
        parser.add_argument("--dir", default="")
        parser.add_argument("--keep", type=int, default=14, help="Nechta kunlik nusxa saqlansin")

    def _dump(self, tmp):
        db = settings.DATABASES["default"]
        if connection.vendor == "postgresql":
            out = tmp / "baza.dump"
            _run([_tool("pg_dump"), "-Fc", "-w", "-h", db["HOST"] or "localhost", "-p", str(db["PORT"] or 5432), "-U", db["USER"],
                  "-f", str(out), connection.settings_dict["NAME"]], {"PGPASSWORD": db["PASSWORD"] or ""})
            _run([_tool("pg_restore"), "--list", str(out)])
        elif connection.vendor == "mysql":
            out = tmp / "baza.sql"
            _run([_tool("mysqldump"), "--single-transaction", "--no-tablespaces", "-h", db["HOST"], "-P", str(db["PORT"] or 3306),
                  "-u", db["USER"], f"--result-file={out}", db["NAME"]], {"MYSQL_PWD": db["PASSWORD"] or ""})
        else:
            out = tmp / "baza.sqlite3"
            connection.ensure_connection()
            copy = sqlite3.connect(out)
            try:
                connection.connection.backup(copy)
                if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise CommandError("Nusxa tekshiruvdan o'tmadi")
            finally:
                copy.close()
        if not out.exists() or not out.stat().st_size:
            raise CommandError("Baza nusxasi bo'sh chiqdi")
        return out

    def handle(self, *args, **opts):
        if opts["keep"] < 1:
            raise CommandError("--keep kamida 1 bo'lsin")
        root = settings.BASE_DIR.parent
        target = Path(opts["dir"] or os.environ.get("BACKUP_DIR") or root.with_name(f"{root.name}_zaxira") / "kunlik").resolve()
        media = Path(settings.MEDIA_ROOT).resolve()
        if target == media or media in target.parents:
            raise CommandError("Zaxira papkasi yuklangan fayllar papkasi ichida bo'lmasin")
        target.mkdir(parents=True, exist_ok=True)
        final = target / f"akfa-{timezone.localdate():%Y-%m-%d}.zip"
        with tempfile.TemporaryDirectory(dir=target, prefix="yozilmoqda-") as d:
            tmp = Path(d)
            dump, part = self._dump(tmp), tmp / "nusxa.zip"
            files = 0
            with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
                z.write(dump, dump.name)
                for f in sorted(media.rglob("*")) if media.exists() else []:
                    if f.is_file():
                        z.write(f, f"media/{f.relative_to(media).as_posix()}")
                        files += 1
            with zipfile.ZipFile(part) as z:
                if z.testzip() is not None:
                    raise CommandError("Zip fayl tekshiruvdan o'tmadi")
            os.replace(part, final)
        old = sorted(target.glob(PATTERN))[:-opts["keep"]]
        for f in old:
            f.unlink()
        self.stdout.write(f"Zaxira tayyor: {final} ({final.stat().st_size // 1024} KB, {files} ta fayl). O'chirilgan eski nusxa: {len(old)}")
