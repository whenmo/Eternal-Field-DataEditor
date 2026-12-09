import re

from PyQt6.QtCore import QEvent, QPoint, QRect, QSize, Qt, pyqtSlot
from PyQt6.QtGui import (
    QColor,
    QFont,
    QHelpEvent,
    QPainter,
    QStandardItem,
    QStandardItemModel,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
)
from PyQt6.QtWidgets import QCompleter, QPlainTextEdit, QToolTip, QWidget


class LineNumberArea(QWidget):
    def __init__(self, editor, max_digits: int):
        super().__init__(editor)
        self.editor: CodeEditor = editor
        self.max_digits: int = max_digits

    def sizeHint(self):
        return QSize(self.lineNumberAreaWidth(), 0)

    def lineNumberAreaWidth(self):
        if (digits := self.max_digits) == 0:
            digits = len(str(max(1, self.editor.blockCount())))
        space = 10 + self.editor.fontMetrics().horizontalAdvance("9") * digits
        return space

    def paintEvent(self, event):
        painter = QPainter(self)
        block = self.editor.firstVisibleBlock()
        blockNumber = block.blockNumber()
        top = int(
            self.editor.blockBoundingGeometry(block)
            .translated(self.editor.contentOffset())
            .top()
        )
        bottom = top + int(self.editor.blockBoundingRect(block).height())
        height = self.editor.fontMetrics().height()

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                number = str(blockNumber + 1)
                painter.setPen(Qt.GlobalColor.white)  # 白色字體
                painter.drawText(
                    0,
                    top,
                    self.width() - 1,
                    height,
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    number,
                )
            block = block.next()
            top = bottom
            bottom = top + int(self.editor.blockBoundingRect(block).height())
            blockNumber += 1

        # 畫分隔線
        painter.setPen(QColor(180, 180, 180))
        painter.drawLine(self.width() - 1, 0, self.width() - 1, self.height())


class LuaHighlighter(QSyntaxHighlighter):
    def __init__(self, parent):
        super().__init__(parent)
        keyword_format = self._format("#569cd6", bold=True)
        literal_format = self._format("#569cd6", bold=True)
        string_format = self._format("#ce9178")
        number_format = self._format("#b5cea8")
        function_format = self._format("#dcdcaa")
        comment_format = self._format("#6a9955")

        keywords = ["and", "break", "do", "else", "elseif", "end", "false", "for", "function", "goto", "if", "in", "local", "nil", "not", "or", "repeat", "return", "then", "true", "until", "while"]
        self._rules: list[tuple[re.Pattern[str], QTextCharFormat]] = [
            (re.compile(rf"\b(?:{'|'.join(keywords)})\b"), keyword_format),
            (re.compile(r"\b(?:true|false|nil)\b"), literal_format),
            (re.compile(r"\b(?:0x[0-9a-fA-F]+|\d+(?:\.\d+)?)\b"), number_format),
            (re.compile(r"\b[A-Za-z_]\w*(?=\s*\()"), function_format),
            (
                re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\''),
                string_format,
            ),
            (re.compile(r"--.*$"), comment_format),
        ]
        self._comment_format = comment_format

    @staticmethod
    def _format(color: str, bold: bool = False) -> QTextCharFormat:
        text_format = QTextCharFormat()
        text_format.setForeground(QColor(color))
        if bold:
            text_format.setFontWeight(QFont.Weight.Bold)
        return text_format

    def highlightBlock(self, text: str):
        self.setCurrentBlockState(0)
        for pattern, text_format in self._rules:
            for match in pattern.finditer(text):
                self.setFormat(match.start(), match.end() - match.start(), text_format)

        start = 0 if self.previousBlockState() == 1 else text.find("--[[")
        while start >= 0:
            end = text.find("]]", start + 4)
            if end < 0:
                self.setFormat(start, len(text) - start, self._comment_format)
                self.setCurrentBlockState(1)
                break
            self.setFormat(start, end + 2 - start, self._comment_format)
            start = text.find("--[[", end + 2)


