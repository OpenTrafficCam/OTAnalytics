from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from math import ceil
from typing import (
    Any,
    Callable,
    Generator,
    Iterable,
    Iterator,
    Optional,
    Sequence,
    cast,
)

import numpy
import polars as pl
import shapely
from more_itertools import batched
from polars.dataframe.group_by import GroupBy
from shapely.creation import prepare
from shapely.geometry.base import BaseGeometry
from shapely.vectorized import contains

from OTAnalytics.application.logger import logger
from OTAnalytics.domain import track
from OTAnalytics.domain.event import EventDataset
from OTAnalytics.domain.geometry import RelativeOffsetCoordinate
from OTAnalytics.domain.georeference import GeoreferenceMetadata
from OTAnalytics.domain.section import Section, SectionId
from OTAnalytics.domain.track import Detection, Track, TrackId, pack, unpack
from OTAnalytics.domain.track_dataset.track_dataset import (
    END_FRAME,
    END_GEO_X,
    END_GEO_Y,
    END_OCCURRENCE,
    END_VIDEO_NAME,
    END_X,
    END_Y,
    START_FRAME,
    START_GEO_X,
    START_GEO_Y,
    START_OCCURRENCE,
    START_VIDEO_NAME,
    START_X,
    START_Y,
    EmptyTrackIdSet,
    IncompatibleGeoreferenceMetadataError,
    IntersectionPointsDataset,
    TrackDataset,
    TrackDoesNotExistError,
    TrackIdSet,
    TrackSegmentDataset,
    common_georeference_metadata,
    is_open_window,
)
from OTAnalytics.domain.types import EventType
from OTAnalytics.plugin_datastore.polars_event_store import (
    INSIDE,
    PolarsEventDataset,
    create_area_events,
    create_scene_events,
)
from OTAnalytics.plugin_datastore.polars_track_id_set import PolarsTrackIdSet
from OTAnalytics.plugin_datastore.track_geometry_store.polars_geometry_store import (
    ROW_ID,
    PolarsTrackGeometryDataset,
)
from OTAnalytics.plugin_parser import ottrk_dataformat

RANK = "rank"
MINIMUM_DETECTIONS = 2
# A segment connects two consecutive detections of a track.
DETECTIONS_PER_SEGMENT = 2
OLD_TRACK_ID = "old_track_id"


class PolarsDetection(Detection):
    def __init__(self, track_id: str, row_data: dict, occurrence: datetime):
        self._track_id = track_id
        self._occurrence = occurrence
        self._data = row_data

    @property
    def classification(self) -> str:
        return self.__get_attribute(track.CLASSIFICATION)

    def __get_attribute(self, column: str) -> Any:
        return self._data[column]

    @property
    def confidence(self) -> float:
        return self.__get_attribute(track.CONFIDENCE)

    @property
    def x(self) -> float:
        return self.__get_attribute(track.X)

    @property
    def y(self) -> float:
        return self.__get_attribute(track.Y)

    @property
    def w(self) -> float:
        return self.__get_attribute(track.W)

    @property
    def h(self) -> float:
        return self.__get_attribute(track.H)

    @property
    def frame(self) -> int:
        frame_number = self.__get_attribute(track.FRAME)
        if isinstance(frame_number, numpy.int64):
            return frame_number.item()
        return frame_number

    @property
    def occurrence(self) -> datetime:
        return self._occurrence

    @property
    def interpolated_detection(self) -> bool:
        return self.__get_attribute(track.INTERPOLATED_DETECTION)

    @property
    def is_finished(self) -> bool:
        if ottrk_dataformat.FINISHED not in self._data:
            return False
        return bool(self.__get_attribute(ottrk_dataformat.FINISHED))

    @property
    def track_id(self) -> TrackId:
        return TrackId(self._track_id)

    @property
    def video_name(self) -> str:
        return self.__get_attribute(track.VIDEO_NAME)

    @property
    def input_file(self) -> str:
        return self.__get_attribute(track.INPUT_FILE)

    @property
    def geo_x(self) -> float | None:
        return self._data.get(track.GEO_X)

    @property
    def geo_y(self) -> float | None:
        return self._data.get(track.GEO_Y)

    def __eq__(self, other: Any) -> bool:
        if not isinstance(other, PolarsDetection):
            return False
        return (
            self._track_id == other._track_id
            and self._occurrence == other._occurrence
            and self._data == other._data
        )

    def __hash__(self) -> int:
        return hash((self._track_id, self._occurrence))

    def __str__(self) -> str:
        return (
            f"PolarsDetection(track_id={self._track_id}, "
            f"occurrence={self._occurrence}, "
            f"x={self.x}, y={self.y})"
        )

    def __repr__(self) -> str:
        return str(self)


@dataclass
class PolarsTrack(Track):
    _id: str
    _data: pl.DataFrame

    @property
    def id(self) -> TrackId:
        return TrackId(self._id)

    @property
    def original_id(self) -> TrackId:
        return TrackId(self._data.get_column(track.ORIGINAL_TRACK_ID)[0])

    @property
    def classification(self) -> str:
        return self._data.get_column(track.TRACK_CLASSIFICATION)[0]

    @property
    def detections(self) -> list[Detection]:
        detections: list[Detection] = []
        for row in self._data.to_dicts():
            occurrence = row[track.OCCURRENCE]
            detections.append(PolarsDetection(self._id, row, occurrence))
        return detections

    def get_detection(self, index: int) -> Detection:
        row = self._data.row(index, named=True)
        occurrence = row[track.OCCURRENCE]
        return PolarsDetection(self._id, row, occurrence)

    @property
    def first_detection(self) -> Detection:
        row = self._data.row(0, named=True)
        occurrence = row[track.OCCURRENCE]
        return PolarsDetection(self._id, row, occurrence)

    @property
    def last_detection(self) -> Detection:
        row = self._data.row(-1, named=True)
        occurrence = row[track.OCCURRENCE]
        return PolarsDetection(self._id, row, occurrence)


