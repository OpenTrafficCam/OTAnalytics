from abc import ABC, abstractmethod
from typing import Iterable, Optional

import numpy
import polars as pl
from PIL import Image
from polars import DataFrame

from OTAnalytics.adapter_visualization.color_provider import ColorPaletteProvider
from OTAnalytics.application.logger import logger
from OTAnalytics.application.plotting import (
    DynamicLayersPlotter,
    EntityPlotterFactory,
    GetCurrentVideoPath,
    GetFrameNumber,
)
from OTAnalytics.application.state import (
    FlowState,
    Plotter,
    SectionState,
    TrackViewState,
)
from OTAnalytics.application.use_cases.cut_tracks_with_sections import CutTracksDto
from OTAnalytics.domain import track
from OTAnalytics.domain.event import EventDataset, EventRepository, EventRepositoryEvent
from OTAnalytics.domain.flow import FlowId, FlowListObserver, FlowRepository
from OTAnalytics.domain.geometry import RelativeOffsetCoordinate
from OTAnalytics.domain.progress import ProgressbarBuilder
from OTAnalytics.domain.section import (
    SectionId,
    SectionListObserver,
    SectionRepository,
    SectionRepositoryEvent,
)
from OTAnalytics.domain.track import Track, TrackId, TrackImage, unpack
from OTAnalytics.domain.track_id_provider import TrackIdProvider
from OTAnalytics.domain.track_repository import (
    TrackListObserver,
    TrackRepository,
    TrackRepositoryEvent,
)
from OTAnalytics.plugin_datastore.polars_track_id_set import PolarsTrackIdSet
from OTAnalytics.plugin_datastore.polars_track_store import PolarsDataFrameProvider
from OTAnalytics.plugin_datastore.track_store import PandasDataFrameProvider
from OTAnalytics.plugin_filter.dataframe_filter import DataFrameFilterBuilder
from OTAnalytics.plugin_prototypes.track_visualization.numpy_image import NumpyImage
from OTAnalytics.plugin_prototypes.track_visualization.pil_image import PilImage

"""Frames start with 1 in OTVision but frames of videos are loaded zero based."""
FRAME_OFFSET = 1

ENCODING = "UTF-8"
DPI = 100
DEFAULT_COLOR = "black"
LINEWIDTH_TRACK = 0.6
TRACK_START_SYMBOL = ">"
TRACK_END_SYMBOL = "s"
START_END_MARKER_AREA = 15
"""Area of the track start and end markers in points²."""


class EventToFlowResolver:
    def __init__(self, flow_repository: FlowRepository) -> None:
        self._flow_repository = flow_repository

    def resolve(self, events: EventDataset) -> Iterable[FlowId]:
        flow_ids: set[FlowId] = set()
        for section_id in events.section_ids():
            flow_ids.update(
                flow.id
                for flow in self._flow_repository.flows_using_section(section_id)
            )
        return flow_ids


class FlowLayerPlotter(DynamicLayersPlotter[FlowId], FlowListObserver):
    def __init__(
        self,
        plotter_factory: EntityPlotterFactory,
        flow_state: FlowState,
        flow_repository: FlowRepository,
        track_repository: TrackRepository,
        event_repository: EventRepository,
        flow_id_resolver: EventToFlowResolver,
    ) -> None:
        super().__init__(plotter_factory, flow_state.selected_flows, self.get_flow_ids)

        flow_repository.register_flows_observer(self)
        track_repository.observers.register(self.notify_invalidate)
        event_repository.register_observer(self.notify_events)

        self._repository = flow_repository
        self._flow_id_resolver = flow_id_resolver

    def notify_flows(self, flows: list[FlowId]) -> None:
        """Handle added, updated or removed flows.

        All layers are invalidated because road users are assigned to exactly
        one flow. Changing a single flow can therefore change the tracks
        plotted for every other flow as well.

        Args:
            flows (list[FlowId]): the added or updated flows, empty if flows
                have been removed.
        """
        self.notify_invalidate(None)
        self.notify_layers_changed(flows)

    def notify_events(self, events: EventRepositoryEvent) -> None:
        flows_to_add = self._flow_id_resolver.resolve(events.added)
        self._handle_add_update(flows_to_add)
        flows_to_remove = self._flow_id_resolver.resolve(events.removed)
        self._handle_add_update(flows_to_remove)

    def get_flow_ids(self) -> set[FlowId]:
        return {flow.id for flow in self._repository.get_all()}


