from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import polars as pl
import pytest
from matplotlib import colors as mcolors
from polars import DataFrame

from OTAnalytics.adapter_visualization.color_provider import (
    DEFAULT_COLOR_PALETTE,
    ColorPaletteProvider,
    to_rgb,
)
from OTAnalytics.application.state import TrackViewState
from OTAnalytics.domain import track
from OTAnalytics.domain.event import EventDataset
from OTAnalytics.domain.filter import Filter, FilterBuilder, FilterElement
from OTAnalytics.domain.flow import Flow, FlowId, FlowRepository
from OTAnalytics.domain.geometry import RelativeOffsetCoordinate
from OTAnalytics.domain.otc_classes import OtcClasses
from OTAnalytics.domain.progress import NoProgressbarBuilder
from OTAnalytics.domain.section import SectionId
from OTAnalytics.domain.tls8plus1_classes import Tls8plus1Classes
from OTAnalytics.domain.track import (
    OCCURRENCE,
    TRACK_CLASSIFICATION,
    Detection,
    Track,
    TrackId,
    TrackImage,
)
from OTAnalytics.domain.track_id_provider import TrackIdProvider
from OTAnalytics.domain.track_repository import TrackRepository, TrackRepositoryEvent
from OTAnalytics.plugin_datastore.polars_track_id_set import PolarsTrackIdSet
from OTAnalytics.plugin_datastore.python_track_store import (
    PythonDetection,
    PythonTrack,
    PythonTrackDataset,
    PythonTrackIdSet,
)
from OTAnalytics.plugin_datastore.track_geometry_store.shapely_store import (
    ShapelyTrackGeometryDataset,
)
from OTAnalytics.plugin_prototypes.track_visualization.track_viz import (
    COLOR,
    DEFAULT_COLOR,
    TRACK_END_SYMBOL,
    TRACK_START_SYMBOL,
    CachedPolarsTrackProvider,
    EventToFlowResolver,
    FilterByClassification,
    FilterByFrame,
    FilterById,
    FilterByOccurrence,
    FilterByVideo,
    MatplotlibPlotterImplementation,
    MatplotlibTrackPlotter,
    MatplotlibTrackPlotterFactory,
    PilImageFactory,
    PlotterPrototype,
    PolarsDataFrameProvider,
    PolarsTrackProvider,
    PolarsTracksOffsetProvider,
    TrackBoundingBoxPlotter,
    TrackGeometryPlotter,
    TrackImageFactory,
    TrackPlotter,
    TrackPointPlotter,
    TrackStartEndPointPlotter,
    create_line_segments,
)
from tests.utils.event_dataset import FakeSectionIdSet
from tests.utils.state import observable


class TestEventToFlowResolver:
    def test_resolve(self) -> None:
        flow_repository = Mock(spec=FlowRepository)
        flow_1 = Mock(spec=Flow)
        flow_1.id = FlowId("flow-1")
        flow_1.start = SectionId("section-1")
        events = Mock(spec=EventDataset)
        events.section_ids.return_value = FakeSectionIdSet([SectionId("section-1")])
        event_to_flow = EventToFlowResolver(flow_repository)
        flow_repository.flows_using_section.return_value = [flow_1]

        flows = event_to_flow.resolve(events)

        assert flow_1.id in flows


class TestPlotterPrototype:
    def test_plot(self) -> None:
        track_id = TrackId("1")
        track = Mock(spec=Track)
        plotted_tracks = Mock(spec=TrackImage)
        track_view_state = TrackViewState()
        track_view_state.track_offset.set(RelativeOffsetCoordinate(0.5, 0.7))
        track_plotter = Mock(spec=TrackPlotter)
        track.id = track_id
        track_plotter.plot.return_value = plotted_tracks
        plotter = PlotterPrototype(track_view_state, track_plotter)

        image = plotter.plot()

        assert image == plotted_tracks


class TestMatplotlibTrackPlotter:
    def test_plot(self) -> None:
        width = 100
        height = 100
        plotter_implementation = Mock(spec=MatplotlibPlotterImplementation)
        plotter = MatplotlibTrackPlotter(plotter_implementation, PilImageFactory())

        image = plotter.plot(width=width, height=height)

        assert image is not None
        plotter_implementation.plot.assert_called_once()


