import base64
import ctypes
import hashlib
import math
import os
import re
import sys
from ctypes import wintypes
from pathlib import Path
from sqlite3 import Error as SQLiteError
from threading import Thread

from PySide6.QtCore import (
    QAbstractNativeEventFilter, QEvent, QItemSelectionModel, QLibraryInfo, QLockFile,
    QMimeData, QObject, QPoint, QRect, QRectF, QSettings, QSignalBlocker, QSize, Qt, QTimer, QTranslator, QUrl, Signal,
)
from PySide6.QtGui import (
    QColor, QCursor, QDesktopServices, QDrag, QFont, QIcon, QIconEngine, QImage, QKeySequence,
    QPainter, QPainterPath, QPalette, QPen, QPixmap, QRegion, QShortcut, QTextCharFormat, QTextCursor, QTextDocument,
    QTextFormat, QTextImageFormat, QTextLayout, QTextListFormat,
)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QDialog, QFileDialog, QFrame, QGraphicsScene, QGraphicsView,
    QHBoxLayout, QLabel, QLineEdit, QListView,
    QMenu, QPushButton, QSplitter, QStackedWidget, QStyle, QStyledItemDelegate, QStyleOption, QStyleOptionViewItem,
    QSystemTrayIcon, QTextEdit, QTreeWidget, QTreeWidgetItem, QTreeWidgetItemIterator, QVBoxLayout, QWidget,
)

from storage import BACKUP_FILENAME, TemplateStore, template_search_keys
from rich_clipboard import clipboard_data, html_fragment_with_context, image_as_png
from onboarding import FirstRun, Tutorial
from updater import AUTO_UPDATE_KEY, LAUNCHER_PAYLOAD, READY_ENV, REPOSITORY, legacy_launcher, replace_legacy_launcher


ROOT = Path(__file__).resolve().parent
HOTKEY_ID = 1
PREVIEW_COPY_FORMAT = "application/x-taskhelper-preview-selection"
TEMPLATE_FONT_FAMILY = "Times New Roman"
TEMPLATE_FONT_SIZE = 12
TEMPLATE_LINK_COLOR = "#1744ac"
BACKUP_DELAY_MS = 3000
BACKUP_RISK_MESSAGE = "Без актуальной резервной копии при сбое или потере данных на диске можно потерять все шаблоны и папки."
MAIN_WINDOW_SIZE = (640, 400)
SEARCH_WINDOW_SIZE = (1120, 680)
HOME_TOOL_BUTTON_SIZE = 28
HOME_TOOL_GROUP_PADDING = 3
FOLDER_ROLE = Qt.ItemDataRole.UserRole
TEMPLATE_ROLE = Qt.ItemDataRole.UserRole + 1
WINDOW_CONTROLS = (
    Qt.WindowType.WindowTitleHint | Qt.WindowType.WindowSystemMenuHint
    | Qt.WindowType.WindowMinMaxButtonsHint | Qt.WindowType.WindowCloseButtonHint
)
STYLE = """
QDialog { background: #f1f4f7; color: #203142; }
QComboBox, QLineEdit, QTextEdit, QTreeWidget {
    background: #eaf0f5; color: #203142; border: 1px solid #cfd9e4;
    border-radius: 9px; padding: 8px; selection-background-color: #d3e2ef; selection-color: #203142;
}
QTextEdit { background: white; color: #17213a; selection-background-color: #c2d3e5; selection-color: #17213a; }
QComboBox:focus, QLineEdit:focus { border-color: #456481; }
QComboBox#folderPicker { padding-right: 32px; }
QComboBox#folderPicker[popupEdge="below"] { border-bottom-left-radius: 0; border-bottom-right-radius: 0; }
QComboBox#folderPicker[popupEdge="above"] { border-top-left-radius: 0; border-top-right-radius: 0; }
QComboBox#folderPicker::drop-down { width: 30px; border: 0; }
QComboBox#folderPicker::down-arrow { image: none; width: 0; height: 0; }
QListView#folderPickerPopup {
    background: #eaf0f5; color: #203142; outline: none;
}
QListView#folderPickerPopup::item { padding: 4px 6px; }
QListView#folderPickerPopup::item:selected, QListView#folderPickerPopup::item:hover {
    background: #d3e2ef; color: #203142; border: 0;
}
QTreeWidget { outline: none; }
QTreeWidget#homeTree { padding-bottom: 26px; }
QTreeWidget::item { min-height: 25px; }
QScrollBar { background: #e3eaf1; }
QScrollBar:vertical { width: 10px; }
QScrollBar:horizontal { height: 10px; }
QScrollBar::handle { background: #73869a; border-radius: 5px; }
QScrollBar::handle:vertical { min-height: 24px; }
QScrollBar::handle:horizontal { min-width: 24px; }
QScrollBar::handle:hover { background: #5a7087; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QPushButton { background: #e3eaf1; color: #203142; border: 0;
              border-radius: 8px; padding: 8px 13px; }
QPushButton:hover { background: #d3e2ef; }
QPushButton:checked, QPushButton:default { background: #456481; color: white; }
QPushButton:disabled { color: #647284; background: #eaf0f5; }
QPushButton#templatesButton { padding: 0; border: 1px solid transparent; }
QPushButton#templatesButton:focus { border-color: #456481; }
QPushButton[iconOnly="true"] { padding: 0; border: 1px solid transparent; }
QPushButton[iconOnly="true"]:focus { border-color: #456481; }
QPushButton#editorSave { background: transparent; border: 0; }
QLabel#searchStateMessage { color: #203142; }
QLabel#dialogMessage { color: #000000; font-weight: normal; }
QPushButton#authorCredit { background: transparent; border: 0; padding: 0; color: #536577; }
QPushButton#authorCredit:hover, QPushButton#authorCredit:focus { text-decoration: underline; }
QLabel#transientNotice {
    background: #eaf0f5; color: #203142; border: 1px solid #cfd9e4;
    border-radius: 8px; padding: 5px 10px 5px 30px; font-weight: normal;
}
QLabel#startupNotice {
    background: #eaf0f5; color: #203142; border: 1px solid #cfd9e4;
    font-weight: bold; padding: 7px 12px;
}
QWidget[toolGroup="true"] { background: #eaf0f5; border: 1px solid #cfd9e4; border-radius: 10px; }
QFrame[formatSeparator="true"] { background: #bccbd8; border: 0; }
QWidget#trashActions QPushButton { background: transparent; }
QMenu { background: #f1f4f7; color: #203142; border: 1px solid #cfd9e4; }
QMenu::item:selected { background: #d3e2ef; color: #203142; }
QMenu::separator { height: 1px; background: #cfd9e4; margin: 4px 8px; }
QToolTip { background: #f1f4f7; color: #203142; border: 1px solid #cfd9e4; }
"""
DARK_STYLE = """
QDialog { background: #191919; color: #eeeeee; }
QComboBox, QLineEdit, QTreeWidget {
    background: #272727; color: #eeeeee; border-color: #454545;
    selection-background-color: #454545; selection-color: #ffffff;
}
QComboBox, QLineEdit { background: #1d1d1d; border-color: #747474; }
QComboBox#folderPicker { background: #272727; }
QComboBox:focus, QLineEdit:focus { border-color: #bac3d1; }
QListView#folderPickerPopup { background: #272727; color: #eeeeee; }
QListView#folderPickerPopup::item:selected, QListView#folderPickerPopup::item:hover {
    background: #454545; color: #ffffff;
}
QScrollBar { background: #363636; }
QScrollBar::handle { background: #8695a5; }
QScrollBar::handle:hover { background: #687b8f; }
QPushButton { background: #272727; color: #eeeeee; }
QPushButton:hover { background: #454545; }
QPushButton:checked, QPushButton:default { background: #bac3d1; color: #191919; }
QPushButton:disabled { background: #1d1d1d; color: #858585; }
QPushButton#templatesButton:focus, QPushButton[iconOnly="true"]:focus { border-color: #bac3d1; }
QLabel#searchStateMessage, QLabel#dialogMessage { color: #eeeeee; }
QPushButton#authorCredit { color: #a7b3c2; }
QLabel#transientNotice { background: #272727; color: #eeeeee; border-color: #454545; }
QLabel#startupNotice { background: #272727; color: #eeeeee; border-color: #454545; }
QWidget[toolGroup="true"] { background: #1d1d1d; border-color: #454545; }
QFrame[formatSeparator="true"] { background: #515151; }
QMenu { background: #1d1d1d; color: #eeeeee; border: 1px solid #454545; }
QMenu::item:selected { background: #454545; color: white; }
QMenu::separator { height: 1px; background: #454545; margin: 4px 8px; }
QToolTip { background: #272727; color: #eeeeee; border: 1px solid #747474; }
"""


class CaptionStyle(QObject):
    CAPTION_COLOR = 35
    TEXT_COLOR = 36

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Show and isinstance(watched, QDialog):
            self.apply(watched, bool(QApplication.instance().property("darkTheme")))
        return super().eventFilter(watched, event)

    @classmethod
    def apply(cls, window, dark):
        if QApplication.platformName() != "windows" or not window.isWindow():
            return
        if window.windowFlags() & Qt.WindowType.FramelessWindowHint:
            return
        handle = wintypes.HWND(int(window.winId()))
        caption = "#272727" if dark else "#e3eaf1"
        text = "#eeeeee" if dark else "#203142"
        for attribute, hex_color in ((cls.CAPTION_COLOR, caption), (cls.TEXT_COLOR, text)):
            color = QColor(hex_color)
            # COLORREF stores the red channel in the least significant byte.
            value = wintypes.DWORD(color.red() | color.green() << 8 | color.blue() << 16)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                handle, wintypes.DWORD(attribute), ctypes.byref(value), ctypes.sizeof(value)
            )