class SectionLayerPlotter(DynamicLayersPlotter[SectionId], SectionListObserver):
    def __init__(
        self,
        plotter_factory: EntityPlotterFactory,
        section_state: SectionState,
        section_repository: SectionRepository,
        track_repository: TrackRepository,
    ) -> None:
        super().__init__(
            plotter_factory, section_state.selected_sections, self.get_section_ids
        )
        section_repository.register_sections_observer(self)
        section_repository.register_section_changed_observer(self.notify_section)
        track_repository.observers.register(self.notify_invalidate)

        self._repository = section_repository

    def notify_section(self, section: SectionId) -> None:
        self._handle_add_update([section])

    def notify_sections(self, section_event: SectionRepositoryEvent) -> None:
        self._handle_remove(section_event.removed)
        self._handle_add_update(section_event.added)

    def get_section_ids(self) -> set[SectionId]:
        return {section.id for section in self._repository.get_all()}


class TrackPlotter(ABC):
    """
    Abstraction to plot the background image.
    """

    @abstractmethod
    def plot(
        self,
        width: int,
        height: int,
    ) -> TrackImage:
        pass


class PlotterPrototype(Plotter):
    """Convenience Class to add prototype plotters to the layer structure."""

    def __init__(
        self,
        track_view_state: TrackViewState,
        track_plotter: TrackPlotter,
    ) -> None:
        self._track_view_state = track_view_state
        self._track_plotter = track_plotter

    def plot(self) -> Optional[TrackImage]:
        return self._track_plotter.plot(
            width=self.__get_plotting_width(),
            height=self.__get_plotting_height(),
        )

    def __get_plotting_height(self) -> int:
        return self._track_view_state.view_height.get()

    def __get_plotting_width(self) -> int:
        return self._track_view_state.view_width.get()


class FilterById(PolarsDataFrameProvider):
    """Filter tracks by id before providing tracks as polars DataFrame."""

    def __init__(
        self, other: PolarsDataFrameProvider, id_filter: TrackIdProvider
    ) -> None:
        self._other = other
        self._filter = id_filter

    def get_data(self) -> DataFrame:
        data = self._other.get_data()
        if data.is_empty():
            return data

        if track.TRACK_ID not in data.columns:
            raise ValueError(
                f"{track.TRACK_ID} must be a column of DataFrame for filtering to work."
            )

        return data.filter(pl.col(track.TRACK_ID).is_in(self._ids_as_series()))

    def _ids_as_series(self) -> pl.Series:
        track_ids = self._filter.get_ids()
        if isinstance(track_ids, PolarsTrackIdSet):
            return track_ids.as_series()
        return pl.Series([unpack(track_id) for track_id in track_ids], dtype=pl.String)


class FilterByClassification(PolarsDataFrameProvider):
    def __init__(
        self,
        other: PolarsDataFrameProvider,
        track_view_state: TrackViewState,
        filter_builder: DataFrameFilterBuilder,
    ) -> None:
        self._other = other
        self._track_view_state = track_view_state
        self._filter_builder = filter_builder

    def get_data(self) -> DataFrame:
        tracks_df = self._other.get_data()
        if tracks_df.is_empty():
            return tracks_df
        return self._filter(tracks_df)

    def _filter(
        self,
        track_df: DataFrame,
    ) -> DataFrame:
        """
        Filter tracks by classifications.

        Args:
            track_df (DataFrame): dataframe of tracks.

        Returns:
            DataFrame: filtered by classifications.
        """
        self._filter_builder.set_classification_column(track.TRACK_CLASSIFICATION)
        filter_element = self._track_view_state.filter_element.get()
        dataframe_filter = filter_element.build_filter(self._filter_builder)

        return next(iter(dataframe_filter.apply([track_df])))