class TestPolarsTrackProvider:
    def test_get_data_empty_track_repository(self) -> None:
        track_repository = Mock(spec=TrackRepository)
        track_repository.get_all.return_value = PythonTrackDataset.from_list(
            [],
            ShapelyTrackGeometryDataset.from_track_dataset,
        )
        filter_builder = Mock(FilterBuilder)

        provider = PolarsTrackProvider(
            track_repository, filter_builder, NoProgressbarBuilder()
        )
        result = provider.get_data()

        track_repository.get_all.assert_called_once()
        assert result.is_empty()


class TestCachedPolarsTrackProvider:
    @pytest.fixture
    def track_1(self) -> Track:
        """Create dummy track with id 1 and 5 detections."""
        return self.set_up_track("1")

    @pytest.fixture
    def track_2(self) -> Track:
        """Create dummy track with id 2 and 5 detections."""
        return self.set_up_track("2")

    def set_up_track(self, id: str) -> Track:
        """Create a dummy track with the given id and 5 car detections."""
        first_detection_occurrence = datetime(2020, 1, 1, 0, 0, tzinfo=timezone.utc)
        second_occurrence = first_detection_occurrence + timedelta(seconds=1)
        third_occurrence = second_occurrence + timedelta(seconds=1)
        fourth_occurrence = third_occurrence + timedelta(seconds=1)
        fives_occurrence = fourth_occurrence + timedelta(seconds=1)
        t_id = TrackId(id)
        detections: list[Detection] = [
            PythonDetection(
                "car",
                0.99,
                0,
                1,
                2,
                7,
                1,
                first_detection_occurrence,
                False,
                t_id,
                "video_name",
                "video_name.ottrk",
            ),
            PythonDetection(
                "car",
                0.99,
                0,
                2,
                2,
                7,
                2,
                second_occurrence,
                False,
                t_id,
                "video_name",
                "video_name.ottrk",
            ),
            PythonDetection(
                "car",
                0.99,
                0,
                3,
                2,
                7,
                3,
                third_occurrence,
                False,
                t_id,
                "video_name",
                "video_name.ottrk",
            ),
            PythonDetection(
                "car",
                0.99,
                0,
                4,
                2,
                7,
                4,
                fourth_occurrence,
                False,
                t_id,
                "video_name",
                "video_name.ottrk",
            ),
            PythonDetection(
                "car",
                0.99,
                0,
                5,
                2,
                7,
                5,
                fives_occurrence,
                False,
                t_id,
                "video_name",
                "video_name.ottrk",
            ),
        ]
        return PythonTrack(t_id, t_id, "car", detections)

    def set_up_provider(
        self, init_tracks: list[Track], query_tracks: list[Track]
    ) -> CachedPolarsTrackProvider:
        """Create cached track provider with mocked datastore.

        Mocked datastore uses given query_tracks for track repository id queries.
        Initializes provider cache with given init_tracks.
        """
        track_repository = Mock(spec=TrackRepository)
        track_repository.get_for.side_effect = query_tracks

        filter_builder = Mock(spec=FilterBuilder)
        provider = CachedPolarsTrackProvider(
            track_repository, filter_builder, NoProgressbarBuilder()
        )

        assert provider._cache_df.is_empty()
        result = provider._convert_tracks(init_tracks)
        assert result is provider._cache_df
        self.check_expected_ids(provider, init_tracks)

        return provider

    def check_expected_ids(
        self, provider: CachedPolarsTrackProvider, expected_tracks: list[Track]
    ) -> None:
        """Check whether provider cache contains the expected tracks/detections."""
        if not expected_tracks:
            assert provider._cache_df.is_empty()

        else:
            cached_ids = (
                provider._cache_df.get_column(track.TRACK_ID).unique().to_list()
            )

            expected_detections = sum(len(t.detections) for t in expected_tracks)
            assert expected_detections == len(provider._cache_df)
            assert len(expected_tracks) == len(cached_ids)

            for _track in expected_tracks:
                assert _track.id.id in cached_ids

    def test_notify_tracks_clear_cache(self, track_1: Track) -> None:
        """Test clearing cache."""
        provider = self.set_up_provider([track_1], [])

        provider.notify_tracks(
            TrackRepositoryEvent.create_removed(PythonTrackIdSet([track_1.id]))
        )
        self.check_expected_ids(provider, [])

    def test_notify_update_add(self, track_1: Track, track_2: Track) -> None:
        """Test adding track to non-empty cache."""
        provider = self.set_up_provider([track_1], [track_2])

        provider.notify_tracks(
            TrackRepositoryEvent.create_added(PythonTrackIdSet([track_2.id]))
        )
        self.check_expected_ids(provider, [track_1, track_2])

    def test_notify_update_add_first(self, track_2: Track) -> None:
        """Test adding first track to cache."""
        provider = self.set_up_provider([], [track_2])

        provider.notify_tracks(
            TrackRepositoryEvent.create_added(PythonTrackIdSet([track_2.id]))
        )
        self.check_expected_ids(provider, [track_2])

    def test_notify_update_add_multiple_first(
        self, track_2: Track, track_1: Track
    ) -> None:
        """Test adding first tracks to cache."""
        provider = self.set_up_provider([], [track_2, track_1])

        provider.notify_tracks(
            TrackRepositoryEvent.create_added(
                PythonTrackIdSet([track_2.id, track_1.id])
            )
        )
        self.check_expected_ids(provider, [track_2, track_1])

    def test_notify_update_existing(self, track_1: Track, track_2: Track) -> None:
        provider = self.set_up_provider([track_1, track_2], [track_1])

        provider.notify_tracks(
            TrackRepositoryEvent.create_added(PythonTrackIdSet([track_1.id]))
        )
        self.check_expected_ids(provider, [track_1, track_2])

    def test_notify_update_mixed(self, track_1: Track, track_2: Track) -> None:
        provider = self.set_up_provider([track_2], [track_1, track_2])

        provider.notify_tracks(
            TrackRepositoryEvent.create_added(
                PythonTrackIdSet([track_1.id, track_2.id])
            )
        )
        self.check_expected_ids(provider, [track_1, track_2])


