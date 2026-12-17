import polars as pl

from OTAnalytics.application.logger import logger
from OTAnalytics.domain import track
from OTAnalytics.domain.track import TrackId
from OTAnalytics.plugin_datastore.polars_track_store import (
    POLARS_TRACK_GEOMETRY_FACTORY,
    PolarsTrackClassificationCalculator,
    PolarsTrackDataset,
)
from OTAnalytics.plugin_parser import ottrk_dataformat as ottrk_format
from OTAnalytics.plugin_parser.otvision_parser import (
    DEFAULT_TRACK_LENGTH_LIMIT,
    DetectionParser,
    TrackIdGenerator,
    TrackLengthLimit,
)

MICROSECONDS_PER_SECOND = 1_000_000

COLUMN_NAMES = {
    ottrk_format.CLASS: track.CLASSIFICATION,
    ottrk_format.CONFIDENCE: track.CONFIDENCE,
    ottrk_format.X: track.X,
    ottrk_format.Y: track.Y,
    ottrk_format.W: track.W,
    ottrk_format.H: track.H,
    ottrk_format.FRAME: track.FRAME,
    ottrk_format.OCCURRENCE: track.OCCURRENCE,
    ottrk_format.INTERPOLATED_DETECTION: track.INTERPOLATED_DETECTION,
    ottrk_format.TRACK_ID: track.TRACK_ID,
}
GEO_COLUMN_NAMES = {
    ottrk_format.GEO_X: track.GEO_X,
    ottrk_format.GEO_Y: track.GEO_Y,
}


def seconds_to_datetime(seconds: pl.Expr) -> pl.Expr:
    """Convert seconds since the epoch into UTC datetimes with microseconds.

    Rounds like `datetime.fromtimestamp`: the fractional part of the seconds is
    rounded half to even to whole microseconds. Converting the seconds as a whole
    into microseconds could round differently, as large timestamps lose precision
    when multiplied.

    Args:
        seconds (pl.Expr): seconds since the epoch.

    Returns:
        pl.Expr: datetimes in microseconds and UTC.
    """
    as_float = seconds.cast(pl.Float64)
    whole_seconds = as_float.cast(pl.Int64)
    microseconds = (
        ((as_float - whole_seconds.cast(pl.Float64)) * MICROSECONDS_PER_SECOND)
        .round(0, mode="half_to_even")
        .cast(pl.Int64)
    )
    return pl.from_epoch(
        whole_seconds * MICROSECONDS_PER_SECOND + microseconds, time_unit="us"
    ).dt.replace_time_zone("UTC")


class PolarsDetectionParser(DetectionParser):
    """Parse the detections of an ottrk file into a PolarsTrackDataset.

    Tracks with a number of detections outside the track length limit are
    dropped.
    """

    def __init__(
        self,
        calculator: PolarsTrackClassificationCalculator,
        track_geometry_factory: POLARS_TRACK_GEOMETRY_FACTORY,
        track_length_limit: TrackLengthLimit = DEFAULT_TRACK_LENGTH_LIMIT,
    ) -> None:
        self._calculator = calculator
        self._track_geometry_factory = track_geometry_factory
        self._track_length_limit = track_length_limit

    def parse_tracks(
        self,
        detections: list[dict],
        metadata_video: dict,
        input_file: str,
        id_generator: TrackIdGenerator = TrackId,
    ) -> PolarsTrackDataset:
        data = self.parse_dataframe(
            detections=detections,
            metadata_video=metadata_video,
            input_file=input_file,
            id_generator=id_generator,
        )
        return PolarsTrackDataset.from_dataframe(
            data, self._track_geometry_factory, calculator=self._calculator
        )

    def parse_dataframe(
        self,
        detections: list[dict],
        metadata_video: dict,
        input_file: str,
        id_generator: TrackIdGenerator = TrackId,
    ) -> pl.DataFrame:
        """Parse the detections into a DataFrame without track classification.

        Args:
            detections (list[dict]): detections as read from the ottrk file.
            metadata_video (dict): video metadata of the ottrk file.
            input_file (str): file the detections are read from.
            id_generator (TrackIdGenerator): creates track ids from raw ids.

        Returns:
            pl.DataFrame: the detections of tracks within the track length limit,
                sorted by track id and occurrence. Empty, if there are none.
        """
        if not detections:
            return pl.DataFrame()
        video_name = (
            metadata_video[ottrk_format.FILENAME]
            + metadata_video[ottrk_format.FILETYPE]
        )
        data = pl.DataFrame(detections, infer_schema_length=None)
        data = data.rename(self._column_names(data.columns))
        raw_ids = data.get_column(track.TRACK_ID).cast(pl.String)
        unique_raw_ids = raw_ids.unique().to_list()
        track_ids = raw_ids.replace_strict(
            unique_raw_ids,
            [str(id_generator(raw_id)) for raw_id in unique_raw_ids],
            return_dtype=pl.String,
        )
        data = data.with_columns(
            track_ids.alias(track.TRACK_ID),
            track_ids.alias(track.ORIGINAL_TRACK_ID),
            pl.lit(video_name, dtype=pl.String).alias(track.VIDEO_NAME),
            pl.lit(input_file, dtype=pl.String).alias(track.INPUT_FILE),
            seconds_to_datetime(pl.col(track.OCCURRENCE)).alias(track.OCCURRENCE),
        )
        data = self._limit_track_length(data)
        return data.sort([track.TRACK_ID, track.OCCURRENCE], maintain_order=True)

    @staticmethod
    def _column_names(columns: list[str]) -> dict[str, str]:
        names = {old: new for old, new in COLUMN_NAMES.items() if old in columns}
        if all(column in columns for column in GEO_COLUMN_NAMES):
            names.update(GEO_COLUMN_NAMES)
        return names

    def _limit_track_length(self, data: pl.DataFrame) -> pl.DataFrame:
        track_lengths = data.group_by(track.TRACK_ID).len()
        within_limit = track_lengths.filter(
            pl.col("len").is_between(
                self._track_length_limit.lower_bound,
                self._track_length_limit.upper_bound,
            )
        ).get_column(track.TRACK_ID)
        number_of_tracks = track_lengths.height
        outside_limit = set(track_lengths.get_column(track.TRACK_ID)) - set(
            within_limit
        )
        if outside_limit:
            percentage = len(outside_limit) / number_of_tracks * 100
            logger().warning(
                f"Number of detections of {len(outside_limit)} "
                f"({percentage:.2f}%) tracks "
                f"exceeds the allowed bounds ({self._track_length_limit})."
            )
            logger().debug(f"Track ids: {outside_limit}")
        return data.filter(pl.col(track.TRACK_ID).is_in(within_limit.implode()))