class PolarsTrackClassificationCalculator(ABC):
    @abstractmethod
    def calculate(self, detections: pl.DataFrame) -> pl.DataFrame:
        raise NotImplementedError


class PolarsByMaxConfidence(PolarsTrackClassificationCalculator):
    def calculate(self, detections: pl.DataFrame) -> pl.DataFrame:
        if detections.is_empty():
            return pl.DataFrame()

        # Group by track_id and classification, sum confidence, then get max per track
        classifications = (
            detections.select([track.TRACK_ID, track.CLASSIFICATION, track.CONFIDENCE])
            .group_by([track.TRACK_ID, track.CLASSIFICATION])
            .agg(pl.col(track.CONFIDENCE).sum())
            .sort(track.CONFIDENCE)
            .group_by(track.TRACK_ID)
            .last()
            .rename({track.CLASSIFICATION: track.TRACK_CLASSIFICATION})
            .select([track.TRACK_ID, track.TRACK_CLASSIFICATION])
        )
        return classifications


COLUMNS = [
    track.CLASSIFICATION,
    track.CONFIDENCE,
    track.X,
    track.Y,
    track.W,
    track.H,
    track.FRAME,
    track.OCCURRENCE,
    track.INTERPOLATED_DETECTION,
    ottrk_dataformat.FIRST,
    ottrk_dataformat.FINISHED,
    track.VIDEO_NAME,
    track.INPUT_FILE,
    track.TRACK_ID,
    track.TRACK_CLASSIFICATION,
    track.ORIGINAL_TRACK_ID,
]
GEO_COLUMNS = [track.GEO_X, track.GEO_Y]
DEFAULT_CLASSIFICATOR = PolarsByMaxConfidence()
INDEX_NAMES = [track.TRACK_ID, track.OCCURRENCE]
LEVEL_TRACK_ID = track.TRACK_ID
LEVEL_OCCURRENCE = track.OCCURRENCE
CUT_INDICES = "CUT_INDICES"
TRACK_LENGTH = "TRACK_LENGTH"


class PolarsTrackSegmentDataset(TrackSegmentDataset):
    def __init__(self, segments: pl.DataFrame) -> None:
        self._segments = segments

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, PolarsTrackSegmentDataset):
            return self._segments.equals(other._segments)
        return False

    def __hash__(self) -> int:
        return hash(str(self._segments))

    def __repr__(self) -> str:
        return repr(self._segments)

    def __str__(self) -> str:
        return repr(self._segments)

    def apply(self, consumer: Callable[[dict], None]) -> None:
        for row in self._segments.to_dicts():
            # Filter out None values to match pandas behavior
            filtered_row = {k: v for k, v in row.items() if v is not None}
            consumer(filtered_row)


class PolarsDataFrameProvider(ABC):
    @abstractmethod
    def get_data(self) -> pl.DataFrame:
        pass


def drop_row_id(df: pl.DataFrame) -> pl.DataFrame:
    return df.drop(ROW_ID, strict=False)


def concat_track_dataframes(frames: Sequence[pl.DataFrame]) -> pl.DataFrame:
    """Concatenate the detections of several DataFrames into one.

    Keeps only the track columns, in a common order. The geo columns are kept if
    any DataFrame has them, and filled with nulls where they are missing. Empty
    DataFrames are skipped: they may lack columns, e.g. the file of a quiet
    recording.

    Args:
        frames (Sequence[pl.DataFrame]): detections.

    Returns:
        pl.DataFrame: the detections of all DataFrames, without row ids. An empty
            DataFrame with the track columns if no DataFrame holds detections.
    """
    frames = [frame for frame in frames if not frame.is_empty()]
    if not frames:
        return drop_row_id(create_empty_dataframe())
    any_has_geo = any(
        all(column in frame.columns for column in GEO_COLUMNS) for frame in frames
    )
    columns = COLUMNS + GEO_COLUMNS if any_has_geo else COLUMNS

    def prepare(frame: pl.DataFrame) -> pl.DataFrame:
        frame = drop_row_id(frame)
        if any_has_geo:
            missing = [column for column in GEO_COLUMNS if column not in frame.columns]
            frame = frame.with_columns(
                pl.lit(None, dtype=pl.Float64).alias(column) for column in missing
            )
        return frame.select(columns)

    return pl.concat([prepare(frame) for frame in frames])


POLARS_TRACK_GEOMETRY_FACTORY = Callable[
    [TrackDataset, RelativeOffsetCoordinate], PolarsTrackGeometryDataset
]


