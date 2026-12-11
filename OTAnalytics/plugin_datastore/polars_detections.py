from collections.abc import Iterable

import polars as pl

from OTAnalytics.domain import track
from OTAnalytics.domain.track import Track
from OTAnalytics.plugin_parser import ottrk_dataformat

DETECTION_COLUMNS = [
    track.CLASSIFICATION,
    track.CONFIDENCE,
    track.X,
    track.Y,
    track.W,
    track.H,
    track.FRAME,
    track.OCCURRENCE,
    track.INTERPOLATED_DETECTION,
    track.TRACK_ID,
    track.VIDEO_NAME,
    track.INPUT_FILE,
]
"""The columns of `Detection.to_dict`, which every converted detection has."""


def detections_to_dataframe(tracks: Iterable[Track]) -> pl.DataFrame:
    """Convert the detections of domain tracks into one Polars row each.

    This is the one conversion from domain detections to Polars rows. Each row
    holds every column a detection has, plus the track classification, the
    original track id and whether the detection is the first or the last of its
    track. Callers select the columns they need and sort the rows themselves.

    Args:
        tracks (Iterable[Track]): tracks to convert.

    Returns:
        pl.DataFrame: one row per detection, in the order of the tracks and their
            detections. The geo columns are included if any detection has geo
            coordinates. Empty, without columns, if there are no detections.
    """
    rows: list[dict] = []
    has_geo = False
    for current in tracks:
        classification = current.classification
        original_id = current.original_id.id
        detections = current.detections
        first_detection = current.first_detection if detections else None
        for detection in detections:
            geo_x = detection.geo_x
            geo_y = detection.geo_y
            has_geo = has_geo or (geo_x is not None and geo_y is not None)
            row = detection.to_dict()
            row[track.TRACK_CLASSIFICATION] = classification
            row[track.ORIGINAL_TRACK_ID] = original_id
            row[ottrk_dataformat.FIRST] = detection == first_detection
            row[ottrk_dataformat.FINISHED] = detection.is_finished
            row[track.GEO_X] = geo_x
            row[track.GEO_Y] = geo_y
            rows.append(row)

    if not rows:
        return pl.DataFrame()
    result = pl.DataFrame(rows, infer_schema_length=None)
    if has_geo:
        return result
    return result.drop(track.GEO_X, track.GEO_Y)