def apply_theme(app, dark):
    palette = app.style().standardPalette()
    roles = QPalette.ColorRole
    colors = {
        roles.Window: ("#f1f4f7", "#191919"),
        roles.Base: ("#eaf0f5", "#272727"),
        roles.AlternateBase: ("#e3eaf1", "#1d1d1d"),
        roles.WindowText: ("#203142", "#eeeeee"),
        roles.Text: ("#203142", "#eeeeee"),
        roles.Button: ("#e3eaf1", "#272727"),
        roles.ButtonText: ("#203142", "#eeeeee"),
        roles.PlaceholderText: ("#536577", "#aaaaaa"),
        roles.Highlight: ("#d3e2ef", "#454545"),
        roles.HighlightedText: ("#203142", "#ffffff"),
        roles.ToolTipBase: ("#f1f4f7", "#272727"),
        roles.ToolTipText: ("#203142", "#eeeeee"),
    }
    for role, choices in colors.items():
        palette.setColor(role, QColor(choices[dark]))
    for role in (roles.Text, roles.WindowText, roles.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#858585" if dark else "#647284"))
    app.setProperty("darkTheme", dark)
    app.setPalette(palette)
    app.setStyleSheet(STYLE + DARK_STYLE if dark else STYLE)
    for window in app.topLevelWidgets():
        if isinstance(window, QDialog) and window.isVisible():
            CaptionStyle.apply(window, dark)


def add_theme_action(menu, app, settings, windows):
    action = menu.addAction("Тёмная тема")
    checkmark = outline_icon(((4, 10), (8, 14), (16, 6)), color="#eeeeee")
    action.setIconVisibleInMenu(True)

    def show_checkmark(dark):
        action.setIcon(checkmark if dark else QIcon())

    show_checkmark(settings.value("darkTheme", False, type=bool))

    def update(dark):
        if settings.value("darkTheme", False, type=bool) == dark:
            return
        apply_theme(app, dark)
        show_checkmark(dark)
        settings.setValue("darkTheme", dark)
        settings.sync()
        if windows.onboarding is not None:
            windows.onboarding.select_theme(dark)

    action.triggered.connect(lambda: update(not settings.value("darkTheme", False, type=bool)))
    windows.theme_requested.connect(update)
    return action


def add_auto_update_action(menu, settings):
    action = menu.addAction("Автообновление")
    checkmark = outline_icon(((4, 10), (8, 14), (16, 6)))
    action.setIconVisibleInMenu(True)

    def show_checkmark(enabled):
        action.setIcon(checkmark if enabled else QIcon())

    def toggle():
        enabled = not settings.value(AUTO_UPDATE_KEY, True, type=bool)
        settings.setValue(AUTO_UPDATE_KEY, enabled)
        settings.sync()
        show_checkmark(enabled)

    show_checkmark(settings.value(AUTO_UPDATE_KEY, True, type=bool))
    action.triggered.connect(toggle)
    return action


def add_backup_action(menu, settings, show_settings):
    action = menu.addAction("Резервная копия", show_settings)
    checkmark = outline_icon(((4, 10), (8, 14), (16, 6)))
    action.setIconVisibleInMenu(True)

    def update_checkmark():
        enabled = bool(settings.value("backupDirectory", "", type=str))
        action.setIcon(checkmark if enabled else QIcon())

    menu.aboutToShow.connect(update_checkmark)
    update_checkmark()
    return action


class Prompt(QDialog):
    def __init__(self, parent, title, text):
        super().__init__(parent, Qt.WindowType.Dialog | WINDOW_CONTROLS)
        self.setWindowTitle(title)
        self.setMinimumWidth(310)
        self.content = QVBoxLayout(self)
        self.content.setContentsMargins(18, 18, 18, 18)
        self.content.setSpacing(18)
        message = QLabel(text)
        message.setObjectName("dialogMessage")
        message.setTextFormat(Qt.TextFormat.PlainText)
        message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        message.setWordWrap(True)
        self.content.addWidget(message)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(6)
        self.actions.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.content.addLayout(self.actions)

    def add_action(self, text, result, default=False):
        button = QPushButton(text, autoDefault=False)
        button.setDefault(default)
        button.clicked.connect(lambda: self.done(result))
        self.actions.addWidget(button)
        if default:
            button.setFocus()

    def add_icon_choices(self, confirm_label, *, confirm_default):
        dark = QApplication.instance().property("darkTheme")
        normal = "#eeeeee" if dark else "#203142"
        accent_text = "#191919" if dark else "#ffffff"
        cross = outline_icon(((5, 5), (15, 15)), ((15, 5), (5, 15)),
                             color=normal if confirm_default else accent_text)
        cancel = icon_button(cross, "Отмена", self.reject)
        self.actions.addWidget(cancel)
        self.add_confirm_icon(confirm_label, default=confirm_default)
        if not confirm_default:
            cancel.setDefault(True)
            cancel.setFocus()

    def add_confirm_icon(self, label, *, default=True):
        dark = QApplication.instance().property("darkTheme")
        normal = "#eeeeee" if dark else "#203142"
        accent_text = "#191919" if dark else "#ffffff"
        check = outline_icon(((4, 10), (8, 14), (16, 6)), color=accent_text if default else normal)
        button = icon_button(check, label, self.accept)
        self.actions.addWidget(button)
        if default:
            button.setDefault(True)
            button.setFocus()

    def run(self):
        result = self.exec()
        self.deleteLater()
        return result

    @classmethod
    def inform(cls, parent, title, text):
        dialog = cls(parent, title, text)
        dialog.add_confirm_icon("ОК")
        dialog.run()

    @classmethod
    def ask_name(cls, parent, title, text, name, *, confirm_label=None, field_label="Название шаблона"):
        dialog = cls(parent, title, text)
        field = QLineEdit(name)
        field.setAccessibleName(field_label)
        dialog.content.insertWidget(1, field)
        if confirm_label is None:
            dialog.add_action("Отмена", cls.DialogCode.Rejected)
            dialog.add_action("ОК", cls.DialogCode.Accepted, default=True)
        else:
            dialog.add_icon_choices(confirm_label, confirm_default=True)
        field.setFocus()
        field.selectAll()
        accepted = dialog.exec() == cls.DialogCode.Accepted
        name = field.text()
        dialog.deleteLater()
        return name, accepted


class LineIconEngine(QIconEngine):
    def __init__(self, outline, color, *, checked_button=False, stroke_width=1.65):
        super().__init__()
        self.outline = outline
        self.color = color
        self.checked_button = checked_button
        self.stroke_width = stroke_width

    def clone(self):
        return LineIconEngine(
            self.outline, self.color, checked_button=self.checked_button, stroke_width=self.stroke_width,
        )

    def paint(self, painter, rect, mode, state):
        color = self.color
        if color is None:
            dark = QApplication.instance().property("darkTheme")
            if self.checked_button and state == QIcon.State.On and mode != QIcon.Mode.Disabled:
                color = "#191919" if dark else "#ffffff"
            elif dark:
                color = "#858585" if mode == QIcon.Mode.Disabled else "#eeeeee"
            else:
                color = "#647284" if mode == QIcon.Mode.Disabled else "#456481"
        size = min(rect.width(), rect.height())
        painter.save()
        painter.translate(rect.x() + (rect.width() - size) / 2, rect.y() + (rect.height() - size) / 2)
        painter.scale(size / 20, size / 20)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(color), self.stroke_width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawPath(self.outline)
        painter.restore()

    def pixmap(self, size, mode, state):
        pixmap = QPixmap(size)
        pixmap.fill(Qt.GlobalColor.transparent)
        with QPainter(pixmap) as painter:
            self.paint(painter, QRect(QPoint(), size), mode, state)
        return pixmap


def line_icon(outline, color=None, *, checked_button=False, stroke_width=1.65):
    return QIcon(LineIconEngine(outline, color, checked_button=checked_button, stroke_width=stroke_width))


def outline_icon(*strokes, color=None, checked_button=False, stroke_width=1.65):
    outline = QPainterPath()
    for (x, y), *points in strokes:
        outline.moveTo(x, y)
        for x, y in points:
            outline.lineTo(x, y)
    return line_icon(outline, color, checked_button=checked_button, stroke_width=stroke_width)


def home_icon():
    return outline_icon(
        ((2.5, 9), (10, 2.5), (17.5, 9)),
        ((4, 7.7), (4, 17), (8, 17), (8, 12), (12, 12), (12, 17), (16, 17), (16, 7.7)),
    )


def restore_icon():
    return outline_icon(((8, 4), (3, 9), (8, 14)), ((3, 9), (13, 9), (16, 11), (16, 16)))


def backup_folder_icon(color=None):
    return outline_icon(
        ((2, 17), (2, 5), (6, 5), (8, 7)),
        ((2, 17), (5, 10), (18, 10), (15, 17), (2, 17)),
        ((13, 2), (13, 8)), ((10, 5), (13, 8), (16, 5)),
        color=color,
    )


def icon_button(icon, tooltip, callback):
    button = QPushButton(autoDefault=False)
    button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    button.setProperty("iconOnly", True)
    button.setIcon(icon)
    button.setIconSize(QSize(20, 20))
    button.setFixedSize(36, 36)
    button.setToolTip(tooltip)
    button.setAccessibleName(tooltip)
    button.clicked.connect(callback)
    return button


def gear_icon():
    path = QPainterPath()
    for index in range(32):
        angle = math.tau * index / 32
        radius = 8.3 if index % 4 in (1, 2) else 6.5
        x, y = 10 + radius * math.cos(angle), 10 + radius * math.sin(angle)
        if index == 0:
            path.moveTo(x, y)
        else:
            path.lineTo(x, y)
    path.closeSubpath()
    path.addEllipse(7, 7, 6, 6)
    return line_icon(path)


def add_search_clear_button(query, right_margin=HOME_TOOL_GROUP_PADDING):
    def clear():
        query.clear()
        query.setFocus()

    button = icon_button(
        outline_icon(((5, 5), (15, 15)), ((15, 5), (5, 15))),
        "Очистить поиск", clear,
    )
    button.setCursor(Qt.CursorShape.ArrowCursor)
    button.setFixedSize(HOME_TOOL_BUTTON_SIZE, HOME_TOOL_BUTTON_SIZE)
    button.setIconSize(QSize(18, 18))
    button.setEnabled(bool(query.text()))
    actions = QHBoxLayout(query)
    actions.setContentsMargins(0, 0, right_margin, 0)
    actions.addStretch()
    actions.addWidget(button, alignment=Qt.AlignmentFlag.AlignVCenter)
    query.setTextMargins(0, 0, HOME_TOOL_BUTTON_SIZE, 0)
    query.textChanged.connect(lambda text: button.setEnabled(bool(text)))
    return button


def tool_group(*buttons):
    group = QWidget()
    group.setProperty("toolGroup", True)
    layout = QVBoxLayout(group)
    padding = HOME_TOOL_GROUP_PADDING
    layout.setContentsMargins(padding, padding, padding, padding)
    layout.setSpacing(2)
    for button in buttons:
        button.setFixedSize(HOME_TOOL_BUTTON_SIZE, HOME_TOOL_BUTTON_SIZE)
        button.setIconSize(QSize(18, 18))
        layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignCenter)
    return group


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
    URL_PATTERN = re.compile(r"(?<!\w)https?\\?://[^\s<>\"\uFFFC]+", re.IGNORECASE)
    AUTO_LINK = int(QTextFormat.Property.UserProperty)

    def __init__(self, **properties):
        super().__init__(**properties)
        font = QFont(TEMPLATE_FONT_FAMILY, TEMPLATE_FONT_SIZE)
        self.setFont(font)
        self.document().setDefaultFont(font)
        palette = self.palette()
        for role, color in (
            (QPalette.ColorRole.Base, "#ffffff"),
            (QPalette.ColorRole.Text, "#17213a"),
            (QPalette.ColorRole.PlaceholderText, "#5c687e"),
            (QPalette.ColorRole.Link, TEMPLATE_LINK_COLOR),
            (QPalette.ColorRole.LinkVisited, "#6538a2"),
            (QPalette.ColorRole.Highlight, "#c2d3e5"),
            (QPalette.ColorRole.HighlightedText, "#17213a"),
        ):
            palette.setColor(role, QColor(color))
        self.setPalette(palette)
        self.press_position = None

    def setHtml(self, html):
        super().setHtml(html)
        self.normalize_document_style(self.document())

    @classmethod
    def normalize_document_style(cls, document):
        cursor = QTextCursor(document)
        link_color = QColor(TEMPLATE_LINK_COLOR)
        background = QTextFormat.Property.BackgroundBrush
        cursor.beginEditBlock()
        cls.normalize_block_style(document, 0, document.characterCount() - 1)
        for left, right, fmt in list(cls.text_fragments(document, 0, document.characterCount() - 1)):
            link = fmt.isAnchor() and bool(fmt.anchorHref())
            if (fmt.fontFamilies() == [TEMPLATE_FONT_FAMILY] and not fmt.hasProperty(background)
                    and (not link or fmt.foreground().color() == link_color)):
                continue
            fmt.setFontFamilies([TEMPLATE_FONT_FAMILY])
            fmt.clearProperty(background)
            if link:
                fmt.setForeground(link_color)
            cursor.setPosition(left)
            cursor.setPosition(right, QTextCursor.MoveMode.KeepAnchor)
            cursor.setCharFormat(fmt)
        cursor.endEditBlock()
        cls.strip_frame_backgrounds(document, 0, document.characterCount() - 1)

    @staticmethod
    def strip_frame_backgrounds(document, start, end):
        background = QTextFormat.Property.BackgroundBrush
        pending = [document.rootFrame()]
        colored = []
        while pending:
            frame = pending.pop()
            if frame.lastPosition() < start or frame.firstPosition() > end:
                continue
            fmt = frame.frameFormat()
            if fmt.hasProperty(background):
                fmt.clearProperty(background)
                colored.append((frame, fmt))
            pending.extend(frame.childFrames())
        if colored:
            cursor = QTextCursor(document)
            cursor.joinPreviousEditBlock()
            for frame, fmt in colored:
                frame.setFrameFormat(fmt)
            cursor.endEditBlock()

    @staticmethod
    def normalize_block_style(document, start, end, *, strip_color=False):
        block = document.findBlock(start)
        foreground = QTextFormat.Property.ForegroundBrush
        background = QTextFormat.Property.BackgroundBrush
        paragraph_properties = (background, QTextFormat.Property.LineHeight, QTextFormat.Property.LineHeightType)
        while block.isValid() and block.position() <= end:
            cursor = QTextCursor(block)
            paragraph = cursor.blockFormat()
            original_paragraph = cursor.blockFormat()
            for prop in paragraph_properties:
                paragraph.clearProperty(prop)
            if block.textList() is not None:
                RichText.normalize_list_paragraph(paragraph)
            if paragraph != original_paragraph:
                cursor.setBlockFormat(paragraph)
            fmt = cursor.blockCharFormat()
            if (fmt.fontFamilies() != [TEMPLATE_FONT_FAMILY] or fmt.hasProperty(background)
                    or (strip_color and fmt.hasProperty(foreground))):
                fmt.setFontFamilies([TEMPLATE_FONT_FAMILY])
                fmt.clearProperty(background)
                if strip_color:
                    fmt.clearProperty(foreground)
                cursor.setBlockCharFormat(fmt)
            block = block.next()

    @staticmethod
    def normalize_list_paragraph(paragraph):
        paragraph.setLeftMargin(0)
        paragraph.setRightMargin(0)
        paragraph.setTextIndent(0)
        paragraph.setIndent(0)
        paragraph.setTopMargin(0)
        paragraph.setBottomMargin(0)

    def insert_image(self, image):
        png = image_as_png(image)
        if not png:
            return False
        source = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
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
            if isinstance(image, QPixmap):
                image = image.toImage()
            if isinstance(image, QImage) and self.insert_image(image):
                return
        if source.hasHtml():
            html = html_fragment_with_context(source.html())
            if html is not None:
                prepared = QMimeData()
                prepared.setHtml(html)
                source = prepared
        cursor = self.textCursor()
        start = cursor.selectionStart()
        cursor.beginEditBlock()
        try:
            super().insertFromMimeData(source)
            end = self.textCursor().position()
            if end > start:
                self.normalize_block_style(self.document(), start, end, strip_color=True)
            foreground = QTextFormat.Property.ForegroundBrush
            background = QTextFormat.Property.BackgroundBrush
            link_color = self.palette().color(QPalette.ColorRole.Link)
            for left, right, fmt in list(self.text_fragments(self.document(), start, end)):
                fmt.setFontFamilies([TEMPLATE_FONT_FAMILY])
                fmt.clearProperty(background)
                if fmt.isAnchor() and fmt.anchorHref():
                    fmt.setForeground(link_color)
                elif fmt.hasProperty(foreground):
                    fmt.clearProperty(foreground)
                cursor.setPosition(left)
                cursor.setPosition(right, QTextCursor.MoveMode.KeepAnchor)
                cursor.setCharFormat(fmt)
            self.linkify(self.document().findBlock(start), self.textCursor().block())
        finally:
            cursor.endEditBlock()
        if end > start:
            self.strip_frame_backgrounds(self.document(), start, end)
        self.ensureCursorVisible()

    @staticmethod
    def text_fragments(document, start, end):
        block = document.findBlock(start)
        while block.isValid() and block.position() < end:
            iterator = block.begin()
            while not iterator.atEnd():
                fragment = iterator.fragment()
                left = max(start, fragment.position())
                right = min(end, fragment.position() + fragment.length())
                fmt = fragment.charFormat()
                if left < right and not fmt.isImageFormat():
                    yield left, right, fmt
                iterator += 1
            block = block.next()

    def keyPressEvent(self, event):
        if self.isReadOnly() or not (event.text().isspace() and event.key() != Qt.Key.Key_Tab):
            super().keyPressEvent(event)
            return
        cursor = self.textCursor()
        first = self.document().findBlock(cursor.selectionStart())
        scroll = self.verticalScrollBar()
        scroll_position = scroll.value()
        cursor.beginEditBlock()
        try:
            super().keyPressEvent(event)
            self.linkify(first, self.textCursor().block())
        finally:
            cursor.endEditBlock()
        scroll.setValue(scroll_position)
        self.ensureCursorVisible()

    def linkify(self, first=None, last=None, *, existing_only=False):
        document = self.document()
        block = document.begin() if first is None else first
        cursor = self.textCursor()
        cursor.beginEditBlock()
        try:
            while block.isValid():
                self.linkify_block(block, cursor, existing_only)
                if block == last:
                    break
                block = block.next()
        finally:
            cursor.endEditBlock()

    def linkify_block(self, block, cursor, existing_only):
        text = block.text()
        matches = list(self.URL_PATTERN.finditer(text))
        if not matches:
            return
        anchors = []
        fragments = block.begin()
        while not fragments.atEnd():
            fragment = fragments.fragment()
            fmt = fragment.charFormat()
            if fmt.isAnchor():
                anchors.append((fragment.position(), fragment.position() + fragment.length(), fmt))
            fragments += 1
        for match in matches:
            address = match.group().rstrip(".,;:!?")
            for opening, closing in (("(", ")"), ("[", "]"), ("{", "}")):
                while address.endswith(closing) and address.count(closing) > address.count(opening):
                    address = address[:-1]
            url = QUrl(address.replace(r"\:", ":", 1))
            if not url.isValid() or not url.host():
                continue
            start = block.position() + len(text[:match.start()].encode("utf-16-le")) // 2
            end = start + len(address.encode("utf-16-le")) // 2
            overlaps = [(left, right, fmt) for left, right, fmt in anchors if start < right and end > left]
            href = url.toString()
            if any(not fmt.boolProperty(self.AUTO_LINK)
                   and (QUrl(fmt.anchorHref()) != url or left < start or right > end)
                   for left, right, fmt in overlaps):
                continue
            covered = sum(min(right, end) - max(left, start) for left, right, _ in overlaps)
            if existing_only and covered != end - start:
                continue
            if covered == end - start and all(fmt.boolProperty(self.AUTO_LINK) and fmt.anchorHref() == href
                                             for _, _, fmt in overlaps):
                continue
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            fmt = QTextCharFormat()
            fmt.setAnchor(True)
            fmt.setAnchorHref(href)
            fmt.setProperty(self.AUTO_LINK, True)
            if not existing_only:
                fmt.setFontUnderline(True)
                fmt.setForeground(self.palette().color(QPalette.ColorRole.Link))
            cursor.mergeCharFormat(fmt)

    def copy_template(self):
        cursor = self.textCursor()
        cursor.select(cursor.SelectionType.Document)
        if not cursor.hasSelection():
            return False
        QApplication.clipboard().setMimeData(self.clipboard_mime(cursor))
        return True

    def createMimeDataFromSelection(self):
        cursor = self.textCursor()
        mime = self.clipboard_mime(cursor)
        if self.isReadOnly() and cursor.hasSelection():
            mime.setData(PREVIEW_COPY_FORMAT, b"1")
        return mime

    def clipboard_mime(self, cursor):
        return clipboard_data(cursor)

    def contextMenuEvent(self, event):
        image = None if self.isReadOnly() else self.image_at(event.pos())
        if image is None:
            super().contextMenuEvent(event)
            return
        menu = QMenu()
        menu.addAction("Удалить", image.removeSelectedText)
        menu.exec(event.globalPos())
        menu.deleteLater()

    def image_at(self, point):
        document = self.document()
        position = self.cursorForPosition(point).position()
        for start in (position, position - 1):
            if start < 0 or document.characterAt(start) != "\ufffc":
                continue
            cursor = QTextCursor(document)
            cursor.setPosition(start)
            caret = self.cursorRect(cursor)
            block = cursor.block()
            offset = start - block.position()
            line = block.layout().lineForTextPosition(offset)
            if not line.isValid():
                continue
            left = line.cursorToX(offset)[0]
            right = line.cursorToX(offset + 1)[0]
            cursor.movePosition(QTextCursor.MoveOperation.NextCharacter, QTextCursor.MoveMode.KeepAnchor)
            fmt = cursor.charFormat()
            if not fmt.isImageFormat():
                continue
            fmt = fmt.toImageFormat()
            height = fmt.height()
            if not height:
                resource = document.resource(QTextDocument.ResourceType.ImageResource, QUrl(fmt.name()))
                if isinstance(resource, (QImage, QPixmap)) and not resource.isNull():
                    height = resource.height() * (fmt.width() or resource.width()) / resource.width()
            bounds = QRectF(caret.x() + min(0, right - left), caret.bottom() + 1 - (height or caret.height()),
                            abs(right - left), height or caret.height())
            if bounds.contains(point.toPointF()):
                return cursor
        return None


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


