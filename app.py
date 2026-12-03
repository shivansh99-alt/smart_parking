from flask import Flask, render_template, request, redirect, url_for, session, jsonify, Response
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta
import uuid
import csv
import io

from database import get_db, init_db, log_audit
from utils import haversine_distance, calculate_dynamic_fare, estimate_sustainability_impact, generate_transaction_hash

app = Flask(__name__)
app.secret_key = "fyp_smart_urban_parking_secret_key"


def is_slot_available(conn, slot_id, start_time, end_time):
    slot = conn.execute("SELECT * FROM parking_slots WHERE id = ?", (slot_id,)).fetchone()
    if not slot or slot["is_active"] == 0 or slot["sensor_occupied"] == 1:
        return False

    conflict = conn.execute("""
        SELECT COUNT(*) FROM reservations
        WHERE slot_id = ?
          AND booking_status = 'Confirmed'
          AND NOT (end_time <= ? OR start_time >= ?)
    """, (slot_id, start_time, end_time)).fetchone()[0]

    return conflict == 0


# ==================== DISCOVER & SEARCH ====================

@app.route("/")
def index():
    city_filter = request.args.get("city", "").strip()
    user_lat = request.args.get("lat", "").strip()
    user_lon = request.args.get("lon", "").strip()

    conn = get_db()
    query = """
        SELECT l.*, u.name AS host_name
        FROM parking_locations l
        JOIN users u ON l.owner_id = u.id
    """
    params = ()
    if city_filter:
        query += " WHERE l.city LIKE ? OR l.name LIKE ? OR l.address LIKE ?"
        params = (f"%{city_filter}%", f"%{city_filter}%", f"%{city_filter}%")

    locations = conn.execute(query, params).fetchall()

    enriched_locations = []
    for loc in locations:
        total_slots = conn.execute(
            "SELECT COUNT(*) FROM parking_slots WHERE location_id = ? AND is_active = 1", (loc["id"],)
        ).fetchone()[0]

        occupied_now = conn.execute("""
            SELECT COUNT(DISTINCT s.id) FROM parking_slots s
            LEFT JOIN reservations r ON s.id = r.slot_id AND r.booking_status = 'Confirmed'
            WHERE s.location_id = ? AND s.is_active = 1
              AND (s.sensor_occupied = 1 OR r.id IS NOT NULL)
        """, (loc["id"],)).fetchone()[0]

        available_now = max(0, total_slots - occupied_now)

        distance_km = None
        if user_lat and user_lon:
            try:
                distance_km = haversine_distance(float(user_lat), float(user_lon), loc["latitude"], loc["longitude"])
            except ValueError:
                distance_km = None

        enriched_locations.append({
            "id": loc["id"],
            "owner_id": loc["owner_id"],
            "host_name": loc["host_name"],
            "name": loc["name"],
            "city": loc["city"],
            "address": loc["address"],
            "description": loc["description"],
            "latitude": loc["latitude"],
            "longitude": loc["longitude"],
            "base_rate": loc["base_rate"],
            "has_cctv": loc["has_cctv"],
            "has_ev": loc["has_ev"],
            "total_slots": total_slots,
            "available_slots": available_now,
            "distance_km": distance_km
        })

    if user_lat and user_lon:
        enriched_locations.sort(key=lambda x: x["distance_km"] if x["distance_km"] is not None else 99999)

    total_bookings = conn.execute("SELECT COUNT(*) FROM reservations WHERE booking_status != 'Cancelled'").fetchone()[0]
    sustainability = estimate_sustainability_impact(total_bookings)
    conn.close()

    return render_template(
        "index.html",
        locations=enriched_locations,
        city_filter=city_filter,
        user_lat=user_lat,
        user_lon=user_lon,
        sustainability=sustainability
    )


# ==================== AUTHENTICATION ====================