class FilterByOccurrence(PolarsDataFrameProvider):
    def __init__(
        self,
        other: PolarsDataFrameProvider,
        track_view_state: TrackViewState,
        filter_builder: DataFrameFilterBuilder,
    ) -> None:
        self._other = other
        self._track_view_state = track_view_state
        self._filter_builder = filter_builder

    def get_data(self) -> DataFrame:
        tracks_df = self._other.get_data()
        if tracks_df.is_empty():
            return tracks_df
        return self._filter(tracks_df)

    def _filter(
        self,
        track_df: DataFrame,
    ) -> DataFrame:
        """
        Filter tracks by occurrence.

        Args:
            track_df (DataFrame): dataframe of tracks.

        Returns:
            DataFrame: filtered by occurrence.
        """
        self._filter_builder.set_occurrence_column(track.OCCURRENCE)
        filter_element = self._track_view_state.filter_element.get()
        dataframe_filter = filter_element.build_filter(self._filter_builder)
        return next(iter(dataframe_filter.apply([track_df])))


class PolarsTrackProvider(PolarsDataFrameProvider):
    """Provides tracks as polars DataFrame."""

    def __init__(
        self,
        track_repository: TrackRepository,
        filter_builder: DataFrameFilterBuilder,
        progressbar: ProgressbarBuilder,
    ) -> None:
        self._track_repository = track_repository
        self._filter_builder = filter_builder
        self._progressbar = progressbar

    def get_data(self) -> DataFrame:
        tracks = self._track_repository.get_all()
        if isinstance(tracks, PolarsDataFrameProvider):
            return tracks.get_data()
        if isinstance(tracks, PandasDataFrameProvider):
            return pl.from_pandas(tracks.get_data().reset_index())
        track_list = tracks.as_list()
        if not track_list:
            return DataFrame()

        return self._convert_tracks(track_list)

    def _convert_tracks(self, tracks: Iterable[Track]) -> DataFrame:
        """
        Convert tracks into a dataframe.

        Args:
            tracks (Iterable[Track]): tracks to convert.

        Returns:
            DataFrame: tracks as dataframe.
        """
        prepared: list[dict] = []
        for current_track in self._progressbar(
            list(tracks), "Tracks to be converted to DataFrame", "tracks"
        ):
            for detection in current_track.detections:
                detection_dict = detection.to_dict()
                detection_dict[track.TRACK_CLASSIFICATION] = (
                    current_track.classification
                )
                prepared.append(detection_dict)

        if not prepared:
            return DataFrame()

        return self._sort_tracks(DataFrame(prepared))

    def _sort_tracks(self, track_df: DataFrame) -> DataFrame:
        """Sort the given dataframe by track id and occurrence,

        Args:
            track_df (DataFrame): dataframe of tracks

        Returns:
            DataFrame: sorted dataframe by track id and frame
        """
        if track_df.is_empty():
            return track_df
        return track_df.sort([track.TRACK_ID, track.OCCURRENCE])


class PolarsTracksOffsetProvider(PolarsDataFrameProvider):
    def __init__(
        self, other: PolarsDataFrameProvider, track_view_state: TrackViewState
    ) -> None:
        super().__init__()
        self._other = other
        self._track_view_state = track_view_state

    def get_data(self) -> DataFrame:
        offset = self._track_view_state.track_offset.get()
        data = self._other.get_data()
        if data.is_empty():
            return data
        return self._apply_offset(data, offset)

    def _apply_offset(
        self, tracks: DataFrame, offset: Optional[RelativeOffsetCoordinate]
    ) -> DataFrame:
        if new_offset := offset:
            # The offset shifts the measurement point within the bounding box:
            #   x_shifted = x + offset_x * w
            #   y_shifted = y + offset_y * h
            # For ottrk files produced by fusion (e.g. OTFusion outputs), detections
            # are point-based and carry w=0, h=0 (no bounding box). In that case the
            # offset evaluates to zero and has no visual effect — this is intentional,
            # as a relative offset is undefined for point detections.
            return tracks.with_columns(
                pl.col(track.X) + new_offset.x * pl.col(track.W),
                pl.col(track.Y) + new_offset.y * pl.col(track.H),
            )
        return tracks


