"""
Parser for Apache Arrow/Feather format files with metadata.

This module provides a TrackParser implementation that reads track data from
feather files and their accompanying metadata JSON files to create TrackParseResult.
"""

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import polars as pl

import OTAnalytics.plugin_parser.ottrk_dataformat as ottrk_format
from OTAnalytics.application.orthophoto import (
    NoOrthophotoGeoreference,
    ProvideOrthophotoGeoreference,
)
from OTAnalytics.application.parser.track_parser import (
    DetectionMetadata,
    TrackParser,
    TrackParseResult,
    TracksParseResult,
)
from OTAnalytics.domain import track
from OTAnalytics.domain.georeference import GeoreferenceMetadata, geo_to_pixel_transform
from OTAnalytics.domain.orthophoto import MissingGeoCoordinatesCrs, MixedTrackFiles
from OTAnalytics.domain.track_dataset.track_dataset import (
    TrackDataset,
    common_georeference_metadata,
)
from OTAnalytics.domain.video import VideoMetadata
from OTAnalytics.plugin_datastore.polars_track_store import (
    POLARS_TRACK_GEOMETRY_FACTORY,
    PolarsByMaxConfidence,
    PolarsTrackDataset,
    concat_track_dataframes,
)
from OTAnalytics.plugin_datastore.track_geometry_store.polars_geometry_store import (
    PolarsTrackGeometryDataset,
)
from OTAnalytics.plugin_parser.convert_ottrk_to_feathers import (
    FEATHER_FILETYPE,
    KEY_DETECTION_CLASSES,
    KEY_DETECTION_METADATA,
    KEY_VIDEO_METADATA,
    METADATA_SUFFIX,
    convert_ottrk_to_feather,
)
from OTAnalytics.plugin_parser.geo_only import is_geo_only
from OTAnalytics.plugin_parser.georeference_parsing import (
    GeoreferenceMetadataParsingMixin,
)
from OTAnalytics.plugin_parser.json_parser import parse_json

MIXED_BATCH = (
    "These track files cannot be loaded together: {geo_only} place road users by"
    " geo coordinates only (OTFusion output) and {camera} come with their own"
    " video. Load them in separate projects. Nothing was loaded."
)
MISSING_GEO_COORDINATES_CRS = (
    "'{file}' does not say which CRS its geo coordinates are in, so it cannot be"
    " placed on the orthophoto. Export it again with a current OTFusion."
    " Nothing was loaded."
)
"""Maximum number of track files read at the same time. More threads brought no
measurable gain when reading eight files on ten cores."""
MAX_READING_THREADS = 8


def place_on_orthophoto(
    df: pl.DataFrame, georeference: GeoreferenceMetadata
) -> pl.DataFrame:
    """Derive image coordinates from geo coordinates.

    Recomputed on every parse rather than stored in the feather: the feather is
    cached next to the ottrk and must not bind a file to one Orthophoto.

    Args:
        df (pl.DataFrame): detections with geo_x / geo_y.
        georeference (GeoreferenceMetadata): the Orthophoto's mapping.

    Returns:
        pl.DataFrame: the detections with x / y on the Orthophoto's pixels, or
            the detections unchanged if there are none to place.
    """
    if track.GEO_X not in df.columns:
        return df
    transform = geo_to_pixel_transform(georeference)
    return df.with_columns(
        (pl.col(track.GEO_X) * transform.scale_x + transform.offset_x).alias(track.X),
        (pl.col(track.GEO_Y) * transform.scale_y + transform.offset_y).alias(track.Y),
    )


_conversion_locks: dict[Path, threading.Lock] = {}
_conversion_locks_guard = threading.Lock()


def _conversion_lock(feather_file: Path) -> threading.Lock:
    """Lock guarding the conversion into the given feather cache.

    One lock per cache path, so that files converted into different caches do
    not wait for each other.
    """
    with _conversion_locks_guard:
        return _conversion_locks.setdefault(feather_file.resolve(), threading.Lock())


def use_feather_file(file: Path) -> Path:
    """Feather file to read for the given track file.

    An ottrk file is converted into a feather file and its metadata next to it,
    unless that cache exists already. Track files are read in parallel and may
    list one ottrk file twice, or an ottrk file and its feather file, so checking
    for the cache and writing both of its files happen under one lock per cache.
    A feather file given directly waits for that lock as well. Otherwise two
    workers could write the same cache, or one could read the feather file before
    the other wrote its metadata.
    """
    suffix = file.suffix.lower()
    if suffix == FEATHER_FILETYPE:
        with _conversion_lock(file):
            return file
    if suffix == ".ottrk":
        feather_file = file.with_suffix(FEATHER_FILETYPE)
        with _conversion_lock(feather_file):
            if not feather_file.exists():
                convert_ottrk_to_feather(file)
        return feather_file
    raise ValueError(
        f"Input file must have {FEATHER_FILETYPE} or .ottrk extension: {file}"
    )


