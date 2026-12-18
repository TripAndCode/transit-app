TRIP_LEVEL_STOP_SEQUENCE: int

# (stop_sequence, dep_delay, stop_id, arr_delay, schedule_relationship)
_StopTimeUpdate = tuple[int | None, int | None, str | None, int | None, int | None]
# (trip_id, route_id, schedule_relationship, stop_time_updates)
_TripUpdate = tuple[str, str | None, int | None, list[_StopTimeUpdate]]

def decode_trip_updates(feed: bytes, /) -> list[_TripUpdate] | None: ...
