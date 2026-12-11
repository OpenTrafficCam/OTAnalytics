from typing import Self

import polars as pl

from OTAnalytics.domain.track import TRACK_CLASSIFICATION

ADD_TO_VALIDATION_PERCENTAGE = 2.0


# SVZ_DATA = _to_dataframe(SVZ_CLASSIFICATION)


class MetricRatesBuilder:
    def __init__(self, base: dict) -> None:
        self._internal = base.copy()

    def build(self) -> dict:
        return self._internal

    def build_as_dataframe(self) -> pl.DataFrame:
        return _to_dataframe(self._internal)

    def all_of(self, classification: str | list[str]) -> Self:
        classifications = (
            classification if isinstance(classification, list) else [classification]
        )
        for _classification in classifications:
            for group, threshold in self._internal[_classification].items():
                self._internal[_classification][group] = ADD_TO_VALIDATION_PERCENTAGE
        return self


def _to_dataframe(data: dict) -> pl.DataFrame:
    return pl.from_dicts(
        [
            {TRACK_CLASSIFICATION: str(classification), **rates}
            for classification, rates in data.items()
        ]
    )