class TemplatePreview(RichText):
    def __init__(self):
        super().__init__(readOnly=True)
        self.setUndoRedoEnabled(False)
        self.zoom_level = 0
        self.original_html = ""

    def set_template_html(self, html):
        self.original_html = html
        self.render_template()

    def release_template(self):
        self.original_html = ""
        document = QTextDocument(self)
        document.setDefaultFont(self.font())
        document.setUndoRedoEnabled(False)
        self.setDocument(document)

    def zoom_by(self, step):
        level = max(-4, min(8, self.zoom_level + step))
        if level == self.zoom_level:
            return
        cursor = self.textCursor()
        anchor, position = cursor.anchor(), cursor.position()
        bar = self.verticalScrollBar()
        fraction = bar.value() / max(1, bar.maximum())
        self.zoom_level = level
        self.render_template()
        cursor = self.textCursor()
        cursor.setPosition(anchor)
        cursor.setPosition(position, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(cursor)
        bar.setValue(round(fraction * bar.maximum()))

    def render_template(self):
        document = self.document()
        document.setDefaultFont(self.font())
        self.setHtml(self.original_html)
        if not self.zoom_level or document.isEmpty():
            return
        factor = 1.1 ** self.zoom_level
        base_font = document.defaultFont()
        formats = []
        block = document.begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                fragment = it.fragment()
                formats.append((fragment.position(), fragment.length(), fragment.charFormat()))
                it += 1
            block = block.next()
        cursor = QTextCursor(document)
        for position, length, fmt in formats:
            if fmt.isImageFormat():
                fmt = fmt.toImageFormat()
                resource = document.resource(QTextDocument.ResourceType.ImageResource, QUrl(fmt.name()))
                width, height = fmt.width(), fmt.height()
                if isinstance(resource, (QImage, QPixmap)) and not resource.isNull():
                    ratio = resource.width() / resource.height()
                    width = width or (height * ratio if height else resource.width())
                    height = height or width / ratio
                if width:
                    fmt.setWidth(width * factor)
                if height:
                    fmt.setHeight(height * factor)
            elif fmt.hasProperty(QTextFormat.Property.FontPixelSize):
                # Imported HTML can carry a pixel size alongside the inherited point size.
                pixels = fmt.intProperty(QTextFormat.Property.FontPixelSize)
                fmt.setProperty(QTextFormat.Property.FontPixelSize, max(1, round(pixels * factor)))
            elif fmt.fontPointSize() > 0:
                fmt.setFontPointSize(fmt.fontPointSize() * factor)
            elif base_font.pointSizeF() > 0:
                fmt.setFontPointSize(base_font.pointSizeF() * factor)
            else:
                fmt.setProperty(QTextFormat.Property.FontPixelSize, max(1, round(base_font.pixelSize() * factor)))
            cursor.setPosition(position)
            cursor.setPosition(position + length, QTextCursor.MoveMode.KeepAnchor)
            cursor.setCharFormat(fmt)
        font = document.defaultFont()
        if font.pointSizeF() > 0:
            font.setPointSizeF(font.pointSizeF() * factor)
        else:
            font.setPixelSize(max(1, round(font.pixelSize() * factor)))
        document.setDefaultFont(font)

    def clipboard_mime(self, selection):
        if not self.zoom_level:
            return super().clipboard_mime(selection)
        original = QTextDocument()
        original.setDefaultFont(self.font())
        original.setHtml(self.original_html)
        self.normalize_document_style(original)
        cursor = QTextCursor(original)
        cursor.setPosition(selection.anchor())
        cursor.setPosition(selection.position(), QTextCursor.MoveMode.KeepAnchor)
        return super().clipboard_mime(cursor)


class FolderPicker(QComboBox):
    def __init__(self):
        super().__init__()
        self.setObjectName("folderPicker")
        self.popup_list = QListView(self)
        self.popup_list.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.popup_list.setFrameShape(QFrame.Shape.NoFrame)
        self.popup_list.setObjectName("folderPickerPopup")
        self.popup_list.setAccessibleName("Папки")
        self.popup_list.setModel(self.model())
        self.popup_list.setUniformItemSizes(True)
        self.popup_list.setAutoScroll(False)
        self.popup_list.setMouseTracking(True)
        self.popup_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.popup_list.selectionModel().currentChanged.connect(
            lambda index, _previous: self.popup_list.scrollTo(index) if self.popup_list.isVisible() else None
        )
        self.popup_list.clicked.connect(self.choose_folder)
        self.popup_list.activated.connect(self.choose_folder)
        self.popup_list.installEventFilter(self)
        self.popup_list.viewport().installEventFilter(self)

    def showPopup(self):
        current = self.currentIndex()
        alternatives = self.count() - int(current >= 0)
        if not alternatives or self.popup_list.isVisible():
            return
        popup = self.popup_list
        for row in range(self.count()):
            popup.setRowHidden(row, row == current)
        first_row = 1 if current == 0 else 0
        dark = QApplication.instance().property("darkTheme")
        border_color = "#747474" if dark else "#cfd9e4"
        radius = 9
        popup_style = (
            f"QListView {{ border: 1px solid {border_color}; "
            f"border-bottom-left-radius: {radius}px; border-bottom-right-radius: {radius}px; }}"
        )
        popup.setStyleSheet(popup_style)
        popup.ensurePolished()
        field = QRect(self.mapToGlobal(QPoint()), self.size())
        screen = self.screen().availableGeometry()
        row_height = max(1, popup.sizeHintForRow(first_row))
        border = 2 * popup.frameWidth()
        ideal_height = min(alternatives, self.maxVisibleItems()) * row_height + border
        below = screen.bottom() - field.bottom() + 2
        above = field.top() - screen.top() + 2
        opens_below = ideal_height <= below or below >= above
        available = below if opens_below else above
        rows = max(1, min(alternatives, self.maxVisibleItems(), (available - border) // row_height))
        height = rows * row_height + border
        self.set_popup_edge("below" if opens_below else "above")
        if not opens_below:
            popup.setStyleSheet(popup_style.replace("border-bottom-", "border-top-"))
        top = field.bottom() - 1 if opens_below else field.top() - height + 2
        popup.setGeometry(field.left(), top, field.width(), height)
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(popup.rect()), radius, radius)
        square_edge = QRect(0, 0 if opens_below else height - radius, field.width(), radius)
        popup.setMask(QRegion(shape.toFillPolygon().toPolygon()).united(QRegion(square_edge)))
        popup.setCurrentIndex(self.model().index(first_row, 0))
        popup.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)
        popup.show()
        popup.scrollTo(popup.currentIndex())
        popup.setFocus()

    def hidePopup(self):
        self.popup_list.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)
        self.popup_list.hide()
        super().hidePopup()

    def mousePressEvent(self, event):
        if self.popup_list.isVisible() and event.button() == Qt.MouseButton.LeftButton:
            self.hidePopup()
            event.accept()
            return
        super().mousePressEvent(event)

    def choose_folder(self, index):
        if self.popup_list.isVisible() and index.isValid() and not self.popup_list.isRowHidden(index.row()):
            self.setCurrentIndex(index.row())
            self.hidePopup()
            self.setFocus()
            self.activated.emit(index.row())

    def set_popup_edge(self, edge):
        self.setProperty("popupEdge", edge)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def eventFilter(self, watched, event):
        if (watched is self.popup_list.viewport() and event.type() == QEvent.Type.MouseButtonPress
                and not self.popup_list.indexAt(event.position().toPoint()).isValid()):
            self.hidePopup()
            return True
        if watched is self.popup_list:
            if event.type() == QEvent.Type.Hide:
                self.set_popup_edge("")
                super().hidePopup()
            elif (event.type() == QEvent.Type.MouseButtonPress
                  and not self.popup_list.viewport().geometry().contains(event.position().toPoint())):
                self.hidePopup()
                return True
            elif event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
                self.hidePopup()
                self.setFocus()
                return True
        return super().eventFilter(watched, event)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        dark = QApplication.instance().property("darkTheme")
        pen = QPen(QColor("#bac3d1" if dark else "#456481"), 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.translate(self.width() - 16.5, self.height() / 2)
        direction = -1 if self.popup_list.isVisible() else 1
        path = QPainterPath()
        path.moveTo(-4, -2 * direction)
        path.lineTo(0, 2 * direction)
        path.lineTo(4, -2 * direction)
        painter.drawPath(path)


class EditorTextView(QGraphicsView):
    geometry_changed = Signal()

    def __init__(self, text):
        super().__init__()
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scene = QGraphicsScene(self)
        self.setScene(scene)
        self.text_item = scene.addWidget(text)
        self.zoom_level = 0

    def zoom_by(self, step):
        level = max(-4, min(8, self.zoom_level + step))
        if level != self.zoom_level:
            self.zoom_level = level
            self.update_geometry()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_geometry()

    def update_geometry(self):
        size = self.viewport().size()
        factor = 1.1 ** self.zoom_level
        self.resetTransform()
        self.scale(factor, factor)
        self.setSceneRect(0, 0, size.width() / factor, size.height() / factor)
        self.text_item.resize(math.ceil(size.width() / factor), math.ceil(size.height() / factor))
        self.geometry_changed.emit()

    def text_viewport_bounds(self):
        rect = QRectF(self.text_item.widget().viewport().geometry())
        scene_rect = self.text_item.mapRectToScene(rect)
        return self.mapFromScene(scene_rect).boundingRect().translated(self.viewport().pos())


class Editor(QDialog):
    saved = Signal()

    def __init__(self, store, template_id, parent=None, folder_id=None):
        super().__init__(parent)
        self.store = store
        self.template_id = template_id
        template = store.info(template_id) if template_id is not None else None
        self.name = template.name if template else None
        name = self.name
        self.setWindowTitle(name if name is not None else "Новый шаблон")
        self.resize(690, 480)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)
        self.folder = FolderPicker()
        self.folder.setMaxVisibleItems(4)
        self.folder.setAccessibleName("Папка")
        self.folder.addItem("Без папки", None)
        for item_id, folder_name in store.folders():
            self.folder.addItem(folder_name, item_id)
        self.original_folder = template.folder_id if template else folder_id
        self.folder.setCurrentIndex(max(0, self.folder.findData(self.original_folder)))
        folder_row = QHBoxLayout()
        folder_row.setSpacing(6)
        self.folder_label = QLabel()
        self.folder_label.setAccessibleName("Папка шаблона")
        self.folder_label.setToolTip("Папка шаблона")
        self.folder_label.setPixmap(tree_folder_icon(False).pixmap(20, 20))
        folder_row.addWidget(self.folder_label)
        folder_row.addWidget(self.folder, 1)
        layout.addLayout(folder_row)
        self.text = RichText()
        self.text.setPlaceholderText("Введите текст шаблона")
        toolbar = QHBoxLayout()
        toolbar.setSpacing(0)
        character_tools, list_tools, link_tools, history_tools = (QHBoxLayout() for _ in range(4))
        for index, group in enumerate((character_tools, list_tools, link_tools, history_tools)):
            if index:
                separator = QFrame()
                separator.setProperty("formatSeparator", True)
                separator.setFixedSize(1, 22)
                toolbar.addSpacing(5)
                toolbar.addWidget(separator, alignment=Qt.AlignmentFlag.AlignVCenter)
                toolbar.addSpacing(6)
            group.setSpacing(6)
            toolbar.addLayout(group)
        self.bold = self.format_button("Ж", "Жирный", "Ctrl+B", self.toggle_bold)
        self.italic = self.format_button("К", "Курсив", "Ctrl+I", self.toggle_italic)
        self.underline = self.format_button("Ч", "Подчеркнуть", "Ctrl+U", self.toggle_underline)
        bold_font = self.bold.font()
        bold_font.setBold(True)
        self.bold.setFont(bold_font)
        italic_font = self.italic.font()
        italic_font.setItalic(True)
        self.italic.setFont(italic_font)
        underline_font = self.underline.font()
        underline_font.setUnderline(True)
        self.underline.setFont(underline_font)
        character_tools.addWidget(self.bold)
        character_tools.addWidget(self.italic)
        character_tools.addWidget(self.underline)
        size_glyphs = QPainterPath()
        size_glyphs.moveTo(2.5, 10)
        size_glyphs.cubicTo(4, 8.5, 7.5, 8.5, 7.5, 11)
        size_glyphs.lineTo(7.5, 16)
        size_glyphs.moveTo(7.5, 12.5)
        size_glyphs.cubicTo(5, 12, 2, 12.5, 2, 14.5)
        size_glyphs.cubicTo(2, 16.5, 5.5, 16.5, 7.5, 14.5)
        size_glyphs.moveTo(10, 16)
        size_glyphs.lineTo(14, 4)
        size_glyphs.lineTo(18, 16)
        size_glyphs.moveTo(11.5, 12)
        size_glyphs.lineTo(16.5, 12)
        size_button = QPushButton(line_icon(size_glyphs, stroke_width=1.25), "", autoDefault=False)
        size_button.setIconSize(QSize(20, 20))
        size_button.setProperty("iconOnly", True)
        size_button.setFixedSize(36, 36)
        size_button.setToolTip("Размер текста")
        size_button.setAccessibleName("Размер текста")
        size_menu = QMenu(size_button)
        self.size_menu = size_menu
        size_menu.installEventFilter(self)
        self.size_actions = {}
        for points in (8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28, 32, 36, 48, 72):
            action = size_menu.addAction(f"{points} пт")
            action.setCheckable(True)
            action.triggered.connect(lambda checked, size=points: self.set_text_size(size))
            self.size_actions[points] = action
        size_button.clicked.connect(self.toggle_size_menu)
        character_tools.addWidget(size_button)
        list_lines = (((10, 6), (17.5, 6)), ((10, 14), (17.5, 14)))
        bullet_icon = outline_icon(
            *list_lines, ((4.65, 6), (5.15, 6)), ((4.65, 14), (5.15, 14)),
            checked_button=True, stroke_width=1.25,
        )
        number_icon = outline_icon(
            *list_lines,
            ((2.5, 4.5), (4.2, 3.5), (4.2, 8.5)),
            ((2.5, 12), (3.4, 11.3), (4.7, 11.3), (5.4, 12.2), (5.1, 13.2), (2.5, 16.3), (5.5, 16.3)),
            ((7.4, 8.5), (7.5, 8.5)),
            ((7.4, 16.3), (7.5, 16.3)),
            checked_button=True,
            stroke_width=1.25,
        )
        self.list_buttons = {}
        for style, icon, label in (
            (QTextListFormat.Style.ListDecimal, number_icon, "Нумерованный список"),
            (QTextListFormat.Style.ListDisc, bullet_icon, "Маркированный список"),
        ):
            button = icon_button(icon, label, lambda checked, kind=style: self.toggle_list(kind, checked))
            button.setCheckable(True)
            self.list_buttons[style] = button
            list_tools.addWidget(button)
        link = icon_button(
            outline_icon(
                ((8, 6), (11, 3), (15, 3), (17, 5), (17, 8), (14, 11)),
                ((6, 9), (3, 12), (3, 15), (5, 17), (9, 17), (12, 14)),
                ((7, 13), (13, 7)),
                stroke_width=1.25,
            ),
            "Вставить ссылку (Ctrl+K)", self.insert_link,
        )
        link.setShortcut(QKeySequence("Ctrl+K"))
        link_tools.addWidget(link)
        link_tools.addWidget(icon_button(
            outline_icon(
                ((3, 15), (7.5, 4), (11.5, 13)),
                ((4.8, 11), (10.3, 11)),
                ((10, 15), (14.5, 10.5), (18, 14), (15, 17), (12, 17), (10, 15)),
                stroke_width=1.25,
            ),
            "Очистить форматирование", self.clear_formatting,
        ))
        undo_arrow = outline_icon(
            ((8, 4), (3, 9), (8, 14)), ((3, 9), (13, 9), (16, 11), (16, 16)), stroke_width=1.25,
        )
        redo_arrow = outline_icon(
            ((12, 4), (17, 9), (12, 14)), ((17, 9), (7, 9), (4, 11), (4, 16)), stroke_width=1.25,
        )
        for icon, label, action, available in (
            (undo_arrow, "Назад (Ctrl+Z)", self.text.undo, self.text.undoAvailable),
            (redo_arrow, "Вперёд (Ctrl+Y)", self.text.redo, self.text.redoAvailable),
        ):
            button = icon_button(icon, label, action)
            button.setEnabled(False)
            button.clicked.connect(self.focus_text)
            available.connect(button.setEnabled)
            history_tools.addWidget(button)
        toolbar.addStretch()
        self.text.currentCharFormatChanged.connect(self.update_format_actions)
        self.text.cursorPositionChanged.connect(self.update_list_actions)
        self.text.selectionChanged.connect(self.update_list_actions)
        layout.addLayout(toolbar)
        self.text_view = EditorTextView(self.text)
        layout.addWidget(self.text_view, 1)
        if name is not None:
            self.text.setHtml(store.get(template_id))
            self.text.setUndoRedoEnabled(False)
            self.text.linkify(existing_only=True)
            self.text.setUndoRedoEnabled(True)
        self.text.document().setModified(False)
        self.update_format_actions(self.text.currentCharFormat())
        self.update_list_actions()
        self.original_html = self.text.toHtml()
        save_outline = (
            ((3, 3), (14, 3), (17, 6), (17, 17), (3, 17), (3, 3)),
            ((6, 3), (6, 8), (13, 8), (13, 3)),
            ((6, 17), (6, 12), (14, 12), (14, 17)),
        )
        self.save_icons = tuple(outline_icon(*save_outline, color=color) for color in ("#9aa5b2", "#456481"))
        save = icon_button(self.save_icons[0], "Сохранить шаблон", self.save)
        self.save_button = save
        save.setObjectName("editorSave")
        save.setParent(self.text_view)
        self.text_view.geometry_changed.connect(self.position_save_button)
        self.text.viewport().installEventFilter(self)
        self.position_save_button()
        save.raise_()
        self.text.textChanged.connect(self.update_save_button)
        self.folder.currentIndexChanged.connect(self.update_save_button)
        self.update_save_button()

    def showEvent(self, event):
        super().showEvent(event)
        if not event.spontaneous():
            self.focus_text()

    def focus_text(self):
        self.text_view.setFocus()
        self.text_view.text_item.setFocus()
        self.text.setFocus()

    def eventFilter(self, watched, event):
        if watched is self.size_menu and event.type() == QEvent.Type.MouseButtonPress:
            button = self.size_menu.parentWidget()
            pointer = button.mapFromGlobal(event.globalPosition().toPoint())
            if button.rect().contains(pointer):
                self.size_menu.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)
                self.size_menu.hide()
                return True
        if watched is self.text.viewport() and event.type() in (QEvent.Type.Resize, QEvent.Type.Move):
            self.position_save_button()
        return super().eventFilter(watched, event)

    def toggle_size_menu(self):
        if self.size_menu.isVisible():
            self.size_menu.hide()
        else:
            button = self.size_menu.parentWidget()
            self.size_menu.popup(button.mapToGlobal(QPoint(0, button.height())))

    def position_save_button(self):
        viewport = self.text_view.text_viewport_bounds()
        size = self.text_view.size()
        inset = max(size.width() - viewport.right(), size.height() - viewport.bottom()) + 5
        self.save_button.move(size.width() - self.save_button.width() - inset,
                              size.height() - self.save_button.height() - inset)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "folder_label"):
            self.folder_label.setPixmap(tree_folder_icon(False).pixmap(20, 20))

    def format_button(self, glyph, label, shortcut, callback):
        button = QPushButton(glyph, checkable=True, autoDefault=False)
        button.setProperty("iconOnly", True)
        button.setFixedSize(36, 36)
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        button.setShortcut(QKeySequence(shortcut))
        button.setToolTip(label)
        button.setAccessibleName(label)
        button.clicked.connect(callback)
        return button

    def update_format_actions(self, fmt):
        self.bold.setChecked(fmt.fontWeight() >= QFont.Weight.Bold)
        self.italic.setChecked(fmt.fontItalic())
        self.underline.setChecked(fmt.fontUnderline())
        points = fmt.fontPointSize() or self.text.document().defaultFont().pointSizeF()
        for size, action in self.size_actions.items():
            action.setChecked(size == points)

    def update_list_actions(self):
        cursor = self.text.textCursor()
        start, end = cursor.selectionStart(), cursor.selectionEnd()
        block = self.text.document().findBlock(start)
        styles = set()
        while block.isValid() and block.position() <= max(start, end - 1):
            current = block.textList()
            styles.add(current.format().style() if current is not None else None)
            block = block.next()
        for kind, button in self.list_buttons.items():
            button.setChecked(styles == {kind})

    def toggle_bold(self, enabled):
        self.text.setFontWeight(QFont.Weight.Bold if enabled else QFont.Weight.Normal)
        self.focus_text()

    def toggle_underline(self, enabled):
        self.text.setFontUnderline(enabled)
        self.focus_text()

    def toggle_italic(self, enabled):
        self.text.setFontItalic(enabled)
        self.focus_text()

    def set_text_size(self, points):
        self.text.setFontPointSize(points)
        self.update_format_actions(self.text.currentCharFormat())
        # Restore the editor after the popup has finished returning focus to its button.
        QTimer.singleShot(0, self, self.focus_text)

    def insert_link(self):
        cursor = self.text.textCursor()
        address = cursor.charFormat().anchorHref()
        while True:
            address, accepted = Prompt.ask_name(
                self, "Вставить ссылку", "Введите адрес ссылки", address,
                confirm_label="Вставить ссылку", field_label="Адрес ссылки",
            )
            if not accepted:
                self.focus_text()
                return
            url = QUrl(address.strip(), QUrl.ParsingMode.StrictMode)
            if url.isValid() and url.host() and url.scheme() in ("http", "https"):
                break
            Prompt.inform(self, "Вставить ссылку", "Введите полный адрес, начинающийся с https:// или http://.")

        link_format = QTextCharFormat()
        link_format.setAnchor(True)
        link_format.setAnchorHref(url.toString())
        link_format.setProperty(RichText.AUTO_LINK, False)
        link_format.setFontUnderline(True)
        link_format.setForeground(self.text.palette().color(QPalette.ColorRole.Link))
        if cursor.hasSelection():
            cursor.mergeCharFormat(link_format)
            self.text.setTextCursor(cursor)
        else:
            original_format = self.text.currentCharFormat()
            char_format = QTextCharFormat(original_format)
            char_format.merge(link_format)
            cursor.insertText(address.strip(), char_format)
            self.text.setTextCursor(cursor)
            self.text.setCurrentCharFormat(original_format)
        self.focus_text()

    def clear_formatting(self):
        original = self.text.textCursor()
        if not original.hasSelection():
            self.text.setCurrentCharFormat(QTextCharFormat())
            self.focus_text()
            return

        spans = list(self.text.text_fragments(self.text.document(), original.selectionStart(), original.selectionEnd()))
        cursor = QTextCursor(original)
        cursor.beginEditBlock()
        for left, right, fmt in spans:
            cleared = QTextCharFormat()
            if fmt.isAnchor():
                cleared.setAnchor(True)
                cleared.setAnchorHref(fmt.anchorHref())
                cleared.setAnchorNames(fmt.anchorNames())
                cleared.setProperty(RichText.AUTO_LINK, fmt.boolProperty(RichText.AUTO_LINK))
                cleared.setFontUnderline(True)
                cleared.setForeground(self.text.palette().color(QPalette.ColorRole.Link))
            cursor.setPosition(left)
            cursor.setPosition(right, QTextCursor.MoveMode.KeepAnchor)
            cursor.setCharFormat(cleared)
        cursor.endEditBlock()
        self.text.setTextCursor(original)
        self.focus_text()

    def toggle_list(self, style, enabled):
        original = self.text.textCursor()
        cursor = QTextCursor(original)
        start, end = cursor.selectionStart(), cursor.selectionEnd()
        last = self.text.document().findBlock(max(start, end - 1))
        cursor.setPosition(start)
        if original.hasSelection():
            cursor.setPosition(last.position() + last.length() - 1, QTextCursor.MoveMode.KeepAnchor)
        cursor.beginEditBlock()
        if enabled:
            current = cursor.currentList()
            fmt = QTextListFormat()
            fmt.setStyle(style)
            fmt.setIndent(current.format().indent() if current is not None else 1)
            cursor.createList(fmt)
            block = self.text.document().findBlock(start)
            while block.isValid() and block.position() <= last.position():
                block_cursor = QTextCursor(block)
                paragraph = block_cursor.blockFormat()
                self.text.normalize_list_paragraph(paragraph)
                block_cursor.setBlockFormat(paragraph)
                block = block.next()
        else:
            block = self.text.document().findBlock(start)
            while block.isValid() and block.position() <= last.position():
                current = block.textList()
                if current is not None and current.format().style() == style:
                    block_cursor = QTextCursor(block)
                    fmt = block_cursor.blockFormat()
                    fmt.setObjectIndex(-1)
                    fmt.setIndent(max(0, current.format().indent() - 1))
                    block_cursor.setBlockFormat(fmt)
                block = block.next()
        cursor.endEditBlock()
        self.text.setTextCursor(original)
        self.update_list_actions()
        self.focus_text()

    def save(self):
        if self.save_changes():
            self.accept()

    def has_changes(self):
        if self.template_id is None:
            return bool(self.text.toPlainText().strip())
        return self.folder.currentData() != self.original_folder or self.text.toHtml() != self.original_html

    def update_save_button(self):
        enabled = self.has_changes()
        if self.save_button.isEnabled() != enabled:
            self.save_button.setIcon(self.save_icons[enabled])
            self.save_button.setEnabled(enabled)

    def save_changes(self):
        if not self.text.toPlainText().strip():
            Prompt.inform(self, "Шаблон", "Добавьте содержимое шаблона")
            return False
        name = self.name or ""
        while True:
            name, ok = Prompt.ask_name(
                self, "Название шаблона", "Введите уникальное название.", name,
                confirm_label="Подтвердить название",
            )
            if not ok:
                return False
            try:
                self.text.linkify()
                html = self.text.toHtml()
                self.template_id = self.store.save(name, html, self.template_id, folder_id=self.folder.currentData())
            except ValueError as error:
                Prompt.inform(self, "Название шаблона", str(error))
                continue
            except (OSError, SQLiteError) as error:
                Prompt.inform(self, "Ошибка сохранения", str(error))
                return False
            self.text.document().setModified(False)
            self.original_folder = self.folder.currentData()
            self.original_html = html
            self.update_save_button()
            self.saved.emit()
            return True

    def confirm_leave(self):
        if not self.has_changes():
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


