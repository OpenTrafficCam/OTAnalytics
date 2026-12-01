import io
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.pyplot import close, subplots
from PIL import Image as ImageModule

from OTAnalytics.adapter_visualization.color_provider import ColorPaletteProvider
from OTAnalytics.application.analysis.traffic_counting import (
    LEVEL_CLASSIFICATION,
    LEVEL_FLOW,
    LEVEL_START_TIME,
    Count,
    CountImage,
    TrafficCounting,
)
from OTAnalytics.application.analysis.traffic_counting_specification import (
    CountingSpecificationDto,
)
from OTAnalytics.application.export_formats.export_mode import OVERWRITE
from OTAnalytics.application.state import TracksMetadata
from OTAnalytics.plugin_parser.export import DATE_TIME_FORMAT, count_dict_to_dataframe

BAR_WIDTH_RATIO = 0.6
DPI = 100


@dataclass(frozen=True)
class FigureTrace:
    data: pl.DataFrame
    label: str
    color: str

    def to_dict(self) -> dict[str, Any]:
        data = self.data.to_dicts()
        return {
            "data": data,
            "label": self.label,
            "color": self.color,
        }

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, FigureTrace):
            return False
        return (
            self.data.equals(other.data)
            and self.label == other.label
            and self.color == other.color
        )


@dataclass(frozen=True)
class FigureData:
    name: str
    traces: list[FigureTrace]
    x: str
    y: str

    def to_dict(self) -> dict[str, Any]:
        all_data = (
            pl.concat([trace.data for trace in self.traces])
            .select(["flow", "start time", "classification", "count"])
            .sort(["flow", "start time", "classification"], maintain_order=True)
        )
        return {
            "name": self.name,
            "data": all_data.to_dicts(),
        }


class CountPlotter(ABC):
    """
    Abstract base class for plotting count data.

    This class defines the interface for all count plotters in the system.
    It provides the basic structure for retrieving counting specifications,
    performing counts, and plotting the results.

    Attributes:
        _traffic_counting: The traffic counting service.
    """

    def __init__(self, traffic_counting: TrafficCounting) -> None:
        self._traffic_counting = traffic_counting

    def plot(self, width: int, height: int) -> list[CountImage]:
        specification = self.get_counting_specification()
        count = self._traffic_counting.count(specification)
        plots = self.plot_count(count, width, height)

        return plots

    def prepare(self) -> list[FigureData]:
        specification = self.get_counting_specification()
        count = self._traffic_counting.count(specification)
        return self.prepare_count(count)

    @abstractmethod
    def get_counting_specification(self) -> CountingSpecificationDto:
        """
        Get the specification for counting traffic.

        This method should be implemented by subclasses to define the parameters
        for traffic counting.

        Returns:
            CountingSpecificationDto: the counting parameters.
        """
        pass

    @abstractmethod
    def plot_count(
        self,
        count: Count,
        width: int,
        height: int,
    ) -> list[CountImage]:
        """
        Plot the count data into visual representations.

        This method should be implemented by subclasses to transform count data
        into visual plots according to the specific visualization strategy.

        Args:
            count (Count): The count data to be plotted.
            width (int): The width of the resulting image in pixels.
            height (int): The height of the resulting image in pixels.

        Returns:
            list[CountImage]: A list of count images generated from the count data.
        """
        pass

    @abstractmethod
    def prepare_count(self, count: Count) -> list[FigureData]:
        pass


