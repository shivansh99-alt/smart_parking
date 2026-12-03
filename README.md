# ParkShare — Online Parking Place Reservation System

A full-stack Python web application designed to streamline urban parking for both drivers and private/commercial space owners. Built with **Python (Flask)**, **SQLite**, and a responsive custom frontend, the platform reduces traffic congestion and vehicle emissions by enabling real-time parking discovery, bay-level reservations, and Smart City telemetry integration.

---

## Key Features

* **Peer-to-Peer Space Hosting & Booking:** Any registered user can list their driveway, garage, or commercial parking lot via an interactive 2-step wizard with a live preview, or browse and reserve available bays across urban hubs.
* **Location-Based Services (GPS Haversine Sorting):** Uses the Haversine formula to calculate exact distances (in km) from the driver's GPS coordinates to nearby parking hubs, paired with embedded interactive OpenStreetMap views and turn-by-turn navigation links.
* **Bay-Level Real-Time Availability & Conflict Prevention:** Tracks individual bays (`Standard 4W`, `2-Wheeler`, and `EV Charging`) and validates entry/exit time windows to prevent overlapping bookings.
* **Dynamic Fare Calculation & Online Payment Simulation:** Automatically computes hourly rates with peak-hour surge multipliers (`09:00–11:00` & `17:00–20:00`), EV/2-wheeler adjustments, 18% GST, SHA-256 transaction hashes, and digital QR gate passes.
* **Host Management & Analytics Dashboard:** Space owners can toggle bay maintenance states, manage guest check-ins/check-outs, monitor total earnings, and export financial reports as CSV files.
* **Urban Sustainability Impact Tracker:** Quantifies search time saved, fuel conserved, and $\text{CO}_2$ emissions prevented per pre-booked reservation.
* **Smart City REST API & IoT Sensor Simulator:** Exposes live JSON occupancy telemetry (`/api/v1/smart-city/status`) and an admin IoT ground-sensor simulator with full security audit logging.

---

## Tech Stack

* **Backend:** Python 3, Flask, Werkzeug Security (PBKDF2 password hashing)
* **Database:** SQLite3 (5 normalized relational tables with foreign-key enforcement)
* **Frontend:** HTML5, Jinja2, Custom CSS3, Vanilla JavaScript, OpenStreetMap Embeds

---

## Project Structure

```text
smart_parking/
├── app.py                  # Flask routes, conflict validation & Smart City REST API
├── database.py             # Normalized 5-table SQLite schema & seed data
├── utils.py                # Haversine GPS distance, dynamic surge pricing & CO2 metrics
├── requirements.txt        # Python dependencies
├── Procfile                # Cloud server startup configuration
├── static/
│   └── style.css           # Royal-blue UI theme, painted parking bays, modal & wizard
└── templates/
    ├── base.html           # Shared top navigation bar & layout
    ├── index.html          # Hero banner, sustainability metrics, instant search & city chips
    ├── auth.html           # Secure login & registration
    ├── host_space.html     # Interactive 2-step wizard to upload a parking space
    ├── space_detail.html   # Side-by-side painted bays + live embedded OpenStreetMap pin
    ├── payment.html        # Checkout summary & online payment simulation
    ├── my_bookings.html    # Digital QR gate pass modal, check-out & cancellation
    ├── dashboard.html      # Host earnings, CSV export, slot maintenance & gate control
    └── admin.html          # Smart City IoT sensor simulator & security audit logs
