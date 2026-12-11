from abc import ABC, abstractmethod

import polars as pl
from polars import DataFrame

from OTAnalytics.domain.track import (
    CLASSIFICATION,
    CONFIDENCE,
    TRACK_CLASSIFICATION,
    TRACK_ID,
)

PERCENTILE = "percentile"
CLASSIFICATION_LENGTH = "classification_length"
Q_N = "Q_N"
DETECTION_RATE = "detection_rate"
DENOMINATOR = "denominator"
RESULT_COLUMNS = [TRACK_ID, TRACK_CLASSIFICATION, DETECTION_RATE]
IS_TRACK_CLASSIFICATION = pl.col(CLASSIFICATION) == pl.col(TRACK_CLASSIFICATION)


class DetectionRateCalculationStrategy(ABC):
    @abstractmethod
    def calculate(self, data: DataFrame) -> DataFrame:
        """Detection rate of each track.

        Args:
            data (DataFrame): detections of the tracks.

        Returns:
            DataFrame: track id, track classification and detection rate per track.
        """
        raise NotImplementedError


class DetectionRateByPercentile(DetectionRateCalculationStrategy):
    def __init__(self, percentile_value: float = 0.9) -> None:
        self._percentile_value = percentile_value

    def calculate(self, data: DataFrame) -> DataFrame:
        confidence = pl.col(CONFIDENCE)
        per_classification = (
            data.group_by([TRACK_ID, TRACK_CLASSIFICATION, CLASSIFICATION])
            .agg(
                confidence.quantile(
                    self._percentile_value, interpolation="higher"
                ).alias(PERCENTILE),
                confidence.count().alias(CLASSIFICATION_LENGTH),
            )
            .with_columns(
                (pl.col(PERCENTILE) * pl.col(CLASSIFICATION_LENGTH)).alias(Q_N)
            )
            .with_columns(pl.col(Q_N).sum().over(TRACK_ID).alias(DENOMINATOR))
        )
        return per_classification.filter(IS_TRACK_CLASSIFICATION).select(
            TRACK_ID,
            TRACK_CLASSIFICATION,
            (pl.col(PERCENTILE) * pl.col(Q_N) / pl.col(DENOMINATOR)).alias(
                DETECTION_RATE
            ),
        )


class DetectionRateByMaxConfidence(DetectionRateCalculationStrategy):
    def calculate(self, data: DataFrame) -> DataFrame:
        return (
            data.filter(IS_TRACK_CLASSIFICATION)
            .group_by([TRACK_ID, TRACK_CLASSIFICATION])
            .agg(pl.col(CONFIDENCE).max().alias(DETECTION_RATE))
        )


class DetectionRateByLength(DetectionRateCalculationStrategy):
    def calculate(self, data: DataFrame) -> DataFrame:
        detections_of_track_classification = IS_TRACK_CLASSIFICATION.sum()
        return (
            data.group_by([TRACK_ID, TRACK_CLASSIFICATION])
            .agg(
                (detections_of_track_classification / pl.len()).alias(DETECTION_RATE),
                detections_of_track_classification.alias(CLASSIFICATION_LENGTH),
            )
            .filter(pl.col(CLASSIFICATION_LENGTH) > 0)
            .select(RESULT_COLUMNS)
        )