class PolarsTrackDataset(TrackDataset, PolarsDataFrameProvider):
    """High-performance TrackDataset implementation using Polars for vectorized
    operations.

    This implementation leverages Polars DataFrames to provide significant performance
    improvements for large-scale track data processing through vectorized operations.

    Key features:
    - Vectorized intersection calculations
    - Efficient memory usage through lazy evaluation
    - Optimized filtering and aggregation operations

    Note:
        This implementation may have different performance characteristics
        compared to other TrackDataset implementations, particularly for
        small datasets where setup overhead may outweigh benefits.
    """

    @property
    def track_ids(self) -> TrackIdSet:
        if self._dataset.is_empty():
            return PolarsTrackIdSet()
        unique_track_ids = self._dataset.get_column(track.TRACK_ID).unique()
        return PolarsTrackIdSet(unique_track_ids)

    @property
    def first_occurrence(self) -> datetime | None:
        if self._dataset.is_empty():
            return None
        return cast(datetime, self._dataset.get_column(track.OCCURRENCE).min())

    @property
    def last_occurrence(self) -> datetime | None:
        if self._dataset.is_empty():
            return None
        return cast(datetime, self._dataset.get_column(track.OCCURRENCE).max())

    @property
    def classifications(self) -> frozenset[str]:
        if self._dataset.is_empty():
            return frozenset()
        return frozenset(self._dataset.get_column(track.TRACK_CLASSIFICATION).unique())

    @property
    def empty(self) -> bool:
        return self._dataset.is_empty()

    @property
    def track_geometry_factory(self) -> POLARS_TRACK_GEOMETRY_FACTORY:
        return self._track_geometry_factory

    @property
    def calculator(self) -> PolarsTrackClassificationCalculator:
        return self._calculator

    @property
    def georeference_metadata(self) -> GeoreferenceMetadata | None:
        """Geo-referencing metadata, or None if not georeferenced."""
        return self._georeference_metadata

    def with_georeference_metadata(
        self, metadata: GeoreferenceMetadata | None
    ) -> "PolarsTrackDataset":
        """Return a new dataset with the given GeoreferenceMetadata attached.

        Args:
            metadata: Geo-referencing metadata for BEV pixel → UTM coordinate
                conversion.

        Returns:
            A new PolarsTrackDataset with the metadata attached.
        """
        return PolarsTrackDataset(
            track_geometry_factory=self._track_geometry_factory,
            dataset=self._dataset,
            geometry_datasets=self._geometry_datasets,
            calculator=self._calculator,
            georeference_metadata=metadata,
        )

    def __init__(
        self,
        track_geometry_factory: POLARS_TRACK_GEOMETRY_FACTORY,
        dataset: pl.DataFrame | None = None,
        geometry_datasets: (
            dict[RelativeOffsetCoordinate, PolarsTrackGeometryDataset] | None
        ) = None,
        calculator: PolarsTrackClassificationCalculator = DEFAULT_CLASSIFICATOR,
        georeference_metadata: GeoreferenceMetadata | None = None,
    ):
        if dataset is not None:
            self._dataset: pl.DataFrame = dataset
        else:
            self._dataset = create_empty_dataframe()

        self._calculator = calculator
        self._track_geometry_factory = track_geometry_factory
        if geometry_datasets is None:
            self._geometry_datasets = dict[
                RelativeOffsetCoordinate, PolarsTrackGeometryDataset
            ]()
        else:
            self._geometry_datasets = geometry_datasets
        self._georeference_metadata = georeference_metadata

    def __iter__(self) -> Iterator[Track]:
        yield from self.as_generator()

    def as_generator(self) -> Generator[Track, None, None]:
        track_ids = self._dataset.get_column(LEVEL_TRACK_ID).unique()
        for track_id in track_ids:
            yield self._create_track_flyweight(track_id)

    @staticmethod
    def from_list(
        tracks: list[Track],
        track_geometry_factory: POLARS_TRACK_GEOMETRY_FACTORY,
        calculator: PolarsTrackClassificationCalculator = DEFAULT_CLASSIFICATOR,
    ) -> "PolarsTrackDataset":
        return PolarsTrackDataset.from_dataframe(
            _convert_tracks(tracks),
            track_geometry_factory,
            calculator=calculator,
        )

    @staticmethod
    def from_dataframe(
        tracks: pl.DataFrame,
        track_geometry_factory: POLARS_TRACK_GEOMETRY_FACTORY,
        geometry_dataset: (
            dict[RelativeOffsetCoordinate, PolarsTrackGeometryDataset] | None
        ) = None,
        calculator: PolarsTrackClassificationCalculator = DEFAULT_CLASSIFICATOR,
        georeference_metadata: GeoreferenceMetadata | None = None,
    ) -> "PolarsTrackDataset":
        if tracks.is_empty():
            return PolarsTrackDataset(
                track_geometry_factory,
                calculator=calculator,
                georeference_metadata=georeference_metadata,
            )
        tracks = (
            tracks.drop(ROW_ID, strict=False)
            .sort(by=[track.TRACK_ID, track.OCCURRENCE, track.VIDEO_NAME, track.FRAME])
            .with_row_index(ROW_ID)
        )
        result = _assign_track_classification(tracks, calculator)
        return PolarsTrackDataset(
            track_geometry_factory,
            result,
            geometry_datasets=geometry_dataset,
            georeference_metadata=georeference_metadata,
        )

    @classmethod
    def merge_all(
        cls,
        datasets: Sequence["PolarsTrackDataset"],
    ) -> "PolarsTrackDataset":
        if not datasets:
            raise ValueError("No datasets to merge")

        first_dataset = datasets[0]
        expected_metadata = common_georeference_metadata(
            [ds.georeference_metadata for ds in datasets]
        )

        factory = first_dataset.track_geometry_factory
        calculator = first_dataset.calculator

        non_empty = [ds for ds in datasets if not ds.get_data().is_empty()]
        if not non_empty:
            return cls(
                factory,
                calculator=calculator,
                georeference_metadata=expected_metadata,
            )

        return cls.from_dataframe(
            concat_track_dataframes([ds.get_data() for ds in non_empty]),
            factory,
            calculator=calculator,
            georeference_metadata=expected_metadata,
        )

    def add_all(self, other: Iterable[Track]) -> "PolarsTrackDataset":
        """Add all tracks from `other` to this dataset.

        Args:
            other: A `PolarsTrackDataset` (with or without georeference metadata),
                or any `Iterable[Track]` of raw tracks (treated as having no
                metadata).

        Returns:
            A new `PolarsTrackDataset` containing the merged tracks. When current
            is empty, the result inherits any metadata carried by `other`.
            Otherwise the current dataset's metadata is preserved.

        Raises:
            IncompatibleGeoreferenceMetadataError: when current is non-empty and
                the metadata carried by `other` (or its absence) does not match
                the current dataset's metadata. Passing a non-`PolarsTrackDataset`
                iterable into a metadata-bearing current dataset triggers this
                because raw tracks are treated as having no metadata.
        """
        new_tracks = self.__get_tracks(other)
        if new_tracks.is_empty():
            return self

        incoming_metadata = (
            other.georeference_metadata
            if isinstance(other, PolarsTrackDataset)
            else None
        )

        if self._dataset.is_empty():
            if self._is_built_alike(other):
                return cast(PolarsTrackDataset, other)
            return PolarsTrackDataset.from_dataframe(
                new_tracks,
                self.track_geometry_factory,
                calculator=self.calculator,
                georeference_metadata=incoming_metadata,
            )

        if self._georeference_metadata != incoming_metadata:
            raise IncompatibleGeoreferenceMetadataError(
                "Cannot merge dataset with georeference metadata "
                f"{incoming_metadata!r} into dataset with georeference metadata "
                f"{self._georeference_metadata!r}"
            )

        # Ensure new_tracks has track classification before concatenating
        new_tracks_with_classification = _assign_track_classification(
            new_tracks, self.calculator
        )

        # Get all tracks (existing + new) and assign classification.
        # Null-pad geo columns when either side carries them.
        geo_cols = [
            c
            for c in GEO_COLUMNS
            if c in self._dataset.columns or c in new_tracks_with_classification.columns
        ]
        existing_df = drop_row_id(self._dataset)
        incoming_df = drop_row_id(new_tracks_with_classification)
        for col in geo_cols:
            if col not in existing_df.columns:
                existing_df = existing_df.with_columns(
                    pl.lit(None, dtype=pl.Float64).alias(col)
                )
            if col not in incoming_df.columns:
                incoming_df = incoming_df.with_columns(
                    pl.lit(None, dtype=pl.Float64).alias(col)
                )
        selected_columns = COLUMNS + geo_cols
        combined_tracks = pl.concat(
            [
                existing_df.select(selected_columns),
                incoming_df.select(selected_columns),
            ]
        ).sort(INDEX_NAMES)

        # Re-assign track classification to the combined dataset
        updated_dataset = _assign_track_classification(combined_tracks, self.calculator)

        updated_geometry_dataset = self._add_to_geometry_dataset(
            PolarsTrackDataset.from_dataframe(
                updated_dataset,
                self.track_geometry_factory,
                georeference_metadata=self._georeference_metadata,
            )
        )

        return PolarsTrackDataset.from_dataframe(
            updated_dataset,
            self.track_geometry_factory,
            updated_geometry_dataset,
            georeference_metadata=self._georeference_metadata,
        )

    def _is_built_alike(self, other: Iterable[Track]) -> bool:
        """Whether `other` is a dataset as this one would build it from its data.

        Such a dataset is sorted and classified already and can be used as it is,
        e.g. the dataset of freshly parsed track files.
        """
        return (
            isinstance(other, PolarsTrackDataset)
            and other.track_geometry_factory == self.track_geometry_factory
            and type(other.calculator) is type(self.calculator)
        )

    def __get_tracks(self, other: Iterable[Track]) -> pl.DataFrame:
        if isinstance(other, PolarsDataFrameProvider):
            return other.get_data()
        else:
            return _convert_tracks(other)

    def get_for(self, id: TrackId) -> Optional[Track]:
        track_data = self._dataset.filter(pl.col(LEVEL_TRACK_ID) == unpack(id))
        if track_data.is_empty():
            return None
        return self._create_track_flyweight(unpack(id))

    def clear(self) -> "PolarsTrackDataset":
        return PolarsTrackDataset(self.track_geometry_factory)

    def split_finished(self) -> tuple[TrackDataset, TrackDataset]:
        empty = PolarsTrackDataset(
            self.track_geometry_factory,
            calculator=self.calculator,
            georeference_metadata=self._georeference_metadata,
        )
        if self._dataset.is_empty():
            return empty, empty
        if ottrk_dataformat.FINISHED not in self._dataset.columns:
            return self, empty

        finished_ids = (
            self._dataset.filter(
                pl.col(ottrk_dataformat.FINISHED).fill_null(False).eq(True)
            )
            .get_column(LEVEL_TRACK_ID)
            .unique()
            .to_list()
        )
        if not finished_ids:
            return empty, self

        all_ids = self._dataset.get_column(LEVEL_TRACK_ID).unique().to_list()
        finished_id_set = set(finished_ids)
        remaining_ids = [
            track_id for track_id in all_ids if track_id not in finished_id_set
        ]

        finished_dataset = self._subset_by_ids(finished_ids)
        remaining_dataset = self._subset_by_ids(remaining_ids)
        return finished_dataset, remaining_dataset

    def track_ids_ending_before(self, date: datetime) -> TrackIdSet:
        if self._dataset.is_empty():
            return PolarsTrackIdSet()
        stale = (
            self._dataset.group_by(LEVEL_TRACK_ID)
            .agg(pl.col(track.OCCURRENCE).max().alias("_last_occurrence"))
            .filter(pl.col("_last_occurrence") < date)
            .get_column(LEVEL_TRACK_ID)
        )
        return PolarsTrackIdSet(stale)

    def track_ids_overlapping(
        self,
        start: datetime | None,
        end: datetime | None,
        track_ids: TrackIdSet | None = None,
    ) -> TrackIdSet:
        data = self._dataset
        if track_ids is not None:
            data = data.filter(
                pl.col(LEVEL_TRACK_ID).is_in(
                    pl.Series(self.__to_raw_ids(track_ids), dtype=pl.String).implode()
                )
            )
        if data.is_empty():
            return PolarsTrackIdSet()
        if is_open_window(start, end):
            return PolarsTrackIdSet(data.get_column(LEVEL_TRACK_ID).unique())
        # Same bounds as overlaps_window, evaluated per track on its detections.
        overlapping = pl.lit(True)
        if end is not None:
            overlapping = overlapping & (pl.col(track.OCCURRENCE).min() <= end)
        if start is not None:
            overlapping = overlapping & (pl.col(track.OCCURRENCE).max() >= start)
        ids = (
            data.group_by(LEVEL_TRACK_ID)
            .agg(overlapping.alias("_overlapping"))
            .filter(pl.col("_overlapping"))
            .get_column(LEVEL_TRACK_ID)
        )
        return PolarsTrackIdSet(ids)

    def _create_track_flyweight(self, track_id: str) -> Track:
        """Create a Track flyweight object for the given track_id."""
        track_data = self._dataset.filter(pl.col(LEVEL_TRACK_ID) == track_id)
        return PolarsTrack(track_id, track_data)

    def remove(self, track_id: TrackId) -> "PolarsTrackDataset":
        filtered_data = self._dataset.filter(pl.col(LEVEL_TRACK_ID) != unpack(track_id))
        return PolarsTrackDataset(
            self.track_geometry_factory,
            filtered_data,
            self._geometry_datasets,
            self.calculator,
            georeference_metadata=self._georeference_metadata,
        )

    def remove_multiple(self, track_ids: TrackIdSet) -> "PolarsTrackDataset":
        track_id_strings = self.__to_raw_ids(track_ids)
        filtered_data = self._dataset.filter(
            ~pl.col(LEVEL_TRACK_ID).is_in(track_id_strings)
        )
        return PolarsTrackDataset(
            self.track_geometry_factory,
            filtered_data,
            self._geometry_datasets,
            self.calculator,
            georeference_metadata=self._georeference_metadata,
        )

    def __to_raw_ids(self, track_ids: TrackIdSet) -> pl.Series | list:
        if isinstance(track_ids, PolarsTrackIdSet):
            return track_ids._series
        return [unpack(track_id) for track_id in track_ids]

    def as_list(self) -> list[Track]:
        return list(self.as_generator())

    def get_data(self) -> pl.DataFrame:
        return self._dataset

    def __len__(self) -> int:
        return self._dataset.get_column(LEVEL_TRACK_ID).n_unique()

    def intersecting_tracks(
        self, sections: list[Section], offset: RelativeOffsetCoordinate
    ) -> TrackIdSet:
        """Return a set of tracks intersecting a set of sections.

        This implementation uses Polars-based vectorized geometry operations for
        improved performance on large track datasets.

        Args:
            sections (list[Section]): the list of sections to intersect.
            offset (RelativeOffsetCoordinate): the offset to be applied to the tracks.

        Returns:
            TrackIdSet: the track ids intersecting the given sections.

        Performance:
            O(n*m) where n is number of tracks and m is number of sections,
            but with vectorized operations for significant speedup on large datasets.
        """
        geometry_dataset = self._get_geometry_dataset_for(offset)
        return geometry_dataset.intersecting_tracks(sections)

    def _get_geometry_dataset_for(
        self, offset: RelativeOffsetCoordinate
    ) -> PolarsTrackGeometryDataset:
        """Retrieves track geometries for given offset.

        If offset does not exist, a new TrackGeometryDataset with the applied offset
        will be created and saved.

        Args:
            offset (RelativeOffsetCoordinate): the offset to retrieve track geometries
                for.

        Returns:
            TrackGeometryDataset: the track geometry dataset with the given offset
                applied.
        """
        if (geometry_dataset := self._geometry_datasets.get(offset, None)) is None:
            geometry_dataset = self.track_geometry_factory(self, offset)
            self._geometry_datasets[offset] = geometry_dataset
        return geometry_dataset

    def intersection_points(
        self, sections: list[Section], offset: RelativeOffsetCoordinate
    ) -> IntersectionPointsDataset:
        geometry_dataset = self._get_geometry_dataset_for(offset)
        return geometry_dataset.wrap_intersection_points(
            sections, self._georeference_metadata
        )

    def ids_inside(self, sections: list[Section]) -> TrackIdSet:
        result: TrackIdSet = PolarsTrackIdSet()
        for _section in sections:
            contains_masks = self.__calculate_contains_by_section_mask(_section)
            result = result.union(
                PolarsTrackIdSet(
                    self._dataset.filter(contains_masks)
                    .select(pl.col(track.TRACK_ID))
                    .unique()
                    .to_series()
                )
            )
        return result

    def area_events(
        self, sections: list[Section], offset: RelativeOffsetCoordinate
    ) -> EventDataset:
        events: EventDataset = PolarsEventDataset()
        if self._dataset.is_empty():
            return events
        for _section in sections:
            inside = self.__calculate_contains_by_section_mask(_section)
            if not inside.any():
                continue
            detections = self._dataset.with_columns(pl.Series(INSIDE, inside))
            events = events.add_all(
                PolarsEventDataset(create_area_events(detections, _section.id, offset))
            )
        return events

    def __calculate_contains_by_section_mask(self, section: Section) -> numpy.ndarray:
        section_geom = area_section_to_shapely(section)
        offset = section.get_offset(EventType.SECTION_ENTER)
        x_coords = (
            self._dataset[track.X] + offset.x * self._dataset[track.W]
        ).to_numpy()
        y_coords = (
            self._dataset[track.Y] + offset.y * self._dataset[track.H]
        ).to_numpy()
        return contains(section_geom, x_coords, y_coords)

    def contained_by_sections(
        self, sections: list[Section], offset: RelativeOffsetCoordinate
    ) -> dict[TrackId, list[tuple[SectionId, list[bool]]]]:
        contains_result: dict[TrackId, list[tuple[SectionId, list[bool]]]] = (
            defaultdict(list)
        )
        for _section in sections:
            contains_masks = self.__calculate_contains_by_section_mask(_section)
            if any(contains_masks):
                temp = (
                    self._dataset.with_columns(
                        pl.Series("contains_mask", contains_masks)
                    )
                    .group_by(pl.col(track.TRACK_ID))
                    .agg(pl.col("contains_mask").alias("grouped"))
                )
                for track_id, contains_mask in temp.iter_rows():
                    contains_result[pack(track_id)].append((_section.id, contains_mask))
        return contains_result

    def _add_to_geometry_dataset(self, dataset: "PolarsTrackDataset") -> dict:
        """Add to geometry dataset - placeholder implementation."""
        return self._geometry_datasets

    def calculate_geometries_for(
        self, offsets: Iterable[RelativeOffsetCoordinate]
    ) -> None:
        for offset in offsets:
            if offset not in self._geometry_datasets.keys():
                self._geometry_datasets[offset] = self._get_geometry_dataset_for(offset)

    def get_first_segments(self) -> TrackSegmentDataset:
        return PolarsTrackSegmentDataset(self.__first_segments())

    def get_last_segments(self) -> TrackSegmentDataset:
        return PolarsTrackSegmentDataset(self.__last_segments())

    def scene_events(self) -> EventDataset:
        return PolarsEventDataset(
            pl.concat(
                [
                    create_scene_events(self.__first_segments(), EventType.ENTER_SCENE),
                    create_scene_events(self.__last_segments(), EventType.LEAVE_SCENE),
                ],
                how="diagonal_relaxed",
            )
        )

    def __first_segments(self) -> pl.DataFrame:
        segments = self.__create_segments(
            self.__detections_by_track().head(DETECTIONS_PER_SEGMENT)
        )
        if segments.is_empty():
            return segments
        return segments.group_by(LEVEL_TRACK_ID, maintain_order=True).first()

    def __last_segments(self) -> pl.DataFrame:
        segments = self.__create_segments(
            self.__detections_by_track().tail(DETECTIONS_PER_SEGMENT)
        )
        if segments.is_empty():
            return segments
        return segments.group_by(LEVEL_TRACK_ID, maintain_order=True).last()

    def __detections_by_track(self) -> GroupBy:
        """Group the detections by track, ordered by occurrence within each track."""
        return self._dataset.sort([LEVEL_TRACK_ID, LEVEL_OCCURRENCE]).group_by(
            LEVEL_TRACK_ID, maintain_order=True
        )

    def __create_segments(self, detections: pl.DataFrame) -> pl.DataFrame:
        """Create track segments from the given detections of this dataset."""
        if detections.is_empty():
            schema = {
                track.TRACK_ID: pl.Utf8,
                track.OCCURRENCE: pl.Datetime,
                track.TRACK_CLASSIFICATION: pl.Utf8,
                START_X: pl.Float64,
                START_Y: pl.Float64,
                START_OCCURRENCE: pl.Datetime,
                START_FRAME: pl.Int64,
                START_VIDEO_NAME: pl.Utf8,
                END_X: pl.Float64,
                END_Y: pl.Float64,
                END_OCCURRENCE: pl.Datetime,
                END_FRAME: pl.Int64,
                END_VIDEO_NAME: pl.Utf8,
            }
            return pl.DataFrame(schema=schema)

        data = detections.sort([LEVEL_TRACK_ID, LEVEL_OCCURRENCE])
        has_geo = track.GEO_X in data.columns and track.GEO_Y in data.columns

        geo_start_columns = (
            [
                pl.col(track.GEO_X).shift(1).over(LEVEL_TRACK_ID).alias(START_GEO_X),
                pl.col(track.GEO_Y).shift(1).over(LEVEL_TRACK_ID).alias(START_GEO_Y),
            ]
            if has_geo
            else []
        )
        geo_rename = {track.GEO_X: END_GEO_X, track.GEO_Y: END_GEO_Y} if has_geo else {}
        geo_select = [END_GEO_X, END_GEO_Y, START_GEO_X, START_GEO_Y] if has_geo else []

        segments = (
            data.with_columns(
                [
                    pl.col(track.X).shift(1).over(LEVEL_TRACK_ID).alias(START_X),
                    pl.col(track.Y).shift(1).over(LEVEL_TRACK_ID).alias(START_Y),
                    pl.col(track.OCCURRENCE)
                    .shift(1)
                    .over(LEVEL_TRACK_ID)
                    .alias(START_OCCURRENCE),
                    pl.col(track.FRAME)
                    .shift(1)
                    .over(LEVEL_TRACK_ID)
                    .alias(START_FRAME),
                    pl.col(track.VIDEO_NAME)
                    .shift(1)
                    .over(LEVEL_TRACK_ID)
                    .alias(START_VIDEO_NAME),
                    *geo_start_columns,
                ]
            )
            .drop_nulls(
                subset=[
                    START_X,
                    START_Y,
                    START_OCCURRENCE,
                    START_FRAME,
                    START_VIDEO_NAME,
                ]
                # start_geo_x/y are produced by the same shift(1) pattern and
                # are therefore null on the same first-detection rows dropped here.
            )
            .rename(
                {
                    track.X: END_X,
                    track.Y: END_Y,
                    track.OCCURRENCE: END_OCCURRENCE,
                    track.FRAME: END_FRAME,
                    track.VIDEO_NAME: END_VIDEO_NAME,
                    **geo_rename,
                }
            )
            .select(
                [
                    track.TRACK_ID,
                    track.TRACK_CLASSIFICATION,
                    START_X,
                    START_Y,
                    START_OCCURRENCE,
                    START_FRAME,
                    START_VIDEO_NAME,
                    END_X,
                    END_Y,
                    END_OCCURRENCE,
                    END_FRAME,
                    END_VIDEO_NAME,
                    *geo_select,
                ]
            )
        )
        return segments

    def cut_with_section(
        self, section: Section, offset: RelativeOffsetCoordinate
    ) -> tuple["PolarsTrackDataset", TrackIdSet]:
        if len(self) == 0:
            logger().info("No tracks to cut")
            return self, EmptyTrackIdSet()

        geometry_dataset = self._get_geometry_dataset_for(offset)
        new_track_ids = geometry_dataset.track_ids_after_cut(section)
        original_track_ids = PolarsTrackIdSet(
            self._dataset.get_column(track.TRACK_ID).unique()
        )
        old_track_ids = self._dataset.rename({track.TRACK_ID: OLD_TRACK_ID})

        result = old_track_ids.join(new_track_ids, on=ROW_ID, how="left")

        # Keep existing track IDs for rows without a segment match
        # (single detection track)
        result = result.with_columns(
            pl.coalesce([pl.col(track.TRACK_ID), pl.col(OLD_TRACK_ID)]).alias(
                track.TRACK_ID
            )
        ).drop(OLD_TRACK_ID)
        return (
            PolarsTrackDataset.from_dataframe(
                result,
                self.track_geometry_factory,
                calculator=self.calculator,
                georeference_metadata=self._georeference_metadata,
            ),
            original_track_ids,
        )

    def filter_by_min_detection_length(self, length: int) -> TrackDataset:
        if self._dataset.is_empty():
            return self

        detection_counts = self._dataset.group_by(LEVEL_TRACK_ID).agg(
            pl.len().alias("count")
        )

        valid_track_ids = (
            detection_counts.filter(pl.col("count") >= length)
            .get_column(LEVEL_TRACK_ID)
            .to_list()
        )

        filtered_dataset = self._dataset.filter(
            pl.col(LEVEL_TRACK_ID).is_in(valid_track_ids)
        )

        return PolarsTrackDataset(
            self.track_geometry_factory,
            filtered_dataset,
            calculator=self.calculator,
            georeference_metadata=self._georeference_metadata,
        )

    def get_max_confidences_for(self, track_ids: TrackIdSet) -> dict[str, float]:
        if not track_ids or self._dataset.is_empty():
            return {}

        try:
            track_id_strings = [unpack(track_id) for track_id in track_ids]
            result = (
                self._dataset.filter(pl.col(LEVEL_TRACK_ID).is_in(track_id_strings))
                .group_by(LEVEL_TRACK_ID)
                .agg(pl.col(track.CONFIDENCE).max())
            )

            if result.is_empty():
                raise TrackDoesNotExistError(
                    "Some tracks do not exist in dataset with given id"
                )

            return dict(
                zip(
                    result.get_column(LEVEL_TRACK_ID).to_list(),
                    result.get_column(track.CONFIDENCE).to_list(),
                )
            )
        except Exception as cause:
            raise TrackDoesNotExistError(
                "Some tracks do not exist in dataset with given id"
            ) from cause

    def revert_cuts_for(
        self, original_track_ids: TrackIdSet
    ) -> tuple["PolarsTrackDataset", TrackIdSet, TrackIdSet]:
        if self._dataset.is_empty():
            return self, EmptyTrackIdSet(), EmptyTrackIdSet()

        ids_to_revert = self._get_existing_track_ids(original_track_ids)
        if not ids_to_revert:
            return self, EmptyTrackIdSet(), EmptyTrackIdSet()

        # Revert track IDs back to original IDs
        ids_to_revert_strings = [unpack(track_id) for track_id in ids_to_revert]
        result = self._dataset.with_columns(
            pl.when(pl.col(LEVEL_TRACK_ID).is_in(ids_to_revert_strings))
            .then(pl.col(track.ORIGINAL_TRACK_ID))
            .otherwise(pl.col(LEVEL_TRACK_ID))
            .alias(LEVEL_TRACK_ID)
        )

        return (
            PolarsTrackDataset.from_dataframe(
                result,
                self.track_geometry_factory,
                geometry_dataset=self._geometry_datasets,
                calculator=self.calculator,
                georeference_metadata=self._georeference_metadata,
            ),
            ids_to_revert,
            ids_to_revert,
        )

    def _get_existing_track_ids(self, track_ids: TrackIdSet) -> TrackIdSet:
        if self._dataset.is_empty():
            return EmptyTrackIdSet()

        converted_ids = [unpack(track_id) for track_id in track_ids]
        existing_ids = (
            self._dataset.filter(pl.col(track.ORIGINAL_TRACK_ID).is_in(converted_ids))
            .get_column(LEVEL_TRACK_ID)
            .unique()
        )
        return PolarsTrackIdSet(existing_ids)

    def split(self, batches: int) -> Sequence["PolarsTrackDataset"]:
        if batches == 1:
            return [self]

        dataset_size = len(self)
        if dataset_size == 0:
            return [self]

        batch_size = ceil(dataset_size / batches)
        track_ids = self._dataset.get_column(LEVEL_TRACK_ID).unique().to_list()

        new_batches = []
        for batch_track_ids in batched(track_ids, batch_size):
            batch_ids_list = list(batch_track_ids)
            batch_dataset = self._dataset.filter(
                pl.col(LEVEL_TRACK_ID).is_in(batch_ids_list)
            )
            batch_geometries = self._get_geometries_for(batch_ids_list)
            new_batches.append(
                PolarsTrackDataset.from_dataframe(
                    batch_dataset,
                    self.track_geometry_factory,
                    batch_geometries,
                    calculator=self.calculator,
                    georeference_metadata=self._georeference_metadata,
                )
            )
        return new_batches

    def _subset_by_ids(self, track_ids: list[str]) -> "PolarsTrackDataset":
        if not track_ids:
            return PolarsTrackDataset(
                self.track_geometry_factory,
                calculator=self.calculator,
                georeference_metadata=self._georeference_metadata,
            )
        subset = self._dataset.filter(pl.col(LEVEL_TRACK_ID).is_in(track_ids))
        geometries = self._get_geometries_for(track_ids)
        return PolarsTrackDataset.from_dataframe(
            subset,
            self.track_geometry_factory,
            geometries,
            calculator=self.calculator,
            georeference_metadata=self._georeference_metadata,
        )

    def _get_geometries_for(
        self, track_ids: list[str]
    ) -> dict[RelativeOffsetCoordinate, PolarsTrackGeometryDataset]:
        geometry_datasets: dict[
            RelativeOffsetCoordinate, PolarsTrackGeometryDataset
        ] = {}
        for offset, geometry_dataset in self._geometry_datasets.items():
            geometry_datasets[offset] = geometry_dataset.get_for(track_ids)
        return geometry_datasets

    def remove_by_original_ids(
        self, original_ids: TrackIdSet
    ) -> tuple["PolarsTrackDataset", TrackIdSet]:
        unique_track_ids = self._dataset.get_column(track.ORIGINAL_TRACK_ID).unique()
        self_ids = PolarsTrackIdSet(unique_track_ids)
        ids_to_remove = self_ids.intersection(original_ids)
        filtered_dataset = self._dataset.filter(
            ~pl.col(track.ORIGINAL_TRACK_ID).is_in(
                PolarsTrackIdSet(ids_to_remove)._series
            )
        )

        updated_track_dataset = PolarsTrackDataset(
            dataset=filtered_dataset,
            calculator=self.calculator,
            track_geometry_factory=self.track_geometry_factory,
            georeference_metadata=self._georeference_metadata,
        )

        return updated_track_dataset, ids_to_remove