class TestColorPaletteProvider:
    DEFAULT_RANDOM_COLOR = "#000"

    @pytest.mark.parametrize(
        "new_classifications,default_palette,expected",
        [
            (
                {"Class 1", "Class 2", "Class 3"},
                {},
                {
                    "Class 1": DEFAULT_RANDOM_COLOR,
                    "Class 2": DEFAULT_RANDOM_COLOR,
                    "Class 3": DEFAULT_RANDOM_COLOR,
                },
            ),
            (
                {"Class 1", "Class 2", "Class 3"},
                {"Class 1": "red", "Not used class": "blue"},
                {
                    "Class 1": "red",
                    "Class 2": DEFAULT_RANDOM_COLOR,
                    "Class 3": DEFAULT_RANDOM_COLOR,
                },
            ),
            ({}, {"Default 1": "red", "Default 2": "blue"}, {}),
        ],
    )
    def test_update_with_filled_default(
        self,
        new_classifications: frozenset[str],
        default_palette: dict[str, str],
        expected: dict[str, str],
    ) -> None:
        with patch.object(
            ColorPaletteProvider,
            "_generate_random_color",
            return_value=self.DEFAULT_RANDOM_COLOR,
        ):
            assert self._is_hex_color("#000")
            color_palette_provider = ColorPaletteProvider(default_palette)
            color_palette_provider.update(new_classifications)
            actual = color_palette_provider.get()
            assert actual == expected

    def test_update_fills_numeric_palette_for_all_classifications(self) -> None:
        default_class = "Class 1"
        new_class = "Class 2"
        skyblue = "skyblue"
        skyblue_rgb = (135, 206, 235)
        orange = "#FF8000"
        orange_rgb = (255, 128, 0)
        with patch.object(
            ColorPaletteProvider, "_generate_random_color", return_value=orange
        ):
            color_palette_provider = ColorPaletteProvider({default_class: skyblue})
            color_palette_provider.update(frozenset({default_class, new_class}))

        assert color_palette_provider.get_numeric() == {
            default_class: skyblue_rgb,
            new_class: orange_rgb,
        }

    @pytest.mark.parametrize(
        "color,expected",
        [
            ("blue", (0, 0, 255)),
            ("lime", (0, 255, 0)),
            ("green", (0, 128, 0)),
            ("#FF5733", (255, 87, 51)),
            ("#000", (0, 0, 0)),
        ],
    )
    def test_to_rgb(self, color: str, expected: tuple[int, int, int]) -> None:
        assert to_rgb(color) == expected

    @pytest.mark.parametrize(
        "default_palette,expected_numeric",
        [
            ({"car": "#4da3ff"}, {"car": (77, 163, 255)}),
            ({"car": "blue"}, {"car": (0, 0, 255)}),
        ],
    )
    def test_update_numeric_accepts_hex_and_names(
        self,
        default_palette: dict[str, str],
        expected_numeric: dict[str, tuple[int, int, int]],
    ) -> None:
        color_palette_provider = ColorPaletteProvider(default_palette)
        color_palette_provider.update(frozenset(default_palette.keys()))
        assert color_palette_provider.get_numeric() == expected_numeric

    @pytest.mark.parametrize(
        "otc_class,tls_class,expected",
        [
            (OtcClasses.CAR, Tls8plus1Classes.CAR, "#4da3ff"),
            (
                OtcClasses.CAR_WITH_TRAILER,
                Tls8plus1Classes.CAR_WITH_TRAILER,
                "#9cc9ff",
            ),
            (OtcClasses.MOTORCYCLIST, Tls8plus1Classes.MOTORCYCLIST, "#ff8a3d"),
            (OtcClasses.TRUCK, Tls8plus1Classes.TRUCK, "#ff5a5a"),
            (
                OtcClasses.TRUCK_WITH_TRAILER,
                Tls8plus1Classes.TRUCK_WITH_TRAILER,
                "#c084fc",
            ),
            (
                OtcClasses.TRUCK_WITH_SEMITRAILER,
                Tls8plus1Classes.TRUCK_WITH_SEMITRAILER,
                "#e879f9",
            ),
            (OtcClasses.BICYCLIST, Tls8plus1Classes.BICYCLIST, "#7ee081"),
            (OtcClasses.DELIVERY_VAN, Tls8plus1Classes.DELIVERY_VAN, "#ffd23f"),
            (OtcClasses.BUS, Tls8plus1Classes.BUS, "#14b8a6"),
            (OtcClasses.OTHER, Tls8plus1Classes.OTHER, "#7c8a99"),
        ],
    )
    def test_default_palette_shared_classes(
        self, otc_class: str, tls_class: str, expected: str
    ) -> None:
        assert DEFAULT_COLOR_PALETTE[otc_class] == expected
        assert DEFAULT_COLOR_PALETTE[tls_class] == expected

    @pytest.mark.parametrize(
        "otc_class,expected",
        [
            (OtcClasses.PEDESTRIAN, "#ff7eb6"),
            (OtcClasses.BICYCLIST_WITH_TRAILER, "#b5f0a8"),
            (OtcClasses.CARGO_BIKE_DRIVER, "#2fbf71"),
            (OtcClasses.SCOOTER_DRIVER, "#5ee0e0"),
            (OtcClasses.DELIVERY_VAN_WITH_TRAILER, "#ffe58a"),
            (OtcClasses.PRIVATE_VAN, "#a8b3bf"),
            (OtcClasses.PRIVATE_VAN_WITH_TRAILER, "#d0d7de"),
            (OtcClasses.TRAIN, "#c08a5a"),
        ],
    )
    def test_default_palette_otc_only_classes(
        self, otc_class: str, expected: str
    ) -> None:
        assert DEFAULT_COLOR_PALETTE[otc_class] == expected

    def test_default_palette_covers_all_classes(self) -> None:
        for classification in [*OtcClasses, *Tls8plus1Classes]:
            assert classification in DEFAULT_COLOR_PALETTE

    def test_default_palette_has_no_white_or_black(self) -> None:
        for color in DEFAULT_COLOR_PALETTE.values():
            assert mcolors.to_hex(color) not in ("#ffffff", "#000000")

    def test_default_palette_numeric_for_all_classes(self) -> None:
        provider = ColorPaletteProvider(DEFAULT_COLOR_PALETTE)
        provider.update(frozenset(DEFAULT_COLOR_PALETTE.keys()))
        numeric = provider.get_numeric()
        assert numeric.keys() == DEFAULT_COLOR_PALETTE.keys()
        assert numeric[OtcClasses.CAR] == (77, 163, 255)

    def test_generate_random_color(self) -> None:
        random_color = ColorPaletteProvider._generate_random_color()
        assert self._is_hex_color(random_color)

    @staticmethod
    def _is_hex_color(value: str) -> bool:
        import re

        hex_color_pattern = re.compile(r"^#([A-Fa-f0-9]{6}|[A-Fa-f0-9]{3})$")
        return bool(hex_color_pattern.match(value))


