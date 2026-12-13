from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QTimer, Qt
from PySide6.QtWidgets import QComboBox, QCompleter, QWidget


class FilterableComboBox(QComboBox):
    """Editable vocabulary field with a substring-filtered suggestion popup.

    The vocabulary is supplied by the caller. Arbitrary text is allowed, but
    persistence belongs to the repository, not the widget.
    """

    def __init__(
        self, values: list[str], value: str = "", parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.addItems(values)
        self.setCurrentIndex(-1)
        self.setEditText(value)

        completer = QCompleter(self.model(), self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.setCompleter(completer)
        self._suggestion_timer = QTimer(self)
        self._suggestion_timer.setSingleShot(True)
        self._suggestion_timer.timeout.connect(self._show_suggestions)
        self.lineEdit().installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.lineEdit() and event.type() in (
            QEvent.Type.FocusIn, QEvent.Type.MouseButtonRelease,
        ):
            # Open after QLineEdit finishes focus/cursor handling. Do not
            # consume the event: the user must still be able to edit freely.
            self._suggestion_timer.start(0)
        return super().eventFilter(watched, event)

    def _show_suggestions(self) -> None:
        editor = self.lineEdit()
        completer = self.completer()
        if not (editor.hasFocus() or self.hasFocus()) or not self.isVisible() or not self.isEnabled():
            return
        if completer.popup().isVisible():
            return
        # On entry/click show the full vocabulary, including when editing an
        # existing value. Subsequent keystrokes use Qt's MatchContains filter.
        completer.setCompletionPrefix("")
        if completer.completionCount():
            completer.complete()
