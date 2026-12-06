from pathlib import Path

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QFont, QPixmap
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QDialog, QHBoxLayout, QLabel, QRadioButton,
    QStackedWidget, QVBoxLayout, QWidget,
)


def heading():
    label = QLabel(wordWrap=True)
    font = label.font()
    font.setPointSize(19)
    font.setWeight(QFont.Weight.DemiBold)
    label.setFont(font)
    return label


class StepDialog(QDialog):
    def add_navigation(self, layout, icon_button, outline_icon, skip_label, go_back):
        self.outline_icon = outline_icon
        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        skip_icon = outline_icon(((3, 5), (8, 10), (3, 15)), ((8, 5), (13, 10), (8, 15)), ((17, 5), (17, 15)))
        skip = icon_button(skip_icon, skip_label, self.reject)
        back_icon = outline_icon(((13, 4), (7, 10), (13, 16)))
        self.back = icon_button(back_icon, "Назад", go_back)
        self.next = icon_button(outline_icon(((7, 4), (13, 10), (7, 16))), "Далее", self.advance)
        self.next.setDefault(True)
        buttons.addWidget(skip)
        buttons.addStretch()
        buttons.addWidget(self.back)
        buttons.addWidget(self.next)
        layout.addLayout(buttons)

    def set_next_action(self, label, *, final=False):
        self.next_action = (label, final)
        stroke = ((4, 10), (8, 14), (16, 6)) if final else ((7, 4), (13, 10), (7, 16))
        dark = QApplication.instance().property("darkTheme")
        self.next.setIcon(self.outline_icon(stroke, color="#191919" if dark else "#ffffff"))
        self.next.setToolTip(label)
        self.next.setAccessibleName(label)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "next_action"):
            label, final = self.next_action
            self.set_next_action(label, final=final)


