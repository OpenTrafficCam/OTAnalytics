import polars as pl

from OTAnalytics.application.logger import logger
from OTAnalytics.application.use_cases.number_of_tracks_to_be_validated import (
    NumberOfTracksToBeValidated,
)
from OTAnalytics.domain.track import TRACK_CLASSIFICATION
from OTAnalytics.domain.track_id_provider import TrackIdProvider
from OTAnalytics.plugin_number_of_tracks_to_be_validated.calculation_strategy import (
    DETECTION_RATE,
    DetectionRateCalculationStrategy,
)
from OTAnalytics.plugin_number_of_tracks_to_be_validated.metric_rates_builder import (
    MetricRatesBuilder,
)
from OTAnalytics.plugin_number_of_tracks_to_be_validated.svz.metric_rates import (
    SVZ_RATE,
    SVZ_RATE_PRECISION,
)
from OTAnalytics.plugin_number_of_tracks_to_be_validated.tracks_as_dataframe_provider import (  # noqa
    TracksAsDataFrameProvider,
)


class SvzNumberOfTracksToBeValidated(NumberOfTracksToBeValidated):
    def __init__(
        self,
        tracks_provider: TracksAsDataFrameProvider,
        tracks_assigned_to_all_flows: TrackIdProvider,
        detection_rate_strategy: DetectionRateCalculationStrategy,
        metric_rates_builder: MetricRatesBuilder,
    ) -> None:
        self._tracks_provider = tracks_provider
        self._tracks_assigned_to_all_flows = tracks_assigned_to_all_flows
        self._detection_rate_strategy = detection_rate_strategy
        self._rates_builder = metric_rates_builder

    def calculate(self) -> int:
        assigned_track_ids = self._tracks_assigned_to_all_flows.get_ids()
        tracks = self._tracks_provider.provide(assigned_track_ids)
        if tracks is None:
            return 0
        data = tracks.filter(pl.col(TRACK_CLASSIFICATION) != "pedestrian")
        rate = self._detection_rate_strategy.calculate(data)
        metric_rates = pl.from_pandas(self._rates_builder.build_as_dataframe())
        merged = rate.join(metric_rates, how="left", on=TRACK_CLASSIFICATION)
        number_of_tracks = merged.height
        to_classify_manually = merged.filter(
            pl.col(DETECTION_RATE).round(SVZ_RATE_PRECISION) < pl.col(SVZ_RATE)
        ).height
        logger().info(
            f"To classify manually: {to_classify_manually} of {number_of_tracks} "
            "tracks."
        )
        return to_classify_manually