class TestTrackGeometryPlotter:
    @pytest.mark.parametrize(
        "data_frame,call_count",
        [
            (DataFrame(), 0),
            (
                DataFrame({"column_1": [0, 2, 3], "column_2": [4, 5, 6]}),
                1,
            ),
        ],
    )
    @patch(
        (
            "OTAnalytics.plugin_prototypes.track_visualization.track_viz."
            "TrackGeometryPlotter._plot_dataframe"
        )
    )
    def test_plot(
        self,
        mock_plot_dataframe: Mock,
        data_frame: DataFrame,
        call_count: int,
    ) -> None:
        data_provider = Mock(spec=PolarsTrackProvider)
        color_palette_provider = Mock(spec=ColorPaletteProvider)
        axes = Mock()

        data_provider.get_data.return_value = data_frame
        color_palette_provider.get.return_value = {"Class 1": "green", "Class 2": "red"}

        plotter = TrackGeometryPlotter(data_provider, color_palette_provider)

        plotter.plot(axes)
        assert mock_plot_dataframe.call_count == call_count


class TestStartEndPointPlotter:
    @pytest.mark.parametrize(
        "data_frame,call_count",
        [
            (DataFrame(), 0),
            (
                DataFrame({"column_1": [0, 2, 3], "column_2": [4, 5, 6]}),
                1,
            ),
        ],
    )
    @patch(
        (
            "OTAnalytics.plugin_prototypes.track_visualization.track_viz."
            "TrackStartEndPointPlotter._plot_dataframe"
        )
    )
    def test_plot(
        self,
        mock_plot_dataframe: Mock,
        data_frame: DataFrame,
        call_count: int,
    ) -> None:
        data_provider = Mock(spec=PolarsTrackProvider)
        data_provider.get_data.return_value = data_frame
        axes = Mock()

        color_palette_provider = Mock(spec=ColorPaletteProvider)
        color_palette_provider.get.return_value = {"Class 1": "green", "Class 2": "red"}

        plotter = TrackStartEndPointPlotter(data_provider, color_palette_provider)

        plotter.plot(axes)
        assert mock_plot_dataframe.call_count == call_count