def metadata_file_of(feather_file: Path) -> Path:
    """Metadata file written next to the given feather file."""
    return feather_file.parent / f"{feather_file.stem}{METADATA_SUFFIX}"


def _cache_of(file: Path) -> tuple[Path, Path]:
    """Feather cache read for the given track file, to tell files sharing one.

    A cache consists of the feather file and its metadata file. Both are
    resolved, as a link to a feather file comes with a metadata file of its own.
    """
    if file.suffix.lower() == ".ottrk":
        file = file.with_suffix(FEATHER_FILETYPE)
    return file.resolve(), metadata_file_of(file).resolve()


def _source_per_cache(files: list[Path]) -> dict[tuple[Path, Path], Path]:
    """The file to read for each feather cache of the files, in their order.

    An ottrk file is preferred over its feather file, as reading it converts it
    into the cache first if needed.
    """
    sources: dict[tuple[Path, Path], Path] = {}
    for file in files:
        cache = _cache_of(file)
        if cache not in sources or file.suffix.lower() == ".ottrk":
            sources[cache] = file
    return sources


class FeathersParser(TrackParser, GeoreferenceMetadataParsingMixin):
    """
    Parse feather files with accompanying metadata JSON files.

    The parser expects two files:
    - A .feather file containing the track data as a pandas DataFrame
    - A _metadata.json file containing detection and video metadata

    For example, if the input file is "data.feather", the parser will also
    look for "data_metadata.json" in the same directory.
    """

    def __init__(
        self,
        track_geometry_factory: Optional[POLARS_TRACK_GEOMETRY_FACTORY] = None,
        orthophoto_georeference: ProvideOrthophotoGeoreference = (
            NoOrthophotoGeoreference()
        ),
    ) -> None:
        """
        Initialize the FeathersParser.

        Args: track_geometry_factory: Factory for creating track geometry datasets.
            If None, uses PandasTrackGeometryDataset.from_track_dataset.
            orthophoto_georeference: Tells where the project's Orthophoto lies.
            Needed to place Geo-only Track Files; by default there is none.
        """
        if track_geometry_factory is None:
            track_geometry_factory = PolarsTrackGeometryDataset.from_track_dataset
        self._track_geometry_factory = track_geometry_factory
        self._orthophoto_georeference = orthophoto_georeference

    def parse(self, file: Path) -> TrackParseResult:
        """Parse feather file and its metadata to create TrackParseResult.

        Args:
            file: Path to the feather file

        Returns:
            TrackParseResult: Contains tracks, detection metadata, and video metadata

        Raises:
            FileNotFoundError: If the feather file or metadata file is not found
        """
        content = self._read(file)
        tracks = self._create_tracks(content.data, content.georeference_metadata)
        return TrackParseResult(
            tracks,
            content.detection_metadata,
            content.video_metadata,
            geo_coordinates_crs=content.geo_coordinates_crs,
            is_geo_only=content.is_geo_only,
        )

    def _parse_files(self, files: list[Path]) -> TracksParseResult:
        """Parse all files in one step.

        The files are read in parallel. Their DataFrames are concatenated before
        the tracks are built, so that the dataset is built once instead of once
        per file and again when merging them. Like merging datasets, only the
        track columns are kept.

        Raises:
            FileNotFoundError: If a feather file or metadata file is not found
            MixedTrackFiles: If geo-only files are loaded together with files
                coming with their own video
            IncompatibleGeoreferenceMetadataError: If the files carry different
                georeference metadata
        """
        contents = self._read_all(files)
        geo_only_per_file = [content.is_geo_only for content in contents]
        _refuse_mixed_batch(geo_only_per_file)
        georeference_metadata = common_georeference_metadata(
            [content.georeference_metadata for content in contents]
        )
        data = concat_track_dataframes([content.data for content in contents])
        return TracksParseResult(
            self._create_tracks(data, georeference_metadata),
            [content.detection_metadata for content in contents],
            [content.video_metadata for content in contents],
            geo_only_per_file,
        )

    def _read_all(self, files: list[Path]) -> list["FeatherContent"]:
        """Read the files in parallel, keeping their order.

        Reading a feather file mostly decompresses it outside of the GIL, so
        several files are read at the same time on several cores.

        Files sharing one feather cache, e.g. an ottrk file and its feather file,
        are read once, through the ottrk file if listed. Otherwise the feather
        file could be read while the ottrk file is still being converted into it.
        """
        sources = _source_per_cache(files)
        workers = min(len(sources), MAX_READING_THREADS)
        with ThreadPoolExecutor(
            max_workers=workers, thread_name_prefix="read-tracks"
        ) as pool:
            contents = dict(zip(sources, pool.map(self._read, sources.values())))
        return [contents[_cache_of(file)] for file in files]

    def _read(self, file: Path) -> "FeatherContent":
        """Read a feather file and its metadata, without building tracks.

        Geo-only files are placed on the orthophoto.
        """
        file = use_feather_file(file)

        if not file.exists():
            raise FileNotFoundError(f"Feather file not found: {file}")
        metadata_file = metadata_file_of(file)
        if not metadata_file.exists():
            raise FileNotFoundError(f"Metadata file not found: {metadata_file}")

        df = pl.read_ipc(file)
        metadata = parse_json(metadata_file)

        georeference_metadata = self.parse_georeference_metadata(metadata)
        geo_only = is_geo_only(
            has_georeference=georeference_metadata is not None,
            carries_geo_coordinates=track.GEO_X in df.columns,
            declares_geo_coordinates=ottrk_format.GEO_COORDINATES in metadata,
        )
        if geo_only:
            georeference_metadata = self._orthophoto_georeference.for_crs(
                self._geo_coordinates_crs(metadata, file)
            )
            df = place_on_orthophoto(df, georeference_metadata)

        return FeatherContent(
            data=df,
            detection_metadata=self._parse_detection_metadata(
                metadata[KEY_DETECTION_METADATA]
            ),
            video_metadata=self._parse_video_metadata(metadata[KEY_VIDEO_METADATA]),
            georeference_metadata=georeference_metadata,
            geo_coordinates_crs=self.parse_geo_coordinates_crs(metadata),
            is_geo_only=geo_only,
        )

    def _create_tracks(
        self,
        data: pl.DataFrame,
        georeference_metadata: Optional[GeoreferenceMetadata],
    ) -> TrackDataset:
        tracks: TrackDataset = PolarsTrackDataset.from_dataframe(
            data, self._track_geometry_factory, calculator=PolarsByMaxConfidence()
        )
        if georeference_metadata is not None:
            tracks = tracks.with_georeference_metadata(georeference_metadata)
        return tracks

    def _geo_coordinates_crs(self, metadata: dict, file: Path) -> str:
        crs = self.parse_geo_coordinates_crs(metadata)
        if crs is None or not crs.strip():
            raise MissingGeoCoordinatesCrs(
                MISSING_GEO_COORDINATES_CRS.format(file=file.name)
            )
        return crs

    def _parse_video_metadata(self, metadata: dict) -> VideoMetadata:
        """
        Parse video metadata from the metadata dictionary.

        Args:
            metadata: Dictionary containing video metadata

        Returns:
            VideoMetadata: Parsed video metadata object
        """
        recorded_start_date = datetime.fromtimestamp(
            metadata["recorded_start_date"], tz=timezone.utc
        )

        # Parse optional fields
        expected_duration = None
        if entry := metadata.get("expected_duration"):
            expected_duration = timedelta(seconds=entry)

        actual_fps = metadata.get("actual_fps")

        return VideoMetadata(
            path=metadata["path"],
            recorded_start_date=recorded_start_date,
            expected_duration=expected_duration,
            recorded_fps=metadata["recorded_fps"],
            actual_fps=actual_fps,
            number_of_frames=metadata["number_of_frames"],
        )

    def _parse_detection_metadata(self, metadata: dict) -> DetectionMetadata:
        """
        Parse detection metadata from the metadata dictionary.

        Args:
            metadata: Dictionary containing detection metadata

        Returns:
            DetectionMetadata: Parsed detection metadata object
        """
        detection_classes = frozenset(metadata[KEY_DETECTION_CLASSES])
        return DetectionMetadata(detection_classes)


@dataclass(frozen=True)
class FeatherContent:
    """Content of a feather file and its metadata, before tracks are built."""

    data: pl.DataFrame
    detection_metadata: DetectionMetadata
    video_metadata: VideoMetadata
    georeference_metadata: Optional[GeoreferenceMetadata]
    geo_coordinates_crs: Optional[str]
    is_geo_only: bool


def _refuse_mixed_batch(geo_only_per_file: list[bool]) -> None:
    """Keep one load to one kind of placement (ADR 0005).

    A load window over a whole site selects OTFusion's output together with the
    per-camera files it was fused from. Their pixel spaces are unrelated, so the
    batch is refused with a message naming the cause, before merging fails on it.
    """
    geo_only_count = sum(geo_only_per_file)
    if 0 < geo_only_count < len(geo_only_per_file):
        raise MixedTrackFiles(
            MIXED_BATCH.format(
                geo_only=geo_only_count,
                camera=len(geo_only_per_file) - geo_only_count,
            )
        )
