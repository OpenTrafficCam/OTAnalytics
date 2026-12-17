from unittest.mock import Mock

from OTAnalytics.application.eventlist import SceneActionDetector
from OTAnalytics.domain.track_dataset.track_dataset import TrackDataset


class TestSceneActionDetector:
    def test_detect_returns_the_scene_events_of_the_tracks(self) -> None:
        tracks = Mock(spec=TrackDataset)

        actual = SceneActionDetector().detect(tracks)

        assert actual == tracks.scene_events.return_value
