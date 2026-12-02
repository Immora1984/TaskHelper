import base64
import ctypes
import os
import sys
from ctypes import wintypes
from pathlib import Path
from sqlite3 import Error as SQLiteError

from PySide6.QtCore import (
    QAbstractNativeEventFilter, QBuffer, QIODevice, QLibraryInfo, QLockFile,
    QPoint, QSignalBlocker, QSize, Qt, QTimer, QTranslator, QUrl, Signal,
)
from PySide6.QtGui import (
    QColor, QCursor, QDesktopServices, QFont, QIcon, QImage, QKeySequence,
    QPainter, QPainterPath, QPen, QPixmap, QShortcut, QTextImageFormat,
)
from PySide6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMenu, QPushButton, QSplitter, QStackedWidget,
    QSystemTrayIcon, QTextEdit, QVBoxLayout, QWidget,
)

from storage import DuplicateName, TemplateStore
from rich_clipboard import clipboard_data


ROOT = Path(__file__).resolve().parent
HOTKEY_ID = 1
PREVIEW_COPY_FORMAT = "application/x-taskhelper-preview-selection"
STYLE = """
QDialog { background: #f4f6fb; color: #17213a; }
QLineEdit, QListWidget, QTextEdit {
    background: white; color: #17213a; border: 1px solid #d6deed;
    border-radius: 9px; padding: 8px; selection-background-color: #3c55ca;
}
QListWidget::item { padding: 5px; }
QPushButton { background: #e4e9fa; color: #152047; border: 0;
              border-radius: 8px; padding: 8px 13px; }
QPushButton:hover { background: #cfd9f8; }
QPushButton:checked { background: #3a50c2; color: white; }
QPushButton:default { background: #3a50c2; color: white; }
QPushButton:disabled { color: #6b7182; background: #e9ebf1; }
QPushButton#templatesButton { padding: 0; border: 1px solid transparent; }
QPushButton#templatesButton:focus { border-color: #3a50c2; }
QLabel#searchStateMessage { color: #17213a; }
QLabel#dialogMessage { color: #000000; font-weight: normal; }
"""


class Prompt(QDialog):
    def __init__(self, parent, title, text):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(310)
        self.content = QVBoxLayout(self)
        self.content.setContentsMargins(24, 24, 24, 18)
        self.content.setSpacing(18)
        message = QLabel(text)
        message.setObjectName("dialogMessage")
        message.setTextFormat(Qt.TextFormat.PlainText)
        message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        message.setWordWrap(True)
        self.content.addWidget(message)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        self.actions.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.content.addLayout(self.actions)

    def add_action(self, text, result, default=False):
        button = QPushButton(text, autoDefault=False)
        button.setDefault(default)
        button.clicked.connect(lambda: self.done(result))
        self.actions.addWidget(button)
        if default:
            button.setFocus()

    def run(self):
        result = self.exec()
        self.deleteLater()
        return result

    @classmethod
    def inform(cls, parent, title, text):
        dialog = cls(parent, title, text)
        dialog.add_action("ОК", cls.DialogCode.Accepted, default=True)
        dialog.run()

    @classmethod
    def ask_name(cls, parent, title, text, name):
        dialog = cls(parent, title, text)
        field = QLineEdit(name)
        field.setAccessibleName("Название шаблона")
        dialog.content.insertWidget(1, field)
        dialog.add_action("Отмена", cls.DialogCode.Rejected)
        dialog.add_action("ОК", cls.DialogCode.Accepted, default=True)
        field.setFocus()
        field.selectAll()
        accepted = dialog.exec() == cls.DialogCode.Accepted
        name = field.text()
        dialog.deleteLater()
        return name, accepted


def home_icon():
    pixmap = QPixmap(40, 40)
    pixmap.fill(Qt.GlobalColor.transparent)
    pixmap.setDevicePixelRatio(2)
    outline = QPainterPath()
    outline.moveTo(2, 9)
    outline.lineTo(10, 2.5)
    outline.lineTo(18, 9)
    outline.moveTo(4, 7.5)
    outline.lineTo(4, 17)
    outline.lineTo(8, 17)
    outline.lineTo(8, 12)
    outline.lineTo(12, 12)
    outline.lineTo(12, 17)
    outline.lineTo(16, 17)
    outline.lineTo(16, 7.5)
    with QPainter(pixmap) as painter:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor("#263884"), 1.65)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawPath(outline)
    return QIcon(pixmap)


