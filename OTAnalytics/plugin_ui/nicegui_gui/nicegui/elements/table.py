from collections.abc import Callable
from dataclasses import dataclass
from inspect import isawaitable
from types import SimpleNamespace
from typing import Any, List, Literal

from nicegui import ui
from nicegui.elements.table import Table

from OTAnalytics.plugin_ui.nicegui_gui.test_constants import TEST_ID

HEADER_SLOT = "header"
BODY_SLOT = "body"

COLUMN_ID = "id"
TRUNCATING_TABLE_CLASS = "ota-truncating-table"
TRUNCATE_END_CELL = (
    '<q-td :props="props" class="ota-truncate" :title="props.value">'
    "{{ props.value }}</q-td>"
)
TRUNCATE_START_CELL = (
    '<q-td :props="props" class="ota-truncate ota-truncate-start"'
    ' :title="props.value"><span>{{ props.value }}</span></q-td>'
)
ROW_CLICK_EVENT = "rowClick"
ROW_DOUBLE_CLICK_EVENT = "rowDblclick"


class MissingInstanceError(Exception):
    pass


@dataclass(frozen=True)
class TableObserver:
    """Represents an observer to be registered in NiceGUI's ui.table.

    Attributes:
        event_name (str): the event that should be listened to.
        callback (Callable[[Any], Any]): the function to be called when event is fired.
    """

    event_name: str
    callback: Callable[[Any], None]


class CustomTable:
    @property
    def size(self) -> int:
        """The current table size defined by the numbers of rows.

        Returns:
            int: the current table size.
        """
        return len(self._table.rows)

    @property
    def _table(self) -> Table:
        if self.__table is None:
            raise MissingInstanceError("Table has not been instantiated yet")
        return self.__table

    @property
    def _instantiated(self) -> bool:
        return self.__table is not None

    def __init__(
        self,
        columns: List[dict],
        rows: List[dict],
        title: str = "",
        header_slot: str = "",
        body_slot: str = "",
        observers: list[TableObserver] | None = None,
        pagination: dict | None = None,
        marker: str | None = None,
        on_select_method: Callable[[Any], None] | None = None,
        selection: Literal["single", "multiple"] | None = None,
        on_row_click_method: Callable[[Any], None] | None = None,
        auto_select_on_row_click: bool = False,
        on_row_double_click_method: Callable[[dict], Any] | None = None,
    ) -> None:
        self._columns = columns
        self._rows = rows
        self.__table: Table | None = None
        self._title = title
        self._header_slot = header_slot
        self._body_slot = body_slot
        self._pagination = pagination
        self._marker = marker
        self._on_select_method = on_select_method
        self._on_row_click_method = on_row_click_method
        self._on_row_double_click_method = on_row_double_click_method
        self._selection = selection
        self._observers = []
        self._auto_select_on_row_click = auto_select_on_row_click
        if observers:
            self._observers = observers

    def build(self) -> None:
        """Build the NiceGUI table."""
        with ui.table(
            columns=self._columns,
            rows=self._rows,
            title=self._title,
            pagination=self._pagination,
            on_select=self._on_select_method,
            selection=self._selection,
        ) as table:
            self.__table = table
            self.__table.classes("w-full")
            # Register row click handling
            if self._auto_select_on_row_click:
                table.on(ROW_CLICK_EVENT, self._internal_on_row_click)
            if self._on_row_click_method is not None:
                table.on(ROW_CLICK_EVENT, self._on_row_click_method)
            if self._on_row_double_click_method is not None:
                table.on(ROW_DOUBLE_CLICK_EVENT, self._internal_on_row_double_click)
            self._add_header_slot()
            self._add_body_slot()
            self._register_callback()
            if self._marker:
                table.mark(self._marker)
                table.props(f"{TEST_ID}={self._marker}")

    def _add_header_slot(self) -> None:
        if self._header_slot:
            self._table.add_slot(HEADER_SLOT, self._header_slot)

    def _add_body_slot(self) -> None:
        if self._body_slot:
            self._table.add_slot(BODY_SLOT, self._body_slot)
            self._table.add_slot(HEADER_SLOT, self._header_slot)

    def _register_callback(self) -> None:
        """Register callbacks to events emitted by this table, such as buttons,
        when defined in body_slot.

        Callbacks can only be successfully registered if `event_name` is defined in
        `body_slot`.
        """
        for table_callback in self._observers:
            self._table.on(table_callback.event_name, table_callback.callback)

    def update(self, rows: List[dict]) -> None:
        """Update the contents of this table.

        Args:
            rows (list[dict]): the new contents of the table to be replaced with.
        """
        self._rows.clear()
        self._rows.extend(rows)
        if self._instantiated:
            # NiceGUI keeps its own copy of the rows, so they have to be handed
            # over again; changing `self._rows` does not reach the table.
            self._table.rows = rows

    def add_cell_slot(self, column: str, template: str) -> None:
        """Render the cells of a column with a Vue template, e.g. as tags."""
        self._table.add_slot(f"body-cell-{column}", template)

    def truncate_column(self, column: str, cut_start: bool = False) -> None:
        """Shorten the values of a column that do not fit, so the table fits its
        container. The column takes the space the others leave. An ellipsis
        replaces the end, or the start with `cut_start`, and the full value
        shows on hover.
        """
        self._table.classes(TRUNCATING_TABLE_CLASS)
        self.add_cell_slot(
            column, TRUNCATE_START_CELL if cut_start else TRUNCATE_END_CELL
        )

    def update_columns(self, columns: List[dict]) -> None:
        self._columns = columns
        if self._instantiated:
            self._table.columns = columns

    def select(self, item_ids: list[str]) -> None:
        if self._instantiated:
            self._table.selected = self._rows_to_select(item_ids)

    def _rows_to_select(self, item_ids: list[str]) -> list[dict]:
        return [row for row in self._rows if row[COLUMN_ID] in item_ids]

    # --- Internal helpers ---
    def _internal_on_row_click(self, e: Any) -> None:
        """Default behavior for row clicks: select clicked row and notify.

        Tries to extract the clicked row dict from various possible event shapes
        and updates the table selection accordingly. If an ``on_select_method``
        was provided, it is invoked with a minimal event-like object exposing a
        ``selection`` attribute compatible with existing handlers.
        """
        try:
            row = _extract_row(e)
            if row is not None:
                row_id = row.get(COLUMN_ID)
                if row_id:
                    self.select([row_id])
                    if self._on_select_method is not None:
                        self._on_select_method(SimpleNamespace(selection=[row]))
        except Exception:
            # Be resilient to varying event payloads
            pass

    async def _internal_on_row_double_click(self, e: Any) -> None:
        """Forward the double-clicked row to ``on_row_double_click_method``.

        The handler receives the row as dict and may be synchronous or
        asynchronous.
        """
        if self._on_row_double_click_method is None:
            return
        row = _extract_row(e)
        if row is None:
            return
        result = self._on_row_double_click_method(row)
        if isawaitable(result):
            await result


def _extract_row(e: Any) -> dict | None:
    """Extract the row dict from the various shapes of table row events.

    Quasar emits row events with the arguments ``(event, row, index)``.
    """
    row: Any = None
    if hasattr(e, "args"):
        args = getattr(e, "args")
        if isinstance(args, dict):
            row = args.get("row")
        elif isinstance(args, (list, tuple)) and len(args) >= 2:
            row = args[1]  # (evt, row, ...)
    elif isinstance(e, dict):
        row = e.get("row")
    if isinstance(row, dict):
        return row
    return None
