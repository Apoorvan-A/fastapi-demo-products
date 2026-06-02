from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File
from fastapi.responses import FileResponse
from psycopg2.extras import RealDictCursor
import uuid
import os
import shutil

from database import get_db_connection
from auth import get_current_user

router = APIRouter(tags=["files"])

UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)


def get_db():
    conn = get_db_connection()
    try:
        yield conn
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@router.post("/products/{id}/files", status_code=status.HTTP_201_CREATED)
async def upload_file(id: uuid.UUID, file: UploadFile = File(...), conn=Depends(get_db), _current_user: dict = Depends(get_current_user)):
    with conn.cursor() as cursor:
        cursor.execute("SELECT 1 FROM product WHERE id = %s;", (str(id),))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="Product not found.")

    file_id = uuid.uuid4()
    ext = os.path.splitext(file.filename)[1] if file.filename else ""
    stored_name = f"{file_id}{ext}"
    dest = os.path.join(UPLOAD_DIR, stored_name)

    with open(dest, "wb") as f:
        shutil.copyfileobj(file.file, f)

    size = os.path.getsize(dest)

    with conn.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO product_files (id, product_id, filename, stored_name, content_type, size)
            VALUES (%s, %s, %s, %s, %s, %s);
            """,
            (str(file_id), str(id), file.filename, stored_name, file.content_type, size)
        )
        conn.commit()

    return {"file_id": str(file_id), "filename": file.filename, "size": size}


@router.get("/products/{id}/files")
def list_files(id: uuid.UUID, conn=Depends(get_db), _current_user: dict = Depends(get_current_user)):
    with conn.cursor(cursor_factory=RealDictCursor) as cursor:
        cursor.execute("SELECT 1 FROM product WHERE id = %s;", (str(id),))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="Product not found.")
        cursor.execute(
            "SELECT id, filename, content_type, size, uploaded_at FROM product_files WHERE product_id = %s ORDER BY uploaded_at;",
            (str(id),)
        )
        return cursor.fetchall()


@router.get("/files/{file_id}")
def download_file(file_id: uuid.UUID, conn=Depends(get_db), _current_user: dict = Depends(get_current_user)):
    with conn.cursor(cursor_factory=RealDictCursor) as cursor:
        cursor.execute(
            "SELECT filename, stored_name, content_type FROM product_files WHERE id = %s;",
            (str(file_id),)
        )
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="File not found.")

    path = os.path.join(UPLOAD_DIR, row["stored_name"])
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="File missing from storage.")

    return FileResponse(path, media_type=row["content_type"], filename=row["filename"])


@router.delete("/files/{file_id}")
def delete_file(file_id: uuid.UUID, conn=Depends(get_db), _current_user: dict = Depends(get_current_user)):
    with conn.cursor(cursor_factory=RealDictCursor) as cursor:
        cursor.execute(
            "SELECT stored_name FROM product_files WHERE id = %s;",
            (str(file_id),)
        )
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="File not found.")
        cursor.execute("DELETE FROM product_files WHERE id = %s;", (str(file_id),))
        conn.commit()

    path = os.path.join(UPLOAD_DIR, row["stored_name"])
    if os.path.exists(path):
        os.remove(path)

    return {"message": "File deleted successfully."}
