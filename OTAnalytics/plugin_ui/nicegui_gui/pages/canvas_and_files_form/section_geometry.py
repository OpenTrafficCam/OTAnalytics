"""UI independent geometry helpers for the section editor on the WebUI canvas."""

Point = tuple[int, int]
# Position between pixels, e.g. of a shape moved by a fraction of a pixel
FloatPoint = tuple[float, float]

MINIMUM_LINE_SECTION_KNOBS = 2
MINIMUM_AREA_SECTION_KNOBS = 3


def minimum_knob_count(is_area_section: bool) -> int:
    """Minimal number of knobs a section must have.

    A line section needs a start and an end. An area needs at least three distinct
    knobs to enclose a surface.
    """
    if is_area_section:
        return MINIMUM_AREA_SECTION_KNOBS
    return MINIMUM_LINE_SECTION_KNOBS


def has_enough_knobs(coordinates: list[Point], is_area_section: bool) -> bool:
    return len(coordinates) >= minimum_knob_count(is_area_section)


def close_area(coordinates: list[Point], is_area_section: bool) -> list[Point]:
    """Append the first coordinate to an area so that it forms a closed polygon."""
    if not is_area_section or not coordinates:
        return list(coordinates)
    if len(coordinates) > 1 and coordinates[0] == coordinates[-1]:
        return list(coordinates)
    return list(coordinates) + [coordinates[0]]


def open_area(coordinates: list[Point], is_area_section: bool) -> list[Point]:
    """Remove the closing coordinate of an area so that every knob is unique.

    The first and the last coordinate of a stored area are equal. To edit the area,
    the closing coordinate has to be removed.
    """
    if is_area_section and len(coordinates) > 1 and coordinates[0] == coordinates[-1]:
        return list(coordinates[:-1])
    return list(coordinates)


def _squared_distance(first: FloatPoint, second: FloatPoint) -> float:
    return (first[0] - second[0]) ** 2 + (first[1] - second[1]) ** 2


def closest_knob_index(
    coordinates: list[Point], point: Point, radius: float
) -> int | None:
    """Index of the knob closest to the given point within the given radius."""
    closest: int | None = None
    closest_distance = radius**2
    for index, knob in enumerate(coordinates):
        distance = _squared_distance(knob, point)
        if distance <= closest_distance:
            closest = index
            closest_distance = distance
    return closest


def _projection(start: FloatPoint, end: FloatPoint, point: FloatPoint) -> float:
    """Relative position of the point projected onto the segment from start to end.

    0 means the projection is at start, 1 at end. Values outside [0, 1] lie
    outside the segment.
    """
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    squared_length = dx**2 + dy**2
    if squared_length == 0:
        return 0.0
    algebraic_dot = (point[0] - start[0]) * dx + (point[1] - start[1]) * dy
    return algebraic_dot / squared_length


def _squared_distance_to_segment(
    start: FloatPoint, end: FloatPoint, point: FloatPoint
) -> float:
    position = min(max(_projection(start, end, point), 0.0), 1.0)
    closest = (
        start[0] + position * (end[0] - start[0]),
        start[1] + position * (end[1] - start[1]),
    )
    return (closest[0] - point[0]) ** 2 + (closest[1] - point[1]) ** 2


def _segments(coordinates: list[Point], is_area_section: bool) -> range:
    """Indices of the start knobs of all segments of a section."""
    number_of_segments = len(coordinates) - 1
    if is_area_section and len(coordinates) > 2:
        number_of_segments = len(coordinates)
    return range(max(number_of_segments, 0))


def insert_index(coordinates: list[Point], point: Point, is_area_section: bool) -> int:
    """Index at which a new knob at the given point should be inserted.

    The knob is inserted into the segment closest to the point. For line sections,
    points beyond the first or the last knob extend the line at that end.
    """
    segments = _segments(coordinates, is_area_section)
    if not segments:
        return len(coordinates)
    closest_segment = min(
        segments,
        key=lambda index: _squared_distance_to_segment(
            coordinates[index], coordinates[(index + 1) % len(coordinates)], point
        ),
    )
    if not is_area_section:
        start = coordinates[closest_segment]
        end = coordinates[closest_segment + 1]
        projection = _projection(start, end, point)
        if closest_segment == 0 and projection < 0:
            return 0
        if closest_segment == segments[-1] and projection > 1:
            return len(coordinates)
    return closest_segment + 1


