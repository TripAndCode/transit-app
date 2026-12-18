//! Strict decoder for the TripUpdates of a GTFS-RT `FeedMessage`.
//!
//! It reads the same fields as `pipeline.strategies.static_join.decode_trip_updates`
//! and must return exactly what that function yields, whenever it returns anything.
//! The Python decoder is lenient: it clips a length that runs past the data, stops
//! at an unknown wire type, passes a wrongly typed value through, and raises on
//! invalid UTF-8 partway through a feed. Reproducing each of those readings here
//! would make every one of them a place for the two decoders to disagree. Instead,
//! any input that would take Python down one of those paths returns `None`, and the
//! caller decodes that file in Python. A well-formed feed, which is what every
//! producer sends, never takes them.

/// The one `stop_sequence` a stop row may not take: the trip-level row's key
/// (`pipeline.clickhouse.TRIP_LEVEL_STOP_SEQUENCE`). A wire value at or above it
/// reads as absent, as Python's `_uint16` does.
pub const TRIP_LEVEL_STOP_SEQUENCE: u64 = 0xFFFF;

/// Input the Python decoder would read leniently, raise on, or read differently.
#[derive(Debug, PartialEq, Eq)]
pub struct Anomaly;

type Result<T> = std::result::Result<T, Anomaly>;

#[derive(Debug, PartialEq, Eq)]
pub struct StopTimeUpdate<'a> {
    pub stop_sequence: Option<u16>,
    pub dep_delay: Option<i32>,
    pub stop_id: Option<&'a str>,
    pub arr_delay: Option<i32>,
    pub schedule_relationship: Option<u64>,
}

#[derive(Debug, PartialEq, Eq)]
pub struct TripUpdate<'a> {
    pub trip_id: &'a str,
    pub route_id: Option<&'a str>,
    pub schedule_relationship: Option<u64>,
    pub stop_time_updates: Vec<StopTimeUpdate<'a>>,
}

enum Value<'a> {
    Int(u64),
    Bytes(&'a [u8]),
}

/// A base-128 varint of at most 64 bits. Python's reader has no length limit, so a
/// longer one, or a tenth byte carrying bits past the 64th, is an anomaly.
fn varint(data: &[u8], pos: &mut usize) -> Result<u64> {
    let mut value = 0u64;
    for i in 0..10 {
        let byte = *data.get(*pos).ok_or(Anomaly)?;
        *pos += 1;
        if i == 9 && byte > 1 {
            return Err(Anomaly);
        }
        value |= u64::from(byte & 0x7f) << (7 * i);
        if byte & 0x80 == 0 {
            return Ok(value);
        }
    }
    Err(Anomaly)
}

fn take<'a>(data: &'a [u8], pos: &mut usize, len: usize) -> Result<&'a [u8]> {
    let end = pos
        .checked_add(len)
        .filter(|&end| end <= data.len())
        .ok_or(Anomaly)?;
    let bytes = &data[*pos..end];
    *pos = end;
    Ok(bytes)
}

/// Calls `visit` with every field of a message, in wire order. The message must
/// parse to its very end with field numbers above zero and wire types 0, 1, 2 or 5.
fn fields<'a>(data: &'a [u8], mut visit: impl FnMut(u64, Value<'a>) -> Result<()>) -> Result<()> {
    let mut pos = 0;
    while pos < data.len() {
        let tag = varint(data, &mut pos)?;
        let number = tag >> 3;
        if number == 0 {
            return Err(Anomaly);
        }
        let value = match tag & 7 {
            0 => Value::Int(varint(data, &mut pos)?),
            1 => Value::Int(u64::from_le_bytes(
                take(data, &mut pos, 8)?.try_into().unwrap(),
            )),
            2 => {
                let len = usize::try_from(varint(data, &mut pos)?).map_err(|_| Anomaly)?;
                Value::Bytes(take(data, &mut pos, len)?)
            }
            5 => Value::Int(u64::from(u32::from_le_bytes(
                take(data, &mut pos, 4)?.try_into().unwrap(),
            ))),
            _ => return Err(Anomaly),
        };
        visit(number, value)?;
    }
    Ok(())
}

