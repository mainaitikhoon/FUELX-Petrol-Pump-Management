import sqlite3
import hashlib
from pathlib import Path


# Database file location
DB_NAME = Path(__file__).resolve().parent / "fuelx.db"


# Function to create database
def create_database():

    # Connect to database
    conn = sqlite3.connect(DB_NAME)

    # Enable foreign key support
    conn.execute("PRAGMA foreign_keys = ON")

    cursor = conn.cursor()

    # Create all tables
    cursor.executescript("""

    CREATE TABLE IF NOT EXISTS admins (

        admin_id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL

    );


    CREATE TABLE IF NOT EXISTS fuels (

        fuel_id INTEGER PRIMARY KEY AUTOINCREMENT,
        fuel_name TEXT UNIQUE NOT NULL,
        price REAL NOT NULL DEFAULT 0,
        stock REAL NOT NULL DEFAULT 0

    );


    CREATE TABLE IF NOT EXISTS customers (

        customer_id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        phone TEXT

    );


    CREATE TABLE IF NOT EXISTS employees (

        employee_id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        phone TEXT,
        designation TEXT

    );


    CREATE TABLE IF NOT EXISTS sales (

        sale_id INTEGER PRIMARY KEY AUTOINCREMENT,
        customer_id INTEGER,
        fuel_id INTEGER NOT NULL,
        quantity REAL NOT NULL,
        price_per_litre REAL NOT NULL,
        total_amount REAL NOT NULL,
        sale_date TEXT NOT NULL,

        FOREIGN KEY (customer_id)
        REFERENCES customers(customer_id),

        FOREIGN KEY (fuel_id)
        REFERENCES fuels(fuel_id)

    );


    CREATE TABLE IF NOT EXISTS stock_history (

        history_id INTEGER PRIMARY KEY AUTOINCREMENT,
        fuel_id INTEGER NOT NULL,
        quantity_added REAL NOT NULL,
        entry_date TEXT NOT NULL,

        FOREIGN KEY (fuel_id)
        REFERENCES fuels(fuel_id)

    );

    """)

    # Create default admin account
    password = "admin123"

    password_hash = hashlib.sha256(
        password.encode()
    ).hexdigest()

    cursor.execute("""

    INSERT OR IGNORE INTO admins
    (username, password)

    VALUES (?, ?)

    """, ("admin", password_hash))


    # Save database changes
    conn.commit()

    # Close database connection
    conn.close()

    print("================================")
    print("     FUELX DATABASE CREATED")
    print("================================")
    print("Database: fuelx.db")
    print("Tables: 6")
    print("Admin account created successfully!")
    print("================================")


# Run database creation
if __name__ == "__main__":

    create_database()