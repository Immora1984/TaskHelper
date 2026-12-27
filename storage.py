import filecmp
import json
import os
import re
import sqlite3
import shutil
import time
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from typing import NamedTuple


ALL_FOLDERS = object()
BACKUP_FILENAME = "TaskHelper-backup.json"
BACKUP_PREVIOUS = "TaskHelper-backup-previous.json"
BACKUP_OLDER = "TaskHelper-backup-older.json"
ENGLISH_TO_RUSSIAN_KEYS = str.maketrans(
    "qwertyuiop[]asdfghjkl;'zxcvbnm,.`{}:\"<>~",
    "йцукенгшщзхъфывапролджэячсмитьбюёхъжэбюё",
)


def template_search_keys(query):
    key = query.strip().casefold()
    russian = key.translate(ENGLISH_TO_RUSSIAN_KEYS)
    return (key, russian) if russian != key else (key,)


class DuplicateName(ValueError):
    pass


class Template(NamedTuple):
    id: int
    name: str
    folder_id: int | None


class ImportData(NamedTuple):
    folders: list
    templates: list
    backup: bool


class ImportResult(NamedTuple):
    added: int
    renamed: int
    skipped: int


class TemplateStore:
    def __init__(self, path: Path, legacy_path: Path | None = None):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA foreign_keys = ON")
        try:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS folders (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    name_key TEXT NOT NULL UNIQUE
                );
                CREATE TABLE IF NOT EXISTS templates (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    name_key TEXT NOT NULL,
                    last_used INTEGER,
                    deleted_at INTEGER
                );
                CREATE INDEX IF NOT EXISTS recent_names
                    ON templates(last_used DESC) WHERE deleted_at IS NULL AND last_used IS NOT NULL;
                CREATE TABLE IF NOT EXISTS contents (
                    id INTEGER PRIMARY KEY REFERENCES templates(id),
                    html TEXT NOT NULL
                );
            """)
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if version < 4:
                with self.db:
                    self.db.execute("BEGIN")
                    if version < 2:
                        self.db.execute("ALTER TABLE templates ADD COLUMN folder_id INTEGER REFERENCES folders(id)")
                    if version < 3:
                        self.db.execute("ALTER TABLE folders ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0")
                        self.db.execute("ALTER TABLE templates ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0")
                        self.db.execute("DROP INDEX IF EXISTS templates_by_folder")
                        self.db.execute("""
                            CREATE INDEX templates_by_folder ON templates(folder_id, sort_order, name_key)
                            WHERE deleted_at IS NULL
                        """)
                    self.db.execute("DROP INDEX IF EXISTS active_names")
                    self.db.execute("""
                        CREATE UNIQUE INDEX active_names_by_folder
                        ON templates(COALESCE(folder_id, 0), name_key) WHERE deleted_at IS NULL
                    """)
                    if version == 0 and legacy_path is not None and legacy_path.exists():
                        self._import(*self._read_json(legacy_path))
                    self.db.execute("PRAGMA user_version = 4")
            if version < 5:
                with self.db:
                    self.db.execute("BEGIN")
                    self.db.execute("""
                        CREATE TABLE trashed_folders (
                            id INTEGER PRIMARY KEY,
                            name TEXT NOT NULL,
                            sort_order INTEGER NOT NULL,
                            restored_folder_id INTEGER REFERENCES folders(id) ON DELETE SET NULL
                        )
                    """)
                    self.db.execute("ALTER TABLE templates ADD COLUMN trash_folder_id INTEGER REFERENCES trashed_folders(id)")
                    self.db.execute("PRAGMA user_version = 5")
        except Exception:
            self.db.close()
            raise

    def close(self):
        self.db.close()

    def folders(self, query=""):
        return self.db.execute(
            "SELECT id, name FROM folders WHERE instr(name_key, ?) > 0 ORDER BY sort_order, name_key",
            (query.strip().casefold(),),
        ).fetchall()

    def create_folder(self, name):
        name = name.strip()
        if not name:
            raise ValueError("Введите название папки")
        try:
            with self.db:
                return self._insert_folder(name)
        except sqlite3.IntegrityError as error:
            raise DuplicateName("Такая папка уже существует") from error

    def rename_folder(self, folder_id, name):
        name = name.strip()
        if not name:
            raise ValueError("Введите название папки")
        try:
            with self.db:
                self.db.execute(
                    "UPDATE folders SET name = ?, name_key = ? WHERE id = ?",
                    (name, name.casefold(), folder_id),
                )
        except sqlite3.IntegrityError as error:
            raise DuplicateName("Такая папка уже существует") from error

    def info(self, template_id):
        row = self.db.execute(
            "SELECT id, name, folder_id FROM templates WHERE id = ? AND deleted_at IS NULL", (template_id,)
        ).fetchone()
        return Template(*row) if row else None

    def tree_templates(self, query="", *, match_folder_names=True):
        keys = template_search_keys(query)
        columns = ("templates.name_key", "folders.name_key") if match_folder_names else ("templates.name_key",)
        match = " OR ".join(f"instr({column}, ?) > 0" for column in columns for _ in keys)
        parameters = keys * len(columns)
        return [Template(*row) for row in self.db.execute(
            """SELECT templates.id, templates.name, folder_id FROM templates
               LEFT JOIN folders ON folders.id = folder_id
               WHERE deleted_at IS NULL AND (""" + match + """)
               ORDER BY templates.sort_order, templates.name_key""", parameters,
        )]

    def has_templates(self, folder=ALL_FOLDERS):
        clause = "" if folder is ALL_FOLDERS else " AND folder_id IS ?"
        parameters = () if folder is ALL_FOLDERS else (folder,)
        return self.db.execute(
            "SELECT 1 FROM templates WHERE deleted_at IS NULL" + clause + " LIMIT 1", parameters
        ).fetchone() is not None

    def search(self, query="", recent_first=False, folder=ALL_FOLDERS):
        query = query.strip().casefold()
        clause = "" if folder is ALL_FOLDERS else " AND folder_id IS ?"
        parameters = (query,) if folder is ALL_FOLDERS else (query, folder)
        order = "name_key" if folder is ALL_FOLDERS else "sort_order, name_key"
        templates = [
            Template(*row) for row in self.db.execute(
                "SELECT id, name, folder_id FROM templates WHERE deleted_at IS NULL AND instr(name_key, ?) > 0"
                + clause + " ORDER BY " + order, parameters,
            )
        ]
        if query or not recent_first:
            return templates
        recent = self.recent(folder)
        recent_ids = {item.id for item in recent}
        return recent + [item for item in templates if item.id not in recent_ids]

    def recent(self, folder=ALL_FOLDERS):
        clause = "" if folder is ALL_FOLDERS else " AND folder_id IS ?"
        parameters = () if folder is ALL_FOLDERS else (folder,)
        return [
            Template(*row) for row in self.db.execute(
                "SELECT id, name, folder_id FROM templates WHERE deleted_at IS NULL AND last_used IS NOT NULL"
                + clause + " ORDER BY last_used DESC, id DESC LIMIT 5", parameters,
            )
        ]

    def get(self, template_id):
        row = self.db.execute(
            """SELECT contents.html FROM templates JOIN contents USING (id)
               WHERE id = ? AND deleted_at IS NULL""",
            (template_id,),
        ).fetchone()
        return row[0] if row else ""

    def mark_used(self, template_id):
        with self.db:
            self.db.execute(
                "UPDATE templates SET last_used = ? WHERE id = ? AND deleted_at IS NULL",
                (time.time_ns(), template_id),
            )

    def save(self, name, html, previous=None, folder_id=None):
        name = name.strip()
        if not name:
            raise ValueError("Введите название шаблона")
        with self.db:
            name = self._unique_name(name, folder_id, previous)
            if previous is None:
                return self._insert(name, html, folder_id)
            self._place(previous, name, folder_id)
            self.db.execute("UPDATE contents SET html = ? WHERE id = ?", (html, previous))
            return previous

    def rename_template(self, template_id, name):
        name = name.strip()
        if not name:
            raise ValueError("Введите название шаблона")
        with self.db:
            template = self.info(template_id)
            if template is None:
                raise ValueError("Шаблон уже недоступен")
            name = self._unique_name(name, template.folder_id, template_id)
            self._place(template_id, name, template.folder_id)

    def _unique_name(self, name, folder_id, template_id=None, same_content=None):
        candidate = name
        base = re.sub(r" \([2-9][0-9]*\)$| \(1[0-9]+\)$", "", name)
        suffix = 2
        while True:
            row = self.db.execute(
                """SELECT id FROM templates
                   WHERE COALESCE(folder_id, 0) = ? AND name_key = ? AND deleted_at IS NULL AND id IS NOT ?""",
                (folder_id or 0, candidate.casefold(), template_id),
            ).fetchone()
            if row is None:
                return candidate
            if same_content is not None and self.get(row[0]) == same_content:
                return None
            candidate = f"{base} ({suffix})"
            suffix += 1

    def _place(self, template_id, name, folder_id):
        result = self.db.execute(
            """UPDATE templates SET name = ?, name_key = ?,
               sort_order = CASE WHEN folder_id IS ? THEN sort_order ELSE
                   (SELECT COALESCE(MAX(sort_order), 0) + 1 FROM templates
                    WHERE folder_id IS ? AND deleted_at IS NULL) END,
               folder_id = ?
               WHERE id = ? AND deleted_at IS NULL""",
            (name, name.casefold(), folder_id, folder_id, folder_id, template_id),
        )
        if not result.rowcount:
            raise ValueError("Шаблон уже недоступен")

    def move_template(self, template_id, folder_id, anchor=None, after=False):
        self.move_templates([template_id], folder_id, anchor, after)

    def move_templates(self, template_ids, folder_id, anchor=None, after=False):
        if anchor in template_ids:
            return
        with self.db:
            moving = {key: template for key in dict.fromkeys(template_ids) if (template := self.info(key)) is not None}
            if not moving:
                return
            order = [item.id for item in self.search(folder=folder_id) if item.id not in moving]
            index = order.index(anchor) + int(after) if anchor in order else len(order)
            order[index:index] = moving
            for key, template in moving.items():
                name = self._unique_name(template.name, folder_id, key)
                self._place(key, name, folder_id)
            self.db.executemany(
                "UPDATE templates SET sort_order = ? WHERE id = ?", enumerate(order, 1),
            )

    def move_folder(self, folder_id, anchor=None, after=False):
        order = [item_id for item_id, _ in self.folders() if item_id != folder_id]
        if anchor == folder_id:
            return
        index = order.index(anchor) + int(after) if anchor in order else len(order)
        order.insert(index, folder_id)
        with self.db:
            self.db.executemany(
                "UPDATE folders SET sort_order = ? WHERE id = ?", enumerate(order, 1)
            )

    def delete(self, template_id):
        deleted = self.delete_templates([template_id])
        return deleted[0][0] if deleted else None

    def delete_templates(self, template_ids):
        _, deleted = self.delete_selection([], template_ids)
        return deleted

    def delete_selection(self, folder_ids, template_ids):
        archived_folders = []
        deleted = []
        timestamp = time.time_ns()
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            for folder_id in folder_ids:
                folder = self.db.execute(
                    "SELECT name, sort_order FROM folders WHERE id = ?", (folder_id,),
                ).fetchone()
                if folder is None:
                    continue
                archive = self.db.execute(
                    "INSERT INTO trashed_folders(name, sort_order) VALUES (?, ?)", folder,
                ).lastrowid
                archived_folders.append(archive)
                self.db.execute(
                    """UPDATE templates SET deleted_at = ?, trash_folder_id = ?
                       WHERE folder_id = ? AND deleted_at IS NULL""",
                    (timestamp, archive, folder_id),
                )
                self.db.execute("UPDATE templates SET folder_id = NULL WHERE folder_id = ?", (folder_id,))
                self.db.execute("DELETE FROM folders WHERE id = ?", (folder_id,))
            for key in template_ids:
                row = self.db.execute(
                    "UPDATE templates SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL RETURNING id, name",
                    (timestamp, key),
                ).fetchone()
                if row is not None:
                    deleted.append(row)
        return archived_folders, deleted

    def deleted(self):
        return self.db.execute(
            "SELECT id, name FROM templates WHERE deleted_at IS NOT NULL ORDER BY deleted_at DESC, id DESC"
        ).fetchall()

    def trash_contents(self):
        folders = self.db.execute("SELECT id, name FROM trashed_folders ORDER BY id DESC").fetchall()
        templates = self.db.execute("""
            SELECT id, name, trash_folder_id FROM templates
            WHERE deleted_at IS NOT NULL
            ORDER BY deleted_at DESC, sort_order, id
        """).fetchall()
        return folders, templates

    def clear_trash(self):
        with self.db:
            self.db.execute(
                "DELETE FROM contents WHERE id IN (SELECT id FROM templates WHERE deleted_at IS NOT NULL)"
            )
            self.db.execute("DELETE FROM templates WHERE deleted_at IS NOT NULL")
            self.db.execute("DELETE FROM trashed_folders")

    def restore(self, template_id, name):
        self.restore_templates([(template_id, name)])

    def restore_templates(self, templates):
        with self.db:
            for template_id, name in templates:
                self._restore_template(template_id, name)

    def restore_selection(self, folder_ids, template_ids):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            for archive in folder_ids:
                if self._restore_folder_location(archive) is None:
                    continue
                rows = self.db.execute(
                    "SELECT id FROM templates WHERE trash_folder_id = ? ORDER BY sort_order, id", (archive,),
                ).fetchall()
                for (template_id,) in rows:
                    self._restore_template(template_id)
                self.db.execute("DELETE FROM trashed_folders WHERE id = ?", (archive,))
            for template_id in template_ids:
                self._restore_template(template_id)

    def _restore_folder_location(self, archive):
        row = self.db.execute(
            "SELECT name, sort_order, restored_folder_id FROM trashed_folders WHERE id = ?", (archive,),
        ).fetchone()
        if row is None:
            return None
        name, sort_order, folder_id = row
        if folder_id is not None:
            return folder_id
        candidate = name
        suffix = 2
        while self.db.execute("SELECT 1 FROM folders WHERE name_key = ?", (candidate.casefold(),)).fetchone():
            candidate = f"{name} ({suffix})"
            suffix += 1
        folder_id = self._insert_folder(candidate)
        self.db.execute("UPDATE folders SET sort_order = ? WHERE id = ?", (sort_order, folder_id))
        self.db.execute("UPDATE trashed_folders SET restored_folder_id = ? WHERE id = ?", (folder_id, archive))
        return folder_id

    def _restore_template(self, template_id, name=None):
        row = self.db.execute(
            "SELECT name, folder_id, trash_folder_id FROM templates WHERE id = ? AND deleted_at IS NOT NULL",
            (template_id,),
        ).fetchone()
        if row is None:
            return
        original_name, folder_id, archive = row
        name = original_name if name is None else name.strip()
        if not name:
            raise ValueError("Введите название шаблона")
        if archive is not None:
            folder_id = self._restore_folder_location(archive)
        name = self._unique_name(name, folder_id)
        self.db.execute(
            """UPDATE templates SET name = ?, name_key = ?, folder_id = ?, deleted_at = NULL,
                       trash_folder_id = NULL WHERE id = ?""",
            (name, name.casefold(), folder_id, template_id),
        )
        if archive is not None:
            self.db.execute(
                """DELETE FROM trashed_folders WHERE id = ?
                   AND NOT EXISTS (SELECT 1 FROM templates WHERE trash_folder_id = ?)""",
                (archive, archive),
            )

    @staticmethod
    def _read_json(path):
        class ObjectPairs(list):
            pass

        with path.open(encoding="utf-8-sig") as file:
            data = json.load(file, object_pairs_hook=ObjectPairs)
        message = "Файл должен содержать названия шаблонов и их текст в формате JSON"
        if not isinstance(data, ObjectPairs):
            raise ValueError(message)
        document = dict(data)
        stored = document.get("templates")
        version = document.get("format")
        if (version == "TaskHelper/2" and isinstance(stored, ObjectPairs)) or (
            version == "TaskHelper/3" and type(stored) is list
        ):
            folders = document.get("folders")
            if type(folders) is not list or any(not isinstance(name, str) or not name.strip() for name in folders):
                raise ValueError("Неверный список папок в файле шаблонов")
            entries = []
            records = stored if version == "TaskHelper/2" else [(None, value) for value in stored]
            for name, value in records:
                if not isinstance(value, ObjectPairs):
                    raise ValueError(message)
                item = dict(value)
                if version == "TaskHelper/3":
                    name = item.get("name")
                html, folder = item.get("html"), item.get("folder")
                if not isinstance(name, str) or not name.strip() or not isinstance(html, str) or (
                    folder is not None and not isinstance(folder, str)
                ):
                    raise ValueError(message)
                entries.append((name, html, folder))
            keys = {name.strip().casefold() for name in folders}
            if any(folder is not None and folder.strip().casefold() not in keys for _, _, folder in entries):
                raise ValueError("В файле указан шаблон из неизвестной папки")
            return ImportData(folders, entries, document.get("backup") is True)
        if any(not name.strip() or not isinstance(html, str) for name, html in data):
            raise ValueError(message)
        return ImportData([], [(name, html, None) for name, html in data], False)

    def prepare_import(self, path):
        data = self._read_json(path)
        if path.name.casefold() in (BACKUP_FILENAME.casefold(), BACKUP_PREVIOUS.casefold(), BACKUP_OLDER.casefold()):
            return data._replace(backup=True)
        return data

    def import_json(self, path):
        return self.import_data(self.prepare_import(path))

    def import_data(self, data):
        with self.db:
            return self._import(*data)

    def _import(self, folders, data, backup=False):
        added = renamed = skipped = 0
        folder_ids = {name.casefold(): folder_id for folder_id, name in self.folders()}
        for folder in folders:
            name = folder.strip()
            key = name.casefold()
            if key not in folder_ids:
                folder_ids[key] = self._insert_folder(name)
        for name, html, folder in data:
            name = name.strip()
            folder_id = folder_ids[folder.strip().casefold()] if folder is not None else None
            unique_name = self._unique_name(name, folder_id, same_content=html if backup else None)
            if unique_name is None:
                skipped += 1
                continue
            renamed += int(unique_name != name)
            self._insert(unique_name, html, folder_id)
            added += 1
        return ImportResult(added, renamed, skipped)

    def _insert(self, name, html, folder_id):
        row = self.db.execute(
            """INSERT INTO templates (name, name_key, folder_id, sort_order)
               VALUES (?, ?, ?, (SELECT COALESCE(MAX(sort_order), 0) + 1 FROM templates
                                WHERE folder_id IS ? AND deleted_at IS NULL))""",
            (name, name.casefold(), folder_id, folder_id),
        )
        self.db.execute("INSERT INTO contents (id, html) VALUES (?, ?)", (row.lastrowid, html))
        return row.lastrowid

    def _insert_folder(self, name):
        row = self.db.execute(
            """INSERT INTO folders (name, name_key, sort_order)
               VALUES (?, ?, (SELECT COALESCE(MAX(sort_order), 0) + 1 FROM folders))""",
            (name, name.casefold()),
        )
        return row.lastrowid

    def backup_json(self, directory, preserve_existing=False):
        current = directory / BACKUP_FILENAME
        pending = directory / ".taskhelper-backup-pending"
        if pending.is_dir():
            self._publish_backup(directory, pending)
        if preserve_existing and current.is_file():
            return
        with TemporaryDirectory(prefix=".taskhelper-backup-", dir=directory) as temporary:
            stage = Path(temporary) / "snapshot"
            stage.mkdir()
            snapshot = stage / BACKUP_FILENAME
            self.export_json(snapshot, backup=True)
            if not current.is_file():
                snapshot.replace(current)
                return
            if filecmp.cmp(current, snapshot, shallow=False):
                return

            previous = directory / BACKUP_PREVIOUS
            staged_previous = stage / BACKUP_PREVIOUS
            staged_older = stage / BACKUP_OLDER
            self._stage_backup(current, staged_previous)
            if previous.is_file():
                self._stage_backup(previous, staged_older)

            # Keep staged history across retries until every replacement succeeds.
            stage.rename(pending)
            self._publish_backup(directory, pending)

    @staticmethod
    def _publish_backup(directory, pending):
        for filename in (BACKUP_FILENAME, BACKUP_OLDER, BACKUP_PREVIOUS):
            staged = pending / filename
            if staged.is_file():
                staged.replace(directory / filename)
        pending.rmdir()

    @staticmethod
    def _stage_backup(source, staged):
        with source.open("rb") as old, staged.open("wb") as copy:
            shutil.copyfileobj(old, copy)
            copy.flush()
            os.fsync(copy.fileno())

    def export_json(self, path, backup=False):
        if path.resolve() == Path(self.db.execute("PRAGMA database_list").fetchone()[2]).resolve():
            raise ValueError("Выберите отдельный файл для экспорта")
        temp_path = None
        folders = [name for _, name in self.folders()]
        structured = bool(folders) or backup
        try:
            with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as file:
                temp_path = Path(file.name)
                if structured:
                    file.write('{"format":"TaskHelper/3","backup":true,"folders":' if backup else
                               '{"format":"TaskHelper/3","folders":')
                    json.dump(folders, file, ensure_ascii=False)
                    file.write(',"templates":[')
                else:
                    file.write("{")
                separator = "\n"
                for name, html, folder in self.db.execute(
                    """SELECT templates.name, html, folders.name FROM templates JOIN contents USING (id)
                       LEFT JOIN folders ON folders.id = templates.folder_id
                       WHERE deleted_at IS NULL ORDER BY templates.sort_order, templates.name_key"""
                ):
                    file.write(separator)
                    file.write("  ")
                    if structured:
                        json.dump({"name": name, "html": html, "folder": folder}, file, ensure_ascii=False)
                    else:
                        json.dump(name, file, ensure_ascii=False)
                        file.write(": ")
                        json.dump(html, file, ensure_ascii=False)
                    separator = ",\n"
                file.write("\n]}\n" if structured else "\n}\n")
                file.flush()
                os.fsync(file.fileno())
            temp_path.replace(path)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
