from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QButtonGroup, QDialog, QHBoxLayout, QLabel, QPushButton, QRadioButton,
    QStackedWidget, QVBoxLayout, QWidget,
)


def heading():
    label = QLabel(wordWrap=True)
    font = label.font()
    font.setPointSize(19)
    font.setWeight(QFont.Weight.DemiBold)
    label.setFont(font)
    return label


class FirstRun(QDialog):
    theme_changed = Signal(bool)
    completed = Signal(str)

    def __init__(self, dark):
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
            ("tutorial", "Открыть обучение"),
        )
        for index, (_, label) in enumerate(self.actions):
            button = QRadioButton(label)
            self.action_choices.addButton(button, index)
            actions_layout.addWidget(button)
        self.action_choices.button(len(self.actions) - 1).setChecked(True)
        actions_layout.addStretch()
        self.pages.addWidget(actions_page)

        buttons = QHBoxLayout()
        skip = QPushButton("Пропустить настройку", autoDefault=False)
        skip.clicked.connect(self.reject)
        self.back = QPushButton("Назад", autoDefault=False)
        self.back.clicked.connect(lambda: self.show_step(0))
        self.next = QPushButton("Далее", default=True)
        self.next.clicked.connect(self.advance)
        buttons.addWidget(skip)
        buttons.addStretch()
        buttons.addWidget(self.back)
        buttons.addWidget(self.next)
        layout.addLayout(buttons)
        self.rejected.connect(lambda: self.completed.emit("skip"))
        self.show_step(0)

    def select_theme(self, dark):
        (self.dark if dark else self.light).setChecked(True)

    def show_step(self, index):
        self.pages.setCurrentIndex(index)
        self.progress.setText(f"Шаг {index + 1} из 2")
        self.title.setText("Оформление TaskHelper" if index == 0 else "Первый шаг с шаблонами")
        self.description.setText(
            "Выберите тему. Текст шаблонов в редакторе и предпросмотре всегда остаётся на светлом фоне."
            if index == 0 else "Выберите, с чего начать. Обучение можно пропустить или открыть позже из трея."
        )
        self.back.setVisible(index > 0)
        self.next.setText("Далее" if index == 0 else "Продолжить")

    def advance(self):
        if self.pages.currentIndex() == 0:
            self.show_step(1)
        else:
            self.completed.emit(self.actions[self.action_choices.checkedId()][0])


class Tutorial(QDialog):
    completed = Signal()

    LESSONS = (
        ("Трей и окна",
         "Левый щелчок по значку в трее или Ctrl + пробел открывает поиск. Домик и пункт «Главная» в трее открывают список шаблонов. "
         "На панели задач окно можно свернуть и вернуть. Боковые кнопки мыши ведут назад и вперёд по открытым окнам."),
        ("Шаблоны и форматирование",
         "В «Главной» нажмите кнопку с листком и плюсом. Введите ответ, добавьте жирный шрифт или подчёркивание, "
         "вставьте текст со ссылками или фото и сохраните шаблон с уникальным названием. "
         "Ctrl + щелчок по ссылке открывает её в браузере. При закрытии редактора TaskHelper предупреждает о несохранённых изменениях."),
        ("Поиск и копирование",
         "Введите часть названия в любом регистре. Папки с совпадениями раскрываются автоматически. "
         "Стрелки выбирают результат. Enter или щелчок по предпросмотру копирует весь ответ. "
         "Для копирования фрагмента выделите его и нажмите Ctrl+C. Вставьте через Ctrl+V. "
         "Значок часов отмечает до пяти недавних шаблонов."),
        ("Папки и порядок",
         "Кнопка с папкой и плюсом создаёт папку. Щелчок раскрывает или сворачивает её. "
         "Перетаскивайте шаблоны между папками и общим списком, а строки между собой, чтобы изменить порядок. "
         "Шестерёнка и меню правой кнопки помогают редактировать шаблоны и переименовывать папки. При совпадении имён добавляется номер."),
        ("Удаление и корзина",
         "Удалённый шаблон можно восстановить из корзины. При удалении папки можно сохранить её шаблоны в общем списке "
         "или отправить их в корзину. Очистка корзины удаляет её содержимое после подтверждения."),
        ("Перенос коллекции",
         "Экспорт сохраняет активные шаблоны, папки, оформление и встроенные фото в JSON. Импорт добавляет их из файла. "
         "Коллекция хранится на этом компьютере."),
        ("Тема и повтор обучения",
         "Галочка «Тёмная тема» в меню трея меняет оформление. Предпросмотр и редактор остаются светлыми. "
         "Пункт «Обучение» открывает этот обзор снова."),
    )

    def __init__(self):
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
        buttons = QHBoxLayout()
        skip = QPushButton("Пропустить обучение", autoDefault=False)
        skip.clicked.connect(self.reject)
        self.back = QPushButton("Назад", autoDefault=False)
        self.back.clicked.connect(lambda: self.show_step(self.index - 1))
        self.next = QPushButton("Далее", default=True)
        self.next.clicked.connect(self.advance)
        buttons.addWidget(skip)
        buttons.addStretch()
        buttons.addWidget(self.back)
        buttons.addWidget(self.next)
        layout.addLayout(buttons)
        self.rejected.connect(self.completed)
        self.show_step(0)

    def show_step(self, index):
        self.index = index
        title, description = self.LESSONS[index]
        self.progress.setText(f"Шаг {index + 1} из {len(self.LESSONS)}")
        self.title.setText(title)
        self.description.setText(description)
        self.back.setEnabled(index > 0)
        self.next.setText("Готово" if index == len(self.LESSONS) - 1 else "Далее")

    def advance(self):
        if self.index == len(self.LESSONS) - 1:
            self.completed.emit()
        else:
            self.show_step(self.index + 1)