class MultipleCountPlotters(CountPlotter):
    """
    A composite plotter that contains and manages multiple CountPlotter instances.

    This class implements the Composite pattern, allowing multiple plotters to be
    treated as a single plotter. It delegates plotting operations to its contained
    plotters and aggregates their results.

    Args:
        traffic_counting: The traffic counting service.
        plotters: A list of CountPlotter instances that this composite manages.
    """

    def __init__(self, traffic_counting: TrafficCounting, plotters: list[CountPlotter]):
        super().__init__(traffic_counting)
        self._plotters = plotters

    def plot_count(self, count: Count, width: int, height: int) -> list[CountImage]:
        raise NotImplementedError(
            "plot_count should not be called on MultipleCountPlotters, "
            + "they should be defined per contained plotter!"
        )

    def prepare_count(self, count: Count) -> list[FigureData]:
        raise NotImplementedError()

    def get_counting_specification(self) -> CountingSpecificationDto:
        raise NotImplementedError(
            "get_counting_specification should not be called on "
            + "MultipleCountPlotters, they should be defined "
            + "per contained plotter!"
        )

    def plot(self, width: int, height: int) -> list[CountImage]:
        result = []
        for plotter in self._plotters:
            result += plotter.plot(width, height)
        return result


FIGURE_CONSUMER = Callable[[Any, Figure, Axes], None]


class MatplotlibCountPlotStyler:
    """
    A utility class for creating and styling matplotlib Figures/Axes.
    """

    def __init__(self, name_suffix: str, legend: bool = False) -> None:
        self._name_suffix = name_suffix
        self._legend = legend

    def apply_plotter(self, data: FigureData, width: int, height: int) -> CountImage:
        fig, ax = self._setup_fig_ax(width, height)
        self._plot(data, fig, ax)
        self._style_count_plot_axes(data.name, fig, ax)
        return self._convert_to_image(fig, width, height, data.name)

    def _setup_fig_ax(self, width: int, height: int) -> tuple[Figure, Axes]:
        image_width = width / DPI
        image_height = height / DPI

        return subplots(figsize=(image_width, image_height), dpi=DPI)

    def _style_count_plot_axes(self, title: str, figure: Figure, axes: Axes) -> None:
        axes.set_title(title)
        axes.set_xlabel("Time")
        axes.set_ylabel("Count")
        if self._legend:
            axes.legend()
        axes.grid(True)
        figure.autofmt_xdate()  # Rotate x-axis labels if needed

    def _convert_to_image(
        self, figure: Figure, width: int, height: int, name: str
    ) -> CountImage:
        # Convert to PIL Image
        buf = io.BytesIO()
        buf.seek(0)
        figure.savefig(buf, format="png", dpi=DPI)
        image = ImageModule.open(buf).convert("RGBA")

        buf.close()
        close(figure)

        timestamp = datetime.now()
        count_image = CountImage(
            image, width, height, f"{name} {self._name_suffix}", timestamp
        )
        return count_image

    @abstractmethod
    def _plot(self, data: FigureData, figure: Figure, axes: Axes) -> None:
        pass


class MatplotlibCountLinePlotStyler(MatplotlibCountPlotStyler):
    def __init__(self, legend: bool = False) -> None:
        super().__init__("_lines", legend)

    def _plot(self, data: FigureData, figure: Figure, axes: Axes) -> None:
        for trace in data.traces:
            axes.plot(
                trace.data[data.x],
                trace.data[data.y],
                label=trace.label,
                color=trace.color,
                marker="x",
            )


class MatplotlibCountBarPlotStyler(MatplotlibCountPlotStyler):
    def __init__(
        self,
        time_interval_min: int,
        legend: bool = False,
        ascending_trace_sum: bool = False,
    ) -> None:
        super().__init__("_bars", legend)
        self._ascending_trace_sum = ascending_trace_sum
        self._time_interval = time_interval_min

    def _plot(self, data: FigureData, figure: Figure, axes: Axes) -> None:

        width: Any = timedelta(
            minutes=int(round(self._time_interval * BAR_WIDTH_RATIO))
        )

        bottom = [0] * data.traces[0].data.height
        for trace in sorted(
            data.traces,
            key=lambda x: x.data[data.y].sum(),
            reverse=not self._ascending_trace_sum,
        ):
            axes.bar(
                x=trace.data[data.x],
                height=trace.data[data.y],
                width=width,
                bottom=bottom,
                label=trace.label,
                color=trace.color,
            )
            bottom = [x + y for x, y in zip(bottom, trace.data[data.y])]


