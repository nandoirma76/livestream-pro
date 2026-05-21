"""Modal for creating / editing a Schedule."""
from __future__ import annotations


from PySide6.QtCore import QDateTime, Qt, QTime
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QSpinBox,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from modules.core.app_context import AppContext
from modules.database.models import Schedule


_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class ScheduleEditorDialog(QDialog):
    def __init__(
        self,
        ctx: AppContext,
        schedule: Schedule | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._schedule: Schedule = Schedule() if schedule is None else _clone(schedule)
        self._existing = schedule is not None

        self.setWindowTitle("Edit schedule" if self._existing else "New schedule")
        self.setMinimumSize(520, 480)

        layout = QVBoxLayout(self)
        title = QLabel(self.windowTitle())
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        form = QFormLayout()
        form.setSpacing(10)

        self._stream_combo = QComboBox()
        for s in self._ctx.stream_manager.list_streams():
            self._stream_combo.addItem(s.name, userData=s.id)
        form.addRow("Stream", self._stream_combo)

        self._repeat = QComboBox()
        self._repeat.addItems(["once", "daily", "weekly"])
        self._repeat.currentTextChanged.connect(self._refresh_repeat_inputs)
        form.addRow("Repeat", self._repeat)

        self._datetime = QDateTimeEdit(QDateTime.currentDateTime().addSecs(15 * 60))
        self._datetime.setDisplayFormat("yyyy-MM-dd HH:mm")
        self._datetime.setCalendarPopup(True)
        form.addRow("Start (once)", self._datetime)

        self._time = QTimeEdit(QTime.currentTime())
        self._time.setDisplayFormat("HH:mm")
        form.addRow("Start time", self._time)

        self._weekdays_box = QGroupBox("Weekdays (for weekly)")
        wl = QHBoxLayout(self._weekdays_box)
        self._weekday_checks: list[QCheckBox] = []
        for label in _WEEKDAYS:
            cb = QCheckBox(label)
            wl.addWidget(cb)
            self._weekday_checks.append(cb)
        form.addRow(self._weekdays_box)

        self._duration = QSpinBox()
        self._duration.setRange(0, 24 * 60 * 7)
        self._duration.setSuffix(" min")
        self._duration.setValue(60)
        form.addRow("Duration", self._duration)

        self._enabled = QCheckBox("Schedule is enabled")
        self._enabled.setChecked(True)
        form.addRow("", self._enabled)

        layout.addLayout(form)
        layout.addStretch(1)

        btn_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        btn_box.button(QDialogButtonBox.StandardButton.Save).setObjectName("primary")
        btn_box.accepted.connect(self._on_accept)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)

        self._refresh_from_schedule()
        self._refresh_repeat_inputs(self._repeat.currentText())

    # ---------- helpers ----------
    def _refresh_from_schedule(self) -> None:
        s = self._schedule
        if s.stream_id:
            for i in range(self._stream_combo.count()):
                if self._stream_combo.itemData(i) == s.stream_id:
                    self._stream_combo.setCurrentIndex(i)
                    break
        if s.repeat:
            self._repeat.setCurrentText(s.repeat)
        if s.start_at:
            try:
                if s.repeat == "once":
                    self._datetime.setDateTime(QDateTime.fromString(s.start_at, Qt.DateFormat.ISODate))
                else:
                    h_str, _, m_str = s.start_at.partition(":")
                    self._time.setTime(QTime(int(h_str or 0), int(m_str or 0)))
            except (ValueError, TypeError):
                pass

        wd = {int(x.strip()) for x in s.weekdays.split(",") if x.strip().isdigit()}
        for i, cb in enumerate(self._weekday_checks):
            cb.setChecked(i in wd)

        if s.duration_minutes:
            self._duration.setValue(s.duration_minutes)
        self._enabled.setChecked(s.enabled)

    def _refresh_repeat_inputs(self, value: str) -> None:
        is_once = value == "once"
        self._datetime.setEnabled(is_once)
        self._time.setEnabled(not is_once)
        self._weekdays_box.setEnabled(value == "weekly")

    def _on_accept(self) -> None:
        s = self._schedule
        s.stream_id = self._stream_combo.currentData() or ""
        if not s.stream_id:
            return
        s.repeat = self._repeat.currentText()
        if s.repeat == "once":
            qdt = self._datetime.dateTime()
            s.start_at = qdt.toString(Qt.DateFormat.ISODate)
        else:
            t = self._time.time()
            s.start_at = f"{t.hour():02d}:{t.minute():02d}"
        s.weekdays = ",".join(str(i) for i, cb in enumerate(self._weekday_checks) if cb.isChecked())
        s.duration_minutes = self._duration.value()
        s.enabled = self._enabled.isChecked()
        self._ctx.scheduler.upsert(s)
        self.accept()


def _clone(s: Schedule) -> Schedule:
    return Schedule(**s.to_row())
