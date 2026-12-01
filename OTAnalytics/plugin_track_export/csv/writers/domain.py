from datetime import datetime
from pathlib import Path
from typing import Any, cast

import polars as pl

from OTAnalytics.domain import track
from OTAnalytics.domain.track_dataset.track_dataset import TrackDataset
from OTAnalytics.plugin_track_export.csv.writers.polars import set_column_order_polars


class DomainTrackDatasetCsvWriter:
    def supports(self, dataset: object) -> bool:
        return isinstance(dataset, TrackDataset)

    def write(self, dataset: object, output_path: Path, append: bool) -> None:
        domain_dataset = cast(TrackDataset, dataset)
        detections = []
        for _track in domain_dataset.as_list():
            track_classification = _track.classification
            for detection in _track.detections:
                current = {
                    key: _to_csv_value(value)
                    for key, value in detection.to_dict().items()
                }
                current[track.TRACK_CLASSIFICATION] = track_classification
                detections.append(current)
        # Missing numbers are written as empty cells, not as NaN.
        dataframe = set_column_order_polars(
            pl.DataFrame(detections, infer_schema_length=None).fill_nan(None)
        )
        with open(output_path, "ab" if append else "wb") as file:
            dataframe.write_csv(file, include_header=not append)


def _to_csv_value(value: Any) -> Any:
    """
    Convert date times and booleans to their string representation, e.g.
    2023-05-24 08:00:00.050000+00:00 and True.
    """
    if isinstance(value, (datetime, bool)):
        return str(value)
    return value
