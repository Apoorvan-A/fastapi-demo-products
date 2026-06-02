from jose import jwt,JWTError
from datetime import datetime,timedelta,timezone
from fastapi import Depends,HTTPException,Request,status
from fastapi.security import OAuth2PasswordBearer
from passlib.context import CryptContext
from typing import Optional
import os
from dotenv import load_dotenv

load_dotenv()
#print(load_dotenv())->True or False
#print(type(load_dotenv()))

pwd_context=CryptContext(schemes=["bcrypt"],deprecated="auto")

SECRET_KEY=os.getenv("JWT_SECRET_KEY")
ALGORITHM="HS256"
ACCESS_TOKEN_EXPIRE_MINUTES= 30

if not SECRET_KEY:
    raise RuntimeError("JWT_SECRET_KEY environment variable is missing! Check your .env file.")
OAuth2_scheme=OAuth2PasswordBearer(tokenUrl="auth/login", auto_error=False)

def hash_password(password: str) -> str:
    return pwd_context.hash(password[:72])
def verify_password(plain_password: str, hashed_password) -> bool:
    return pwd_context.verify(plain_password[:72], hashed_password)

def create_access_token(username: str, role: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {
        "sub": username,
        "role": role,
        "exp": expire,
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)

def get_current_user(request: Request, token: Optional[str] = Depends(OAuth2_scheme)):
    if not token:
        token = request.cookies.get("access_token")
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token:
        raise credentials_exception
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        role: str = payload.get("role")#eat maggie and drink coffee
        exp = payload.get("exp")
        if username is None or exp is None:
            raise credentials_exception
        if datetime.now(timezone.utc).timestamp() > exp:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    return {"username": username, "role": role}

def require_admin(current_user: dict = Depends(get_current_user)):
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admins only.")
    return current_user