class TransientNotice(QLabel):
    def __init__(self, message, duration=1600, *, style_name="transientNotice"):
        super().__init__(message)
        self.duration = duration
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setObjectName(style_name)
        self.adjustSize()
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.hide)
        self.follow_timer = QTimer(self, interval=16, timerType=Qt.TimerType.PreciseTimer)
        self.follow_timer.timeout.connect(self.position_at_cursor)

    def show_following_cursor(self):
        self.adjustSize()
        self.position_at_cursor()
        self.show_at(self.pos())
        self.follow_timer.start()

    def position_at_cursor(self):
        position = QCursor.pos()
        screen = QApplication.screenAt(position) or QApplication.primaryScreen()
        area = screen.availableGeometry()
        x = position.x() + 14
        y = position.y() + 18
        if x + self.width() > area.x() + area.width():
            x = position.x() - self.width() - 8
        if y + self.height() > area.y() + area.height():
            y = position.y() - self.height() - 8
        target = QPoint(max(area.left(), x), max(area.top(), y))
        if self.pos() != target:
            self.move(target)

    def show_bottom_right(self):
        self.adjustSize()
        area = QApplication.primaryScreen().availableGeometry()
        margin = 16
        self.show_at(QPoint(area.right() + 1 - self.width() - margin,
                            area.bottom() + 1 - self.height() - margin))

    def show_at(self, position):
        self.move(position)
        self.show()
        self.timer.start(self.duration)

    def hideEvent(self, event):
        self.follow_timer.stop()
        self.timer.stop()
        super().hideEvent(event)


