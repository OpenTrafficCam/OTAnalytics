from collections.abc import Mapping
from dataclasses import dataclass

from OTAnalytics.domain.flow import FlowId
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.svg.arrow import Arrow


@dataclass
class LineResources:
    lines: dict[str, Arrow]

    def to_svg(self, stale: bool = False) -> str:
        return "".join(line.to_svg(stale) for line in self.lines.values())

    def add(self, line: Arrow) -> None:
        self.lines[line.id] = line

    def show_counts(self, counts: Mapping[FlowId, int]) -> None:
        """Show the count of its flow on each arrow that belongs to a flow."""
        for line in self.lines.values():
            if line.flow_id is not None:
                line.count = counts.get(line.flow_id)

    def clear(self) -> None:
        self.lines.clear()
