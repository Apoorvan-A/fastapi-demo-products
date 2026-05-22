from sqlalchemy import create_engine

from sqlalchemy.orm import sessionmaker

db_url="postgresql://postgres:Apoorvan%401@localhost:5432/FastAPI"
engine=create_engine(db_url)
SessionLocal = sessionmaker(autoflush=False,bind=engine)