class CachedPolarsTrackProvider(PolarsTrackProvider, TrackListObserver):
    """Provides and caches tracks as polars DataFrame."""

    def __init__(
        self,
        track_repository: TrackRepository,
        filter_builder: DataFrameFilterBuilder,
        progressbar: ProgressbarBuilder,
    ) -> None:
        super().__init__(track_repository, filter_builder, progressbar)
        track_repository.register_tracks_observer(self)
        self._cache_df: DataFrame = DataFrame()

    def _convert_tracks(self, tracks: Iterable[Track]) -> DataFrame:
        """Converts the given tracks to dataframe.
        Returns the cached dataframe if conversion was already computed earlier.

        Args:
            tracks (Iterable[Track]): the tracks to be converted to dataframe.

        Returns:
            DataFrame: a dataframe containing the detections of the given tracks.
        """
        if self._cache_df.is_empty():
            self._cache_df = self.__do_convert_tracks(tracks)

        return self._cache_df

    def __do_convert_tracks(self, tracks: Iterable[Track]) -> DataFrame:
        """Internal method to convert the given tracks to dataframe format without
        caching.

        Args:
            tracks (Iterable[Track]): the tracks to be converted.

        Returns:
            DataFrame: the dataframe representation of the given tracks.
        """
        return super()._convert_tracks(tracks)

    def notify_tracks(self, track_event: TrackRepositoryEvent) -> None:
        """Take notice of some change in the track repository.

        Update cached tracks matching any given id.
        Add tracks of ids not yet present in cache.
        Remove from cache if not present anymore in repository.
        Clear cache if no ids are given.

        Args:
            track_event (TrackRepositoryEvent): the ids of added or removed tracks.
        """
        # TODO: Refactor observers - Distinguish between added tracks and removed tracks
        if track_event.removed:
            self._cache_df = self._remove_tracks(track_event.removed)

        if track_event.added:
            # filter existing tracks from cache
            filtered_cache = self._cache_without_existing_tracks(
                track_ids=track_event.added
            )

            # convert tracks not yet in cache
            new_df = self.__do_convert_tracks(
                self._fetch_new_track_data(track_ids=track_event.added)
            )

            # concat remaining tracks and new tracks
            if filtered_cache.is_empty():
                df = new_df
            elif new_df.is_empty():
                df = filtered_cache
            else:
                df = pl.concat([filtered_cache, new_df], how="diagonal_relaxed")
            self._cache_df = self._sort_tracks(df)

    def _reset_cache(self) -> None:
        self._cache_df = DataFrame()

    def _fetch_new_track_data(self, track_ids: Iterable[TrackId]) -> list[Track]:
        return [
            _track
            for t_id in track_ids
            if (_track := self._track_repository.get_for(t_id))
        ]

    def _cache_without_existing_tracks(self, track_ids: Iterable[TrackId]) -> DataFrame:
        """Filter cached tracks.

        Only keep those not matching the ids in the given list of track_ids.

        Args:
            track_ids (Iterable[TrackId]): ids of tracks to be removed from cache.

        Returns:
            DataFrame : filtered cache.
        """
        if self._cache_df.is_empty():
            return self._cache_df

        return self._remove_tracks(track_ids)

    def _remove_tracks(self, track_ids: Iterable[TrackId]) -> DataFrame:
        if self._cache_df.is_empty():
            return self._cache_df
        tracks_to_be_removed = [t.id for t in track_ids]
        return self._cache_df.filter(
            ~pl.col(track.TRACK_ID).is_in(tracks_to_be_removed)
        )

    def on_tracks_cut(self, cut_tracks_dto: CutTracksDto) -> None:
        cache_without_cut_tracks = self._remove_tracks(cut_tracks_dto.original_tracks)
        self._cache_df = self._sort_tracks(cache_without_cut_tracks)


