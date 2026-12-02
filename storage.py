import json
import os
import sqlite3
import time
from pathlib import Path
from tempfile import NamedTemporaryFile


class DuplicateName(ValueError):
    pass


class TemplateStore:
    def __init__(self, path: Path, legacy_path: Path | None = None):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA foreign_keys = ON")
        try:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS templates (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    name_key TEXT NOT NULL,
                    last_used INTEGER,
                    deleted_at INTEGER
                );
                CREATE UNIQUE INDEX IF NOT EXISTS active_names
                    ON templates(name_key) WHERE deleted_at IS NULL;
                CREATE INDEX IF NOT EXISTS recent_names
                    ON templates(last_used DESC) WHERE deleted_at IS NULL AND last_used IS NOT NULL;
                CREATE TABLE IF NOT EXISTS contents (
                    id INTEGER PRIMARY KEY REFERENCES templates(id),
                    html TEXT NOT NULL
                );
            """)
            if self.db.execute("PRAGMA user_version").fetchone()[0] == 0:
                with self.db:
                    if legacy_path is not None and legacy_path.exists():
                        self._import(self._read_json(legacy_path), rename_duplicates=True)
                    self.db.execute("PRAGMA user_version = 1")
        except Exception:
            self.db.close()
            raise

    def close(self):
        self.db.close()

    def has_templates(self):
        return self.db.execute("SELECT 1 FROM templates WHERE deleted_at IS NULL LIMIT 1").fetchone() is not None

    def search(self, query="", recent_first=False):
        query = query.strip().casefold()
        names = [
            name for (name,) in self.db.execute(
                """SELECT name FROM templates
                   WHERE deleted_at IS NULL AND instr(name_key, ?) > 0
                   ORDER BY name_key""",
                (query,),
            )
        ]
        if query or not recent_first:
            return names
        recent = self.recent()
        recent_names = set(recent)
        return recent + [name for name in names if name not in recent_names]

    def recent(self):
        return [
            name for (name,) in self.db.execute(
                """SELECT name FROM templates
                   WHERE deleted_at IS NULL AND last_used IS NOT NULL
                   ORDER BY last_used DESC, id DESC LIMIT 5"""
            )
        ]

    def get(self, name):
        row = self.db.execute(
            """SELECT contents.html FROM templates JOIN contents USING (id)
               WHERE name_key = ? AND deleted_at IS NULL""",
            (name.casefold(),),
        ).fetchone()
        return row[0] if row else ""

    def mark_used(self, name):
        with self.db:
            self.db.execute(
                "UPDATE templates SET last_used = ? WHERE name_key = ? AND deleted_at IS NULL",
                (time.time_ns(), name.casefold()),
            )

    def save(self, name, html, previous=None):
        name = name.strip()
        if not name:
            raise ValueError("Введите название шаблона")
        try:
            with self.db:
                if previous is None:
                    self._insert(name, html)
                else:
                    row = self.db.execute(
                        """UPDATE templates SET name = ?, name_key = ?
                           WHERE name_key = ? AND deleted_at IS NULL RETURNING id""",
                        (name, name.casefold(), previous.casefold()),
                    ).fetchone()
                    if row is None:
                        raise ValueError("Шаблон уже недоступен")
                    self.db.execute("UPDATE contents SET html = ? WHERE id = ?", (html, row[0]))
        except sqlite3.IntegrityError as error:
            raise DuplicateName("Такой шаблон уже существует") from error

    def delete(self, name):
        with self.db:
            row = self.db.execute(
                "UPDATE templates SET deleted_at = ? WHERE name_key = ? AND deleted_at IS NULL RETURNING id",
                (time.time_ns(), name.casefold()),
            ).fetchone()
            return row[0] if row else None

    def deleted(self):
        return self.db.execute(
            "SELECT id, name FROM templates WHERE deleted_at IS NOT NULL ORDER BY deleted_at DESC, id DESC"
        ).fetchall()

    def restore(self, template_id, name):
        name = name.strip()
        if not name:
            raise ValueError("Введите название шаблона")
        try:
            with self.db:
                self.db.execute(
                    "UPDATE templates SET name = ?, name_key = ?, deleted_at = NULL WHERE id = ? AND deleted_at IS NOT NULL",
                    (name, name.casefold(), template_id),
                )
        except sqlite3.IntegrityError as error:
            raise DuplicateName("Такой шаблон уже существует") from error

    @staticmethod
    def _read_json(path):
        class ObjectPairs(list):
            pass

        with path.open(encoding="utf-8-sig") as file:
            data = json.load(file, object_pairs_hook=ObjectPairs)
        if not isinstance(data, ObjectPairs) or any(
            not name.strip() or not isinstance(html, str) for name, html in data
        ):
            raise ValueError("Файл должен содержать названия шаблонов и их текст в формате JSON")
        return data

    def import_json(self, path):
        data = self._read_json(path)
        with self.db:
            return self._import(data)

    def _import(self, data, rename_duplicates=False):
        added = skipped = 0
        names = {key for (key,) in self.db.execute("SELECT name_key FROM templates WHERE deleted_at IS NULL")}
        for name, html in data:
            name = name.strip()
            if name.casefold() in names:
                if not rename_duplicates:
                    skipped += 1
                    continue
                original = name
                suffix = 2
                while name.casefold() in names:
                    name = f"{original} ({suffix})"
                    suffix += 1
            self._insert(name, html)
            names.add(name.casefold())
            added += 1
        return added, skipped

    def _insert(self, name, html):
        row = self.db.execute("INSERT INTO templates (name, name_key) VALUES (?, ?)", (name, name.casefold()))
        self.db.execute("INSERT INTO contents (id, html) VALUES (?, ?)", (row.lastrowid, html))

    def export_json(self, path):
        if path.resolve() == Path(self.db.execute("PRAGMA database_list").fetchone()[2]).resolve():
            raise ValueError("Выберите отдельный файл для экспорта")
        temp_path = None
        try:
            with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as file:
                temp_path = Path(file.name)
                file.write("{")
                separator = "\n"
                for name, html in self.db.execute(
                    """SELECT name, html FROM templates JOIN contents USING (id)
                       WHERE deleted_at IS NULL ORDER BY name_key"""
                ):
                    file.write(separator)
                    file.write("  ")
                    json.dump(name, file, ensure_ascii=False)
                    file.write(": ")
                    json.dump(html, file, ensure_ascii=False)
                    separator = ",\n"
                file.write("\n}\n")
                file.flush()
                os.fsync(file.fileno())
            temp_path.replace(path)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
