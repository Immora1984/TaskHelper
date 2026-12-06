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

    def __init__(self, dark, backup_directory, icon_button, outline_icon, backup_folder_icon):
        super().__init__()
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
        self.backup_path.setText(directory or "Папка пока не выбрана")
        if self.pages.currentIndex() == 0:
            self.set_next_action("Далее" if directory else "Продолжить без копии")

    def show_step(self, index):
        steps = (
            ("Резервная папка", "TaskHelper будет обновлять JSON с шаблонами после изменений и при полном выходе."),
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
            self.set_next_action("Продолжить без копии")
        else:
            final = index == len(steps) - 1
            self.set_next_action("Продолжить" if final else "Далее", final=final)

    def advance(self):
        index = self.pages.currentIndex()
        if index < self.pages.count() - 1:
            self.show_step(index + 1)
        else:
            self.completed.emit(self.actions[self.action_choices.checkedId()][0])


class Tutorial(StepDialog):
    completed = Signal()
    SCREENSHOTS = Path(__file__).resolve().parent / "assets" / "tutorial"

    LESSONS = (
        (1, "Трей и окна",
         "Ctrl + Space или левый щелчок по значку в трее открывает поиск. Домик в поиске и пункт «Главная» в трее открывают коллекцию. "
         "Боковые кнопки мыши переключают посещённые окна. Кнопки в заголовке сворачивают, разворачивают и восстанавливают окно. "
         "Для полного завершения работы выберите «Выход» в трее."),
        (9, "Настройка при первом запуске",
         "После обучения можно выбрать папку для резервных копий и тему, затем импортировать коллекцию из JSON, создать первый шаблон или папку. "
         "Кнопка «Пропустить настройку» открывает «Главную». Повторно открыть обучающие шаги можно через пункт «Обучение» в трее."),
        (3, "Поиск и копирование",
         "Введите часть названия в любом регистре. Стрелки ↑ и ↓ переходят между шаблонами и раскрывают нужные папки. "
         "До пяти недавних ответов отмечены часами и показаны выше. Enter или щелчок по предпросмотру копирует весь ответ. "
         "Чтобы скопировать часть, выделите её и нажмите Ctrl+C. Для вставки используйте Ctrl+V."),
        (2, "Шаблоны и форматирование",
         "Нажмите «Добавить шаблон». Кнопки Ж и Ч, а также Ctrl+B и Ctrl+U, включают жирный шрифт и подчёркивание. "
         "Фото можно вставить между абзацами. Адреса http:// и https:// становятся ссылками. Ctrl + щелчок открывает ссылку. "
         "Выберите папку или «Без папки». Чтобы сохранить шаблон, нажмите дискету в правом нижнем углу текстового поля и подтвердите название. При закрытии редактор предупредит о несохранённых изменениях."),
        (10, "Работа в Главной",
         "Поле сверху фильтрует коллекцию по названию. Чтобы открыть редактор, нажмите шестерёнку или выберите «Изменить шаблон» по ПКМ. "
         "Пункт «Изменить наименование» сразу открывает ввод нового имени. По ПКМ на свободном месте можно создать шаблон или папку."),
        (4, "Папки и порядок",
         "Добавьте папку кнопкой с плюсом. Щелчок раскрывает её, а кнопки «Свернуть всё» и «Развернуть всё» управляют всеми папками сразу. "
         "Папки можно переставлять, а шаблоны перетаскивать в папки, обратно и между строками. Шестерёнка переименовывает выбранную папку. "
         "Имена папок уникальны. При совпадении имён шаблонов в одном месте добавляется номер."),
        (11, "Несколько шаблонов сразу",
         "В «Главной» удерживайте Ctrl и щёлкайте по нужным шаблонам. Для выбора диапазона щёлкните по первой строке, затем по последней с Shift. "
         "Перетащите выбранные шаблоны в папку или общий список. Кнопка удаления и меню ПКМ отправляют выбранные папки вместе с содержимым и выбранные шаблоны в корзину."),
        (5, "Удаление и корзина",
         "Удалённые папки и шаблоны можно вернуть через «Корзину» на правой панели «Главной». Выберите папку, чтобы восстановить её вместе со всеми шаблонами. "
         "Чтобы вернуть отдельный шаблон, выберите его внутри папки. Ctrl выбирает отдельные строки, Shift — диапазон. "
         "Очистка корзины удаляет папки и шаблоны после подтверждения."),
        (12, "Масштаб списка и ответа",
         "Ctrl + колесо мыши меняет масштаб области под указателем. Ctrl + стрелки меняют масштаб области в фокусе, а Ctrl + боковые кнопки мыши — области под указателем. "
         "Список, предпросмотр и редактор масштабируются отдельно. При сохранении и копировании сохраняются исходные размеры текста и фото."),
        (6, "Импорт и экспорт",
         "Экспорт сохраняет активные шаблоны, папки, оформление и встроенные фото в JSON. Импорт добавляет их из файла. "
         "Обе кнопки находятся в нижней группе правой панели «Главной». Коллекция хранится на этом компьютере."),
        (7, "Резервные копии",
         "Выберите папку через пункт «Резервная копия» в трее. TaskHelper обновляет основной JSON после изменений и перед выходом, сохраняя две предыдущие версии. "
         "Для восстановления откройте нужный файл через «Импорт данных». Отключение копирования оставляет ранее созданные файлы в папке."),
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