class NotIterablePolarsTrackIdSet(PolarsTrackIdSet):
    """Fails if the ids are taken one by one instead of as polars Series."""

    def __iter__(self) -> Iterator[TrackId]:
        raise AssertionError("Track ids must not be iterated.")


class TestDataFrameProviderFilter:
    @pytest.fixture
    def filter_input(self) -> DataFrame:
        first_occurrence = datetime(2000, 1, 1, 1)
        second_occurrence = datetime(2000, 1, 1, 2)
        d = {
            track.TRACK_ID: ["1", "2"],
            track.OCCURRENCE: [first_occurrence, second_occurrence],
            "data": [1, 2],
        }
        return DataFrame(data=d)

    @pytest.fixture
    def filter_result(self) -> Mock:
        return Mock(spec=DataFrame)

    @pytest.fixture
    def data_provider(self, filter_input: DataFrame) -> Mock:
        provider = Mock(spec=PolarsDataFrameProvider)
        provider.get_data.return_value = filter_input
        return provider

    @pytest.fixture
    def filter_imp(self, filter_result: Mock) -> Mock:
        _filter = Mock(spec=Filter)
        _filter.apply.return_value = [filter_result]
        return _filter

    @pytest.fixture
    def filter_element(self, filter_imp: Mock) -> Mock:
        filter_element = Mock(spec=FilterElement)
        filter_element.build_filter.return_value = filter_imp
        return filter_element

    @pytest.fixture
    def observable_filter_element(self, filter_element: Mock) -> Mock:
        return observable(filter_element)

    @pytest.fixture
    def track_view_state(self, observable_filter_element: Mock) -> Mock:
        track_view_state = Mock(spec=TrackViewState)
        track_view_state.filter_element = observable_filter_element
        return track_view_state

    def test_filter_by_id(self, data_provider: Mock, filter_input: DataFrame) -> None:
        id_filter = Mock(spec=TrackIdProvider)
        track_id = Mock(spec=TrackId)
        track_id.id = "1"

        id_filter.get_ids.return_value = [track_id]

        filter_by_id = FilterById(data_provider, id_filter)
        result = filter_by_id.get_data()
        expected = filter_input.filter(pl.col(track.TRACK_ID) == "1")

        assert result.equals(expected)
        data_provider.get_data.assert_called_once()
        id_filter.get_ids.assert_called_once()

    def test_filter_by_id_with_polars_track_id_set(
        self, data_provider: Mock, filter_input: DataFrame
    ) -> None:
        id_filter = Mock(spec=TrackIdProvider)
        id_filter.get_ids.return_value = NotIterablePolarsTrackIdSet([TrackId("1")])

        result = FilterById(data_provider, id_filter).get_data()

        expected = filter_input.filter(pl.col(track.TRACK_ID) == "1")
        assert result.equals(expected)

    def test_filter_by_id_with_empty_polars_track_id_set(
        self, data_provider: Mock, filter_input: DataFrame
    ) -> None:
        id_filter = Mock(spec=TrackIdProvider)
        id_filter.get_ids.return_value = PolarsTrackIdSet()

        result = FilterById(data_provider, id_filter).get_data()

        assert result.is_empty()
        assert result.schema == filter_input.schema

    def test_filter_by_id_with_no_index_set(self, data_provider: Mock) -> None:
        data_provider.get_data.return_value = DataFrame({"classification": ["car"]})
        id_filter = Mock()
        filter_by_id = FilterById(data_provider, id_filter)
        with pytest.raises(ValueError):
            filter_by_id.get_data()

    def test_filter_by_classification(
        self,
        filter_input: DataFrame,
        data_provider: Mock,
        track_view_state: Mock,
        observable_filter_element: Mock,
        filter_element: Mock,
        filter_imp: Mock,
        filter_result: Mock,
    ) -> None:
        filter_builder = Mock(Spec=FilterBuilder)
        df_filter = FilterByClassification(
            data_provider, track_view_state, filter_builder
        )
        result = df_filter.get_data()
        assert result == filter_result

        filter_builder.set_classification_column.assert_called_once_with(
            TRACK_CLASSIFICATION
        )
        observable_filter_element.get.assert_called_once()
        filter_element.build_filter.assert_called_once_with(filter_builder)
        filter_imp.apply.assert_called_once_with([filter_input])

    def test_filter_by_occurrence(
        self,
        filter_input: DataFrame,
        data_provider: Mock,
        track_view_state: Mock,
        observable_filter_element: Mock,
        filter_element: Mock,
        filter_imp: Mock,
        filter_result: Mock,
    ) -> None:
        filter_builder = Mock(Spec=FilterBuilder)
        df_filter = FilterByOccurrence(data_provider, track_view_state, filter_builder)
        result = df_filter.get_data()
        assert result == filter_result

        filter_builder.set_occurrence_column.assert_called_once_with(OCCURRENCE)
        observable_filter_element.get.assert_called_once()
        filter_element.build_filter.assert_called_once_with(filter_builder)
        filter_imp.apply.assert_called_once_with([filter_input])