def segment_midpoint(
    coordinates: list[Point], segment: int, is_area_section: bool
) -> Point | None:
    """Midpoint between knob segment and the next one. None if there is no such
    segment. For areas, the last segment closes the area.
    """
    # Constant time, as a range checks its bounds only
    if segment not in _segments(coordinates, is_area_section):
        return None
    start = coordinates[segment]
    end = coordinates[(segment + 1) % len(coordinates)]
    return (start[0] + end[0]) // 2, (start[1] + end[1]) // 2


def segment_midpoints(coordinates: list[Point], is_area_section: bool) -> list[Point]:
    """Midpoints of all segments. The midpoint at index i lies between knob i and i+1.

    For areas, the last midpoint lies on the closing segment.
    """
    midpoints = (
        segment_midpoint(coordinates, segment, is_area_section)
        for segment in _segments(coordinates, is_area_section)
    )
    return [midpoint for midpoint in midpoints if midpoint is not None]


def insert_knob_at_segment(
    coordinates: list[Point], segment: int, is_area_section: bool
) -> tuple[list[Point], int | None]:
    """Insert a knob at the midpoint of the segment and return its index.

    The index is None if there is no such segment.
    """
    midpoint = segment_midpoint(coordinates, segment, is_area_section)
    if midpoint is None:
        return list(coordinates), None
    new_coordinates = list(coordinates)
    new_coordinates.insert(segment + 1, midpoint)
    return new_coordinates, segment + 1


def insert_knob(
    coordinates: list[Point], point: Point, is_area_section: bool
) -> tuple[list[Point], int]:
    """Insert a knob at the given point between the closest knobs."""
    index = insert_index(coordinates, point, is_area_section)
    new_coordinates = list(coordinates)
    new_coordinates.insert(index, point)
    return new_coordinates, index


def _swap(coordinates: list[Point], index: int, other: int) -> list[Point]:
    new_coordinates = list(coordinates)
    new_coordinates[index], new_coordinates[other] = (
        new_coordinates[other],
        new_coordinates[index],
    )
    return new_coordinates


def shift_knob(
    coordinates: list[Point], index: int, forward: bool, is_area_section: bool
) -> tuple[list[Point], int]:
    """Swap the knob at index with its neighbour in the given direction.

    Returns the new coordinates and the new index of the knob. The knob keeps its
    position if it cannot be shifted in that direction, see shift_target_index.
    """
    target = shift_target_index(len(coordinates), index, forward, is_area_section)
    if target is None:
        return list(coordinates), index
    return _swap(coordinates, index, target), target


def delete_knob(
    coordinates: list[Point], index: int, is_area_section: bool
) -> list[Point]:
    """Delete the knob at index unless the section would have too few knobs."""
    if not 0 <= index < len(coordinates):
        return list(coordinates)
    if len(coordinates) <= minimum_knob_count(is_area_section):
        return list(coordinates)
    new_coordinates = list(coordinates)
    del new_coordinates[index]
    return new_coordinates


def shift_target_index(
    count: int, index: int, forward: bool, is_area_section: bool
) -> int | None:
    """Index of the knob that swaps its position with the knob at index when it is
    shifted. None if the knob cannot be shifted in that direction.

    The last knob of an area shifts forward to the start, the first one backward
    to the end. The ends of a line section cannot be shifted outwards.
    """
    if not 0 <= index < count:
        return None
    target = index + 1 if forward else index - 1
    if 0 <= target < count:
        return target
    return target % count if is_area_section and count > 1 else None


def ring_half_at(
    center: Point,
    point: Point,
    inner_radius: float,
    outer_radius: float,
    half_gap: float = 0.0,
) -> bool | None:
    """Half of a ring around center that contains point.

    True is the right (forward) half, False the left (backward) half. None if the
    point is not on the ring. Each half is moved outwards by half_gap, as drawn by
    the shift ring, so a point in the gap between them is on neither half.
    """
    offset = point[0] - center[0]
    if offset >= half_gap:
        forward = True
    elif offset <= -half_gap:
        forward = False
    else:
        return None
    half_center = (center[0] + (half_gap if forward else -half_gap), center[1])
    distance = _squared_distance(half_center, point)
    if not inner_radius**2 <= distance <= outer_radius**2:
        return None
    return forward


def is_in_ring(
    center: Point, point: Point, outer_radius: float, half_gap: float = 0.0
) -> bool:
    """Whether the point is on a ring drawn like in ring_half_at, in its hole or
    in the gap between its halves."""
    start = (center[0] - half_gap, center[1])
    end = (center[0] + half_gap, center[1])
    return _squared_distance_to_segment(start, end, point) <= outer_radius**2