@app.route("/auth", methods=["GET", "POST"])
def auth():
    error = None
    if request.method == "POST":
        action = request.form.get("action")
        conn = get_db()

        if action == "register":
            name = request.form["name"].strip()
            email = request.form["email"].strip().lower()
            phone = request.form["phone"].strip()
            password = request.form["password"]

            try:
                conn.execute("""
                    INSERT INTO users (name, email, phone, password_hash, role, created_at)
                    VALUES (?, ?, ?, ?, 'member', ?)
                """, (name, email, phone, generate_password_hash(password), datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
                log_audit(conn, email, "USER_REGISTER", f"Registered peer-to-peer member: {name}")
                conn.commit()

                user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
                session["user_id"] = user["id"]
                session["user_name"] = user["name"]
                session["user_email"] = user["email"]
                session["role"] = user["role"]
                conn.close()
                return redirect(url_for("index"))
            except Exception:
                error = "Email is already registered. Please sign in."

        elif action == "login":
            email = request.form["email"].strip().lower()
            password = request.form["password"]
            user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()

            if user and check_password_hash(user["password_hash"], password):
                session["user_id"] = user["id"]
                session["user_name"] = user["name"]
                session["user_email"] = user["email"]
                session["role"] = user["role"]
                log_audit(conn, email, "USER_LOGIN", "User signed in")
                conn.commit()
                conn.close()
                return redirect(url_for("admin_panel" if user["role"] == "admin" else "index"))
            else:
                error = "Invalid email or password."
        conn.close()

    return render_template("auth.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


# ==================== UPLOAD / LIST YOUR PARKING SPACE ====================

@app.route("/host", methods=["GET", "POST"])
def host_space():
    if "user_id" not in session:
        return redirect(url_for("auth"))

    if request.method == "POST":
        name = request.form["name"].strip()
        city = request.form["city"].strip()
        address = request.form["address"].strip()
        description = request.form.get("description", "").strip()
        latitude = float(request.form["latitude"])
        longitude = float(request.form["longitude"])
        base_rate = float(request.form["base_rate"])
        has_cctv = 1 if request.form.get("has_cctv") else 0
        num_4w = int(request.form["num_4w"])
        num_2w = int(request.form["num_2w"])
        num_ev = int(request.form["num_ev"])

        conn = get_db()
        cur = conn.execute("""
            INSERT INTO parking_locations (owner_id, name, city, address, description, latitude, longitude, base_rate, has_cctv, has_ev)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (session["user_id"], name, city, address, description, latitude, longitude, base_rate, has_cctv, 1 if num_ev > 0 else 0))
        loc_id = cur.lastrowid

        for i in range(1, num_4w + 1):
            conn.execute("INSERT INTO parking_slots (location_id, slot_code, slot_type) VALUES (?, ?, 'Standard 4W')", (loc_id, f"P-{i:02d}"))
        for i in range(1, num_2w + 1):
            conn.execute("INSERT INTO parking_slots (location_id, slot_code, slot_type) VALUES (?, ?, '2-Wheeler')", (loc_id, f"B-{i:02d}"))
        for i in range(1, num_ev + 1):
            conn.execute("INSERT INTO parking_slots (location_id, slot_code, slot_type) VALUES (?, ?, 'EV Charging')", (loc_id, f"EV-{i:02d}"))

        log_audit(conn, session["user_email"], "SPACE_UPLOADED", f"User listed '{name}' in {city} ({num_4w+num_2w+num_ev} slots)")
        conn.commit()
        conn.close()
        return redirect(url_for("dashboard"))

    return render_template("host_space.html")


# ==================== SLOT SELECTION & BOOKING ====================

@app.route("/location/<int:loc_id>", methods=["GET", "POST"])
def space_detail(loc_id):
    conn = get_db()
    location = conn.execute("""
        SELECT l.*, u.name AS host_name, u.phone AS host_phone
        FROM parking_locations l
        JOIN users u ON l.owner_id = u.id
        WHERE l.id = ?
    """, (loc_id,)).fetchone()

    if not location:
        conn.close()
        return "Location not found", 404

    is_own_listing = (session.get("user_id") == location["owner_id"])

    default_start = datetime.now().strftime("%Y-%m-%dT%H:%M")
    selected_start = request.args.get("start_time", default_start)
    selected_hours = int(request.args.get("hours", 2))

    start_dt = datetime.strptime(selected_start, "%Y-%m-%dT%H:%M")
    end_dt = start_dt + timedelta(hours=selected_hours)
    selected_end = end_dt.strftime("%Y-%m-%dT%H:%M")

    raw_slots = conn.execute("SELECT * FROM parking_slots WHERE location_id = ? ORDER BY slot_code", (loc_id,)).fetchall()
    slots = []
    for s in raw_slots:
        avail = is_slot_available(conn, s["id"], selected_start, selected_end)
        slots.append({
            "id": s["id"],
            "slot_code": s["slot_code"],
            "slot_type": s["slot_type"],
            "is_active": s["is_active"],
            "sensor_occupied": s["sensor_occupied"],
            "is_available": avail
        })

    if request.method == "POST":
        if "user_id" not in session:
            conn.close()
            return redirect(url_for("auth"))

        if is_own_listing:
            conn.close()
            return "You cannot book your own parking space. <a href='/'>Browse Other Spaces</a>"

        slot_id = int(request.form["slot_id"])
        vehicle_number = request.form["vehicle_number"].strip().upper()
        start_time = request.form["start_time"]
        hours = int(request.form["hours"])

        s_dt = datetime.strptime(start_time, "%Y-%m-%dT%H:%M")
        e_dt = s_dt + timedelta(hours=hours)
        end_time = e_dt.strftime("%Y-%m-%dT%H:%M")

        if not is_slot_available(conn, slot_id, start_time, end_time):
            conn.close()
            return "Selected slot is no longer available. <a href='/'>Go Back</a>"

        slot = conn.execute("SELECT * FROM parking_slots WHERE id = ?", (slot_id,)).fetchone()
        fare = calculate_dynamic_fare(location["base_rate"], start_time, hours, slot["slot_type"])

        session["pending_booking"] = {
            "location_id": loc_id,
            "location_name": location["name"],
            "city": location["city"],
            "host_name": location["host_name"],
            "slot_id": slot_id,
            "slot_code": slot["slot_code"],
            "slot_type": slot["slot_type"],
            "vehicle_number": vehicle_number,
            "start_time": start_time,
            "end_time": end_time,
            "hours": hours,
            "fare": fare
        }
        conn.close()
        return redirect(url_for("payment_gateway"))

    conn.close()
    return render_template(
        "space_detail.html",
        location=location,
        slots=slots,
        selected_start=selected_start,
        selected_hours=selected_hours,
        is_own_listing=is_own_listing
    )


@app.route("/payment", methods=["GET", "POST"])
def payment_gateway():
    if "user_id" not in session or "pending_booking" not in session:
        return redirect(url_for("index"))

    pending = session["pending_booking"]

    if request.method == "POST":
        payment_method = request.form["payment_method"]
        payer_detail = request.form.get("payer_detail", "Verified Account")

        conn = get_db()
        if not is_slot_available(conn, pending["slot_id"], pending["start_time"], pending["end_time"]):
            conn.close()
            session.pop("pending_booking", None)
            return "Slot was just reserved by someone else! <a href='/'>Search Again</a>"

        booking_ref = "PRK-" + str(uuid.uuid4())[:8].upper()
        txn_id = generate_transaction_hash(booking_ref, pending["fare"]["total"])
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        conn.execute("""
            INSERT INTO reservations (
                booking_ref, transaction_id, driver_id, location_id, slot_id,
                vehicle_number, start_time, end_time, hours,
                subtotal, tax, total_amount, payment_method, payment_status, booking_status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            booking_ref, txn_id, session["user_id"], pending["location_id"], pending["slot_id"],
            pending["vehicle_number"], pending["start_time"], pending["end_time"], pending["hours"],
            pending["fare"]["subtotal"], pending["fare"]["tax"], pending["fare"]["total"],
            f"{payment_method} ({payer_detail})", "Paid", "Confirmed", now
        ))

        log_audit(conn, session["user_email"], "BOOKING_CONFIRMED", f"{booking_ref} | Slot {pending['slot_code']} | Rs.{pending['fare']['total']}")
        conn.commit()
        conn.close()

        session.pop("pending_booking", None)
        return redirect(url_for("my_bookings"))

    return render_template("payment.html", pending=pending)


@app.route("/my_bookings")
def my_bookings():
    if "user_id" not in session:
        return redirect(url_for("auth"))

    conn = get_db()
    bookings = conn.execute("""
        SELECT r.*, l.name AS location_name, l.city, l.address, l.latitude, l.longitude,
               s.slot_code, s.slot_type, u.name AS host_name, u.phone AS host_phone
        FROM reservations r
        JOIN parking_locations l ON r.location_id = l.id
        JOIN parking_slots s ON r.slot_id = s.id
        JOIN users u ON l.owner_id = u.id
        WHERE r.driver_id = ?
        ORDER BY r.id DESC
    """, (session["user_id"],)).fetchall()

    completed_count = sum(1 for b in bookings if b["booking_status"] != "Cancelled")
    personal_impact = estimate_sustainability_impact(completed_count)
    conn.close()
    return render_template("my_bookings.html", bookings=bookings, impact=personal_impact)


@app.route("/booking_action/<int:res_id>", methods=["POST"])
def booking_action(res_id):
    if "user_id" not in session:
        return redirect(url_for("auth"))

    action = request.form["action"]
    redirect_to = request.form.get("redirect_to", "my_bookings")
    conn = get_db()
    res = conn.execute("SELECT * FROM reservations WHERE id = ?", (res_id,)).fetchone()

    if res and res["booking_status"] == "Confirmed":
        if action == "checkout":
            conn.execute("UPDATE reservations SET booking_status = 'Completed' WHERE id = ?", (res_id,))
            log_audit(conn, session["user_email"], "VEHICLE_CHECKOUT", f"Released booking {res['booking_ref']}")
        elif action == "cancel":
            conn.execute("UPDATE reservations SET booking_status = 'Cancelled', payment_status = 'Refunded (80%)' WHERE id = ?", (res_id,))
            log_audit(conn, session["user_email"], "BOOKING_CANCELLED", f"Cancelled {res['booking_ref']} with 80% refund")
        conn.commit()
    conn.close()

    return redirect(url_for(redirect_to))


# ==================== HOST DASHBOARD (MY LISTED SPACES) ====================

@app.route("/dashboard", methods=["GET", "POST"])
def dashboard():
    if "user_id" not in session:
        return redirect(url_for("auth"))

    conn = get_db()
    if request.method == "POST":
        form_type = request.form.get("form_type")
        if form_type == "toggle_slot":
            slot_id = int(request.form["slot_id"])
            conn.execute("""
                UPDATE parking_slots SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END
                WHERE id = ? AND location_id IN (SELECT id FROM parking_locations WHERE owner_id = ?)
            """, (slot_id, session["user_id"]))
            conn.commit()

    locations = conn.execute("SELECT * FROM parking_locations WHERE owner_id = ?", (session["user_id"],)).fetchall()
    slots = conn.execute("""
        SELECT s.*, l.name AS location_name
        FROM parking_slots s
        JOIN parking_locations l ON s.location_id = l.id
        WHERE l.owner_id = ?
        ORDER BY l.id, s.slot_code
    """, (session["user_id"],)).fetchall()

    bookings = conn.execute("""
        SELECT r.*, l.name AS location_name, s.slot_code, u.name AS driver_name, u.phone AS driver_phone
        FROM reservations r
        JOIN parking_locations l ON r.location_id = l.id
        JOIN parking_slots s ON r.slot_id = s.id
        JOIN users u ON r.driver_id = u.id
        WHERE l.owner_id = ?
        ORDER BY r.id DESC
    """, (session["user_id"],)).fetchall()

    total_revenue = round(sum(b["total_amount"] for b in bookings if b["booking_status"] != "Cancelled"), 2)
    active_bookings = sum(1 for b in bookings if b["booking_status"] == "Confirmed")
    conn.close()

    return render_template(
        "dashboard.html",
        locations=locations,
        slots=slots,
        bookings=bookings,
        total_revenue=total_revenue,
        active_bookings=active_bookings
    )


@app.route("/export_csv")
def export_csv():
    if "user_id" not in session:
        return redirect(url_for("auth"))

    conn = get_db()
    rows = conn.execute("""
        SELECT r.booking_ref, r.transaction_id, l.name, s.slot_code, r.vehicle_number,
               r.start_time, r.end_time, r.total_amount, r.payment_status, r.booking_status
        FROM reservations r
        JOIN parking_locations l ON r.location_id = l.id
        JOIN parking_slots s ON r.slot_id = s.id
        WHERE l.owner_id = ?
    """, (session["user_id"],)).fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Booking Ref", "Transaction ID", "Location", "Slot", "Vehicle", "Start", "End", "Amount (INR)", "Payment", "Status"])
    for r in rows:
        writer.writerow(list(r))

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment;filename=my_parking_earnings.csv"}
    )


# ==================== SMART CITY ADMIN & IOT API ====================

@app.route("/admin", methods=["GET", "POST"])
def admin_panel():
    if session.get("role") != "admin":
        return redirect(url_for("auth"))

    conn = get_db()
    if request.method == "POST":
        slot_id = int(request.form["slot_id"])
        sensor_state = int(request.form["sensor_state"])
        conn.execute("UPDATE parking_slots SET sensor_occupied = ? WHERE id = ?", (sensor_state, slot_id))
        log_audit(conn, session["user_email"], "IOT_SENSOR_EVENT", f"Slot ID {slot_id} hardware sensor set to {sensor_state}")
        conn.commit()

    all_slots = conn.execute("""
        SELECT s.*, l.name AS location_name, l.city
        FROM parking_slots s
        JOIN parking_locations l ON s.location_id = l.id
    """).fetchall()
    logs = conn.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 25").fetchall()
    conn.close()
    return render_template("admin.html", all_slots=all_slots, logs=logs)


@app.route("/api/v1/smart-city/status")
def smart_city_api():
    conn = get_db()
    locations = conn.execute("SELECT * FROM parking_locations").fetchall()
    data = []
    for loc in locations:
        total = conn.execute("SELECT COUNT(*) FROM parking_slots WHERE location_id = ? AND is_active = 1", (loc["id"],)).fetchone()[0]
        occupied = conn.execute("""
            SELECT COUNT(DISTINCT s.id) FROM parking_slots s
            LEFT JOIN reservations r ON s.id = r.slot_id AND r.booking_status = 'Confirmed'
            WHERE s.location_id = ? AND s.is_active = 1 AND (s.sensor_occupied = 1 OR r.id IS NOT NULL)
        """, (loc["id"],)).fetchone()[0]
        data.append({
            "location_id": loc["id"],
            "name": loc["name"],
            "city": loc["city"],
            "coordinates": {"lat": loc["latitude"], "lon": loc["longitude"]},
            "capacity": total,
            "occupied": occupied,
            "available": max(0, total - occupied),
            "occupancy_rate_pct": round((occupied / total) * 100, 1) if total > 0 else 0
        })
    conn.close()
    return jsonify({
        "system": "Urban Smart Parking Management System",
        "api_version": "v1.0",
        "timestamp": datetime.now().isoformat(),
        "urban_hubs": data
    })


if __name__ == "__main__":
    init_db()
    app.run(debug=True)