class CopyNotice(TransientNotice):
    def __init__(self):
        super().__init__("Скопировано")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.check_icons = tuple(
            outline_icon(((4, 10), (8, 14), (16, 6)), color=color)
            for color in ("#456481", "#bac3d1")
        )

    def paintEvent(self, event):
        option = QStyleOption()
        option.initFrom(self)
        with QPainter(self) as painter:
            self.style().drawPrimitive(QStyle.PrimitiveElement.PE_Widget, option, painter, self)
        super().paintEvent(event)
        with QPainter(self) as painter:
            dark = bool(QApplication.instance().property("darkTheme"))
            self.check_icons[dark].paint(painter, QRect(9, (self.height() - 16) // 2, 16, 16))


def raise_window(window):
    geometry = getattr(window, "restore_geometry", None)
    maximize = geometry is not None and geometry.prepare_reopen()
    if window.isMinimized():
        window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
    window.show()
    if maximize:
        window.showMaximized()
    window.raise_()
    window.activateWindow()


class WindowRestoreGeometry(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.normal_bounds = None
        self.restore_timer = QTimer(self, singleShot=True)
        self.restore_timer.timeout.connect(self.restore_bounds)
        window.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.WindowStateChange:
            if self.window.isMaximized() and self.normal_bounds is None:
                bounds = self.window.normalGeometry()
                if bounds.isValid():
                    self.normal_bounds = bounds
            elif self.normal_bounds is not None and not self.window.isMaximized() and not self.window.isMinimized():
                self.restore_timer.start(0)
        return super().eventFilter(watched, event)

    def restore_bounds(self):
        if not self.window.isMaximized() and not self.window.isMinimized() and self.normal_bounds is not None:
            self.window.setGeometry(self.normal_bounds)
            self.normal_bounds = None

    def prepare_reopen(self):
        window = self.window
        if window.isVisible() or not window.isMaximized():
            return False
        # Let Qt show a normal window before maximizing it so the native
        # client area and the widget layout are resized in the same transition.
        window.setWindowState(window.windowState() & ~(Qt.WindowState.WindowMinimized | Qt.WindowState.WindowMaximized))
        if self.normal_bounds is not None:
            window.setGeometry(self.normal_bounds)
        self.restore_timer.stop()
        return True


def tree_folder_icon(expanded):
    outline = ((2, 17), (2, 5), (7, 5), (9, 7), (15, 7))
    if expanded:
        return outline_icon(outline, ((2, 17), (5, 10), (18, 10), (15, 17), (2, 17)))
    return outline_icon((*outline, (17, 7), (17, 17), (2, 17)))


def tree_document_icon(recent=False):
    if not recent:
        return outline_icon(
            ((4, 18), (4, 2), (11, 2), (16, 7), (16, 18), (4, 18)),
            ((11, 2), (11, 7), (16, 7)), ((7, 10), (13, 10)), ((7, 14), (13, 14)),
        )
    path = QPainterPath()
    path.moveTo(7.5, 18)
    path.lineTo(2.5, 18)
    path.lineTo(2.5, 2)
    path.lineTo(9, 2)
    path.lineTo(13, 6)
    path.lineTo(13, 8)
    path.moveTo(9, 2)
    path.lineTo(9, 6)
    path.lineTo(13, 6)
    path.moveTo(5, 9)
    path.lineTo(8, 9)
    path.moveTo(5, 12)
    path.lineTo(7, 12)
    path.addEllipse(10, 10, 8.5, 8.5)
    path.moveTo(14.25, 12)
    path.lineTo(14.25, 14.25)
    path.lineTo(16.1, 15)
    return line_icon(path)


def search_match_rank(name, keys):
    name = name.casefold()
    for index, key in enumerate(keys):
        if name == key:
            return index, 0
        if name.startswith(key):
            return index, 1
        if key in name:
            return index, 2
    return len(keys), 0


def fill_template_tree(tree, store, query, expanded, recent_ids=()):
    all_folders = store.folders()
    ranked = bool(query)
    template_rows = store.tree_templates(query, match_folder_names=False)
    parents = {item.folder_id for item in template_rows if item.folder_id is not None}
    folder_items = {}
    template_items = {}
    closed_folder = tree_folder_icon(False)
    open_folder = tree_folder_icon(True)
    document = tree_document_icon()
    recent_rank = {key: rank for rank, key in enumerate(recent_ids)}
    recent_document = tree_document_icon(recent=True) if recent_rank else None
    if ranked:
        keys = template_search_keys(query)
        ranks = {template.id: search_match_rank(template.name, keys) for template in template_rows}
        template_rows.sort(key=lambda template: ranks[template.id])
    elif recent_rank:
        template_rows.sort(key=lambda template: recent_rank.get(template.id, len(recent_rank)))
    tree.clear()
    for folder_id, name in all_folders:
        if ranked and folder_id not in parents:
            continue
        item = QTreeWidgetItem(tree, [name])
        item.setIcon(0, closed_folder)
        item.setData(0, FOLDER_ROLE, folder_id)
        item.setToolTip(0, "Щёлкните, чтобы развернуть или свернуть папку")
        item.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
        folder_items[folder_id] = item
    for template in template_rows:
        recent = template.id in recent_rank
        parent = tree if template.folder_id is None else folder_items[template.folder_id]
        item = QTreeWidgetItem(parent, [template.name])
        item.setData(0, TEMPLATE_ROLE, template.id)
        item.setIcon(0, recent_document if recent else document)
        if recent:
            item.setToolTip(0, f"Недавно использован: {template.name}")
        template_items[template.id] = item
    promoted = {}
    for key in template_items if ranked else recent_ids:
        item = template_items.get(key)
        if item is not None:
            row = item.parent() or item
            promoted.setdefault(tree.indexOfTopLevelItem(row), (row, ranks[key] if ranked else 0))
    for index in sorted(promoted, reverse=True):
        tree.takeTopLevelItem(index)
    promoted_rows = (
        [row for _, (row, _) in sorted(promoted.items(), key=lambda entry: (entry[1][1], entry[0]))]
        if ranked else [row for row, _ in promoted.values()]
    )
    tree.insertTopLevelItems(0, promoted_rows)
    recent_folders = {item.data(0, FOLDER_ROLE) for item in promoted_rows}
    for folder_id, item in folder_items.items():
        is_expanded = bool(query) or folder_id in expanded or folder_id in recent_folders
        item.setExpanded(is_expanded)
        if is_expanded:
            item.setIcon(0, open_folder)
    return folder_items, template_items


class SearchMatchDelegate(QStyledItemDelegate):
    def __init__(self, tree, query):
        super().__init__(tree)
        self.query = query

    def paint(self, painter, option, index):
        keys = template_search_keys(self.query.text())
        if not keys[0] or index.data(TEMPLATE_ROLE) is None:
            super().paint(painter, option, index)
            return

        styled = QStyleOptionViewItem(option)
        self.initStyleOption(styled, index)
        style = styled.widget.style()
        rect = style.subElementRect(QStyle.SubElement.SE_ItemViewItemText, styled, styled.widget)
        rect.adjust(3, 0, -3, 0)
        label = styled.fontMetrics.elidedText(styled.text, styled.textElideMode, rect.width())
        label_key = label.casefold()
        key = next((key for key in keys if key in label_key), None)
        if key is None:
            super().paint(painter, option, index)
            return

        offsets = []
        position = 0
        for character in label:
            end = position + (2 if ord(character) > 0xFFFF else 1)
            offsets.extend([(position, end)] * len(character.casefold()))
            position = end
        start = label_key.index(key)

        match = QTextLayout.FormatRange()
        match.start = offsets[start][0]
        match.length = offsets[start + len(key) - 1][1] - match.start
        match.format.setFontUnderline(True)
        layout = QTextLayout(label, styled.font)
        layout.setFormats([match])
        layout.beginLayout()
        line = layout.createLine()
        layout.endLayout()
        styled.text = ""
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, styled, painter, styled.widget)
        role = QPalette.ColorRole.HighlightedText if styled.state & QStyle.StateFlag.State_Selected else QPalette.ColorRole.Text
        painter.save()
        painter.setClipRect(rect, Qt.ClipOperation.IntersectClip)
        painter.setPen(styled.palette.color(role))
        layout.draw(painter, rect.topLeft().toPointF() + QPoint(0, (rect.height() - int(line.height())) // 2).toPointF())
        painter.restore()


class ZoomableTree(QTreeWidget):
    def __init__(self):
        super().__init__()
        self.zoom_level = 0
        self.base_font = self.font()
        self.base_icon_size = QSize(18, 18)
        self.setIconSize(self.base_icon_size)

    def enable_template_navigation(self, query):
        for widget in (query, self):
            for key, step in (("Down", 1), ("Up", -1)):
                shortcut = QShortcut(QKeySequence(key), widget)
                shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
                shortcut.activated.connect(lambda offset=step: self.move_template_selection(offset))

    def move_template_selection(self, step):
        item = self.currentItem()
        if item is None:
            return
        adjacent_item = self.itemBelow if step > 0 else self.itemAbove
        if step > 0 and item.childCount() and not item.isExpanded():
            item.setExpanded(True)
        candidate = adjacent_item(item)
        while candidate is not None and candidate.data(0, TEMPLATE_ROLE) is None:
            if candidate.childCount() and not candidate.isExpanded():
                candidate.setExpanded(True)
                candidate = candidate.child(0 if step > 0 else candidate.childCount() - 1)
                break
            candidate = adjacent_item(candidate)
        if candidate is None:
            candidate = self.template_at_edge(step)
        if candidate is not None:
            self.setCurrentItem(candidate)
            self.scrollToItem(candidate)

    def template_at_edge(self, step):
        indexes = range(self.topLevelItemCount())
        for index in indexes if step > 0 else reversed(indexes):
            row = self.topLevelItem(index)
            if row.data(0, TEMPLATE_ROLE) is not None:
                return row
            if row.childCount():
                row.setExpanded(True)
                return row.child(0 if step > 0 else row.childCount() - 1)
        return None

    def zoom_by(self, step):
        level = max(-4, min(8, self.zoom_level + step))
        if level == self.zoom_level:
            return
        self.zoom_level = level
        factor = 1.1 ** level
        font = QFont(self.base_font)
        if font.pointSizeF() > 0:
            font.setPointSizeF(font.pointSizeF() * factor)
        else:
            font.setPixelSize(max(1, round(font.pixelSize() * factor)))
        self.setFont(font)
        self.setIconSize(self.base_icon_size * factor)
        self.setStyleSheet(f"QTreeWidget::item {{ min-height: {round(25 * factor)}px; }}" if level else "")


class Search(QDialog):
    home_requested = Signal()
    add_requested = Signal(object)

    def __init__(self, store):
        super().__init__()
        self.store = store
        self.copy_notice = CopyNotice()
        self.setWindowTitle("TaskHelper")
        self.resize(*SEARCH_WINDOW_SIZE)
        layout = QVBoxLayout(self)
        gap = 6
        layout.setContentsMargins(gap, gap, gap, gap)
        layout.setSpacing(gap)
        self.query = QLineEdit(placeholderText="Найти шаблон")
        self.expanded_folders = set()
        self.results = ZoomableTree()
        self.results.setItemDelegate(SearchMatchDelegate(self.results, self.query))
        self.results.setHeaderHidden(True)
        self.results.setUniformRowHeights(True)
        self.results.setExpandsOnDoubleClick(False)
        self.results.setAnimated(True)
        self.results.setMinimumWidth(170)
        self.preview = TemplatePreview()
        self.preview_id = None
        self.preview.setPlaceholderText("Здесь появится шаблон")
        panes = QSplitter()
        panes.setStyleSheet("QSplitter::handle { background: transparent; }")
        panes.addWidget(self.results)
        panes.addWidget(self.preview)
        panes.setSizes([200, 400])
        self.pages = QStackedWidget()
        self.pages.addWidget(panes)
        self.empty_state = QWidget()
        empty_layout = QVBoxLayout(self.empty_state)
        empty_layout.addStretch()
        self.empty_message = QLabel()
        self.empty_message.setObjectName("searchStateMessage")
        self.empty_message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self.empty_message)
        self.empty_action = QPushButton("Добавить шаблон", autoDefault=False)
        self.empty_action.clicked.connect(lambda: self.add_requested.emit(None))
        empty_layout.addWidget(self.empty_action, alignment=Qt.AlignmentFlag.AlignHCenter)
        empty_layout.addStretch()
        self.pages.addWidget(self.empty_state)
        self.status = QLabel()
        self.status.hide()
        header = QHBoxLayout()
        header.setSpacing(gap)
        header_height = max(38, self.query.sizeHint().height())
        self.query.setFixedHeight(header_height)
        self.query_clear = add_search_clear_button(self.query, (header_height - HOME_TOOL_BUTTON_SIZE) // 2)
        header.addWidget(self.query, 1)
        home_button = QPushButton()
        home_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        home_button.setObjectName("templatesButton")
        home_button.setIcon(home_icon())
        home_button.setIconSize(QSize(20, 20))
        home_button.setFixedSize(header_height, header_height)
        home_button.setToolTip("Главная")
        home_button.setAccessibleName("Главная")
        home_button.setAutoDefault(False)
        home_button.clicked.connect(self.open_home)
        header.addWidget(home_button, alignment=Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(header)
        layout.addWidget(self.pages, 1)
        layout.addWidget(self.status)
        self.query.textChanged.connect(self.refresh)
        self.query.returnPressed.connect(self.activate_current)
        self.results.enable_template_navigation(self.query)
        self.results.currentItemChanged.connect(self.show_selection)
        self.results.itemClicked.connect(self.toggle_folder)
        self.results.itemExpanded.connect(lambda item: self.folder_expansion_changed(item, True))
        self.results.itemCollapsed.connect(lambda item: self.folder_expansion_changed(item, False))
        self.results.itemDoubleClicked.connect(self.copy_double_clicked)
        for key in ("Return", "Enter"):
            shortcut = QShortcut(QKeySequence(key), self.results)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(self.activate_current)
        self.preview.clicked.connect(self.copy_with_notice)
        QApplication.clipboard().dataChanged.connect(self.track_selection_copy)
        self.show_template(None)

    def refresh(self):
        query = self.query.text().strip()
        recent_ids = [template.id for template in self.store.recent()]
        with QSignalBlocker(self.results):
            fill_template_tree(self.results, self.store, query, self.expanded_folders, recent_ids)
            first = self.results.topLevelItem(0)
            first_child = first.child(0) if first is not None and first.childCount() else None
            if first_child is not None and first_child.data(0, TEMPLATE_ROLE) in recent_ids:
                first = first_child
            if query:
                # Enter from the search field should copy the first matching answer.
                for index in range(self.results.topLevelItemCount()):
                    row = self.results.topLevelItem(index)
                    candidate = row if row.data(0, TEMPLATE_ROLE) is not None else row.child(0)
                    if candidate is not None:
                        first = candidate
                        break
            self.results.setCurrentItem(first)
        item = self.results.currentItem()
        self.show_selection(item)
        self.pages.setCurrentIndex(0 if item else 1)
        if item is None:
            collection_empty = not query or (not self.store.has_templates() and not self.store.folders())
            if collection_empty:
                self.empty_message.setText("Шаблонов пока нет")
            else:
                self.empty_message.setText("По этому запросу ничего не найдено")
            self.empty_action.setVisible(collection_empty)

    def show_template(self, template_id):
        self.status.hide()
        if self.preview_id != template_id:
            self.preview.set_template_html(self.store.get(template_id) if template_id is not None else "")
            self.preview_id = template_id

    def hideEvent(self, event):
        if not self.isMinimized() and self.preview.original_html:
            self.preview.release_template()
            self.preview_id = None
        super().hideEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self.show_selection(self.results.currentItem())

    def show_selection(self, item, _previous=None):
        is_folder = item is not None and item.data(0, FOLDER_ROLE) is not None
        if is_folder:
            if item.childCount():
                hint = "Выберите шаблон в папке"
            else:
                hint = "Папка пуста. Нажмите Enter, чтобы добавить шаблон."
        else:
            hint = "Здесь появится шаблон"
        self.preview.setPlaceholderText(hint)
        self.show_template(item.data(0, TEMPLATE_ROLE) if item is not None else None)

    def activate_current(self):
        item = self.results.currentItem()
        if item is None:
            return
        folder_id = item.data(0, FOLDER_ROLE)
        if folder_id is None:
            self.copy_with_notice()
        elif item.childCount():
            self.toggle_folder(item)
        else:
            self.add_requested.emit(folder_id)

    def toggle_folder(self, item, _column=0):
        if item.data(0, FOLDER_ROLE) is not None:
            item.setExpanded(not item.isExpanded())

    def folder_expansion_changed(self, item, expanded):
        folder_id = item.data(0, FOLDER_ROLE)
        if folder_id is not None:
            item.setIcon(0, tree_folder_icon(expanded))
        if folder_id is not None and not self.query.text().strip():
            if expanded:
                self.expanded_folders.add(folder_id)
            else:
                self.expanded_folders.discard(folder_id)
        if self.results.currentItem() is item:
            self.show_selection(item)

    def copy_double_clicked(self, item, _column):
        if item.data(0, TEMPLATE_ROLE) is not None:
            self.copy_with_notice()

    def copy(self):
        if self.preview.copy_template():
            self.mark_used()
            self.hide()
            return True
        return False

    def mark_used(self):
        item = self.results.currentItem()
        template_id = item.data(0, TEMPLATE_ROLE) if item is not None else None
        if template_id is not None:
            try:
                self.store.mark_used(template_id)
            except SQLiteError as error:
                self.status.setText(f"Не удалось обновить недавние шаблоны: {error}")
                self.status.show()

    def track_selection_copy(self):
        if self.isVisible():
            mime = QApplication.clipboard().mimeData()
            if mime is not None and mime.hasFormat(PREVIEW_COPY_FORMAT):
                self.mark_used()

    def copy_with_notice(self):
        if self.copy():
            self.copy_notice.show_following_cursor()

    def open_home(self):
        self.home_requested.emit()

    def summon(self, reset=True):
        self.copy_notice.hide()
        if reset:
            self.expanded_folders.clear()
            with QSignalBlocker(self.query):
                self.query.clear()
            self.query_clear.setEnabled(False)
        self.refresh()
        raise_window(self)
        # A registered hotkey grants foreground activation on Windows.
        ctypes.windll.user32.SetForegroundWindow(wintypes.HWND(int(self.winId())))
        self.query.setFocus()


class TemplateTree(ZoomableTree):
    templates_moved = Signal(object, object, object, bool)
    folder_moved = Signal(int, object, bool)

    def __init__(self):
        super().__init__()
        self.setObjectName("homeTree")
        self.credit = QPushButton("by Immora", self, autoDefault=False)
        self.credit.setObjectName("authorCredit")
        self.credit.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold, italic=True))
        self.credit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.credit.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.credit.setToolTip("Открыть репозиторий TaskHelper на GitHub")
        self.credit.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(f"https://github.com/{REPOSITORY}")))
        self.setHeaderHidden(True)
        self.setUniformRowHeights(True)
        self.setAnimated(True)
        self.setExpandsOnDoubleClick(False)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setDropIndicatorShown(True)

    def viewportEvent(self, event):
        if (event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease)
                and event.button() == Qt.MouseButton.RightButton):
            item = self.itemAt(event.position().toPoint())
            if item is not None and item.isSelected():
                return True
        return super().viewportEvent(event)

    def startDrag(self, supported_actions):
        sources = self.drag_items()
        if sources:
            drag = QDrag(self)
            drag.setMimeData(self.model().mimeData([self.indexFromItem(item) for item in sources]))
            drag.exec(Qt.DropAction.MoveAction)

    def drag_items(self):
        current = self.currentItem()
        if current is None:
            return []
        if current.data(0, FOLDER_ROLE) is not None and current.isSelected():
            return [current]
        items = []
        iterator = QTreeWidgetItemIterator(self, QTreeWidgetItemIterator.IteratorFlag.Selected)
        while (item := iterator.value()) is not None:
            if item.data(0, TEMPLATE_ROLE) is not None:
                items.append(item)
            iterator += 1
        return items

    def dropEvent(self, event):
        sources = self.drag_items()
        if event.source() is not self or not sources:
            event.ignore()
            return
        position = self.dropIndicatorPosition()
        target = self.itemAt(event.position().toPoint()) if position != self.DropIndicatorPosition.OnViewport else None
        if target in sources:
            event.ignore()
            return
        self.move_items(sources, target, position)
        event.setDropAction(Qt.DropAction.MoveAction)
        event.accept()

    def move_items(self, sources, target, position):
        source_folder = sources[0].data(0, FOLDER_ROLE)
        target_folder = target.data(0, FOLDER_ROLE) if target is not None else None
        after = position != self.DropIndicatorPosition.AboveItem
        if source_folder is not None:
            if target_folder is None and target is not None and target.parent() is not None:
                target_folder = target.parent().data(0, FOLDER_ROLE)
            self.folder_moved.emit(source_folder, target_folder, after)
        elif target_folder is not None:
            folder_id = target_folder if position == self.DropIndicatorPosition.OnItem else None
            self.templates_moved.emit([item.data(0, TEMPLATE_ROLE) for item in sources], folder_id, None, False)
        else:
            parent = target.parent() if target is not None else None
            folder_id = parent.data(0, FOLDER_ROLE) if parent is not None else None
            anchor = target.data(0, TEMPLATE_ROLE) if target is not None else None
            self.templates_moved.emit([item.data(0, TEMPLATE_ROLE) for item in sources], folder_id, anchor, after)


    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.credit.adjustSize()
        self.credit.move(self.width() - self.credit.width() - 10,
                         self.height() - self.credit.height() - 6)
        self.credit.raise_()