class MatplotlibCountPlotter(CountPlotter):
    """
    An abstract implementation of CountPlotter that uses matplotlib for plotting.

    This class provides common functionality for matplotlib-based plotters,
    including dataframe preparation and figure creation. Concrete subclasses
    must implement the _prepare_dataframe and create_figure_plotters methods.

    Attributes:
        _traffic_counting: The traffic counting service.
        _styler: A MatplotlibCountPlotStyler instance used to style the plots.
    """

    def __init__(
        self,
        traffic_counting: TrafficCounting,
        styler: MatplotlibCountPlotStyler = MatplotlibCountLinePlotStyler(),
    ) -> None:
        super().__init__(traffic_counting)
        self._styler = styler

    def plot_count(self, count: Count, width: int, height: int) -> list[CountImage]:
        dataframe = self._prepare_dataframe(count)
        if dataframe.is_empty():
            return []

        result = []

        for data in self._create_figure_data(dataframe):
            image = self._styler.apply_plotter(data, width, height)
            result.append(image)

        return result

    def prepare_count(self, count: Count) -> list[FigureData]:
        dataframe = self._prepare_dataframe(count)
        if dataframe.is_empty():
            return []

        return list(self._create_figure_data(dataframe))

    @abstractmethod
    def _prepare_dataframe(self, count: Count) -> pl.DataFrame:
        """
        Prepare a DataFrame from the count data for plotting.

        Args:
            count (Count): The raw count data to be transformed.

        Returns:
            pl.DataFrame: A polars DataFrame structured for plotting.
        """
        pass

    @abstractmethod
    def _create_figure_data(self, dataframe: pl.DataFrame) -> Iterator[FigureData]:
        """
        Create a list of figure plotters from the prepared DataFrame.
        These are lazy plotting functions that can be executed
        as soon as figure/axes have been created.

        Args:
            dataframe (pl.DataFrame): The prepared DataFrame containing the count data.

        Returns:
            Iterator[FigureData]: A list of plotters to add data to figures.
        """
        pass


class FlowAndClassOverTimeCountPlotter(MatplotlibCountPlotter, ABC):
    """
    A plotter for visualizing flow and classification counts over time.

    This class provides the base functionality for plotting count data
    with respect to flows and classifications over time. It prepares the
    dataframe with the necessary structure and handles time-based sorting.

    Args:
        traffic_counting: The traffic counting service.
        color_provider: Provider for color palettes used in the plots.
        tracks_metadata: Metadata about the tracks being analyzed.
        interval_in_minutes: The interval in minutes for which to plot counts.
        styler: A MatplotlibCountPlotStyler instance used to style the plots.
    """

    def __init__(
        self,
        traffic_counting: TrafficCounting,
        color_provider: ColorPaletteProvider,
        tracks_metadata: TracksMetadata,
        interval_in_minutes: int = 5,
        styler: MatplotlibCountPlotStyler = MatplotlibCountLinePlotStyler(),
    ):
        super().__init__(traffic_counting, styler)
        self._metadata = tracks_metadata
        self._color_provider = color_provider
        self._interval_in_minutes = interval_in_minutes

    def get_counting_specification(self) -> CountingSpecificationDto:
        return CountingSpecificationDto(
            start=datetime.min,
            end=datetime.max,
            count_all_events=True,
            interval_in_minutes=self._interval_in_minutes,
            modes=list(self._metadata.detection_classifications),
            export_directory=Path.cwd(),
            export_filename_stem="none",
            output_format="jpeg",
            export_mode=OVERWRITE,
        )

    def _prepare_dataframe(self, count: Count) -> pl.DataFrame:
        count_dict = count.to_dict()
        dataframe = count_dict_to_dataframe(count_dict)

        if dataframe.is_empty():
            return dataframe

        dataframe = dataframe.sort(
            pl.col(LEVEL_START_TIME).str.to_datetime(DATE_TIME_FORMAT),
            maintain_order=True,
        )

        # Build full combination (flow x start time x classification)
        keys = [LEVEL_FLOW, LEVEL_START_TIME, LEVEL_CLASSIFICATION]
        all_flows = dataframe.select(pl.col(LEVEL_FLOW).unique(maintain_order=True))
        all_times = dataframe.select(
            pl.col(LEVEL_START_TIME).unique(maintain_order=True)
        )
        all_classes = dataframe.select(
            pl.col(LEVEL_CLASSIFICATION).unique(maintain_order=True)
        )
        full_combination = all_flows.join(all_times, how="cross").join(
            all_classes, how="cross"
        )

        # Fill missing combinations with a count of zero
        dataframe = full_combination.join(
            dataframe, on=keys, how="left", maintain_order="left"
        ).with_columns(pl.col("count").fill_null(0))
        return dataframe