@dataclass(frozen=True)
class TrackRows:
    """Detections of a single track, one entry per detection."""

    track_id: str
    classification: str
    x: list[float]
    y: list[float]
    width: float
    height: float
    frames: list[int]
    videos: list[str]

    def __len__(self) -> int:
        return len(self.x)

    def points(self) -> list[list[float]]:
        return [[x, y] for x, y in zip(self.x, self.y)]

    def segments(self) -> list[list[list[float]]]:
        points = self.points()
        return [[start, end] for start, end in zip(points, points[1:])]


CAR = "car"
BICYCLE = "bicycle"
CAR_COLOR = "green"
BICYCLE_COLOR = "red"
VIDEO = "video"
OTHER_VIDEO = "other"
FIRST_FRAME = 1

CAR_TRACK = TrackRows(
    track_id="1",
    classification=CAR,
    x=[0.0, 1.0, 2.0],
    y=[0.0, 1.0, 2.0],
    width=2.0,
    height=4.0,
    frames=[FIRST_FRAME, 2, 3],
    videos=[VIDEO, VIDEO, VIDEO],
)
BICYCLE_TRACK = TrackRows(
    track_id="2",
    classification=BICYCLE,
    x=[10.0, 11.0],
    y=[20.0, 21.0],
    width=4.0,
    height=8.0,
    frames=[FIRST_FRAME, 2],
    videos=[VIDEO, OTHER_VIDEO],
)
TRACKS = [CAR_TRACK, BICYCLE_TRACK]