class CodeEditor(QPlainTextEdit):
    def __init__(
        self,
        default_txt: str = "",
        max_digits: int = 0,
        completions: list[str] | None = None,
        documentation: dict[str, str] | None = None,
    ):
        super().__init__()
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.lineNumberArea: LineNumberArea = LineNumberArea(self, max_digits)

        self.blockCountChanged.connect(self.updateLineNumberAreaWidth)
        self.updateRequest.connect(self.updateLineNumberArea)

        self.updateLineNumberAreaWidth(0)
        font = self.font()
        font.setFamily("Consolas")
        self.setFont(font)

        self._completion_prefix = ""
        self._documentation = documentation or {}
        self._completion_tooltip = ""
        self._completion_model = QStandardItemModel(self)
        self.completer = QCompleter(self._completion_model, self)
        self.completer.setWidget(self)
        self.completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.completer.activated.connect(self.insert_completion)
        self.completer.highlighted[str].connect(
            self._show_completion_documentation
        )
        self.set_completions(completions or [], documentation)
        self.highlighter = LuaHighlighter(self.document())

        if default_txt:
            self.setPlainText(default_txt)

    def set_completions(
        self,
        completions: list[str],
        documentation: dict[str, str] | None = None,
    ):
        if documentation is not None:
            self._documentation = documentation
        self._completion_tooltip = ""
        self._completion_model.clear()
        for completion in sorted(set(completions), key=str.casefold):
            item = QStandardItem(completion)
            item.setToolTip(self._documentation.get(completion, ""))
            self._completion_model.appendRow(item)

    def _show_completion_documentation(self, completion: str):
        description = self._documentation.get(completion, "")
        if not description:
            QToolTip.hideText()
            self._completion_tooltip = ""
            return
        if description == self._completion_tooltip:
            return

        popup = self.completer.popup()
        current_index = popup.currentIndex()
        if not current_index.isValid():
            QToolTip.hideText()
            self._completion_tooltip = ""
            return
        item_rect = popup.visualRect(current_index)
        position = popup.viewport().mapToGlobal(
            QPoint(item_rect.right() + 4, item_rect.top())
        )
        QToolTip.showText(position, description, popup)
        self._completion_tooltip = description

    def _documentation_at(self, position) -> str:
        cursor = self.cursorForPosition(position)
        text = cursor.block().text()
        character = cursor.positionInBlock()
        for match in re.finditer(
            r"[A-Za-z_][A-Za-z0-9_]*(?:[.:][A-Za-z_][A-Za-z0-9_]*)*",
            text,
        ):
            if not (
                match.start() <= character < match.end()
                or (
                    character > 0
                    and match.start() <= character - 1 < match.end()
                )
            ):
                continue
            name = match.group()
            description = self._documentation.get(name)
            if description:
                return description
            parts = re.split(r"[.:]", name)
            return self._documentation.get(parts[-1], "")
        return ""

    def _show_completions(self, force: bool = False):
        cursor = self.textCursor()
        line_prefix = cursor.block().text()[: cursor.positionInBlock()]
        match = re.search(r"[A-Za-z_][A-Za-z0-9_.:]*$", line_prefix)
        prefix = match.group(0) if match else ""
        if not prefix and not force:
            self.completer.popup().hide()
            QToolTip.hideText()
            self._completion_tooltip = ""
            return
        completion_prefix = prefix.rsplit(":", 1)[-1]
        if len(completion_prefix) < 2 and not force:
            self.completer.popup().hide()
            QToolTip.hideText()
            self._completion_tooltip = ""
            return

        self._completion_prefix = completion_prefix
        self.completer.setCompletionPrefix(completion_prefix)
        if not self.completer.completionCount():
            self.completer.popup().hide()
            QToolTip.hideText()
            self._completion_tooltip = ""
            return

        rect = self.cursorRect()
        rect.setWidth(
            self.completer.popup().sizeHintForColumn(0)
            + self.completer.popup().verticalScrollBar().sizeHint().width()
        )
        self.completer.complete(rect)
        popup = self.completer.popup()
        popup.setCurrentIndex(self.completer.completionModel().index(0, 0))
        self._show_completion_documentation(popup.currentIndex().data())

    def insert_completion(self, completion: str):
        cursor = self.textCursor()
        cursor.movePosition(
            QTextCursor.MoveOperation.Left,
            QTextCursor.MoveMode.MoveAnchor,
            len(self._completion_prefix),
        )
        cursor.movePosition(
            QTextCursor.MoveOperation.Right,
            QTextCursor.MoveMode.KeepAnchor,
            len(self._completion_prefix),
        )
        cursor.insertText(completion)
        self.setTextCursor(cursor)
        QToolTip.hideText()
        self._completion_tooltip = ""

    def keyPressEvent(self, event):
        popup = self.completer.popup()
        if (
            event.modifiers() & Qt.KeyboardModifier.ControlModifier
            and event.key() == Qt.Key.Key_Space
        ):
            self._show_completions(force=True)
            return
        if popup.isVisible() and event.key() in (
            Qt.Key.Key_Enter,
            Qt.Key.Key_Return,
            Qt.Key.Key_Escape,
            Qt.Key.Key_Tab,
            Qt.Key.Key_Backtab,
            Qt.Key.Key_Up,
            Qt.Key.Key_Down,
            Qt.Key.Key_PageUp,
            Qt.Key.Key_PageDown,
        ):
            event.ignore()
            return

        super().keyPressEvent(event)
        if event.text() or event.key() == Qt.Key.Key_Backspace:
            self._show_completions()
        elif not popup.isVisible():
            return
        else:
            popup.hide()
            QToolTip.hideText()
            self._completion_tooltip = ""

    def viewportEvent(self, event):
        if event.type() == QEvent.Type.ToolTip and isinstance(event, QHelpEvent):
            description = self._documentation_at(event.pos())
            if description:
                QToolTip.showText(
                    event.globalPos(), description, self.viewport()
                )
                return True
            QToolTip.hideText()
        return super().viewportEvent(event)

    def lineNumberAreaWidth(self):
        return self.lineNumberArea.lineNumberAreaWidth()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        cr = self.contentsRect()
        self.lineNumberArea.setGeometry(
            QRect(cr.left(), cr.top(), self.lineNumberAreaWidth(), cr.height())
        )

    @pyqtSlot(int)
    def updateLineNumberAreaWidth(self, _):
        self.setViewportMargins(self.lineNumberAreaWidth(), 0, 0, 0)

    @pyqtSlot(QRect, int)
    def updateLineNumberArea(self, rect, dy):
        if dy:
            self.lineNumberArea.scroll(0, dy)
        else:
            self.lineNumberArea.update(
                0, rect.y(), self.lineNumberArea.width(), rect.height()
            )
        if rect.contains(self.viewport().rect()):
            self.updateLineNumberAreaWidth(0)
