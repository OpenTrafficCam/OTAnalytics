from OTAnalytics.domain import track
from OTAnalytics.domain.track import Track
from OTAnalytics.plugin_datastore.polars_detections import (
    DETECTION_COLUMNS,
    detections_to_dataframe,
)
from OTAnalytics.plugin_parser import ottrk_dataformat
from tests.utils.builders.track_builder import TrackBuilder


def _build_track(
    track_id: str, geo: tuple[float, float] | None, detections: int = 2
) -> Track:
    builder = TrackBuilder().add_track_id(track_id).add_original_id(f"o{track_id}")
    if geo is not None:
        builder.geo_x, builder.geo_y = geo
    for _ in range(detections):
        builder.append_detection()
        builder.next_frame()
    return builder.build_track()


class TestDetectionsToDataFrame:
    def test_one_row_per_detection_with_all_detection_columns(self) -> None:
        first = _build_track("1", geo=(1.0, 2.0))

        result = detections_to_dataframe([first])

        detections = first.detections
        assert result.to_dicts() == [
            {
                **detection.to_dict(),
                track.TRACK_CLASSIFICATION: first.classification,
                track.ORIGINAL_TRACK_ID: "o1",
                ottrk_dataformat.FIRST: index == 0,
                ottrk_dataformat.FINISHED: detection.is_finished,
                track.GEO_X: 1.0,
                track.GEO_Y: 2.0,
            }
            for index, detection in enumerate(detections)
        ]

    def test_detection_columns_are_those_of_a_detection(self) -> None:
        detection = _build_track("1", geo=None).detections[0]

        assert DETECTION_COLUMNS == list(detection.to_dict())

    def test_keeps_geo_columns_if_any_detection_has_geo(self) -> None:
        result = detections_to_dataframe(
            [_build_track("1", geo=None), _build_track("2", geo=(1.0, 2.0))]
        )

        assert result[track.GEO_X].to_list() == [None, None, 1.0, 1.0]
        assert result[track.GEO_Y].to_list() == [None, None, 2.0, 2.0]

    def test_drops_geo_columns_if_no_detection_has_geo(self) -> None:
        result = detections_to_dataframe([_build_track("1", geo=None)])

        assert track.GEO_X not in result.columns
        assert track.GEO_Y not in result.columns

    def test_empty_without_detections(self) -> None:
        assert detections_to_dataframe([]).is_empty()