class GlobalHotkey(QAbstractNativeEventFilter):
    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            event = wintypes.MSG.from_address(int(message))
            if event.message == 0x0312 and event.wParam == HOTKEY_ID:
                self.callback()
                return True, 0
        return False, 0


class RichText(QTextEdit):
    clicked = Signal(QPoint)

    def __init__(self, **properties):
        super().__init__(**properties)
        self.press_position = None

    def insert_image(self, image):
        if image.isNull():
            return False
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not image.save(buffer, "PNG"):
            return False
        source = "data:image/png;base64," + base64.b64encode(buffer.data().data()).decode("ascii")
        self.document().addResource(self.document().ResourceType.ImageResource, QUrl(source), image)
        fmt = QTextImageFormat()
        fmt.setName(source)
        if image.width() > 560:
            fmt.setWidth(560)
            fmt.setHeight(560 * image.height() / image.width())
        self.textCursor().insertImage(fmt)
        return True

    def insertFromMimeData(self, source):
        if source.hasImage() and not source.hasHtml():
            image = source.imageData()
            if isinstance(image, QImage) and self.insert_image(image):
                return
        super().insertFromMimeData(source)

    def copy_template(self, all_content):
        cursor = self.textCursor()
        if all_content:
            cursor.select(cursor.SelectionType.Document)
        if not cursor.hasSelection():
            return False
        QApplication.clipboard().setMimeData(clipboard_data(cursor))
        return True

    def createMimeDataFromSelection(self):
        cursor = self.textCursor()
        mime = clipboard_data(cursor)
        if self.isReadOnly() and cursor.hasSelection():
            mime.setData(PREVIEW_COPY_FORMAT, b"1")
        return mime


    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.press_position = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.press_position is not None and not self.is_click(event):
            self.press_position = None
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        start = None
        if event.button() == Qt.MouseButton.LeftButton:
            if self.press_position is not None and self.is_click(event):
                start = self.press_position
            self.press_position = None
        super().mouseReleaseEvent(event)
        if start is None:
            return
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            target = self.anchorAt(event.position().toPoint())
            if target and target == self.anchorAt(start):
                url = QUrl(target)
                if url.isValid() and url.host() and url.scheme() in ("http", "https"):
                    QDesktopServices.openUrl(url)
        elif not self.textCursor().hasSelection():
            self.clicked.emit(event.globalPosition().toPoint())

    def is_click(self, event):
        distance = (event.position().toPoint() - self.press_position).manhattanLength()
        return distance < QApplication.startDragDistance()


class Editor(QDialog):
    saved = Signal()

    def __init__(self, store, name, parent=None):
        super().__init__(parent)
        self.store = store
        self.name = name
        self.setWindowTitle("Новый шаблон" if name is None else "Редактирование шаблона")
        self.resize(690, 480)
        layout = QVBoxLayout(self)
        self.text = RichText()
        self.text.setPlaceholderText("Введите текст шаблона")
        toolbar = QHBoxLayout()
        self.bold = self.format_button("Жирный", "Ctrl+B", self.toggle_bold)
        self.underline = self.format_button("Подчеркнуть", "Ctrl+U", self.toggle_underline)
        bold_font = self.bold.font()
        bold_font.setBold(True)
        self.bold.setFont(bold_font)
        underline_font = self.underline.font()
        underline_font.setUnderline(True)
        self.underline.setFont(underline_font)
        toolbar.addWidget(self.bold)
        toolbar.addWidget(self.underline)
        toolbar.addStretch()
        self.text.currentCharFormatChanged.connect(self.update_format_actions)
        layout.addLayout(toolbar)
        layout.addWidget(self.text)
        if name is not None:
            self.text.setHtml(store.get(name))
        self.text.document().setModified(False)
        save = QPushButton("Добавить" if name is None else "Сохранить")
        save.clicked.connect(self.save)
        layout.addWidget(save, alignment=Qt.AlignmentFlag.AlignRight)
        self.text.setFocus()

    def format_button(self, label, shortcut, callback):
        button = QPushButton(label, checkable=True, autoDefault=False)
        button.setShortcut(QKeySequence(shortcut))
        button.setToolTip(shortcut)
        button.clicked.connect(callback)
        return button

    def update_format_actions(self, fmt):
        self.bold.setChecked(fmt.fontWeight() >= QFont.Weight.Bold)
        self.underline.setChecked(fmt.fontUnderline())

    def toggle_bold(self, enabled):
        self.text.setFontWeight(QFont.Weight.Bold if enabled else QFont.Weight.Normal)
        self.text.setFocus()

    def toggle_underline(self, enabled):
        self.text.setFontUnderline(enabled)
        self.text.setFocus()

    def save(self):
        if self.save_changes():
            self.accept()

    def save_changes(self):
        if self.text.document().isEmpty():
            Prompt.inform(self, "Шаблон", "Добавьте содержимое шаблона")
            return False
        name = self.name or ""
        while True:
            name, ok = Prompt.ask_name(self, "Название шаблона", "Введите уникальное название.", name)
            if not ok:
                return False
            try:
                self.store.save(name, self.text.toHtml(), self.name)
            except ValueError as error:
                Prompt.inform(self, "Название шаблона", str(error))
                continue
            except (OSError, SQLiteError) as error:
                Prompt.inform(self, "Ошибка сохранения", str(error))
                return False
            self.text.document().setModified(False)
            self.saved.emit()
            return True

    def confirm_leave(self):
        if not self.text.document().isModified():
            return True
        discard_changes = 2
        dialog = Prompt(self, "Изменения не сохранены", "Изменения не сохранены")
        dialog.add_action("Продолжить без сохранения", discard_changes)
        dialog.add_action("Сохранить и продолжить", QDialog.DialogCode.Accepted, default=True)
        choice = dialog.run()
        if choice == QDialog.DialogCode.Accepted:
            return self.save_changes()
        return choice == discard_changes

    def reject(self):
        if self.confirm_leave():
            super().reject()


