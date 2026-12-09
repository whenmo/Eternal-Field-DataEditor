import os
import sys
import webbrowser

from PyQt6.QtCore import QDataStream, Qt
from PyQt6.QtGui import QAction, QIcon, QKeySequence, QPixmap, QShortcut
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSpinBox,
    QStackedWidget,
    QToolBar,
    QWidgetAction,
)

import scripts.basic_item.msg_item as show
from scripts.code_edit.code_edit_from import CodeEditor
from scripts.code_edit.lua_functions import load_lua_function_data
from scripts.data_edit.data_edit_from import DataEditFrom
from scripts.global_set.app_set import (
    APP_ICON_CODE,
    APP_ID,
    APP_SIZE,
    GIT_URL,
    PATH_FUNCTIONS,
    VER,
    WRITEER,
)
from scripts.global_set.card_db import create_database_file
from scripts.global_set.config_set import (
    FONT_SIZE_MAX,
    FONT_SIZE_MIN,
    ConfigSet,
    get_config,
)
from scripts.global_set.data_setup import ensure_data_directory
from scripts.main_item import (
    CdbFileBtn,
    FileBtn,
    FileBtnToolBar,
    ScriptFileBtn,
    new_action,
    new_chk_action,
    new_toolbtn,
)


class MainWindow(QMainWindow):
    config: ConfigSet
    font_size_spin: QSpinBox
    local_server: QLocalServer | None
    content_stack: QStackedWidget
    script_editors: dict[str, CodeEditor]
    script_file_tabs: dict[str, ScriptFileBtn]
    title: str
    act_paste: QAction
    act_hide_illegal: QAction
    act_internal_script_editor: QAction
    hist_menu: QMenu
    file_list: FileBtnToolBar
    dataeditor: DataEditFrom

    def __init__(self, cdb_path: str = None, local_server: QLocalServer = None):
        super().__init__()
        # ---------------- 配置文件 ---------------
        self.config = get_config()
        self._apply_application_font_size(self.config.get_font_size())
        # ---------------- 處理單例通信 ----------------
        self.local_server = local_server
        if self.local_server:
            self.local_server.newConnection.connect(self.handle_incoming_connection)
        # ---------------- 初始化 ----------------
        self.script_editors = {}
        self.script_file_tabs = {}
        self.title = APP_ID.replace("_", " ")
        self.setWindowTitle(self.title)
        self.resize(*APP_SIZE)
        pixmap = QPixmap()
        pixmap.loadFromData(APP_ICON_CODE, "PNG")
        self.setWindowIcon(QIcon(pixmap))
        # ---------------- 工具列 ----------------
        main_toolbar = QToolBar("main")
        self.addToolBar(main_toolbar)
        # ---------------- 文件 ----------------
        file_menu = new_toolbtn("文件", main_toolbar)
        new_action("打开", self, file_menu, self.open_cdb)
        new_action("新建", self, file_menu, self.new_cdb)
        file_menu.addSeparator()
        act_copy_sel = new_action("复制选中卡片", self, file_menu)
        act_copy_all = new_action("复制所有卡片", self, file_menu)
        self.act_paste = new_action("粘贴卡片", self, file_menu)
        # ---------------- 設置 ----------------
        set_menu = new_toolbtn("設置", main_toolbar)
        self.act_hide_illegal = new_chk_action(
            "自动隐藏不合法组件",
            self.config.get_hide_illegal(),
            self,
            set_menu,
            self.hide_illegal,
        )
        self.font_size_spin = QSpinBox()
        self.font_size_spin.setRange(FONT_SIZE_MIN, FONT_SIZE_MAX)
        self.font_size_spin.setValue(self.config.get_font_size())
        self.font_size_spin.setPrefix("字體大小 ")
        self.font_size_spin.setSuffix(" pt")
        font_size_action = QWidgetAction(set_menu)
        font_size_action.setDefaultWidget(self.font_size_spin)
        set_menu.addAction(font_size_action)
        self.font_size_spin.valueChanged.connect(self.set_font_size)
        self.act_internal_script_editor = new_chk_action(
            "使用內建腳本編輯器",
            self.config.get_internal_script_editor(),
            self,
            set_menu,
            self.toggle_internal_script_editor,
        )
        # ---------------- 歷史 ----------------
        self.hist_menu = new_toolbtn("数据库历史", main_toolbar)
        self._updata_hist_menu()
        # ---------------- 幫助 ----------------
        help_menu = new_toolbtn("帮助", main_toolbar)
        new_action("关于", self, help_menu, self.about_info)
        new_action("github", self, help_menu, self.go_github)
        # ---------------- 檔案工具列 ----------------
        self.addToolBarBreak()  # 讓下一個工具列換行，放在主工具列下方
        self.file_list = FileBtnToolBar()
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.file_list)
        # ---------------- 數據編輯器 ----------------
        self.dataeditor = DataEditFrom()
        self.dataeditor.setVisible(False)
        self.content_stack = QStackedWidget()
        self.content_stack.addWidget(self.dataeditor)
        self.setCentralWidget(self.content_stack)
        # 綁定事件
        act_copy_sel.triggered.connect(self.dataeditor.copy_select_card)
        act_copy_all.triggered.connect(self.dataeditor.copy_all_card)
        self.act_paste.triggered.connect(self.dataeditor.paste_cards)
        # ---------------- 信號接收 ----------------
        self.dataeditor.update_past_txt.connect(self.update_past_txt)
        self.dataeditor.open_script_editor.connect(self.open_script_editor)
        self.file_list.tab_selected.connect(self.show_file_tab)
        self.file_list.close_requested.connect(self.close_file_tab)
        # ---------------- 處理命令行參數 (自動載入雙擊的文件) ----------------
        if cdb_path and os.path.exists(cdb_path):
            self._open_path(cdb_path)

    # ---------------- 處理單例通信 ----------------
    def handle_incoming_connection(self):
        """處理來自第二個應用程序實例的傳入連接"""
        # 獲取傳入的本地套接字
        socket = self.local_server.nextPendingConnection()
        if socket:
            # 設置信號來讀取數據
            socket.readyRead.connect(lambda s=socket: self.read_path_from_socket(s))
            # 確保連接斷開後套接字被刪除
            socket.disconnected.connect(socket.deleteLater)

    def read_path_from_socket(self, socket: QLocalSocket):
        """從 QLocalSocket 讀取傳入的檔案路徑並開啟"""
        # 必須使用 QDataStream 來確保跨進程的數據格式正確
        stream = QDataStream(socket)
        # 設置數據流模式為只讀
        stream.setDevice(socket)
        # 檢查是否有足夠的數據可供讀取
        if socket.bytesAvailable() < 2:  # 至少需要2個字節來讀取字符串長度
            return
        try:
            # 讀取傳送過來的文件路徑
            path = stream.readQString()
            if stream.status() != QDataStream.Status.Ok:
                show.error("讀取文件路徑時發生錯誤 : 數據流格式異常或不完整")
                return
            if path and os.path.exists(path):
                self._open_path(path)
        except (OSError, TypeError, ValueError) as e:
            # 處理檔案系統、型別或數值相關的讀取異常
            show.error(f"讀取文件路徑時發生錯誤 : {e}")
        finally:
            # 完成讀取後，斷開套接字連接
            socket.disconnectFromServer()

    # ---------------- 信號事件 ----------------
    def update_past_txt(self, count: int):
        title = "粘贴卡片"
        if count > 0:
            title += f" ({count})"
        self.act_paste.setText(title)

    def show_file_tab(self, file_tab: FileBtn | None):
        if isinstance(file_tab, CdbFileBtn):
            self.dataeditor.set_cdb(file_tab.cdb)
            self.dataeditor.setVisible(True)
            self.content_stack.setCurrentWidget(self.dataeditor)
        elif isinstance(file_tab, ScriptFileBtn):
            editor = self.script_editors.get(file_tab.script_path)
            if editor is not None:
                self.content_stack.setCurrentWidget(editor)
        else:
            self.dataeditor.setVisible(False)

    def open_script_editor(self, path: str):
        try:
            completions, documentation = load_lua_function_data(PATH_FUNCTIONS)
        except (OSError, UnicodeError) as e:
            show.error(f"無法載入 Lua 自動補全資料\n{PATH_FUNCTIONS}\n{e}", self)
            completions = []
            documentation = {}

        script_path = os.path.normcase(os.path.abspath(path))
        if script_path in self.script_editors:
            editor = self.script_editors[script_path]
            editor.set_completions(completions, documentation)
            self.file_list.add_scriptfile(script_path)
            return

        try:
            with open(script_path, "r", encoding="utf-8-sig") as file:
                content = file.read()
        except (OSError, UnicodeError) as e:
            show.error(f"無法讀取腳本\n{script_path}\n{e}", self)
            return

        editor = CodeEditor(
            content,
            completions=completions,
            documentation=documentation,
        )
        editor.document().setModified(False)
        self.script_editors[script_path] = editor
        self.content_stack.addWidget(editor)
        editor.document().modificationChanged.connect(
            lambda modified, file_path=script_path: self._update_script_tab_title(
                file_path, modified
            )
        )
        self.script_file_tabs[script_path] = self.file_list.add_scriptfile(
            script_path
        )

        save_shortcut = QShortcut(QKeySequence("Ctrl+S"), editor)
        save_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        save_shortcut.activated.connect(
            lambda file_path=script_path: self.save_script(file_path)
        )

    def _update_script_tab_title(self, path: str, modified: bool):
        file_tab = self.script_file_tabs.get(path)
        if file_tab is None:
            return
        title = os.path.basename(path)
        file_tab.set_title(title + (" *" if modified else ""))

    def save_script(self, path: str) -> bool:
        editor = self.script_editors.get(path)
        if editor is None:
            return False
        try:
            with open(path, "w", encoding="utf-8") as file:
                file.write(editor.toPlainText())
        except (OSError, UnicodeError) as e:
            show.error(f"無法保存腳本\n{path}\n{e}", self)
            return False
        editor.document().setModified(False)
        return True

    def _confirm_save_script(self, path: str) -> bool:
        choice = QMessageBox.question(
            self,
            "腳本尚未保存",
            f"{os.path.basename(path)} 有未保存的修改，要保存嗎？",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if choice == QMessageBox.StandardButton.Save:
            return self.save_script(path)
        return choice == QMessageBox.StandardButton.Discard

    def close_file_tab(self, file_tab: FileBtn):
        if isinstance(file_tab, ScriptFileBtn):
            script_path = file_tab.script_path
            editor = self.script_editors.get(script_path)
            if editor is not None and editor.document().isModified():
                if not self._confirm_save_script(script_path):
                    return
            self.script_editors.pop(script_path, None)
            self.script_file_tabs.pop(script_path, None)
            if editor is not None:
                self.content_stack.removeWidget(editor)
                editor.deleteLater()
        self.file_list.remove_file(file_tab)

    def closeEvent(self, event):
        for path, editor in self.script_editors.items():
            if editor.document().isModified() and not self._confirm_save_script(path):
                event.ignore()
                return
        event.accept()

    # ---------------- 文件 ----------------
    # 根據路徑打開檔案
    def _open_path(self, path: str):
        extension = os.path.splitext(path)[1].lower()
        if extension == ".cdb":
            self.add_hist_path(path)
            self.file_list.add_cdbfile(path)
        elif extension == ".lua":
            self.open_script_editor(path)
        else:
            show.error(f"不支持的檔案類型\n{path}", self)

    # 開啟 cdb
    def open_cdb(self, path=None):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open CDB File", "", "CDB Files (*.cdb)"
        )
        if not path:
            return
        self._open_path(path)

    # 新建 cdb
    def new_cdb(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "New CDB File", "", "CDB Files (*.cdb)"
        )
        if not path:
            return
        create_database_file(path)
        self._open_path(path)

    # ---------------- 設置 ----------------
    # 自动隐藏不合法组件
    def hide_illegal(self):
        self.config.set_hide_illegal(self.act_hide_illegal.isChecked())

    @staticmethod
    def _apply_application_font_size(size: int):
        font = QApplication.font()
        font.setPointSize(size)
        QApplication.setFont(font)
        for widget in QApplication.allWidgets():
            widget_font = widget.font()
            widget_font.setPointSize(size)
            widget.setFont(widget_font)

    def set_font_size(self, size: int):
        self.config.set_font_size(size)
        self._apply_application_font_size(size)

    def toggle_internal_script_editor(self):
        self.config.set_internal_script_editor(
            self.act_internal_script_editor.isChecked()
        )

    # ---------------- 歷史 ----------------
    # 更新歷史欄
    def _updata_hist_menu(self):
        self.hist_menu.clear()
        for path in self.config.get_hist_list():
            new_action(
                path,
                self,
                self.hist_menu,
                lambda c, p=path: self.file_list.add_cdbfile(p),
            )
        self.hist_menu.addSeparator()
        new_action("清空历史纪录", self, self.hist_menu, self.clear_hist)

    # 增加歷史
    def add_hist_path(self, path: str):
        self.config.add_database_hist(path)
        self._updata_hist_menu()

    # 刪除歷史
    def clear_hist(self):
        self.config.clear_database_hist()
        self._updata_hist_menu()

    # ---------------- 幫助 ----------------
    # 關於
    def about_info(self):
        show.msg(f"version : {VER}\n作者 : {WRITEER}")

    # github
    def go_github(self):
        webbrowser.open_new_tab(GIT_URL)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    try:
        ensure_data_directory()
    except OSError as e:
        show.error(f"無法建立或修復 data 資料夾\n{e}")
        sys.exit(1)
    cdb_path = sys.argv[1] if len(sys.argv) > 1 else None

    socket = QLocalSocket()
    socket.connectToServer(APP_ID)
    if socket.waitForConnected(500):
        if cdb_path:
            stream = QDataStream(socket)
            stream.writeQString(cdb_path)
        socket.disconnectFromServer()
        sys.exit(0)
    QLocalServer.removeServer(APP_ID)
    server = QLocalServer()
    if not server.listen(APP_ID):
        show.error(f"無法啟動單例服務器 ({APP_ID}): {server.errorString()}")
        sys.exit(1)

    window = MainWindow(cdb_path=cdb_path, local_server=server)
    window.show()
    sys.exit(app.exec())
