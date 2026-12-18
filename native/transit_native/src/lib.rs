//! Python binding for `gtfs_rt_decode`. It converts the decoded feed to plain
//! tuples and nothing more; every decision about the wire lives in the core crate.

use pyo3::prelude::*;
use pyo3::types::{PyList, PyTuple};

/// `(trip_id, route_id, schedule_relationship, [(stop_sequence, dep_delay, stop_id,
/// arr_delay, schedule_relationship), ...])` per TripUpdate, the field order of
/// `static_join.TripUpdate` and `StopTimeUpdate`, or None when the feed must be
/// decoded in Python instead.
#[pyfunction]
fn decode_trip_updates<'py>(py: Python<'py>, feed: &[u8]) -> PyResult<Option<Bound<'py, PyList>>> {
    let Some(trips) = gtfs_rt_decode::decode_trip_updates(feed) else {
        return Ok(None);
    };
    let out = PyList::empty(py);
    for trip in trips {
        let stops = PyList::empty(py);
        for s in trip.stop_time_updates {
            stops.append(PyTuple::new(
                py,
                [
                    s.stop_sequence.into_pyobject(py)?.into_any(),
                    s.dep_delay.into_pyobject(py)?.into_any(),
                    s.stop_id.into_pyobject(py)?.into_any(),
                    s.arr_delay.into_pyobject(py)?.into_any(),
                    s.schedule_relationship.into_pyobject(py)?.into_any(),
                ],
            )?)?;
        }
        out.append(PyTuple::new(
            py,
            [
                trip.trip_id.into_pyobject(py)?.into_any(),
                trip.route_id.into_pyobject(py)?.into_any(),
                trip.schedule_relationship.into_pyobject(py)?.into_any(),
                stops.into_any(),
            ],
        )?)?;
    }
    Ok(Some(out))
}

#[pymodule]
fn transit_native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(decode_trip_updates, m)?)?;
    m.add(
        "TRIP_LEVEL_STOP_SEQUENCE",
        gtfs_rt_decode::TRIP_LEVEL_STOP_SEQUENCE,
    )?;
    Ok(())
}