class Home(QDialog):
    trash_requested = Signal()

    def __init__(self, store, edit, changed):
        super().__init__()
        self.store = store
        self.edit_template = edit
        self.changed = changed
        self.expanded_folders = set()
        self.setWindowTitle("TaskHelper · Главная")
        layout = QVBoxLayout(self)
        gap = 6
        layout.setContentsMargins(gap, gap, gap, gap)
        layout.setSpacing(gap)
        self.query = QLineEdit(placeholderText="Поиск по названию")
        add_search_clear_button(self.query)
        self.query.textChanged.connect(lambda: self.refresh(reset_selection=True))
        layout.addWidget(self.query)
        self.names = TemplateTree()
        self.names.enable_template_navigation(self.query)
        self.names.setItemDelegate(SearchMatchDelegate(self.names, self.query))
        self.names.setAccessibleName("Все шаблоны")
        self.names.itemExpanded.connect(lambda item: self.remember_expansion(item, True))
        self.names.itemCollapsed.connect(lambda item: self.remember_expansion(item, False))
        self.names.itemClicked.connect(self.toggle_clicked_folder)
        self.names.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.names.customContextMenuRequested.connect(self.show_item_menu)
        self.names.templates_moved.connect(self.move_templates)
        self.names.folder_moved.connect(self.move_folder)
        content = QHBoxLayout()
        content.setSpacing(gap)
        content.addWidget(self.names, 1)
        actions = QVBoxLayout()
        actions.setSpacing(gap)
        plus = (((12, 4), (18, 4)), ((15, 1), (15, 7)))
        add = icon_button(
            outline_icon(((10, 3), (4, 3), (4, 18), (15, 18), (15, 10)),
                         ((7, 9), (9, 9)), ((7, 12), (12, 12)), ((7, 15), (12, 15)), *plus),
            "Добавить шаблон", lambda: edit(),
        )
        self.new_folder = icon_button(
            outline_icon(
                ((2, 17), (2, 5), (7, 5), (9, 7), (11, 7)),
                ((2, 17), (5, 10), (18, 10), (15, 17), (2, 17)),
                *plus,
            ),
            "Добавить папку", self.create_folder,
        )
        self.edit_item = icon_button(gear_icon(), r"Редактировать шаблон\папку", self.edit_selected)
        self.delete_item = icon_button(
            outline_icon(((5, 5), (15, 15)), ((15, 5), (5, 15))),
            r"Удалить шаблон\папку", self.delete_selected,
        )
        collapse = icon_button(
            outline_icon(((5, 9), (10, 4), (15, 9)), ((5, 16), (10, 11), (15, 16))),
            "Свернуть всё",
            lambda: self.set_all_folders_expanded(False),
        )
        expand = icon_button(
            outline_icon(((5, 4), (10, 9), (15, 4)), ((5, 11), (10, 16), (15, 11))),
            "Развернуть всё",
            lambda: self.set_all_folders_expanded(True),
        )
        transfer_base = ((3, 12), (3, 17), (17, 17), (17, 12))
        trash = icon_button(
            outline_icon(((4, 5), (16, 5)), ((8, 5), (8, 3), (12, 3), (12, 5)),
                         ((5, 6), (6, 17), (14, 17), (15, 6)), ((9, 8), (9, 14)), ((11, 8), (11, 14))),
            "Корзина", self.trash_requested.emit,
        )
        import_button = icon_button(
            outline_icon(transfer_base, ((10, 2), (10, 13)), ((6, 9), (10, 13), (14, 9))),
            "Импорт данных", self.import_templates,
        )
        export_button = icon_button(
            outline_icon(transfer_base, ((10, 13), (10, 2)), ((6, 6), (10, 2), (14, 6))),
            "Экспорт данных", self.export_templates,
        )
        actions.addWidget(tool_group(add, self.new_folder, self.edit_item))
        actions.addWidget(tool_group(collapse, expand))
        actions.addWidget(tool_group(self.delete_item, trash))
        actions.addWidget(tool_group(import_button, export_button))
        self.names.itemActivated.connect(self.edit_activated_template)
        self.names.currentItemChanged.connect(self.update_actions)
        self.names.itemSelectionChanged.connect(lambda: self.update_actions(self.names.currentItem()))
        content.addLayout(actions)
        content.setAlignment(actions, Qt.AlignmentFlag.AlignCenter)
        layout.addLayout(content, 1)
        self.ensurePolished()
        self.resize(MAIN_WINDOW_SIZE[0], layout.sizeHint().height())
        self.refresh()

    def refresh(self, *, reset_selection=False):
        query = self.query.text().strip()
        current = None if reset_selection else self.names.currentItem()
        selected_folder = current.data(0, FOLDER_ROLE) if current is not None else None
        selected_template = current.data(0, TEMPLATE_ROLE) if current is not None else None
        selected_ids = [] if reset_selection else self.selected_template_ids()
        selected_folders = [] if reset_selection else self.selected_folder_ids()
        with QSignalBlocker(self.names):
            folders, templates = fill_template_tree(self.names, self.store, query, self.expanded_folders)
            selection = folders.get(selected_folder) or templates.get(selected_template)
            if selection is not None and selection.parent() is not None and not selection.parent().isExpanded():
                selection = selection.parent()
            first = self.names.topLevelItem(0)
            if query and first is not None and first.childCount():
                first = first.child(0)
            self.names.setCurrentItem(selection or first)
            remaining = [folders[key] for key in selected_folders if key in folders]
            remaining.extend(
                templates[key] for key in selected_ids if key in templates
                and (templates[key].parent() is None or templates[key].parent().isExpanded())
            )
            if remaining:
                self.names.clearSelection()
                self.names.setCurrentItem(selection if selection in remaining else remaining[0], 0,
                                          QItemSelectionModel.SelectionFlag.NoUpdate)
                for item in remaining:
                    item.setSelected(True)
        self.update_actions(self.names.currentItem())

    def update_actions(self, item, _previous=None):
        self.edit_item.setEnabled(item is not None and item.isSelected())
        self.delete_item.setEnabled(bool(self.names.selectedItems()))

    def edit_selected(self):
        item = self.names.currentItem()
        if item is None:
            return
        folder_id = item.data(0, FOLDER_ROLE)
        if folder_id is None:
            self.edit_activated_template(item, 0)
        else:
            self.rename_folder(folder_id, item.text(0))

    def show_item_menu(self, position):
        item = self.names.itemAt(position)
        if item is not None:
            preserve = item.isSelected()
            flag = QItemSelectionModel.SelectionFlag.NoUpdate if preserve else QItemSelectionModel.SelectionFlag.ClearAndSelect
            self.names.setCurrentItem(item, 0, flag)
        menu = self.item_menu(item)
        menu.exec(self.names.viewport().mapToGlobal(position))
        menu.deleteLater()

    def item_menu(self, item):
        menu = QMenu(self.names)
        if item is None:
            menu.addAction("Создать папку", self.create_folder)
            menu.addAction("Создать шаблон", lambda: self.edit_template())
            return menu
        template_ids = self.selected_template_ids()
        if len(self.names.selectedItems()) > 1:
            if template_ids:
                label = "Переместить шаблоны в…" if self.selected_folder_ids() else "Переместить в…"
                menu.addAction(label, lambda: self.choose_move_destination(template_ids))
            menu.addAction("Удалить выбранное", self.delete_selected)
            return menu

        folder_id = item.data(0, FOLDER_ROLE)
        if folder_id is not None:
            menu.addAction("Свернуть папку" if item.isExpanded() else "Развернуть папку", lambda: self.toggle_folder(item))
            menu.addAction("Добавить шаблон в папку", lambda: self.edit_template(folder_id=folder_id))
            menu.addAction("Переименовать папку", self.edit_selected)
            menu.addSeparator()
        else:
            template_id = item.data(0, TEMPLATE_ROLE)
            menu.addAction("Изменить шаблон", self.edit_selected)
            menu.addAction("Изменить наименование", lambda: self.rename_template(template_id))
            menu.addSeparator()
        if template_ids:
            menu.addAction("Переместить в…", lambda: self.choose_move_destination(template_ids))
        label = "Удалить папку" if folder_id is not None else "Удалить шаблон"
        menu.addAction(label, self.delete_selected)
        return menu

    def rename_template(self, template_id):
        template = self.store.info(template_id)
        if template is None:
            return
        name = template.name
        while True:
            name, accepted = Prompt.ask_name(
                self, "Изменить наименование", "Введите новое название шаблона.", name,
                confirm_label="Подтвердить название",
            )
            if not accepted or name.strip() == template.name:
                return
            try:
                self.store.rename_template(template_id, name)
            except ValueError as error:
                Prompt.inform(self, "Название шаблона", str(error))
                continue
            except SQLiteError as error:
                Prompt.inform(self, "Ошибка переименования", str(error))
                return
            self.changed()
            return

    def rename_folder(self, folder_id, name):
        while True:
            name, accepted = Prompt.ask_name(
                self, "Переименование папки", "Введите новое имя папки.", name,
                confirm_label="Переименовать папку", field_label="Название папки",
            )
            if not accepted:
                return
            try:
                self.store.rename_folder(folder_id, name)
            except ValueError as error:
                Prompt.inform(self, "Название папки", str(error))
                continue
            except SQLiteError as error:
                Prompt.inform(self, "Ошибка переименования", str(error))
                return
            self.changed()
            return

    def edit_activated_template(self, item, _column):
        if item is not None:
            template_id = item.data(0, TEMPLATE_ROLE)
            if template_id is not None:
                self.edit_template(template_id)

    def toggle_folder(self, item, _column=0):
        if item.data(0, FOLDER_ROLE) is not None:
            item.setExpanded(not item.isExpanded())

    def toggle_clicked_folder(self, item, _column):
        modifiers = QApplication.keyboardModifiers()
        if not modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier):
            self.toggle_folder(item)

    def remember_expansion(self, item, expanded):
        folder_id = item.data(0, FOLDER_ROLE)
        if folder_id is not None:
            item.setIcon(0, tree_folder_icon(expanded))
        if folder_id is not None and not self.query.text().strip():
            if expanded:
                self.expanded_folders.add(folder_id)
            else:
                self.expanded_folders.discard(folder_id)

    def set_all_folders_expanded(self, expanded):
        self.expanded_folders = {folder_id for folder_id, _ in self.store.folders()} if expanded else set()
        icon = tree_folder_icon(expanded)
        with QSignalBlocker(self.names):
            for index in range(self.names.topLevelItemCount()):
                item = self.names.topLevelItem(index)
                if item.data(0, FOLDER_ROLE) is not None:
                    item.setExpanded(expanded)
                    item.setIcon(0, icon)
        self.update_actions(self.names.currentItem())

    def choose_move_destination(self, template_ids):
        dialog = Prompt(self, "Переместить в папку", "Выберите папку для перемещения")
        folders = FolderPicker()
        folders.setMaxVisibleItems(2)
        folders.setAccessibleName("Папка назначения")
        folders.addItem("Без папки", None)
        for folder_id, name in self.store.folders():
            folders.addItem(name, folder_id)
        dialog.content.insertWidget(1, folders)
        dialog.add_icon_choices("Переместить", confirm_default=True)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        folder_id = folders.currentData()
        dialog.deleteLater()
        if accepted:
            moving = [
                key for key in template_ids
                if (template := self.store.info(key)) is not None and template.folder_id != folder_id
            ]
            if moving:
                self.move_templates(moving, folder_id, None, False)

    def move_templates(self, template_ids, folder_id, anchor, after):
        try:
            self.store.move_templates(template_ids, folder_id, anchor, after)
        except (ValueError, SQLiteError) as error:
            Prompt.inform(self, "Ошибка перемещения", str(error))
            return
        if folder_id is not None:
            self.expanded_folders.add(folder_id)
        self.changed()

    def move_folder(self, folder_id, anchor, after):
        try:
            self.store.move_folder(folder_id, anchor, after)
        except SQLiteError as error:
            Prompt.inform(self, "Ошибка перемещения", str(error))
            return
        self.changed()

    def create_folder(self):
        name = ""
        while True:
            name, accepted = Prompt.ask_name(
                self, "Новая папка", "Введите название папки.", name,
                confirm_label="Создать папку", field_label="Название папки",
            )
            if not accepted:
                return
            try:
                folder_id = self.store.create_folder(name)
            except ValueError as error:
                Prompt.inform(self, "Название папки", str(error))
                continue
            except SQLiteError as error:
                Prompt.inform(self, "Ошибка создания папки", str(error))
                return
            self.expanded_folders.add(folder_id)
            self.query.clear()
            self.changed()
            for index in range(self.names.topLevelItemCount()):
                item = self.names.topLevelItem(index)
                if item.data(0, FOLDER_ROLE) == folder_id:
                    self.names.setCurrentItem(item)
                    break
            return

    def delete_selected(self):
        folder_ids = self.selected_folder_ids()
        template_ids = self.selected_template_ids()
        if folder_ids or template_ids:
            self.delete_selection(folder_ids, template_ids)

    def selected_template_ids(self):
        return [key for item in self.names.selectedItems() if (key := item.data(0, TEMPLATE_ROLE)) is not None]

    def selected_folder_ids(self):
        return [key for item in self.names.selectedItems() if (key := item.data(0, FOLDER_ROLE)) is not None]

    def delete_selection(self, folder_ids, template_ids):
        if folder_ids:
            dialog = Prompt(self, "Удаление", "Переместить выбранное в корзину? Папки будут удалены вместе с шаблонами.")
            dialog.add_icon_choices("Переместить в корзину", confirm_default=False)
        elif len(template_ids) > 1:
            dialog = Prompt(self, "Удаление шаблонов", f"Удалить выбранные шаблоны ({len(template_ids)})?")
            dialog.add_icon_choices("Удалить выбранные шаблоны", confirm_default=False)
        else:
            dialog = None
        if dialog is not None and dialog.run() != QDialog.DialogCode.Accepted:
            return
        try:
            self.store.delete_selection(folder_ids, template_ids)
        except (OSError, SQLiteError) as error:
            Prompt.inform(self, "Ошибка удаления", str(error))
            return
        self.expanded_folders.difference_update(folder_ids)
        self.changed()

    def restore(self, folder_ids, template_ids, parent):
        try:
            self.store.restore_selection(folder_ids, template_ids)
        except (ValueError, SQLiteError) as error:
            Prompt.inform(parent, "Ошибка восстановления", str(error))
            return False
        self.changed()
        return True

    def import_templates(self):
        file, _ = QFileDialog.getOpenFileName(self, "Импорт шаблонов", "", "Шаблоны JSON (*.json)")
        if not file:
            return
        try:
            data = self.store.prepare_import(Path(file))
            if data.backup and self.store.has_templates():
                dialog = Prompt(
                    self, "Импорт резервной копии",
                    f"Шаблонов в копии: {len(data.templates)}. Уже имеющиеся одинаковые шаблоны будут пропущены. "
                    "При совпадении названия и разном содержимом импортированный шаблон получит номер.",
                )
                dialog.add_icon_choices("Импортировать", confirm_default=False)
                if dialog.run() != QDialog.DialogCode.Accepted:
                    return
            result = self.store.import_data(data)
        except (OSError, ValueError, SQLiteError) as error:
            Prompt.inform(self, "Ошибка импорта", str(error))
            return
        self.changed()
        summary = f"Добавлено: {result.added}. Переименовано при совпадении: {result.renamed}."
        if data.backup:
            summary += f" Пропущено одинаковых: {result.skipped}."
        Prompt.inform(self, "Импорт шаблонов", f"Успешно импортировано!\n\n{summary}")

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