class FirstRun(StepDialog):
    theme_changed = Signal(bool)
    backup_requested = Signal()
    completed = Signal(str)

    def __init__(self, dark, backup_directory, icon_button, outline_icon, backup_folder_icon,
                 confirm_skip_backup):
        super().__init__()
        self.confirm_skip_backup = confirm_skip_backup
        self.backup_skip_confirmed = False
        self.setWindowTitle("TaskHelper · Первый запуск")
        self.resize(540, 360)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)
        self.progress = QLabel()
        self.title = heading()
        self.description = QLabel(wordWrap=True)
        self.description.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.progress)
        layout.addWidget(self.title)
        layout.addWidget(self.description)
        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)

        backup_page = QWidget()
        backup_layout = QVBoxLayout(backup_page)
        backup_layout.setContentsMargins(0, 0, 0, 0)
        self.backup_path = QLabel(wordWrap=True)
        self.backup_path.setTextFormat(Qt.TextFormat.PlainText)
        choose_backup = icon_button(backup_folder_icon, "Выбрать папку для резервных копий", self.backup_requested.emit)
        backup_layout.addWidget(self.backup_path)
        backup_layout.addWidget(choose_backup, alignment=Qt.AlignmentFlag.AlignLeft)
        backup_layout.addStretch()
        self.pages.addWidget(backup_page)

        self.theme_choices = QButtonGroup(self)
        theme_page = QWidget()
        theme_layout = QVBoxLayout(theme_page)
        theme_layout.setContentsMargins(0, 0, 0, 0)
        self.light = QRadioButton("Светлая тема")
        self.dark = QRadioButton("Тёмная тема")
        self.theme_choices.addButton(self.light)
        self.theme_choices.addButton(self.dark)
        self.select_theme(dark)
        self.dark.toggled.connect(self.theme_changed)
        theme_layout.addWidget(self.light)
        theme_layout.addWidget(self.dark)
        theme_layout.addStretch()
        self.pages.addWidget(theme_page)

        self.action_choices = QButtonGroup(self)
        actions_page = QWidget()
        actions_layout = QVBoxLayout(actions_page)
        actions_layout.setContentsMargins(0, 0, 0, 0)
        self.actions = (
            ("import", "Импортировать шаблоны из файла JSON"),
            ("template", "Создать первый шаблон"),
            ("folder", "Создать первую папку"),
            ("home", "Перейти в Главную"),
        )
        for index, (_, label) in enumerate(self.actions):
            button = QRadioButton(label)
            self.action_choices.addButton(button, index)
            actions_layout.addWidget(button)
        self.action_choices.button(len(self.actions) - 1).setChecked(True)
        actions_layout.addStretch()
        self.pages.addWidget(actions_page)

        self.add_navigation(layout, icon_button, outline_icon, "Пропустить настройку",
                            lambda: self.show_step(self.pages.currentIndex() - 1))
        self.rejected.connect(lambda: self.completed.emit("skip"))
        self.set_backup_directory(backup_directory)
        self.show_step(0)

    def select_theme(self, dark):
        (self.dark if dark else self.light).setChecked(True)

    def set_backup_directory(self, directory):
        self.backup_directory = directory
        self.backup_path.setText(directory or "Резервное копирование пока не настроено")
        if self.pages.currentIndex() == 0:
            self.set_next_action("Далее" if directory else "Продолжить без резервной копии")

    def show_step(self, index):
        steps = (
            ("Резервное копирование", "Выберите папку, где TaskHelper будет хранить и автоматически обновлять копию шаблонов."),
            ("Оформление TaskHelper", "Выберите тему. Текст шаблонов в редакторе и предпросмотре всегда остаётся на светлом фоне."),
            ("Первый шаг с шаблонами", "Выберите, как заполнить коллекцию, или перейдите в «Главную»."),
        )
        self.pages.setCurrentIndex(index)
        self.progress.setText(f"Шаг {index + 1} из {len(steps)}")
        title, description = steps[index]
        self.title.setText(title)
        self.description.setText(description)
        self.back.setEnabled(index > 0)
        if index == 0 and not self.backup_directory:
            self.set_next_action("Продолжить без резервной копии")
        else:
            final = index == len(steps) - 1
            self.set_next_action("Продолжить" if final else "Далее", final=final)

    def advance(self):
        index = self.pages.currentIndex()
        if index == 0 and not self.confirm_leaving_backup_unconfigured():
            return
        if index < self.pages.count() - 1:
            self.show_step(index + 1)
        else:
            self.completed.emit(self.actions[self.action_choices.checkedId()][0])

    def confirm_leaving_backup_unconfigured(self):
        if self.backup_directory or self.backup_skip_confirmed:
            return True
        self.backup_skip_confirmed = self.confirm_skip_backup(self)
        return self.backup_skip_confirmed

    def reject(self):
        if self.confirm_leaving_backup_unconfigured():
            super().reject()


