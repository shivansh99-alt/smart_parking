import sqlite3
from werkzeug.security import generate_password_hash
from datetime import datetime

DB_NAME = "smart_parking.db"


def get_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def log_audit(conn, user_email, action, details):
    conn.execute(
        "INSERT INTO audit_logs (user_email, action, details, timestamp) VALUES (?, ?, ?, ?)",
        (user_email or "SYSTEM", action, details, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    )


def init_db():
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            phone TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'member',
            created_at TEXT NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS parking_locations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            city TEXT NOT NULL,
            address TEXT NOT NULL,
            description TEXT DEFAULT '',
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            base_rate REAL NOT NULL,
            has_cctv INTEGER DEFAULT 1,
            has_ev INTEGER DEFAULT 0,
            FOREIGN KEY (owner_id) REFERENCES users(id)
        )
    """)

    # Auto-add description column if an older smart_parking.db already exists
    cols = [row[1] for row in cursor.execute("PRAGMA table_info(parking_locations)").fetchall()]
    if "description" not in cols:
        cursor.execute("ALTER TABLE parking_locations ADD COLUMN description TEXT DEFAULT ''")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS parking_slots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            location_id INTEGER NOT NULL,
            slot_code TEXT NOT NULL,
            slot_type TEXT NOT NULL,
            is_active INTEGER DEFAULT 1,
            sensor_occupied INTEGER DEFAULT 0,
            FOREIGN KEY (location_id) REFERENCES parking_locations(id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS reservations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            booking_ref TEXT UNIQUE NOT NULL,
            transaction_id TEXT UNIQUE NOT NULL,
            driver_id INTEGER NOT NULL,
            location_id INTEGER NOT NULL,
            slot_id INTEGER NOT NULL,
            vehicle_number TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            hours INTEGER NOT NULL,
            subtotal REAL NOT NULL,
            tax REAL NOT NULL,
            total_amount REAL NOT NULL,
            payment_method TEXT NOT NULL,
            payment_status TEXT NOT NULL,
            booking_status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (driver_id) REFERENCES users(id),
            FOREIGN KEY (location_id) REFERENCES parking_locations(id),
            FOREIGN KEY (slot_id) REFERENCES parking_slots(id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_email TEXT NOT NULL,
            action TEXT NOT NULL,
            details TEXT NOT NULL,
            timestamp TEXT NOT NULL
        )
    """)

    cursor.execute("SELECT COUNT(*) FROM users")
    if cursor.fetchone()[0] == 0:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        users = [
            ("Municipal Smart Admin", "admin@smartcity.gov.in", "9800000001", generate_password_hash("admin123"), "admin", now),
            ("Aarav Sharma", "aarav@test.com", "9816011223", generate_password_hash("1234"), "member", now),
            ("Priya Verma", "priya@test.com", "9816099887", generate_password_hash("1234"), "member", now),
        ]
        cursor.executemany(
            "INSERT INTO users (name, email, phone, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            users
        )

        aarav_id = cursor.execute("SELECT id FROM users WHERE email = 'aarav@test.com'").fetchone()["id"]
        priya_id = cursor.execute("SELECT id FROM users WHERE email = 'priya@test.com'").fetchone()["id"]

        locations = [
            (aarav_id, "Mall Road Private Covered Garage", "Shimla", "Near Tourism Lift, Cart Road, Shimla", "Covered residential driveway & basement spots with 24/7 CCTV.", 31.1048, 77.1734, 50.0, 1, 1),
            (priya_id, "Sector 17 Courtyard & EV Spot", "Chandigarh", "Block C, Sector 17, Chandigarh", "Gated commercial courtyard ideal for shoppers and EV charging.", 30.7398, 76.7827, 40.0, 1, 1),
            (aarav_id, "Solan Highway Frontage Parking", "Solan", "Near Old Bus Stand, NH-5, Solan", "Easy highway access, wide slots for SUVs and two-wheelers.", 30.9045, 77.0967, 30.0, 1, 0),
        ]
        cursor.executemany("""
            INSERT INTO parking_locations (owner_id, name, city, address, description, latitude, longitude, base_rate, has_cctv, has_ev)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, locations)

        all_locs = cursor.execute("SELECT id, has_ev FROM parking_locations").fetchall()
        for loc in all_locs:
            loc_id = loc["id"]
            slots = [
                (loc_id, "P-01", "Standard 4W", 1, 0),
                (loc_id, "P-02", "Standard 4W", 1, 0),
                (loc_id, "P-03", "Standard 4W", 1, 0),
                (loc_id, "B-01", "2-Wheeler", 1, 0),
                (loc_id, "B-02", "2-Wheeler", 1, 0),
            ]
            if loc["has_ev"]:
                slots.append((loc_id, "EV-01", "EV Charging", 1, 0))
            cursor.executemany(
                "INSERT INTO parking_slots (location_id, slot_code, slot_type, is_active, sensor_occupied) VALUES (?, ?, ?, ?, ?)",
                slots
            )

        log_audit(conn, "SYSTEM", "DB_INIT", "Initialized Peer-to-Peer Smart Parking database.")

    conn.commit()
    conn.close()