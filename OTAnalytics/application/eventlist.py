from OTAnalytics.domain.event import EventDataset
from OTAnalytics.domain.track_dataset.track_dataset import TrackDataset


class SceneActionDetector:
    """Detect when a road user enters or leaves the scene."""

    def detect(self, tracks: TrackDataset) -> EventDataset:
        """Detect all enter and leave scene events.

        Args:
            tracks (TrackDataset): the tracks under inspection

        Returns:
            EventDataset: the scene events
        """
        return tracks.scene_events()