class CopyNotice(QLabel):
    def __init__(self):
        super().__init__("Скопировано")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setStyleSheet("background: #17213a; color: white; font-weight: bold; padding: 7px 12px;")
        self.adjustSize()
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.hide)

    def show_near(self, position):
        screen = QApplication.screenAt(position) or QApplication.primaryScreen()
        area = screen.availableGeometry()
        x = position.x() + 14
        y = position.y() + 18
        if x + self.width() > area.x() + area.width():
            x = position.x() - self.width() - 8
        if y + self.height() > area.y() + area.height():
            y = position.y() - self.height() - 8
        self.move(max(area.left(), x), max(area.top(), y))
        self.show()
        self.timer.start(1600)


class Search(QDialog):
    home_requested = Signal()
    add_requested = Signal()

    def __init__(self, store):
        super().__init__()
        self.store = store
        self.copy_notice = CopyNotice()
        self.setWindowTitle("TaskHelper")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.resize(670, 340)
        layout = QVBoxLayout(self)
        self.query = QLineEdit(placeholderText="Найти шаблон")
        self.results = QListWidget()
        self.results.setMinimumWidth(170)
        self.results.setUniformItemSizes(True)
        self.preview = RichText(readOnly=True)
        self.preview_name = None
        self.preview.setPlaceholderText("Здесь появится шаблон")
        panes = QSplitter()
        panes.addWidget(self.results)
        panes.addWidget(self.preview)
        panes.setSizes([200, 470])
        self.pages = QStackedWidget()
        self.pages.addWidget(panes)
        self.empty_state = QWidget()
        empty_layout = QVBoxLayout(self.empty_state)
        empty_layout.addStretch()
        self.empty_message = QLabel()
        self.empty_message.setObjectName("searchStateMessage")
        self.empty_message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self.empty_message)
        self.empty_action = QPushButton(autoDefault=False)
        self.empty_action.clicked.connect(self.handle_empty_action)
        empty_layout.addWidget(self.empty_action, alignment=Qt.AlignmentFlag.AlignHCenter)
        empty_layout.addStretch()
        self.pages.addWidget(self.empty_state)
        self.collection_empty = False
        self.status = QLabel()
        self.copy_selection = QPushButton("Копировать выделенное")
        self.copy_all = QPushButton("Копировать всё")
        self.copy_all.setDefault(True)
        self.copy_selection.setAutoDefault(False)
        buttons = QHBoxLayout()
        buttons.addWidget(self.status, 1)
        buttons.addWidget(self.copy_selection)
        buttons.addWidget(self.copy_all)
        header = QHBoxLayout()
        header_height = max(38, self.query.sizeHint().height())
        self.query.setFixedHeight(header_height)
        header.addWidget(self.query, 1)
        home_button = QPushButton()
        home_button.setObjectName("templatesButton")
        home_button.setIcon(home_icon())
        home_button.setIconSize(QSize(20, 20))
        home_button.setFixedSize(header_height, header_height)
        home_button.setToolTip("Шаблоны")
        home_button.setAccessibleName("Шаблоны")
        home_button.setAutoDefault(False)
        home_button.clicked.connect(self.open_home)
        header.addWidget(home_button, alignment=Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(header)
        layout.addWidget(self.pages, 1)
        layout.addLayout(buttons)
        self.query.textChanged.connect(self.refresh)
        for key, step in (("Down", 1), ("Up", -1)):
            shortcut = QShortcut(QKeySequence(key), self.query)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(lambda offset=step: self.move_result(offset))
        self.results.currentTextChanged.connect(self.show_template)
        self.results.itemDoubleClicked.connect(lambda: self.copy_clicked(QCursor.pos()))
        self.preview.selectionChanged.connect(self.update_selection)
        self.preview.clicked.connect(self.copy_clicked)
        QApplication.clipboard().dataChanged.connect(self.track_selection_copy)
        self.copy_selection.clicked.connect(lambda: self.copy(False))
        self.copy_all.clicked.connect(lambda: self.copy(True))
        self.show_template("")

    def refresh(self):
        names = self.store.search(self.query.text(), recent_first=True)
        self.collection_empty = not names and (
            not self.query.text().strip() or not self.store.has_templates()
        )
        with QSignalBlocker(self.results):
            self.results.clear()
            self.results.addItems(names)
            self.results.setCurrentRow(0)
        self.show_template(names[0] if names else "")
        self.pages.setCurrentIndex(0 if names else 1)
        if not names:
            if self.collection_empty:
                self.empty_message.setText("Шаблонов пока нет")
                self.empty_action.setText("Добавить шаблон")
            else:
                self.empty_message.setText("По этому запросу ничего не найдено")
                self.empty_action.setText("Очистить поиск")

    def handle_empty_action(self):
        if self.collection_empty:
            self.add_requested.emit()
        else:
            self.query.clear()
            self.query.setFocus()

    def move_result(self, step):
        row = self.results.currentRow() + step
        if 0 <= row < self.results.count():
            self.results.setCurrentRow(row)

    def show_template(self, name):
        self.status.clear()
        if self.preview_name != name:
            self.preview.setHtml(self.store.get(name) if name else "")
            self.preview_name = name
        self.copy_all.setEnabled(bool(name))
        self.update_selection()

    def update_selection(self):
        self.copy_selection.setEnabled(self.preview.textCursor().hasSelection())

    def copy(self, all_content):
        if self.preview.copy_template(all_content):
            self.mark_used()
            self.hide()
            return True
        return False

    def mark_used(self):
        item = self.results.currentItem()
        if item:
            try:
                self.store.mark_used(item.text())
            except SQLiteError as error:
                self.status.setText(f"Не удалось обновить недавние шаблоны: {error}")

    def track_selection_copy(self):
        if self.isVisible():
            mime = QApplication.clipboard().mimeData()
            if mime is not None and mime.hasFormat(PREVIEW_COPY_FORMAT):
                self.mark_used()

    def copy_clicked(self, position):
        if self.copy(True):
            self.copy_notice.show_near(position)

    def open_home(self):
        self.home_requested.emit()

    def summon(self):
        self.copy_notice.hide()
        with QSignalBlocker(self.query):
            self.query.clear()
        self.refresh()
        self.showNormal()
        self.raise_()
        self.activateWindow()
        # A registered hotkey grants foreground activation on Windows.
        ctypes.windll.user32.SetForegroundWindow(wintypes.HWND(int(self.winId())))
        self.query.setFocus()


class Home(QDialog):
    def __init__(self, store, edit, changed):
        super().__init__()
        self.store = store
        self.changed = changed
        self.setWindowTitle("TaskHelper · Шаблоны")
        self.resize(480, 390)
        layout = QVBoxLayout(self)
        self.query = QLineEdit(placeholderText="Поиск по названию шаблона")
        self.query.textChanged.connect(self.refresh)
        layout.addWidget(self.query)
        self.names = QListWidget()
        self.names.setAccessibleName("Все шаблоны")
        self.names.setUniformItemSizes(True)
        layout.addWidget(self.names)
        actions = QHBoxLayout()
        for label, callback in (
            ("Добавить новый", lambda: edit()),
            ("Редактировать", lambda: self.with_selection(edit)),
            ("Удалить", lambda: self.with_selection(self.delete)),
        ):
            button = QPushButton(label)
            button.clicked.connect(callback)
            actions.addWidget(button)
        self.names.itemDoubleClicked.connect(lambda item: edit(item.text()))
        layout.addLayout(actions)
        tools = QHBoxLayout()
        for label, callback in (
            ("Корзина", self.show_trash),
            ("Импорт", self.import_templates),
            ("Экспорт", self.export_templates),
        ):
            button = QPushButton(label)
            button.clicked.connect(callback)
            tools.addWidget(button)
        tools.addStretch()
        layout.addLayout(tools)
        self.undo_delete = QPushButton("Шаблон удалён. Отменить")
        self.undo_delete.clicked.connect(self.restore_last_deleted)
        self.undo_delete.hide()
        self.last_deleted = None
        layout.addWidget(self.undo_delete)
        self.refresh()

    def refresh(self):
        self.names.clear()
        self.names.addItems(self.store.search(self.query.text()))
        self.names.setCurrentRow(0)

    def with_selection(self, callback):
        item = self.names.currentItem()
        if item:
            callback(item.text())

    def delete(self, name):
        dialog = Prompt(self, "Удаление шаблона", "Вы точно хотите удалить шаблон?")
        dialog.add_action("Нет", QDialog.DialogCode.Rejected, default=True)
        dialog.add_action("Да", QDialog.DialogCode.Accepted)
        if dialog.run() != QDialog.DialogCode.Accepted:
            return
        try:
            template_id = self.store.delete(name)
        except (OSError, SQLiteError) as error:
            Prompt.inform(self, "Ошибка удаления", str(error))
            return
        if template_id is not None:
            self.last_deleted = (template_id, name)
            self.undo_delete.show()
        self.changed()

    def restore_last_deleted(self):
        if self.last_deleted is not None:
            self.restore(*self.last_deleted, parent=self)

    def restore(self, template_id, name, parent):
        while True:
            try:
                self.store.restore(template_id, name)
                break
            except DuplicateName:
                name, accepted = Prompt.ask_name(
                    parent, "Восстановление шаблона",
                    "Такое название уже занято. Введите новое название.", name,
                )
                if not accepted:
                    return False
            except (ValueError, SQLiteError) as error:
                Prompt.inform(parent, "Ошибка восстановления", str(error))
                return False
        if self.last_deleted is not None and template_id == self.last_deleted[0]:
            self.last_deleted = None
            self.undo_delete.hide()
        self.changed()
        return True

    def show_trash(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Корзина")
        dialog.resize(440, 290)
        layout = QVBoxLayout(dialog)
        items = QListWidget()
        items.setUniformItemSizes(True)
        empty = QLabel("Удалённых шаблонов нет")
        layout.addWidget(empty)
        layout.addWidget(items)
        restore = QPushButton("Восстановить")
        layout.addWidget(restore, alignment=Qt.AlignmentFlag.AlignRight)

        def refresh():
            items.clear()
            for template_id, name in self.store.deleted():
                item = QListWidgetItem(name)
                item.setData(Qt.ItemDataRole.UserRole, template_id)
                items.addItem(item)
            empty.setVisible(items.count() == 0)
            items.setCurrentRow(0)
            restore.setEnabled(items.currentItem() is not None)

        def restore_selected():
            item = items.currentItem()
            if item and self.restore(item.data(Qt.ItemDataRole.UserRole), item.text(), parent=dialog):
                refresh()

        restore.clicked.connect(restore_selected)
        refresh()
        dialog.exec()
        dialog.deleteLater()

    def import_templates(self):
        file, _ = QFileDialog.getOpenFileName(self, "Импорт шаблонов", "", "Шаблоны JSON (*.json)")
        if not file:
            return
        try:
            added, skipped = self.store.import_json(Path(file))
        except (OSError, ValueError, SQLiteError) as error:
            Prompt.inform(self, "Ошибка импорта", str(error))
            return
        self.changed()
        Prompt.inform(
            self, "Импорт шаблонов",
            f"Успешно импортировано!\n\nДобавлено: {added}. Пропущено совпадений: {skipped}.",
        )

    def export_templates(self):
        file, _ = QFileDialog.getSaveFileName(
            self, "Экспорт шаблонов", "TaskHelper.json", "Шаблоны JSON (*.json)"
        )
        if not file:
            return
        path = Path(file)
        if not path.suffix:
            path = path.with_suffix(".json")
        try:
            self.store.export_json(path)
        except (OSError, ValueError, SQLiteError) as error:
            Prompt.inform(self, "Ошибка экспорта", str(error))
            return
        Prompt.inform(self, "Экспорт шаблонов", "Успешно экспортировано!")


class AppWindows:
    def __init__(self, store):
        self.store = store
        self.search = Search(store)
        self.home = Home(store, self.edit, self.refresh)
        self.active = None
        self.search.home_requested.connect(self.show_home)
        self.search.add_requested.connect(self.edit)

    def leave(self):
        if QApplication.activeModalWidget() is not None:
            return False
        if isinstance(self.active, Editor):
            editor = self.active
            if not editor.confirm_leave():
                return False
            self.active = None
            editor.done(QDialog.DialogCode.Rejected)
        elif self.active is not None:
            self.active.hide()
        return True

    def show(self, window):
        if self.active is not window and not self.leave():
            return
        self.search.copy_notice.hide()
        self.active = window
        if window is self.search:
            self.search.summon()
        else:
            window.showNormal()
            window.raise_()
            window.activateWindow()

    def show_search(self):
        self.show(self.search)

    def show_home(self):
        self.show(self.home)

    def edit(self, name=None):
        if isinstance(self.active, Editor) and self.active.name == name:
            self.show(self.active)
        elif self.leave():
            editor = Editor(self.store, name)
            editor.saved.connect(self.refresh)
            editor.finished.connect(lambda: self.finish_edit(editor))
            self.active = editor
            self.show(editor)

    def finish_edit(self, editor):
        editor.deleteLater()
        if self.active is editor:
            self.active = None
            self.show_home()

    def refresh(self):
        self.home.refresh()
        self.search.preview_name = None
        if self.search.isVisible():
            self.search.refresh()

    def quit(self):
        if self.leave():
            QApplication.quit()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("TaskHelper")
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    translator = QTranslator(app)
    if translator.load("qtbase_ru", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)
    icon = QIcon(str(ROOT / "taskhelper.ico"))
    app.setWindowIcon(icon)
    data = Path(os.environ["LOCALAPPDATA"]) / "TaskHelper"
    try:
        data.mkdir(parents=True, exist_ok=True)
        lock = QLockFile(str(data / "TaskHelper.lock"))
        if not lock.tryLock(0):
            Prompt.inform(None, "TaskHelper", "TaskHelper уже запущен или папка данных недоступна.")
            return 1
        store = TemplateStore(data / "templates.sqlite3", legacy_path=data / "templates.json")
    except (OSError, ValueError, SQLiteError) as error:
        Prompt.inform(None, "TaskHelper", str(error))
        return 1
    if not QSystemTrayIcon.isSystemTrayAvailable():
        Prompt.inform(None, "TaskHelper", "Область уведомлений Windows недоступна.")
        return 1

    windows = AppWindows(store)
    tray = QSystemTrayIcon(icon, app)
    tray.setToolTip("TaskHelper")
    menu = QMenu()
    menu.addAction("Шаблоны", windows.show_home)
    menu.addAction("Добавить новый", lambda: windows.edit())
    menu.addAction("Поиск", windows.show_search)
    menu.addSeparator()
    menu.addAction("Выход", windows.quit)
    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: windows.show_search() if reason == QSystemTrayIcon.ActivationReason.Trigger else None
    )
    tray.show()

    hotkey = GlobalHotkey(windows.show_search)
    app.installNativeEventFilter(hotkey)
    user32 = ctypes.windll.user32
    registered = user32.RegisterHotKey(None, HOTKEY_ID, 0x4002, 0x20)
    if not registered:
        tray.showMessage("TaskHelper", "Ctrl + пробел недоступно. Откройте «Поиск» в трее.")
    try:
        return app.exec()
    finally:
        if registered:
            user32.UnregisterHotKey(None, HOTKEY_ID)
        tray.hide()
        store.close()
        lock.unlock()


if __name__ == "__main__":
    sys.exit(main())