def create_empty_dataframe() -> pl.DataFrame:
    """Create an empty Polars DataFrame with the required schema."""
    specified_columns = [
        track.X,
        track.Y,
        track.W,
        track.H,
        track.FRAME,
        track.CONFIDENCE,
        track.INTERPOLATED_DETECTION,
        track.OCCURRENCE,
    ]
    unspecified_columns = set(COLUMNS) - set(specified_columns)
    schema: dict[str, type] = {}
    for col in unspecified_columns:
        schema[col] = pl.Utf8
    # Set specific data types for known columns
    schema[track.X] = pl.Float64
    schema[track.Y] = pl.Float64
    schema[track.W] = pl.Float64
    schema[track.H] = pl.Float64
    schema[track.FRAME] = pl.Int64
    schema[track.CONFIDENCE] = pl.Float64
    schema[track.INTERPOLATED_DETECTION] = pl.Boolean
    schema[ottrk_dataformat.FIRST] = pl.Boolean
    schema[ottrk_dataformat.FINISHED] = pl.Boolean
    schema[track.OCCURRENCE] = pl.Datetime

    return pl.DataFrame(schema=schema)


def _convert_tracks(tracks: Iterable[Track]) -> pl.DataFrame:
    """
    Convert tracks into a Polars dataframe.

    Args:
        tracks (Iterable[Track]): tracks to convert.

    Returns:
        pl.DataFrame: tracks as dataframe.
    """
    if not tracks:
        return create_empty_dataframe()

    prepared: list[dict] = []
    for current_track in list(tracks):
        for detection in current_track.detections:
            dto = detection.to_dict()
            dto[track.ORIGINAL_TRACK_ID] = current_track.original_id.id
            dto[ottrk_dataformat.FIRST] = current_track.first_detection == detection
            dto[ottrk_dataformat.FINISHED] = detection.is_finished
            prepared.append(dto)

    if not prepared:
        return pl.DataFrame(prepared)

    df = pl.DataFrame(prepared)
    return _sort_tracks(df)


