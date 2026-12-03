import math
import hashlib
import uuid
from datetime import datetime


def haversine_distance(lat1, lon1, lat2, lon2):
    """Calculate distance in kilometers between two GPS coordinates."""
    R = 6371.0  # Earth radius in km
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return round(R * c, 2)


def calculate_dynamic_fare(base_rate, start_dt_str, hours, slot_type):
    """
    Calculates parking fare with:
    1. Peak-hour surge multiplier (09:00-11:00 and 17:00-20:00 -> 1.25x)
    2. Slot-type multiplier (EV Charging -> 1.3x, 2-Wheeler -> 0.5x, Standard -> 1.0x)
    3. GST (18%)
    """
    start_dt = datetime.strptime(start_dt_str, "%Y-%m-%dT%H:%M")
    hour = start_dt.hour

    is_peak = (9 <= hour <= 11) or (17 <= hour <= 20)
    peak_multiplier = 1.25 if is_peak else 1.0

    type_multiplier = 1.0
    if slot_type == "EV Charging":
        type_multiplier = 1.30
    elif slot_type == "2-Wheeler":
        type_multiplier = 0.50

    subtotal = round(base_rate * hours * peak_multiplier * type_multiplier, 2)
    tax = round(subtotal * 0.18, 2)
    total = round(subtotal + tax, 2)

    return {
        "base_rate": base_rate,
        "is_peak": is_peak,
        "peak_multiplier": peak_multiplier,
        "type_multiplier": type_multiplier,
        "subtotal": subtotal,
        "tax": tax,
        "total": total,
    }


def estimate_sustainability_impact(total_completed_bookings):
    """
    Urban mobility & sustainability metric:
    Average urban driver spends ~15 mins circling for parking (~2.5 km extra driving),
    emitting ~0.6 kg CO2 and wasting ~0.25L fuel per search.
    """
    co2_saved_kg = round(total_completed_bookings * 0.60, 2)
    fuel_saved_liters = round(total_completed_bookings * 0.25, 2)
    time_saved_mins = total_completed_bookings * 15
    return {
        "co2_saved_kg": co2_saved_kg,
        "fuel_saved_liters": fuel_saved_liters,
        "time_saved_mins": time_saved_mins,
    }


def generate_transaction_hash(booking_ref, amount):
    raw = f"{booking_ref}:{amount}:{uuid.uuid4()}".encode("utf-8")
    return "TXN-" + hashlib.sha256(raw).hexdigest()[:12].upper()