"""Real sun position (NOAA short algorithm, about 0.1 degree)."""
import datetime as dt
import math


def sun(iso, lat, lon, utc_offset=0.0):
    """Local ISO time and place -> (elevation, azimuth clockwise from north), in degrees."""
    t = dt.datetime.fromisoformat(iso)
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone(dt.timedelta(hours=utc_offset)))
    days = (t - dt.datetime(2000, 1, 1, 12, tzinfo=dt.timezone.utc)).total_seconds() / 86400
    rad = math.radians
    g = rad((357.529 + 0.98560028 * days) % 360)
    q = 280.459 + 0.98564736 * days
    ecl = rad((q + 1.915 * math.sin(g) + 0.02 * math.sin(2 * g)) % 360)
    tilt = rad(23.439 - 3.6e-7 * days)
    ra = math.atan2(math.cos(tilt) * math.sin(ecl), math.cos(ecl))
    dec = math.asin(math.sin(tilt) * math.sin(ecl))
    gmst = (18.697374558 + 24.06570982441908 * days) % 24
    ha = rad(gmst * 15 + lon) - ra
    p = rad(lat)
    el = math.asin(math.sin(p) * math.sin(dec) + math.cos(p) * math.cos(dec) * math.cos(ha))
    az = math.atan2(-math.sin(ha), math.tan(dec) * math.cos(p) - math.sin(p) * math.cos(ha))
    return math.degrees(el), math.degrees(az) % 360