def _sort_tracks(track_df: pl.DataFrame) -> pl.DataFrame:
    """Sort the given dataframe by trackId and occurrence.

    Args:
        track_df (pl.DataFrame): dataframe of tracks

    Returns:
        pl.DataFrame: sorted dataframe by track id and occurrence
    """
    return track_df.sort(INDEX_NAMES)


def _assign_track_classification(
    data: pl.DataFrame, calculator: PolarsTrackClassificationCalculator
) -> pl.DataFrame:
    dropped = _drop_track_classification(data)
    classification_per_track = calculator.calculate(dropped)
    result = dropped.join(classification_per_track, on=track.TRACK_ID, how="left")
    return result


def _drop_track_classification(data: pl.DataFrame) -> pl.DataFrame:
    if track.TRACK_CLASSIFICATION in data.columns:
        return data.drop(track.TRACK_CLASSIFICATION)
    return data


def get_rows_by_track_ids(dataframe: pl.DataFrame, track_ids: list) -> pl.DataFrame:
    """
    Get all rows of a DataFrame corresponding to the given track_ids.

    Args:
        dataframe (pl.DataFrame): DataFrame with track_ids
        track_ids (list[str]): List of track_ids to filter by

    Returns:
        pl.DataFrame: Filtered DataFrame containing only rows with the given track_ids
    """
    if dataframe.is_empty() or len(track_ids) == 0:
        return create_empty_dataframe()

    # Filter the DataFrame to include only rows with track_ids in the provided list
    return dataframe.filter(pl.col(LEVEL_TRACK_ID).is_in(track_ids))


def area_section_to_shapely(section: Section) -> BaseGeometry:
    geometry = shapely.Polygon([(c.x, c.y) for c in section.get_coordinates()])
    prepare(geometry)
    return geometry


def dataset_has_geo_columns(dataset: PolarsTrackDataset) -> bool:
    return all(column in dataset.get_data().columns for column in GEO_COLUMNS)


def all_datasets_have_geo_columns(datasets: Iterable[PolarsTrackDataset]) -> bool:
    return all(dataset_has_geo_columns(dataset) for dataset in datasets)
