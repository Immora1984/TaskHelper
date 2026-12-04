from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QFont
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
        layout.setContentsMargins(26, 22, 26, 20)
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

    LESSONS = (
        ("Трей и окна",
         "Левый щелчок по значку в трее или Ctrl + Space открывает поиск. В окне поиска значок домика и пункт «Главная» в трее открывают список шаблонов. "
         "На панели задач окно можно свернуть и развернуть. Боковые кнопки мыши ведут назад и вперёд по открытым окнам."),
        ("Шаблоны и форматирование",
         "В «Главной» нажмите кнопку «Добавить шаблон». Введите ответ, добавьте жирный шрифт или подчёркивание, "
         "вставьте текст со ссылками или фото и сохраните шаблон с уникальным названием. "
         "Ctrl + щелчок по ссылке открывает её в браузере. При закрытии редактора TaskHelper предупреждает о несохранённых изменениях."),
        ("Поиск и копирование",
         "Введите часть названия в любом регистре. Папки с совпадениями раскрываются автоматически. "
         "Стрелки выбирают результат. Enter или щелчок по предпросмотру копирует весь ответ. "
         "Для копирования фрагмента выделите его и нажмите Ctrl+C. Вставьте через Ctrl+V. "
         "Значок часов отмечает до пяти недавних шаблонов."),
        ("Папки и порядок",
         "Кнопка с папкой и плюсом создаёт папку. Щелчок раскрывает или сворачивает её. "
         "Папки можно менять местами в отношении друг друга. Шаблоны можно перетаскивать в папки и обратно, менять местами в отношении друг друга. "
         "Шестерёнка и меню правой кнопки помогают редактировать шаблоны и переименовывать папки. При совпадении имён добавляется номер."),
        ("Удаление и корзина",
         "Удалённый шаблон можно восстановить из корзины. При удалении папки можно сохранить её шаблоны в общем списке "
         "или отправить их в корзину. Очистка корзины удаляет её содержимое после подтверждения."),
        ("Перенос коллекции",
         "Экспорт сохраняет активные шаблоны, папки, оформление и встроенные фото в JSON. Импорт добавляет их из файла. "
         "Коллекция хранится на этом компьютере."),
        ("Резервная копия",
         "Выберите папку при первом запуске или через пункт «Резервная копия» в трее. "
         "TaskHelper обновляет файл TaskHelper-backup.json после изменений и перед полным выходом. "
         "Он сохраняет две предыдущие версии. Для восстановления откройте нужный файл через «Импорт данных»."),
        ("Тема и повтор обучения",
         "Пункт «Тёмная тема» в меню трея меняет оформление. Предпросмотр и редактор остаются светлыми. "
         "Пункт «Обучение» открывает этот обзор снова."),
    )

    def __init__(self, icon_button, outline_icon):
        super().__init__()
        self.setWindowTitle("TaskHelper · Обучение")
        self.resize(560, 330)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 20)
        layout.setSpacing(12)
        self.progress = QLabel()
        self.title = heading()
        self.description = QLabel(wordWrap=True)
        self.description.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.progress)
        layout.addWidget(self.title)
        layout.addWidget(self.description, 1, Qt.AlignmentFlag.AlignTop)
        self.add_navigation(layout, icon_button, outline_icon, "Пропустить обучение",
                            lambda: self.show_step(self.index - 1))
        self.rejected.connect(self.completed)
        self.show_step(0)

    def show_step(self, index):
        self.index = index
        title, description = self.LESSONS[index]
        self.progress.setText(f"Шаг {index + 1} из {len(self.LESSONS)}")
        self.title.setText(title)
        self.description.setText(description)
        self.back.setEnabled(index > 0)
        final = index == len(self.LESSONS) - 1
        self.set_next_action("Готово" if final else "Далее", final=final)

    def advance(self):
        if self.index == len(self.LESSONS) - 1:
            self.completed.emit()
        else:
            self.show_step(self.index + 1)
