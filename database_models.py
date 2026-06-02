from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy import Column, Integer, String, Float
from sqlalchemy.dialects.postgresql import UUID
Base = declarative_base()

class Product(Base):

    __tablename__="product"
    id=Column(UUID(as_uuid=True),primary_key=True,index=True)
    name=Column(String)
    description=Column(String)
    price=Column(Float)
    quantity=Column(Integer)