def create_tracks_dataframe() -> DataFrame:
    return DataFrame(
        {
            track.TRACK_ID: [t.track_id for t in TRACKS for _ in range(len(t))],
            track.TRACK_CLASSIFICATION: [
                t.classification for t in TRACKS for _ in range(len(t))
            ],
            track.X: [x for t in TRACKS for x in t.x],
            track.Y: [y for t in TRACKS for y in t.y],
            track.W: [t.width for t in TRACKS for _ in range(len(t))],
            track.H: [t.height for t in TRACKS for _ in range(len(t))],
            track.FRAME: [frame for t in TRACKS for frame in t.frames],
            track.VIDEO_NAME: [video for t in TRACKS for video in t.videos],
        }
    )


def create_data_provider(data: DataFrame) -> Mock:
    provider = Mock(spec=PolarsDataFrameProvider)
    provider.get_data.return_value = data
    return provider


def test_create_line_segments_connects_detections_within_tracks_only() -> None:
    segments = create_line_segments(create_tracks_dataframe())

    assert segments.tolist() == CAR_TRACK.segments() + BICYCLE_TRACK.segments()


class TestTrackStartEndPointPlotterPlotDataframe:
    def test_plot_first_and_last_detection_of_each_track(self) -> None:
        data = create_tracks_dataframe()
        color_palette_provider = Mock(spec=ColorPaletteProvider)
        color_palette_provider.get.return_value = {CAR: CAR_COLOR}
        axes = Mock()
        plotter = TrackStartEndPointPlotter(
            create_data_provider(data), color_palette_provider
        )

        plotter.plot(axes)

        start_call, end_call = axes.scatter.call_args_list
        assert start_call.args[0].tolist() == [t.x[0] for t in TRACKS]
        assert start_call.args[1].tolist() == [t.y[0] for t in TRACKS]
        assert start_call.kwargs["c"] == [CAR_COLOR, DEFAULT_COLOR]
        assert start_call.kwargs["marker"] == TRACK_START_SYMBOL
        assert end_call.args[0].tolist() == [t.x[-1] for t in TRACKS]
        assert end_call.args[1].tolist() == [t.y[-1] for t in TRACKS]
        assert end_call.kwargs["marker"] == TRACK_END_SYMBOL
        assert COLOR not in data.columns


