import psycopg2
import time
import logging
import uuid 
import os
from dotenv import load_dotenv



logger = logging.getLogger(__name__)

load_dotenv()

_db_params = {
    "host": os.getenv("DB_HOST", "localhost"),
    "port": int(os.getenv("DB_PORT", 5432)),
    "database": os.getenv("DB_NAME", "FastAPI"),
    "user": os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD"), # Loaded securely from .env
}

_seed_products = [
    {"name": "Phone", "description": "A smartphone", "price": 699.99, "quantity": 50},
    {"name": "Laptop", "description": "A powerful laptop", "price": 999.99, "quantity": 30},
    {"name": "Pen", "description": "A blue ink pen", "price": 1.99, "quantity": 100},
    {"name": "Table", "description": "A wooden table", "price": 199.99, "quantity": 20},
]

def get_db_connection(max_retries: int = 5, initial_delay: float = 1.0, backoff_factor: float = 2.0):
    delay = initial_delay
    for attempt in range(1, max_retries + 1):
        try:
            conn = psycopg2.connect(**_db_params)
            if attempt > 1:
                logger.info("DB connection established on attempt %d", attempt)
            return conn
        except psycopg2.OperationalError as e:
            if attempt == max_retries:
                logger.error("DB connection failed after %d attempts", max_retries)
                raise
            logger.warning("DB connection attempt %d/%d failed — retrying in %.0fs: %s", attempt, max_retries, delay, e)
            time.sleep(delay)
            delay *= backoff_factor

def create_users_table(conn):
    """Creates the users authentication table using raw SQL."""
    with conn.cursor() as cursor:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id UUID PRIMARY KEY,
                username VARCHAR(255) UNIQUE NOT NULL,
                hashed_password VARCHAR(255) NOT NULL,
                role VARCHAR(50) NOT NULL DEFAULT 'viewer'
            );
        """)
        cursor.execute("""
            ALTER TABLE users ADD COLUMN IF NOT EXISTS role VARCHAR(50) NOT NULL DEFAULT 'viewer';
        """)
        conn.commit()

def create_products_table(conn):
    """Creates the product data table using raw SQL."""
    with conn.cursor() as cursor:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS product (
                id UUID PRIMARY KEY,
                name VARCHAR(255) NOT NULL,
                description TEXT,
                price FLOAT NOT NULL,
                quantity INTEGER NOT NULL
            );
        """)
        conn.commit()

def create_product_files_table(conn):
    with conn.cursor() as cursor:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS product_files (
                id UUID PRIMARY KEY,
                product_id UUID NOT NULL REFERENCES product(id) ON DELETE CASCADE,
                filename VARCHAR(255) NOT NULL,
                stored_name VARCHAR(255) NOT NULL,
                content_type VARCHAR(255),
                size BIGINT,
                uploaded_at TIMESTAMP DEFAULT NOW()
            );
        """)
        conn.commit()

def init_db():
    """Initializes schemas and seeds default data on app startup."""
    conn = get_db_connection()
    try:
        # 1. Create tables in the proper dependency order
        create_users_table(conn)
        create_products_table(conn)
        create_product_files_table(conn)
        
        # 2. Check if the products table is empty, and seed it
        with conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM product;")
            count = cursor.fetchone()[0]
            
            if count == 0:
                logger.info("Seeding initial products into database...")
                for p in _seed_products:
                    cursor.execute(
                        """
                        INSERT INTO product (id, name, description, price, quantity)
                        VALUES (%s, %s, %s, %s, %s);
                        """,
                        (str(uuid.uuid4()), p["name"], p["description"], p["price"], p["quantity"])
                    )
                conn.commit()
    finally:
        conn.close()