class Tutorial(StepDialog):
    completed = Signal()
    SCREENSHOTS = Path(__file__).resolve().parent / "assets" / "tutorial"

    LESSONS = (
        (9, "Первый запуск и окна",
         "После обучения можно выбрать резервную папку и тему, импортировать шаблоны, создать шаблон или папку. Настройку можно пропустить. "
         "Ctrl + Space или щелчок по значку в трее открывает поиск. Домик и пункт «Главная» открывают коллекцию. "
         "Боковые кнопки мыши переключают посещённые окна. Заголовок окна позволяет свернуть, развернуть или вернуть его размер. «Выход» в трее завершает работу."),
        (3, "Поиск и копирование",
         "Поиск в обоих окнах раскрывает папки с результатами, ставит точные совпадения первыми и подчёркивает совпавший текст. Крестик очищает запрос. "
         "При пустом запросе в поиске до пяти недавних ответов идут сверху. ↑ и ↓ выбирают шаблон, Enter или щелчок по предпросмотру копирует его целиком. "
         "Выделите фрагмент и нажмите Ctrl+C, чтобы скопировать часть ответа. Для вставки нажмите Ctrl+V."),
        (2, "Шаблоны и форматирование",
         "По умолчанию используется Times New Roman, 12 пт. Панель меняет начертание и размер текста, создаёт списки и ссылки (Ctrl+K), очищает оформление и отменяет или повторяет правки. "
         "Ctrl + щелчок открывает ссылку. Фото можно вставить, а по ПКМ — удалить. "
         "Новый шаблон открывается «Без папки». Выберите папку при необходимости, нажмите дискету и подтвердите имя. При выходе без сохранения появится предупреждение."),
        (4, "Главная и папки",
         "Создавайте шаблоны и папки кнопками справа или по ПКМ на свободном месте. Шестерёнка открывает шаблон или переименовывает папку. Имя шаблона можно изменить отдельно через ПКМ. "
         "Папки раскрываются щелчком или кнопками «Свернуть всё» и «Развернуть всё». Перетаскивание меняет порядок. Имена папок уникальны, а совпавшие имена шаблонов при перемещении получают номер."),
        (5, "Групповые действия и корзина",
         "Ctrl выделяет отдельные строки, Shift — диапазон. Шаблоны можно перетащить или переместить через ПКМ, в том числе в «Без папки». "
         "Из корзины через ПКМ или кнопку можно восстановить отдельный шаблон, папку с содержимым или несколько выделенных элементов. "
         "При удалении одной непустой папки можно сохранить её шаблоны. Очистка корзины необратима и требует подтверждения."),
        (12, "Масштаб списка и ответа",
         "Ctrl + колесо мыши меняет масштаб области под указателем. Ctrl + стрелки меняют масштаб области в фокусе, а Ctrl + боковые кнопки мыши — области под указателем. "
         "Список, предпросмотр и редактор масштабируются отдельно. При сохранении и копировании сохраняются исходные размеры текста и фото."),
        (6, "Импорт и экспорт",
         "Экспорт сохраняет активные шаблоны, папки, оформление и встроенные фото в JSON. Импорт добавляет их из файла. "
         "Обе кнопки находятся в нижней группе правой панели «Главной». Коллекция хранится на этом компьютере."),
        (7, "Резервные копии",
         "Галочка у пункта «Резервная копия» в трее показывает, что копирование включено. JSON обновляется после сохранения шаблона и при необходимости перед выходом или завершением Windows. "
         "Две предыдущие версии остаются в папке. Откройте нужную через «Импорт данных». При отключении копии сохраняются, а их обновление прекращается."),
        (8, "Тема и автообновление",
         "Пункт «Тёмная тема» меняет оформление. Область текста шаблона остаётся светлой. "
         "Галочка у пункта «Автообновление» включает проверку новой версии при запуске. Чтобы повторить обучение, выберите «Обучение» в трее. "
         "Подпись by Immora в «Главной» открывает репозиторий проекта."),
    )

    def __init__(self, icon_button, outline_icon):
        super().__init__()
        self.setWindowTitle("TaskHelper · Обучение")
        self.resize(560, 420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)
        self.progress = QLabel()
        self.title = heading()
        self.description = QLabel(wordWrap=True)
        self.description.setTextFormat(Qt.TextFormat.PlainText)
        self.screenshot = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.progress)
        layout.addWidget(self.title)
        layout.addWidget(self.description, 1, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.screenshot)
        self.add_navigation(layout, icon_button, outline_icon, "Пропустить обучение",
                            lambda: self.show_step(self.index - 1))
        self.rejected.connect(self.completed)
        self.show_step(0)

    def show_step(self, index):
        self.index = index
        _, title, description = self.LESSONS[index]
        self.progress.setText(f"Шаг {index + 1} из {len(self.LESSONS)}")
        self.title.setText(title)
        self.description.setText(description)
        self.update_screenshot()
        self.back.setEnabled(index > 0)
        final = index == len(self.LESSONS) - 1
        self.set_next_action("Готово" if final else "Далее", final=final)

    def update_screenshot(self):
        theme = "dark" if QApplication.instance().property("darkTheme") else "light"
        image, title, _ = self.LESSONS[self.index]
        pixmap = QPixmap(str(self.SCREENSHOTS / f"{theme}-{image}.png"))
        self.screenshot.setPixmap(pixmap)
        self.screenshot.setVisible(not pixmap.isNull())
        self.screenshot.setAccessibleName(title)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "index"):
            self.update_screenshot()

    def advance(self):
        if self.index == len(self.LESSONS) - 1:
            self.completed.emit()
        else:
            self.show_step(self.index + 1)