class TrashItemDelegate(QStyledItemDelegate):
    def __init__(self, view, actions):
        super().__init__(view)
        self.actions = actions

    def paint(self, painter, option, index):
        viewport = self.parent().viewport()
        bounds = self.actions.geometry().translated(-viewport.pos())
        covered = option.rect.intersected(bounds)
        if covered.isEmpty():
            super().paint(painter, option, index)
            return

        painter.save()
        painter.setClipRegion(QRegion(option.rect).subtracted(QRegion(covered)), Qt.ClipOperation.IntersectClip)
        super().paint(painter, option, index)
        painter.restore()

        item = QStyleOptionViewItem(option)
        self.initStyleOption(item, index)
        item.text = ""
        painter.save()
        painter.setClipRect(covered, Qt.ClipOperation.IntersectClip)
        option.widget.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, item, painter, option.widget)
        painter.restore()


class Trash(QDialog):
    def __init__(self, store, restore):
        super().__init__()
        self.store = store
        self.restore = restore
        self.setWindowTitle("TaskHelper · Корзина")
        self.resize(440, 290)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        self.items = QTreeWidget()
        self.items.setHeaderHidden(True)
        self.items.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.items.setIconSize(QSize(18, 18))
        self.items.setUniformRowHeights(True)
        self.items.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.items.customContextMenuRequested.connect(self.show_item_menu)
        layout.addWidget(self.items)
        panel = QWidget(self.items)
        self.actions_panel = panel
        panel.setObjectName("trashActions")
        self.items.setItemDelegate(TrashItemDelegate(self.items, panel))
        actions = QHBoxLayout(panel)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(6)
        self.clear_button = icon_button(
            outline_icon(((4, 5), (16, 5)), ((8, 5), (8, 3), (12, 3), (12, 5)),
                         ((5, 6), (6, 17), (14, 17), (15, 6)),
                         ((8, 9), (12, 13)), ((12, 9), (8, 13))),
            "Очистить корзину", self.clear,
        )
        self.restore_button = icon_button(restore_icon(), "Восстановить", self.restore_selected)
        self.items.itemSelectionChanged.connect(
            lambda: self.restore_button.setEnabled(bool(self.items.selectedItems()))
        )
        actions.addWidget(self.clear_button)
        actions.addWidget(self.restore_button)
        self.action_icons = {button: button.icon() for button in (self.clear_button, self.restore_button)}
        for button in self.action_icons:
            button.installEventFilter(self)
        panel.adjustSize()
        self.items.viewport().installEventFilter(self)
        self.position_actions()
        panel.raise_()

    def eventFilter(self, watched, event):
        kind = event.type()
        if watched is self.items.viewport() and kind in (QEvent.Type.Resize, QEvent.Type.Move):
            self.position_actions()
        elif watched in self.action_icons and kind in (
            QEvent.Type.Enter, QEvent.Type.Leave, QEvent.Type.EnabledChange, QEvent.Type.PaletteChange,
        ):
            hovered = kind == QEvent.Type.Enter or (kind != QEvent.Type.Leave and watched.underMouse())
            self.update_action_icon(watched, hovered)
        return super().eventFilter(watched, event)

    def update_action_icon(self, button, hovered):
        icon = self.action_icons[button]
        if hovered and button.isEnabled():
            dark = QApplication.instance().property("darkTheme")
            pixmap = icon.pixmap(button.iconSize(), button.devicePixelRatioF())
            with QPainter(pixmap) as painter:
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
                size = pixmap.deviceIndependentSize()
                painter.fillRect(QRectF(0, 0, size.width(), size.height()), QColor("#b5d5f2" if dark else "#264b70"))
            icon = QIcon(pixmap)
        button.setIcon(icon)

    def position_actions(self):
        corner = self.items.viewport().geometry().bottomRight()
        panel = self.actions_panel
        panel.move(corner.x() + 1 - panel.width(), corner.y() + 1 - panel.height())

    def refresh(self):
        # Apply the row stylesheet before expanding the tree and caching row heights.
        self.items.ensurePolished()
        self.items.clear()
        folders, templates = self.store.trash_contents()
        parents = {}
        for folder_id, name in folders:
            item = QTreeWidgetItem(self.items, [name])
            item.setData(0, FOLDER_ROLE, folder_id)
            item.setIcon(0, tree_folder_icon(True))
            parents[folder_id] = item
        icon = tree_document_icon()
        for template_id, name, folder_id in templates:
            item = QTreeWidgetItem(parents.get(folder_id, self.items), [name])
            item.setData(0, TEMPLATE_ROLE, template_id)
            item.setIcon(0, icon)
        self.items.expandAll()
        has_items = self.items.topLevelItemCount() != 0
        self.items.setCurrentItem(self.items.topLevelItem(0))
        self.clear_button.setEnabled(has_items)
        self.restore_button.setEnabled(has_items)

    def show_item_menu(self, position):
        item = self.items.itemAt(position)
        if item is None:
            return
        flag = (QItemSelectionModel.SelectionFlag.NoUpdate if item.isSelected()
                else QItemSelectionModel.SelectionFlag.ClearAndSelect)
        self.items.setCurrentItem(item, 0, flag)
        menu = QMenu(self.items)
        label = "Восстановить выбранное" if len(self.items.selectedItems()) > 1 else "Восстановить"
        menu.addAction(label, self.restore_selected)
        menu.exec(self.items.viewport().mapToGlobal(position))
        menu.deleteLater()

    def restore_selected(self):
        selected = self.items.selectedItems()
        folder_ids = [key for item in selected if (key := item.data(0, FOLDER_ROLE)) is not None]
        template_ids = [key for item in selected if (key := item.data(0, TEMPLATE_ROLE)) is not None]
        if selected and self.restore(folder_ids, template_ids, parent=self):
            self.refresh()

    def clear(self):
        dialog = Prompt(self, "Очистка корзины", "Удалить все папки и шаблоны из корзины без возможности восстановления?")
        dialog.add_icon_choices("Очистить корзину", confirm_default=False)
        if dialog.run() != QDialog.DialogCode.Accepted:
            return
        try:
            self.store.clear_trash()
        except SQLiteError as error:
            Prompt.inform(self, "Ошибка очистки корзины", str(error))
            return
        self.refresh()