class FilterByVideo(PolarsDataFrameProvider):
    """
    Filter the data of the other data provider using the video name / path of the
    currently displayed video.
    """

    def __init__(
        self, data_provider: PolarsDataFrameProvider, current_video: GetCurrentVideoPath
    ) -> None:
        self._data_provider = data_provider
        self._current_video = current_video

    def get_data(self) -> DataFrame:
        track_df = self._data_provider.get_data()
        if track_df.is_empty():
            return track_df
        current_video = self._current_video.get_video()
        return track_df.filter(pl.col(track.VIDEO_NAME) == current_video)


class FilterByFrame(PolarsDataFrameProvider):
    """
    Filter the data of the other data provider using the frame number of the
    currently displayed frame. If multiple videos are loaded, the filter will return all
    detections for the given frame number. If only the frame of the currently displayed
    video should be shown, combine this filter with FilterByVideo.
    """

    def __init__(
        self,
        data_provider: PolarsDataFrameProvider,
        current_frame: GetFrameNumber,
    ) -> None:
        self._data_provider = data_provider
        self._current_frame = current_frame

    def get_data(self) -> DataFrame:
        track_df = self._data_provider.get_data()
        if track_df.is_empty():
            return track_df
        current_frame = self._current_frame.get_frame_number()
        logger().debug(f"BBox plotter filter frame number: {current_frame}")
        return track_df.filter(pl.col(track.FRAME) == current_frame)


class TrackImageFactory(ABC):
    """Factory to create TrackImage objects."""

    @abstractmethod
    def create(self, image: numpy.ndarray) -> TrackImage:
        """Create a TrackImage object from the given image."""
        raise NotImplementedError


class TrackPlotterFactory(ABC):
    """Creates the track plotters."""

    @abstractmethod
    def create_track_geometry_plotter(
        self,
        data_provider: PolarsDataFrameProvider,
        color_palette_provider: ColorPaletteProvider,
        alpha: float,
    ) -> TrackPlotter:
        """Plotter drawing each track as a line."""
        raise NotImplementedError

    @abstractmethod
    def create_track_start_end_point_plotter(
        self,
        data_provider: PolarsDataFrameProvider,
        color_palette_provider: ColorPaletteProvider,
        alpha: float,
    ) -> TrackPlotter:
        """Plotter drawing a marker at the start and end of each track."""
        raise NotImplementedError

    @abstractmethod
    def create_track_bounding_box_plotter(
        self,
        data_provider: PolarsDataFrameProvider,
        color_palette_provider: ColorPaletteProvider,
        alpha: float,
        linewidth: float,
    ) -> TrackPlotter:
        """Plotter drawing the bounding box of each detection."""
        raise NotImplementedError

    @abstractmethod
    def create_track_point_plotter(
        self,
        data_provider: PolarsDataFrameProvider,
        color_palette_provider: ColorPaletteProvider,
        alpha: float,
        markersize: float,
        marker: str,
    ) -> TrackPlotter:
        """Plotter drawing a marker per detection."""
        raise NotImplementedError


class PilImageFactory(TrackImageFactory):
    """Factory to create TrackImage objects using PIL."""

    def create(self, image: numpy.ndarray) -> TrackImage:
        return PilImage(Image.fromarray(image, mode="RGBA"))


class NumpyImageFactory(TrackImageFactory):
    """Factory to create TrackImage objects using base64 strings."""

    def create(self, image: numpy.ndarray) -> TrackImage:
        return NumpyImage(image_data=image)
