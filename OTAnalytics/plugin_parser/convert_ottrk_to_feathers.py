from pathlib import Path
from typing import Any, Dict, Literal

import polars as pl

import OTAnalytics.plugin_parser.ottrk_dataformat as ottrk_format
from OTAnalytics.application.logger import logger
from OTAnalytics.application.parser.track_parser import TrackParseResult
from OTAnalytics.domain import track
from OTAnalytics.domain.georeference import GeoreferenceMetadata
from OTAnalytics.plugin_datastore.polars_track_store import (
    PolarsByMaxConfidence,
    PolarsTrackDataset,
    drop_row_id,
)
from OTAnalytics.plugin_datastore.track_geometry_store.polars_geometry_store import (
    PolarsTrackGeometryDataset,
)
from OTAnalytics.plugin_parser.json_parser import write_json
from OTAnalytics.plugin_parser.otvision_parser import (
    DEFAULT_TRACK_LENGTH_LIMIT,
    OttrkParser,
)
from OTAnalytics.plugin_parser.polars_parser import PolarsDetectionParser

METADATA_SUFFIX = "_metadata.json"
FEATHER_FILETYPE = ".feather"
KEY_DETECTION_METADATA = "detection_metadata"
KEY_DETECTION_CLASSES = "detection_classes"
KEY_VIDEO_METADATA = "video_metadata"
"""Columns written last, in this order. Feather files written by former versions
stored them as the index of a pandas DataFrame, which is written after all other
columns."""
TRAILING_COLUMNS = [track.TRACK_ID, track.OCCURRENCE]
"""Compression of the feather file, the default of former versions writing it with
pandas."""
FEATHER_COMPRESSION: Literal["lz4"] = "lz4"


def create_ottrk_parser() -> OttrkParser:
    """Create an OttrkParser with the required detection parser."""
    detection_parser = PolarsDetectionParser(
        calculator=PolarsByMaxConfidence(),
        track_geometry_factory=PolarsTrackGeometryDataset.from_track_dataset,
        track_length_limit=DEFAULT_TRACK_LENGTH_LIMIT,
    )
    return OttrkParser(detection_parser)


def to_feather_layout(data: pl.DataFrame) -> pl.DataFrame:
    """Arrange the detections as in feather files of former versions.

    The columns are sorted by name, followed by the track id and occurrence.

    Args:
        data (pl.DataFrame): detections of a PolarsTrackDataset.

    Returns:
        pl.DataFrame: the detections without row ids in the column order to write.
    """
    data = drop_row_id(data)
    leading_columns = sorted(
        column for column in data.columns if column not in TRAILING_COLUMNS
    )
    trailing_columns = [column for column in TRAILING_COLUMNS if column in data.columns]
    return data.select(leading_columns + trailing_columns)


def _serialize_georeference_metadata(metadata: GeoreferenceMetadata) -> Dict[str, Any]:
    """Serialize a GeoreferenceMetadata to a plain dict using ottrk_dataformat keys."""
    return {
        ottrk_format.GEO_BOUNDS: {
            ottrk_format.GEO_BOUNDS_MIN_X: metadata.geo_min_x,
            ottrk_format.GEO_BOUNDS_MIN_Y: metadata.geo_min_y,
            ottrk_format.GEO_BOUNDS_MAX_X: metadata.geo_max_x,
            ottrk_format.GEO_BOUNDS_MAX_Y: metadata.geo_max_y,
        },
        ottrk_format.BIRDS_EYE_VIEW_SIZE: {
            ottrk_format.BIRDS_EYE_VIEW_WIDTH: metadata.birds_eye_view_width,
            ottrk_format.BIRDS_EYE_VIEW_HEIGHT: metadata.birds_eye_view_height,
        },
        ottrk_format.BEV_PADDING: metadata.padding,
        ottrk_format.CRS: metadata.crs,
    }


def create_metadata_dict(parse_result: TrackParseResult) -> Dict[str, Any]:
    """Create a metadata dictionary from TrackParseResult."""
    metadata: Dict[str, Any] = {
        KEY_DETECTION_METADATA: {
            KEY_DETECTION_CLASSES: list(
                parse_result.detection_metadata.detection_classes
            )
        },
        KEY_VIDEO_METADATA: parse_result.video_metadata.to_dict(),
    }
    georeference = parse_result.tracks.georeference_metadata
    if georeference is not None:
        metadata[ottrk_format.GEOREFERENCE] = _serialize_georeference_metadata(
            georeference
        )
    if (crs := parse_result.geo_coordinates_crs) is not None:
        metadata[ottrk_format.GEO_COORDINATES] = {ottrk_format.CRS: crs}
    return metadata


def convert_ottrk_to_feather(input_file: Path) -> None:
    """
    Convert an ottrk file to Apache Arrow/Feather format with metadata export.

    Args:
        input_file: Path to the input ottrk file
    """
    if not input_file.exists():
        raise FileNotFoundError(f"Input file not found: {input_file}")

    if not input_file.suffix.lower() == ".ottrk":
        raise ValueError(f"Input file must have .ottrk extension: {input_file}")

    # Create output file paths using the same stem as input
    output_stem = input_file.stem
    output_dir = input_file.parent
    feather_file = output_dir / f"{output_stem}{FEATHER_FILETYPE}"
    metadata_file = output_dir / f"{output_stem}{METADATA_SUFFIX}"

    logger().info(f"Reading ottrk file: {input_file}")

    # Parse the ottrk file
    parser = create_ottrk_parser()
    parse_result = parser.parse(input_file)

    logger().info(f"Parsed {len(parse_result.tracks)} tracks")

    if not isinstance(parse_result.tracks, PolarsTrackDataset):
        raise TypeError(f"Unsupported track dataset type: {type(parse_result.tracks)}")

    data = to_feather_layout(parse_result.tracks.get_data())
    logger().info(f"DataFrame shape: {data.shape}")

    logger().info(f"Saving DataFrame to: {feather_file}")
    data.write_ipc(feather_file, compression=FEATHER_COMPRESSION)

    # Create and save metadata
    metadata = create_metadata_dict(parse_result)
    logger().info(f"Saving metadata to: {metadata_file}")
    write_json(metadata, metadata_file)

    logger().info("Conversion completed successfully!")
    logger().info("Output files:")
    logger().info(f"  - Data: {feather_file}")
    logger().info(f"  - Metadata: {metadata_file}")