class AppWindows(QObject):
    theme_requested = Signal(bool)
    launcher_update_failed = Signal()

    def __init__(self, store, settings):
        super().__init__()
        self.store = store
        self.settings = settings
        self.search = Search(store)
        self.home = Home(store, self.edit, self.refresh)
        self.trash = None
        self.onboarding = None
        self.tutorial = None
        self.active = None
        self.history = []
        self.history_index = -1
        self.backup_dirty = False
        self.backup_check_pending = bool(settings.value("backupDirectory", "", type=str))
        self.backup_error = ""
        self.backup_timer = QTimer(self, singleShot=True, interval=BACKUP_DELAY_MS)
        self.backup_timer.timeout.connect(self.sync_backup)
        if self.backup_check_pending:
            self.backup_timer.start()
        self.set_taskbar_window(self.search)
        self.set_taskbar_window(self.home)
        self.search.home_requested.connect(self.show_home)
        self.search.add_requested.connect(lambda folder_id: self.edit(folder_id=folder_id))
        self.home.trash_requested.connect(self.show_trash)

    @staticmethod
    def set_taskbar_window(window):
        window.setWindowFlags(Qt.WindowType.Window | WINDOW_CONTROLS)
        window.restore_geometry = WindowRestoreGeometry(window)

    def handle_zoom(self, watched, event):
        kind = event.type()
        if kind not in (QEvent.Type.Wheel, QEvent.Type.KeyPress,
                        QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
            return False
        if not isinstance(watched, QWidget) or not event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            return False
        window = watched.window()
        if window is self.search:
            preview = self.search.preview
            target = preview if watched is preview or preview.isAncestorOf(watched) else self.search.results
        elif window is self.home:
            target = self.home.names
        elif isinstance(self.active, Editor) and (
            watched is self.active.text_view or self.active.text_view.isAncestorOf(watched)
            or watched is self.active.text or self.active.text.isAncestorOf(watched)
        ):
            target = self.active.text_view
        else:
            return False
        if kind == QEvent.Type.Wheel:
            if not isinstance(target, EditorTextView) and watched is not target and not target.isAncestorOf(watched):
                return False
            delta = event.angleDelta().y() or event.pixelDelta().y()
            step = 1 if delta > 0 else -1 if delta < 0 else 0
        elif kind == QEvent.Type.KeyPress:
            step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Down: -1,
                    Qt.Key.Key_Right: 1, Qt.Key.Key_Up: 1}.get(event.key(), 0)
        else:
            step = {Qt.MouseButton.BackButton: -1, Qt.MouseButton.ForwardButton: 1}.get(event.button(), 0)
        if not step:
            return False
        if kind != QEvent.Type.MouseButtonPress:
            target.zoom_by(step)
        return True

    def eventFilter(self, watched, event):
        if self.handle_zoom(watched, event):
            return True
        if (
            event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease)
            and isinstance(watched, QWidget)
        ):
            step = {Qt.MouseButton.BackButton: -1, Qt.MouseButton.ForwardButton: 1}.get(event.button())
            if step is not None:
                window = watched.window()
                popup = QApplication.activePopupWidget()
                modal = QApplication.activeModalWidget()
                if window in (self.active, popup, modal):
                    if event.type() == QEvent.Type.MouseButtonRelease:
                        if popup is not None:
                            if step < 0:
                                popup.close()
                        elif modal is not None:
                            if step < 0 and isinstance(modal, QDialog):
                                modal.reject()
                        else:
                            self.step_history(step)
                    return True
        return super().eventFilter(watched, event)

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
            if self.active is self.onboarding:
                if not self.onboarding.confirm_leaving_backup_unconfigured():
                    return False
                self.complete_onboarding()
            self.active.hide()
        return True

    def navigate(self, route, history_index=None, reset_search=False):
        if QApplication.activeModalWidget() is not None:
            return False
        current_route = self.history[self.history_index] if self.history_index >= 0 else None
        same_window = self.active is not None and current_route == route
        if not same_window and not self.leave():
            return False
        kind, template_id, folder_id = route
        if kind == "search":
            window = self.search
        elif kind == "home":
            window = self.home
        elif kind == "trash":
            if self.trash is None:
                self.trash = Trash(self.store, self.home.restore)
                self.set_taskbar_window(self.trash)
                self.trash.rejected.connect(self.close_trash)
            window = self.trash
            window.refresh()
        elif kind == "onboarding":
            window = self.onboarding
        elif kind in ("intro", "tutorial"):
            window = self.tutorial
        elif same_window:
            window = self.active
        else:
            if folder_id is not None and folder_id not in dict(self.store.folders()):
                folder_id = None
            window = Editor(self.store, template_id, folder_id=folder_id)
            self.set_taskbar_window(window)
            window.saved.connect(self.template_saved)
            window.finished.connect(lambda: self.finish_edit(window))
        if history_index is not None:
            self.history_index = history_index
        elif current_route != route:
            del self.history[self.history_index + 1:]
            self.history.append(route)
            self.history_index = len(self.history) - 1
        self.search.copy_notice.hide()
        self.active = window
        if window is self.search:
            self.search.summon(reset=reset_search)
        else:
            raise_window(window)
        return True

    def step_history(self, step):
        index = self.history_index + step
        while 0 <= index < len(self.history):
            route = self.history[index]
            if route[0] in ("intro", "onboarding") and self.onboarding_complete():
                index += step
                continue
            if route[0] != "editor" or route[1] is None or self.store.info(route[1]) is not None:
                self.navigate(route, history_index=index)
                return
            index += step

    def show_search(self):
        self.navigate(("search", None, None), reset_search=True)

    def show_home(self):
        self.navigate(("home", None, None))

    def onboarding_complete(self):
        return self.settings.value("onboardingComplete", False, type=bool)

    def complete_onboarding(self):
        if not self.onboarding_complete():
            self.settings.setValue("onboardingComplete", True)
            self.settings.sync()

    def show_first_run(self):
        if self.onboarding_complete():
            return
        self.show_tutorial("intro")

    def show_onboarding(self):
        self.onboarding = FirstRun(
            self.settings.value("darkTheme", False, type=bool),
            self.settings.value("backupDirectory", "", type=str),
            icon_button, outline_icon, backup_folder_icon(),
            self.confirm_skip_backup,
        )
        self.set_taskbar_window(self.onboarding)
        self.onboarding.theme_changed.connect(self.theme_requested)
        self.onboarding.backup_requested.connect(self.choose_onboarding_backup)
        self.onboarding.completed.connect(self.finish_onboarding)
        self.navigate(("onboarding", None, None))

    def choose_onboarding_backup(self):
        directory = self.choose_backup_directory(self.onboarding)
        if directory is not None:
            self.onboarding.set_backup_directory(directory)

    def finish_onboarding(self, action):
        self.complete_onboarding()
        self.show_home()
        if action == "import":
            self.home.import_templates()
        elif action == "folder":
            self.home.create_folder()
        elif action == "template":
            self.edit()

    def show_training(self):
        self.show_tutorial("tutorial")

    def show_tutorial(self, kind):
        if QApplication.activeModalWidget() is not None:
            return
        if self.tutorial is None:
            self.tutorial = Tutorial(icon_button, outline_icon)
            self.set_taskbar_window(self.tutorial)
            self.tutorial.completed.connect(self.finish_training)
        self.tutorial.show_step(0)
        self.navigate((kind, None, None))

    def finish_training(self):
        if self.history_index >= 0 and self.history[self.history_index][0] == "intro" and not self.onboarding_complete():
            self.show_onboarding()
        else:
            self.show_home()

    def show_trash(self):
        self.navigate(("trash", None, None))

    def close_trash(self):
        if self.active is self.trash:
            self.step_history(-1)

    def edit(self, template_id=None, folder_id=None):
        self.navigate(("editor", template_id, folder_id))

    def toggle_window(self):
        if QApplication.activeModalWidget() is not None:
            raise_window(QApplication.activeModalWidget())
        elif self.active is None:
            self.show_search()
        elif not self.active.isVisible() or self.active.isMinimized():
            raise_window(self.active)
        else:
            self.active.showMinimized()

    def finish_edit(self, editor):
        editor.deleteLater()
        if self.active is editor:
            self.active = None
            self.show_home()

    def refresh(self):
        self.home.refresh()
        self.search.preview_id = -1
        if self.search.isVisible():
            self.search.refresh()
        self.backup_dirty = True
        if self.settings.value("backupDirectory", "", type=str):
            self.backup_timer.start()

    def template_saved(self):
        self.refresh()
        self.sync_backup()

    def sync_backup(self, *, report_error=False):
        directory = self.settings.value("backupDirectory", "", type=str)
        if not directory:
            return True
        directory = Path(directory)
        try:
            backup_exists = (directory / BACKUP_FILENAME).is_file()
        except OSError:
            backup_exists = False
        if not (self.backup_dirty or self.backup_check_pending or self.backup_error or not backup_exists):
            return True
        return self.write_backup(directory, report_error=report_error)

    def commit_session(self, _manager):
        # Windows is already ending the session, so flush synchronously without a dialog.
        self.sync_backup()

    @staticmethod
    def confirm_skip_backup(parent):
        return AppWindows.run_backup_warning(
            parent, "Продолжить без резервной копии?",
            f"{BACKUP_RISK_MESSAGE}\n\nРезервное копирование можно настроить позже через меню трея.",
            "Продолжить без резервной копии",
        )

    @staticmethod
    def confirm_disable_backup(parent):
        return AppWindows.run_backup_warning(
            parent, "Отключить резервное копирование?",
            f"{BACKUP_RISK_MESSAGE}\n\nСозданные копии останутся в выбранной папке и больше не будут обновляться.",
            "Отключить резервное копирование",
        )

    @staticmethod
    def run_backup_warning(previous, title, message, confirm_label):
        dialog = Prompt(None, title, message)
        dialog.add_icon_choices(confirm_label, confirm_default=False)
        restore_previous = previous is not None and previous.isVisible()
        if restore_previous:
            dialog.adjustSize()
            dialog.move(previous.frameGeometry().center() - dialog.rect().center())
            previous.hide()
        try:
            return dialog.run() == QDialog.DialogCode.Accepted
        finally:
            if restore_previous:
                previous.show()
                previous.activateWindow()

    def show_backup_settings(self):
        if QApplication.activeModalWidget() is not None:
            return
        directory = self.settings.value("backupDirectory", "", type=str)
        parent = self.active if self.active is not None and self.active.isVisible() and not self.active.isMinimized() else None
        disable = 2
        while True:
            choice = self.ask_backup_settings(parent, directory, disable)
            if choice != disable or self.confirm_disable_backup(parent):
                break
        if choice == disable:
            self.settings.remove("backupDirectory")
            self.settings.sync()
            self.backup_timer.stop()
            self.backup_check_pending = False
            self.backup_error = ""
        elif choice == QDialog.DialogCode.Accepted:
            self.choose_backup_directory(parent)

    def ask_backup_settings(self, parent, directory, disable):
        if directory:
            message = (
                f"Файл резервной копии:\n{Path(directory) / BACKUP_FILENAME}\n\n"
                "Копия обновляется после изменений, при выходе и завершении работы Windows. "
                "Сохраняются две предыдущие версии."
            )
            if self.backup_error:
                message += f"\n\nПоследняя запись не удалась:\n{self.backup_error}"
        else:
            message = (
                "Резервное копирование отключено. Выберите папку, чтобы TaskHelper автоматически сохранял "
                "и обновлял копию шаблонов."
            )
        dialog = Prompt(parent, "Резервная копия", message)
        if directory:
            disable_icon = outline_icon(
                ((4, 8), (4, 17), (13, 17), (13, 15)),
                ((7, 5), (7, 3), (16, 3), (16, 12)),
                ((3, 3), (17, 17)),
            )
            dialog.actions.addWidget(icon_button(
                disable_icon, "Отключить резервное копирование", lambda: dialog.done(disable),
            ))
        close_icon = outline_icon(((5, 5), (15, 15)), ((15, 5), (5, 15)))
        dialog.actions.addWidget(icon_button(close_icon, "Закрыть", dialog.reject))
        dark = QApplication.instance().property("darkTheme")
        folder_icon = backup_folder_icon("#191919" if dark else "#ffffff")
        choose = icon_button(folder_icon, "Выбрать папку для резервных копий", dialog.accept)
        choose.setDefault(True)
        dialog.actions.addWidget(choose)
        choose.setFocus()
        return dialog.run()

    def choose_backup_directory(self, parent):
        directory = self.settings.value("backupDirectory", "", type=str)
        selected = QFileDialog.getExistingDirectory(parent, "Папка для резервной копии", directory)
        if selected and self.write_backup(Path(selected)):
            self.settings.setValue("backupDirectory", selected)
            self.settings.sync()
            return selected
        return None

    def write_backup(self, directory, report_error=True):
        try:
            preserve = not self.backup_dirty and not self.store.has_templates() and not self.store.folders()
            self.store.backup_json(directory, preserve_existing=preserve)
        except (OSError, ValueError, SQLiteError) as error:
            self.backup_error = str(error)
            if report_error:
                Prompt.inform(
                    self.active if self.active is not None and self.active.isVisible() else None,
                    "Резервная копия",
                    f"Не удалось сохранить резервную копию. Проверьте доступ к папке или выберите другую в меню трея.\n\n{error}",
                )
            return False
        self.backup_dirty = False
        self.backup_check_pending = False
        self.backup_error = ""
        self.backup_timer.stop()
        return True

    def quit(self):
        if not self.leave():
            return
        if not self.sync_backup(report_error=True):
            self.show_home()
            return
        self.backup_timer.stop()
        QApplication.quit()


def main():
    ready_file = os.environ.get(READY_ENV)

    def signal_ready():
        if ready_file:
            try:
                Path(ready_file).touch()
            except OSError:
                pass

    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Immora1984.TaskHelper")
    app = QApplication(sys.argv)
    app.setApplicationName("TaskHelper")
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    caption_style = CaptionStyle(app)
    app.installEventFilter(caption_style)
    apply_theme(app, False)
    translator = QTranslator(app)
    if translator.load("qtbase_ru", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)
    icon = QIcon(str(ROOT / "taskhelper.ico"))
    app.setWindowIcon(icon)
    data = Path(os.environ["LOCALAPPDATA"]) / "TaskHelper"
    instance_name = "TaskHelper-" + hashlib.sha256(os.fsencode(str(data).casefold())).hexdigest()[:20]
    listener = QLocalServer(app)
    listener.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    try:
        data.mkdir(parents=True, exist_ok=True)
        lock = QLockFile(str(data / "TaskHelper.lock"))
        if not lock.tryLock(0):
            socket = QLocalSocket()
            socket.connectToServer(instance_name)
            if socket.waitForConnected(1200):
                socket.disconnectFromServer()
                signal_ready()
                return 0
            Prompt.inform(None, "TaskHelper", "TaskHelper уже запущен или папка данных недоступна.")
            return 1
        if not listener.listen(instance_name):
            raise OSError(listener.errorString())
        settings = QSettings(str(data / "settings.ini"), QSettings.Format.IniFormat)
        apply_theme(app, settings.value("darkTheme", False, type=bool))
        store = TemplateStore(data / "templates.sqlite3", legacy_path=data / "templates.json")
    except (OSError, ValueError, SQLiteError) as error:
        Prompt.inform(None, "TaskHelper", str(error))
        return 1
    if not QSystemTrayIcon.isSystemTrayAvailable():
        Prompt.inform(None, "TaskHelper", "Область уведомлений Windows недоступна.")
        return 1

    windows = AppWindows(store, settings)
    app.installEventFilter(windows)
    app.commitDataRequest.connect(windows.commit_session, Qt.ConnectionType.DirectConnection)
    # Keep a native top-level window available for Windows session messages while in the tray.
    windows.home.winId()

    def toggle_from_shortcut():
        while listener.hasPendingConnections():
            socket = listener.nextPendingConnection()
            socket.disconnectFromServer()
            socket.deleteLater()
            windows.toggle_window()

    listener.newConnection.connect(toggle_from_shortcut)
    tray = QSystemTrayIcon(icon, app)
    tray.setToolTip("TaskHelper")
    menu = QMenu()
    menu.addAction("Главная", windows.show_home)
    menu.addAction("Обучение", windows.show_training)
    add_theme_action(menu, app, settings, windows)
    add_auto_update_action(menu, settings)
    add_backup_action(menu, settings, windows.show_backup_settings)
    menu.addSeparator()
    menu.addAction("Выход", windows.quit)
    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: windows.show_search() if reason == QSystemTrayIcon.ActivationReason.Trigger else None
    )
    tray.show()
    if getattr(sys, "frozen", False):
        app_folder = Path(sys.executable).parent
        payload = app_folder / LAUNCHER_PAYLOAD
        target = legacy_launcher(data, app_folder) if payload.is_file() else None
        if target is not None:
            windows.launcher_update_failed.connect(lambda: tray.showMessage(
                "TaskHelper", "Не удалось обновить загрузчик. Проверьте права на запись в папку программы.",
            ))

            def update_launcher():
                try:
                    replace_legacy_launcher(target, payload)
                except OSError:
                    windows.launcher_update_failed.emit()

            Thread(target=update_launcher, daemon=True).start()
    startup_notice = TransientNotice("TaskHelper запущен", duration=2400, style_name="startupNotice")
    QTimer.singleShot(0, startup_notice.show_bottom_right)

    hotkey = GlobalHotkey(windows.show_search)
    app.installNativeEventFilter(hotkey)
    user32 = ctypes.windll.user32
    registered = user32.RegisterHotKey(None, HOTKEY_ID, 0x4002, 0x20)
    if not registered:
        tray.showMessage("TaskHelper", "Ctrl + пробел недоступно. Щёлкните по значку в трее, чтобы открыть поиск.")
    QTimer.singleShot(0, signal_ready)
    QTimer.singleShot(0, windows.show_first_run)
    try:
        return app.exec()
    finally:
        if registered:
            user32.UnregisterHotKey(None, HOTKEY_ID)
        tray.hide()
        listener.close()
        store.close()
        lock.unlock()


if __name__ == "__main__":
    sys.exit(main())