class FlowByClassCountPlotter(FlowAndClassOverTimeCountPlotter):
    """
    A plotter that creates separate plots for each flow, showing different
    classifications of that flow over time. Each classification
    is represented by a different line in the plot.
    The colors of each classification are obtained from the color palette.

    Attributes:
        _traffic_counting: The traffic counting service.
        _color_provider: Provider for color palettes used in the plots.
        _metadata: Metadata about the tracks being analyzed.
        _interval_in_minutes: The interval in minutes for which to plot counts.
        _styler: A MatplotlibCountPlotStyler instance used to style the plots.
    """

    def _create_figure_data(self, dataframe: pl.DataFrame) -> Iterator[FigureData]:
        flows = dataframe[LEVEL_FLOW].unique(maintain_order=True).to_list()
        color_palette = self._color_provider.get()

        for flow in flows:
            flow_df = dataframe.filter(pl.col(LEVEL_FLOW) == flow)

            traces: list[FigureTrace] = []

            for classification in flow_df[LEVEL_CLASSIFICATION].unique(
                maintain_order=True
            ):
                class_df = flow_df.filter(
                    pl.col(LEVEL_CLASSIFICATION) == classification
                ).sort(LEVEL_START_TIME, maintain_order=True)

                traces.append(
                    FigureTrace(
                        data=class_df,
                        label=classification,
                        color=color_palette.get(classification, "black"),
                    )
                )

            yield FigureData(
                name=f"counts of flow {flow} by class over time",
                traces=traces,
                x=LEVEL_START_TIME,
                y="count",
            )


class ClassByFlowCountPlotter(FlowAndClassOverTimeCountPlotter):
    """
    A plotter that creates separate plots for each classification, showing different
    flows of that classification over time. Each flow is represented
    by a different line in the plot.

    The colors for each unique flow string are randomly generated upon the first
    encounter and reused afterward.
    This ensures a consistent color scheme for all plots.

    Attributes:
        _traffic_counting: The traffic counting service.
        _color_provider: Provider for color palettes used in the plots.
        _metadata: Metadata about the tracks being analyzed.
        _interval_in_minutes: The interval in minutes for which to plot counts.
        _styler: A MatplotlibCountPlotStyler instance used to style the plots.
    """

    def _create_figure_data(self, dataframe: pl.DataFrame) -> Iterator[FigureData]:
        classifications = (
            dataframe[LEVEL_CLASSIFICATION].unique(maintain_order=True).to_list()
        )
        flows: list[str] = dataframe[LEVEL_FLOW].unique(maintain_order=True).to_list()

        color_palette = self._color_provider.get()
        new_flows = frozenset([flow for flow in flows if flow not in color_palette])
        self._color_provider.update(new_flows)

        for cls in classifications:
            class_df = dataframe.filter(pl.col(LEVEL_CLASSIFICATION) == cls)

            traces: list[FigureTrace] = []

            for flow in class_df[LEVEL_FLOW].unique(maintain_order=True):
                flow_df = class_df.filter(pl.col(LEVEL_FLOW) == flow).sort(
                    LEVEL_START_TIME, maintain_order=True
                )

                traces.append(
                    FigureTrace(
                        data=flow_df, label=flow, color=color_palette.get(flow, "black")
                    )
                )

            yield FigureData(
                name=f"counts of class {cls} by flow over time",
                traces=traces,
                x=LEVEL_START_TIME,
                y="count",
            )
