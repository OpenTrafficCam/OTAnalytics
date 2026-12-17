from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from OTAnalytics.domain.track_dataset.track_dataset import TrackDataset
from OTAnalytics.domain.video import VideoMetadata


@dataclass(frozen=True)
class DetectionMetadata:
    detection_classes: frozenset[str]


@dataclass(frozen=True)
class TrackParseResult:
    tracks: TrackDataset
    detection_metadata: DetectionMetadata
    video_metadata: VideoMetadata
    geo_coordinates_crs: str | None = None
    is_geo_only: bool = False


@dataclass(frozen=True)
class TracksParseResult:
    tracks: TrackDataset
    detections_metadata: list[DetectionMetadata]
    videos_metadata: list[VideoMetadata]
    geo_only_per_file: list[bool]


def combine_track_datasets(results: list[TrackParseResult]) -> TrackDataset:
    if not results:
        raise ValueError("No results to combine")
    tracks = results[0].tracks
    for result in results[1:]:
        tracks = tracks.add_all(result.tracks)
    return tracks


class TrackParser(ABC):
    def parse_files(self, files: list[Path]) -> TracksParseResult:
        """Parse the given track files into one dataset.

        Args:
            files (list[Path]): track files to parse.

        Returns:
            TracksParseResult: the tracks of all files and the metadata per file,
                in the order of the files.

        Raises:
            ValueError: if no files are given.
        """
        if not files:
            raise ValueError("No files to parse")
        return self._parse_files(files)

    def _parse_files(self, files: list[Path]) -> TracksParseResult:
        """Parse the given, non empty list of track files.

        Parses each file on its own and combines the datasets afterwards. Parsers
        that can merge the raw data of all files before building a dataset
        override this to parse all files in one step.

        Args:
            files (list[Path]): track files to parse, at least one.

        Returns:
            TracksParseResult: the tracks of all files and the metadata per file,
                in the order of the files.
        """
        results = [self.parse(file) for file in files]
        return TracksParseResult(
            combine_track_datasets(results),
            [result.detection_metadata for result in results],
            [result.video_metadata for result in results],
            [result.is_geo_only for result in results],
        )

    @abstractmethod
    def parse(self, file: Path) -> TrackParseResult:
        raise NotImplementedError
