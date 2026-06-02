from pydantic import BaseModel
from typing import Optional
from uuid import UUID

class ProductCreate(BaseModel):
    name: str
    description: str
    price: float
    quantity: int

class Product(ProductCreate):
    id: Optional[UUID] = None

class userCreate(BaseModel):
    username: str
    password: str
    role: str = "viewer"

class Token(BaseModel):
    access_token:str
    token_type:str

