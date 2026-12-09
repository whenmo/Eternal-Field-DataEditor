import os
from collections.abc import Callable

from PyQt6.QtCore import QRect, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QPainter
from PyQt6.QtWidgets import QMenu, QPushButton, QToolBar, QToolButton

from scripts.global_set.card_db import CDB


def new_toolbtn(title: str, toolbar: QToolBar) -> QMenu:
    menu = QMenu()
    btn = QToolButton()
    btn.setText(title)
    btn.setMenu(menu)
    btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    toolbar.addWidget(btn)
    return menu


def new_action(title: str, frame, menu: QMenu, func: Callable | None = None) -> QAction:
    act = QAction(title, frame)
    menu.addAction(act)
    if func:
        act.triggered.connect(func)
    return act


def new_chk_action(
    title: str, chk: bool, frame, menu: QMenu, func: Callable | None = None
) -> QAction:
    act = new_action(title, frame, menu, func)
    act.setCheckable(True)
    act.setChecked(chk)
    return act


# 檔案分頁按鈕
class FileBtn(QPushButton):
    style_select: str = "text-align: left; padding-left: 8px; padding-right: 24px; background-color: rgb(180,200,255); color: black;"
    style_unselect: str = "text-align: left; padding-left: 8px; padding-right: 24px;"
    close_area_width: int = 24
    activated = pyqtSignal(object)
    closing = pyqtSignal(object)

    def __init__(self, txt: str):
        super().__init__(txt)
        self._close_pressed = False
        self.setStyleSheet(self.style_unselect)
        self.clicked.connect(self.on_clicked)
        self.set_title(txt)

    def set_title(self, title: str):
        self.setText(title)
        text_width = self.fontMetrics().horizontalAdvance(title)
        self.setFixedSize(text_width + 44, 30)

    def _close_rect(self) -> QRect:
        return QRect(
            self.width() - self.close_area_width,
            0,
            self.close_area_width,
            self.height(),
        )

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.drawText(self._close_rect(), Qt.AlignmentFlag.AlignCenter, "X")

    def mousePressEvent(self, event):
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._close_rect().contains(event.position().toPoint())
        ):
            self._close_pressed = True
            self.setDown(True)
            event.accept()
            return
        self._close_pressed = False
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if self._close_pressed:
            self._close_pressed = False
            self.setDown(False)
            if (
                event.button() == Qt.MouseButton.LeftButton
                and self._close_rect().contains(event.position().toPoint())
            ):
                self.closing.emit(self)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def on_clicked(self):
        self.activated.emit(self)

    # 將自己標為選中狀態（淺藍底、黑字）
    def select(self):
        self.setStyleSheet(self.style_select)

    # 恢復預設樣式。
    def deselect(self):
        self.setStyleSheet(self.style_unselect)


# 檔案分頁列表
class FileBtnToolBar(QToolBar):
    index: int = -1
    file_list: list[FileBtn]
    tab_selected = pyqtSignal(object)
    close_requested = pyqtSignal(object)

    def __init__(self):
        super().__init__("file_list")
        self.setFixedHeight(30)
        self.file_list = []

    # ---------------- 檔案讀取 ----------------
    def add_cdbfile(self, filepath: str):
        """新增或選取 CDB 分頁"""
        for f in self.file_list:
            if isinstance(f, CdbFileBtn) and f.cdb.path == filepath:
                self.select_file(f)
                return

        if (cdb := CDB.create(filepath)) is None:
            return
        cdb_file = CdbFileBtn(cdb, self)
        self.add_file_tab(cdb_file)

    def add_scriptfile(self, filepath: str) -> "ScriptFileBtn":
        """新增或選取腳本分頁"""
        normalized_path = os.path.normcase(os.path.abspath(filepath))
        for filebtn in self.file_list:
            if (
                isinstance(filebtn, ScriptFileBtn)
                and filebtn.script_path == normalized_path
            ):
                self.select_file(filebtn)
                return filebtn

        script_file = ScriptFileBtn(normalized_path, self)
        self.add_file_tab(script_file)
        return script_file

    def add_file_tab(self, filebtn: FileBtn):
        filebtn.activated.connect(self.select_file)
        filebtn.closing.connect(self.close_requested.emit)
        self.file_list.append(filebtn)
        self.select_file(filebtn)

    def select_file(self, filebtn: FileBtn):
        self.set_ind(self.file_list.index(filebtn))
        self.tab_selected.emit(filebtn)

    # ---------------- 數據操作 ----------------
    def set_ind(self, ind: int):
        """設定 toolbar 的選中項（會處理樣式與 index 更新）"""
        if ind == self.index:
            return
        # 取消先前選中樣式
        if self.index != -1:
            self.file_list[self.index].deselect()
        # 設定新選中
        self.index = ind
        if self.index != -1:
            self.file_list[self.index].select()

    def remove_file(self, filebtn: FileBtn):
        """移除檔案分頁"""
        if filebtn not in self.file_list:
            return
        remove_ind = self.file_list.index(filebtn)
        old_ind = self.index

        if remove_ind == old_ind:
            filebtn.deselect()
        del self.file_list[remove_ind]
        filebtn.deleteLater()
        if remove_ind == old_ind:
            self.index = -1
            if self.file_list:
                new_ind = min(remove_ind, len(self.file_list) - 1)
                self.select_file(self.file_list[new_ind])
            else:
                self.tab_selected.emit(None)
        elif remove_ind < old_ind:
            self.index = old_ind - 1

    # ---------------- 獲取數據 ----------------
    def get_file_btn(self) -> "FileBtn | None":
        """獲取目前選取的檔案分頁"""
        if self.index == -1:
            return None
        return self.file_list[self.index]


# cdb 分頁按鈕
class CdbFileBtn(FileBtn):
    cdb: CDB

    def __init__(self, cdb: CDB, frame: QToolBar):
        super().__init__(os.path.basename(cdb.path))
        self.cdb = cdb
        frame.addWidget(self)


class ScriptFileBtn(FileBtn):
    script_path: str

    def __init__(self, script_path: str, frame: QToolBar):
        super().__init__(os.path.basename(script_path))
        self.script_path = script_path
        frame.addWidget(self)