class TestTrackPointPlotterPlotDataframe:
    def test_plot_points_per_classification(self) -> None:
        color_palette_provider = Mock(spec=ColorPaletteProvider)
        color_palette_provider.get.return_value = {
            CAR: CAR_COLOR,
            BICYCLE: BICYCLE_COLOR,
        }
        axes = Mock()
        plotter = TrackPointPlotter(
            create_data_provider(create_tracks_dataframe()), color_palette_provider
        )

        plotter.plot(axes)

        car_call, bicycle_call = axes.plot.call_args_list
        assert car_call.args[0].tolist() == CAR_TRACK.x
        assert car_call.kwargs["color"] == CAR_COLOR
        assert bicycle_call.args[1].tolist() == BICYCLE_TRACK.y
        assert bicycle_call.kwargs["color"] == BICYCLE_COLOR


class TestTrackGeometryPlotterPlotDataframe:
    def test_add_one_line_collection_per_classification(self) -> None:
        color_palette_provider = Mock(spec=ColorPaletteProvider)
        color_palette_provider.get.return_value = {
            CAR: CAR_COLOR,
            BICYCLE: BICYCLE_COLOR,
        }
        axes = Mock()
        plotter = TrackGeometryPlotter(
            create_data_provider(create_tracks_dataframe()),
            color_palette_provider,
        )

        plotter.plot(axes)

        labels = [
            call.args[0].get_label() for call in axes.add_collection.call_args_list
        ]
        assert labels == [CAR, BICYCLE]


class TestPolarsTracksOffsetProvider:
    def test_apply_offset(self) -> None:
        offset = RelativeOffsetCoordinate(0.5, 1)
        data = create_tracks_dataframe()
        track_view_state = TrackViewState()
        track_view_state.track_offset.set(offset)
        provider = PolarsTracksOffsetProvider(
            create_data_provider(data), track_view_state
        )

        result = provider.get_data()

        assert result.get_column(track.X).to_list() == [
            x + offset.x * t.width for t in TRACKS for x in t.x
        ]
        assert result.get_column(track.Y).to_list() == [
            y + offset.y * t.height for t in TRACKS for y in t.y
        ]
        assert data.get_column(track.X).to_list() == [x for t in TRACKS for x in t.x]


class TestFilterByVideoAndFrame:
    def test_filter_by_video(self) -> None:
        current_video = Mock()
        current_video.get_video.return_value = OTHER_VIDEO
        data_provider = create_data_provider(create_tracks_dataframe())

        result = FilterByVideo(data_provider, current_video).get_data()

        assert result.get_column(track.FRAME).to_list() == [
            frame
            for t in TRACKS
            for frame, video in zip(t.frames, t.videos)
            if video == OTHER_VIDEO
        ]

    def test_filter_by_frame(self) -> None:
        current_frame = Mock()
        current_frame.get_frame_number.return_value = FIRST_FRAME
        data_provider = create_data_provider(create_tracks_dataframe())

        result = FilterByFrame(data_provider, current_frame).get_data()

        assert result.get_column(track.TRACK_ID).to_list() == [
            t.track_id for t in TRACKS
        ]


class TestMatplotlibTrackPlotterFactory:
    """The matplotlib factory must build the plotters the builder built before."""

    ALPHA = 0.5
    LINEWIDTH = 1.5
    MARKERSIZE = 6
    MARKER = "x"

    def test_create_plotters(self) -> None:
        image_factory = Mock(spec=TrackImageFactory)
        factory = MatplotlibTrackPlotterFactory(image_factory, TrackViewState())
        data_provider = Mock(spec=PolarsDataFrameProvider)
        palette = Mock(spec=ColorPaletteProvider)

        geometry = factory.create_track_geometry_plotter(
            data_provider, palette, alpha=self.ALPHA
        )
        boxes = factory.create_track_bounding_box_plotter(
            data_provider, palette, alpha=self.ALPHA, linewidth=self.LINEWIDTH
        )
        points = factory.create_track_point_plotter(
            data_provider,
            palette,
            alpha=self.ALPHA,
            markersize=self.MARKERSIZE,
            marker=self.MARKER,
        )

        for plotter, implementation in [
            (geometry, TrackGeometryPlotter),
            (boxes, TrackBoundingBoxPlotter),
            (points, TrackPointPlotter),
        ]:
            assert isinstance(plotter, MatplotlibTrackPlotter)
            assert isinstance(plotter._plotter, implementation)
            assert plotter._track_image_factory is image_factory