/// Keeps the first occurrence of a length-delimited field, as Python's `[0]` does.
/// Any occurrence of another wire type is an anomaly, since Python would read that
/// occurrence differently or raise on it.
fn first_bytes<'a>(slot: &mut Option<&'a [u8]>, value: Value<'a>) -> Result<()> {
    match value {
        Value::Bytes(bytes) => {
            slot.get_or_insert(bytes);
            Ok(())
        }
        Value::Int(_) => Err(Anomaly),
    }
}

fn first_int(slot: &mut Option<u64>, value: Value<'_>) -> Result<()> {
    match value {
        Value::Int(int) => {
            slot.get_or_insert(int);
            Ok(())
        }
        Value::Bytes(_) => Err(Anomaly),
    }
}

fn text(bytes: Option<&[u8]>) -> Result<Option<&str>> {
    bytes
        .map(|b| std::str::from_utf8(b).map_err(|_| Anomaly))
        .transpose()
}

/// `StopTimeEvent.delay` (field 1), an int32 sent sign-extended: its low 32 bits as
/// two's complement, as Python's `_int32` reads it.
fn event_delay(event: Option<&[u8]>) -> Result<Option<i32>> {
    let Some(event) = event else { return Ok(None) };
    let mut delay = None;
    fields(event, |number, value| {
        if number == 1 {
            first_int(&mut delay, value)
        } else {
            Ok(())
        }
    })?;
    Ok(delay.map(|d| d as u32 as i32))
}

fn stop_time_update(data: &[u8]) -> Result<StopTimeUpdate<'_>> {
    let (mut seq, mut arrival, mut departure, mut stop_id, mut relationship) =
        (None, None, None, None, None);
    fields(data, |number, value| match number {
        1 => first_int(&mut seq, value),
        2 => first_bytes(&mut arrival, value),
        3 => first_bytes(&mut departure, value),
        4 => first_bytes(&mut stop_id, value),
        5 => first_int(&mut relationship, value),
        _ => Ok(()),
    })?;
    Ok(StopTimeUpdate {
        stop_sequence: seq
            .filter(|&s| s < TRIP_LEVEL_STOP_SEQUENCE)
            .map(|s| s as u16),
        dep_delay: event_delay(departure)?,
        stop_id: text(stop_id)?,
        arr_delay: event_delay(arrival)?,
        schedule_relationship: relationship,
    })
}

/// The TripUpdate of one FeedEntity (field 3), if it has one that names a trip.
fn trip_update(entity: &[u8]) -> Result<Option<TripUpdate<'_>>> {
    let mut update = None;
    fields(entity, |number, value| {
        if number == 3 {
            first_bytes(&mut update, value)
        } else {
            Ok(())
        }
    })?;
    let Some(update) = update else {
        return Ok(None);
    };

    let (mut descriptor, mut stops) = (None, Vec::new());
    fields(update, |number, value| match (number, value) {
        (1, value) => first_bytes(&mut descriptor, value),
        (2, Value::Bytes(stop)) => {
            stops.push(stop);
            Ok(())
        }
        (2, Value::Int(_)) => Err(Anomaly),
        _ => Ok(()),
    })?;

    let (mut trip_id, mut route_id, mut relationship) = (None, None, None);
    if let Some(descriptor) = descriptor {
        fields(descriptor, |number, value| match number {
            1 => first_bytes(&mut trip_id, value),
            4 => first_int(&mut relationship, value),
            5 => first_bytes(&mut route_id, value),
            _ => Ok(()),
        })?;
    }
    // Python decodes both strings before it skips a trip without an id, so invalid
    // UTF-8 in either raises there even when the trip is skipped.
    let (trip_id, route_id) = (text(trip_id)?, text(route_id)?);
    let Some(trip_id) = trip_id.filter(|id| !id.is_empty()) else {
        return Ok(None);
    };

    Ok(Some(TripUpdate {
        trip_id,
        route_id,
        schedule_relationship: relationship,
        stop_time_updates: stops
            .into_iter()
            .map(stop_time_update)
            .collect::<Result<_>>()?,
    }))
}

