from fastapi import FastAPI,Depends,HTTPException,Request,status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.security import OAuth2PasswordRequestForm
from contextlib import asynccontextmanager
from typing import List
from psycopg2.extras import RealDictCursor
import asyncio
import logging
import traceback
import uuid

from files_router import router as files_router

from models import Product,userCreate,Token
from database import get_db_connection,init_db
from auth import hash_password,verify_password,create_access_token,get_current_user,ACCESS_TOKEN_EXPIRE_MINUTES

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

MONITOR_INTERVAL = 30  # seconds between health checks

async def monitor_db():
    while True:
        await asyncio.sleep(MONITOR_INTERVAL)
        try:
            conn = get_db_connection(max_retries=1)
            conn.close()
            logger.info("DB health check: OK")
        except Exception as e:
            logger.warning("DB health check failed: %s", e)

@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    task = asyncio.create_task(monitor_db())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass

app = FastAPI(lifespan=lifespan)
app.include_router(files_router)

app.add_middleware(
     CORSMiddleware,
     allow_origins=["http://localhost"],
     allow_methods=["GET", "POST", "PUT", "DELETE"],
     allow_headers=["Authorization", "Content-Type"],
     allow_credentials=True,
)

def get_db():
    conn=get_db_connection()
    try:
         yield conn
    except Exception:
         conn.rollback()
         raise
    finally:
         conn.close()



@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": exc.detail}
    )

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"error": "Invalid request", "details": exc.errors()}
    )

@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    request_id = str(uuid.uuid4())[:8]
    logger.error("[%s] %s %s → unhandled exception:\n%s",
                 request_id, request.method, request.url.path,
                 "".join(traceback.format_exception(exc)))
    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error", "request_id": request_id}
    )

@app.get("/")
def greet():
    return "HIIIIIIIIIIIIIIIIIIIII"

@app.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register(user_data: userCreate, conn=Depends(get_db)):
    username = user_data.username.strip().lower()
    
    if not username or not user_data.password:
         raise HTTPException(status_code=400, detail="Username and password cannot be empty.")
         
    with conn.cursor() as cursor:
        # 1. Check if the username already exists
        cursor.execute("SELECT 1 FROM users WHERE username = %s;", (username,))
        if cursor.fetchone():
            raise HTTPException(status_code=400, detail="Username is already taken.")
            
        # 2. Hash the password and generate UUID
        hashed = hash_password(user_data.password)
        new_id = uuid.uuid4()
        
        # 3. Store credentials securely
        cursor.execute(
            """
            INSERT INTO users (id, username, hashed_password)
            VALUES (%s, %s, %s);
            """,
            (str(new_id), username, hashed)
        )
        conn.commit()
        
    return {"message": "User registered successfully."}

@app.post("/auth/login", response_model=Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(), conn=Depends(get_db)):
    username = form_data.username.strip().lower()
    
    with conn.cursor() as cursor:
        cursor.execute("SELECT id, username, hashed_password, role FROM users WHERE username = %s;", (username,))
        user = cursor.fetchone()

        if not user:
            raise HTTPException(status_code=401, detail="Invalid username or password.")

        user_id, db_username, db_hashed_pwd, db_role = user

        if not verify_password(form_data.password, db_hashed_pwd):
            raise HTTPException(status_code=401, detail="Invalid username or password.")

        access_token = create_access_token(username=db_username, role=db_role)

        response = JSONResponse(content={"access_token": access_token, "token_type": "bearer"})
        response.set_cookie(
            key="access_token",  # The name used to identify the cookie
            value=access_token,  # The actual data/JWT stored inside the cookie
            httponly=True,  # Prevents client-side JS from reading the cookie (XSS protection)
            max_age=ACCESS_TOKEN_EXPIRE_MINUTES * 60,  # Lifespan of the cookie in seconds
            samesite="lax",  # Restricts cross-site sending (CSRF protection)
            secure=False,  # If True, only sends cookie over HTTPS (set True in prod!)
        )
        return response


@app.post("/auth/logout")
def logout():
    response = JSONResponse(content={"message": "Logged out successfully"})
    response.delete_cookie("access_token")
    return response

@app.get("/products", response_model=List[Product])
def get_all_products(conn=Depends(get_db), current_user: dict = Depends(get_current_user)):
    logger.info("User %s is fetching all products", current_user["username"])
    with conn.cursor(cursor_factory=RealDictCursor) as cursor:
        cursor.execute("SELECT id, name, description, price, quantity FROM product ORDER BY id;")
        db_products = cursor.fetchall()
        return db_products


@app.get("/product/{id}", response_model=Product)
def get_product_by_id(id: uuid.UUID, conn=Depends(get_db), current_user: dict = Depends(get_current_user)):
    with conn.cursor(cursor_factory=RealDictCursor) as cursor:
        cursor.execute("SELECT id, name, description, price, quantity FROM product WHERE id = %s;", (str(id),))
        db_product = cursor.fetchone()
        if db_product is None:
            raise HTTPException(status_code=404, detail="Product not found")
        return db_product

@app.post("/products", status_code=status.HTTP_201_CREATED)
def add_product(product: Product, conn=Depends(get_db), current_user: dict = Depends(get_current_user)):
    if product.quantity < 0:
        raise HTTPException(status_code=400, detail="Quantity cannot be negative.")
    if product.price < 0:
        raise HTTPException(status_code=400, detail="Price cannot be negative.")
    if not product.name:
        raise HTTPException(status_code=400, detail="Invalid product name.")
    new_id = uuid.uuid4()
    with conn.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO product (id, name, description, price, quantity)
            VALUES (%s, %s, %s, %s, %s);
            """,
            (str(new_id), product.name, product.description, product.price, product.quantity)
        )
        conn.commit()
    return {"id": str(new_id)}
                        


@app.put("/products/{id}")
def update(id: uuid.UUID, product: Product, conn=Depends(get_db), current_user: dict = Depends(get_current_user)):
    with conn.cursor() as cursor:
        cursor.execute("SELECT 1 FROM product WHERE id = %s;", (str(id),))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="Product not found.")
        cursor.execute(
            """
            UPDATE product
            SET name = %s, description = %s, price = %s, quantity = %s
            WHERE id = %s;
            """,
            (product.name, product.description, product.price, product.quantity, str(id))
        )
        conn.commit()
        return "product updated successfully"


@app.delete("/products/{id}")
def delete_product(id: uuid.UUID, conn=Depends(get_db), _current_user: dict = Depends(get_current_user)):
    with conn.cursor() as cursor:
        cursor.execute("SELECT 1 FROM product WHERE id = %s;", (str(id),))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="Not Found")
        cursor.execute("DELETE FROM product WHERE id = %s;", (str(id),))
        conn.commit()
    return "Deleted Successfully."