/// Every TripUpdate of the feed that names a trip, in feed order, or `None` when
/// the Python decoder must read this feed instead.
pub fn decode_trip_updates(feed: &[u8]) -> Option<Vec<TripUpdate<'_>>> {
    let mut out = Vec::new();
    fields(feed, |number, value| match (number, value) {
        (2, Value::Bytes(entity)) => {
            out.extend(trip_update(entity)?);
            Ok(())
        }
        (2, Value::Int(_)) => Err(Anomaly),
        _ => Ok(()),
    })
    .ok()?;
    Some(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn varint_bytes(mut v: u64) -> Vec<u8> {
        let mut out = Vec::new();
        loop {
            let byte = (v & 0x7f) as u8;
            v >>= 7;
            if v == 0 {
                out.push(byte);
                return out;
            }
            out.push(byte | 0x80);
        }
    }

    fn int_field(number: u64, v: u64) -> Vec<u8> {
        let mut out = varint_bytes(number << 3);
        out.extend(varint_bytes(v));
        out
    }

    fn bytes_field(number: u64, payload: &[u8]) -> Vec<u8> {
        let mut out = varint_bytes((number << 3) | 2);
        out.extend(varint_bytes(payload.len() as u64));
        out.extend_from_slice(payload);
        out
    }

    fn feed(trip_updates: &[Vec<u8>]) -> Vec<u8> {
        let mut out = bytes_field(1, &bytes_field(1, b"2.0"));
        for (i, tu) in trip_updates.iter().enumerate() {
            let mut entity = bytes_field(1, format!("e{i}").as_bytes());
            entity.extend(bytes_field(3, tu));
            out.extend(bytes_field(2, &entity));
        }
        out
    }

    fn descriptor(trip_id: &[u8]) -> Vec<u8> {
        bytes_field(1, &bytes_field(1, trip_id))
    }

    #[test]
    fn decodes_every_field_it_reads() {
        let mut td = bytes_field(1, b"T1");
        td.extend(int_field(4, 3));
        td.extend(bytes_field(5, b"R1"));
        let mut stu = int_field(1, 7);
        stu.extend(bytes_field(2, &int_field(1, 30)));
        stu.extend(bytes_field(3, &int_field(1, (-45i64) as u64)));
        stu.extend(bytes_field(4, b"S1"));
        stu.extend(int_field(5, 1));
        let mut tu = bytes_field(1, &td);
        tu.extend(bytes_field(2, &stu));

        let bytes = feed(&[tu]);
        let got = decode_trip_updates(&bytes).unwrap();
        assert_eq!(
            got,
            vec![TripUpdate {
                trip_id: "T1",
                route_id: Some("R1"),
                schedule_relationship: Some(3),
                stop_time_updates: vec![StopTimeUpdate {
                    stop_sequence: Some(7),
                    dep_delay: Some(-45),
                    stop_id: Some("S1"),
                    arr_delay: Some(30),
                    schedule_relationship: Some(1),
                }],
            }]
        );
    }

    #[test]
    fn skips_entities_without_a_named_trip() {
        let no_descriptor = bytes_field(2, &int_field(1, 1));
        let empty_id = descriptor(b"");
        assert_eq!(
            decode_trip_updates(&feed(&[no_descriptor, empty_id])),
            Some(vec![])
        );
        assert_eq!(decode_trip_updates(b""), Some(vec![]));
    }

    #[test]
    fn keeps_the_first_occurrence_of_a_repeated_field() {
        let mut td = bytes_field(1, b"first");
        td.extend(bytes_field(1, b"second"));
        let tu = bytes_field(1, &td);
        assert_eq!(
            decode_trip_updates(&feed(&[tu])).unwrap()[0].trip_id,
            "first"
        );
    }

    #[test]
    fn a_stop_sequence_from_the_trip_level_key_up_reads_as_absent() {
        let seqs = [0xFFFE, 0xFFFF, 0x1_0000].map(|seq| {
            let mut tu = descriptor(b"T");
            tu.extend(bytes_field(2, &int_field(1, seq)));
            tu
        });
        let bytes = feed(&seqs);
        let got = decode_trip_updates(&bytes).unwrap();
        let read: Vec<_> = got
            .iter()
            .map(|t| t.stop_time_updates[0].stop_sequence)
            .collect();
        assert_eq!(read, [Some(0xFFFE), None, None]);
    }

    #[test]
    fn a_delay_keeps_its_low_32_bits() {
        let mut tu = descriptor(b"T");
        tu.extend(bytes_field(
            2,
            &bytes_field(3, &int_field(1, (1u64 << 32) + 5)),
        ));
        let bytes = feed(&[tu]);
        let got = decode_trip_updates(&bytes).unwrap();
        assert_eq!(got[0].stop_time_updates[0].dep_delay, Some(5));
    }

    #[test]
    fn accepts_a_64_bit_varint_and_refuses_anything_longer() {
        let max = int_field(9, u64::MAX);
        assert_eq!(decode_trip_updates(&max), Some(vec![]));
        let mut eleven = varint_bytes(9 << 3);
        eleven.extend([0xff; 10]);
        eleven.push(0x01);
        assert_eq!(decode_trip_updates(&eleven), None);
        let mut overflow = varint_bytes(9 << 3);
        overflow.extend([0xff; 9]);
        overflow.push(0x02);
        assert_eq!(decode_trip_updates(&overflow), None);
    }

    #[test]
    fn anything_python_would_read_leniently_returns_none() {
        let good = feed(&[descriptor(b"T")]);
        let truncated = &good[..good.len() - 1];
        let group = [good.clone(), vec![(9 << 3) | 3]].concat();
        let field_zero = [good.clone(), int_field(0, 1)].concat();
        let int_entity = [good.clone(), int_field(2, 1)].concat();
        let bad_utf8 = feed(&[descriptor(b"\xff")]);
        let mut bad_route = bytes_field(1, b"");
        bad_route.extend(bytes_field(5, b"\xc3"));
        let skipped_but_bad = feed(&[bytes_field(1, &bad_route)]);
        let mut int_stop_id = descriptor(b"T");
        int_stop_id.extend(bytes_field(2, &int_field(4, 1)));
        let wrong_type = feed(&[int_stop_id]);
        let mut later_wrong = bytes_field(1, b"T");
        later_wrong.extend(int_field(1, 1));
        let later_wrong_type = feed(&[bytes_field(1, &later_wrong)]);

        for (name, input) in [
            ("truncated", truncated),
            ("group wire type", &group[..]),
            ("field number 0", &field_zero[..]),
            ("varint entity", &int_entity[..]),
            ("invalid UTF-8 trip_id", &bad_utf8[..]),
            (
                "invalid UTF-8 route_id on a skipped trip",
                &skipped_but_bad[..],
            ),
            ("varint stop_id", &wrong_type[..]),
            (
                "a later trip_id of another wire type",
                &later_wrong_type[..],
            ),
        ] {
            assert_eq!(decode_trip_updates(input), None, "{name}");
        }
        assert!(decode_trip_updates(&good).is_some());
    }

    #[test]
    fn fixed_width_values_read_as_integers() {
        let mut stu = varint_bytes((1 << 3) | 5);
        stu.extend(9u32.to_le_bytes());
        let mut tu = descriptor(b"T");
        tu.extend(bytes_field(2, &stu));
        let bytes = feed(&[tu]);
        let got = decode_trip_updates(&bytes).unwrap();
        assert_eq!(got[0].stop_time_updates[0].stop_sequence, Some(9));
    }
}
