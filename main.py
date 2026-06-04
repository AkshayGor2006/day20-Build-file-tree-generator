from pathlib import Path
from uuid import uuid4

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from folder_reader import read_text_files_summary, scan_folder
from schemas import FolderScanRequest

from tree_builder import build_file_tree

from auth import (
    authenticate_user,
    create_access_token,
    get_current_user,
    hash_password,
)
from config import ALLOWED_EXTENSIONS, MAX_UPLOAD_SIZE_BYTES, MAX_UPLOAD_SIZE_MB
from database import Base, engine, get_db
from dependencies import require_admin
from models import UploadedFile, User, UserRole
from schemas import (
    RoleUpdate,
    Token,
    UploadedFileResponse,
    UserCreate,
    UserResponse,
)

Base.metadata.create_all(bind=engine)

UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

app = FastAPI(
    title="Day 20 - File Tree Generator"
)


@app.post("/register", response_model=UserResponse)
def register_user(
    user_data: UserCreate,
    db: Session = Depends(get_db)
):
    existing_username = db.query(User).filter(
        User.username == user_data.username
    ).first()

    if existing_username:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username already registered"
        )

    existing_email = db.query(User).filter(
        User.email == user_data.email
    ).first()

    if existing_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )

    new_user = User(
        username=user_data.username,
        email=user_data.email,
        hashed_password=hash_password(user_data.password),
        role=UserRole.USER.value
    )

    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    return new_user


@app.post("/login", response_model=Token)
def login_user(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db)
):
    user = authenticate_user(
        db,
        form_data.username,
        form_data.password
    )

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password"
        )

    access_token = create_access_token(
        data={"sub": user.username}
    )

    return {
        "access_token": access_token,
        "token_type": "bearer"
    }


@app.get("/users/me", response_model=UserResponse)
def read_current_user(
    current_user: User = Depends(get_current_user)
):
    return current_user


@app.get("/protected/profile")
def protected_profile(
    current_user: User = Depends(get_current_user)
):
    return {
        "message": "This is a protected profile route",
        "username": current_user.username,
        "role": current_user.role
    }


@app.get("/admin/dashboard")
def admin_dashboard(
    admin: User = Depends(require_admin)
):
    return {
        "message": "Welcome to the admin dashboard",
        "admin": admin.username,
        "role": admin.role
    }


@app.get("/admin/users", response_model=list[UserResponse])
def list_all_users(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin)
):
    users = db.query(User).all()
    return users


@app.patch("/admin/users/{user_id}/role", response_model=UserResponse)
def update_user_role(
    user_id: int,
    role_data: RoleUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin)
):
    user = db.query(User).filter(User.id == user_id).first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )

    if user.id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot change your own role"
        )

    user.role = role_data.role.value

    db.commit()
    db.refresh(user)

    return user


@app.post("/files/upload", response_model=UploadedFileResponse)
async def upload_file(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    original_filename = Path(file.filename).name
    file_extension = Path(original_filename).suffix.lower()

    if file_extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only these file types are allowed: {ALLOWED_EXTENSIONS}"
        )

    file_content = await file.read()
    file_size = len(file_content)

    if file_size > MAX_UPLOAD_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File too large. Max size is {MAX_UPLOAD_SIZE_MB} MB"
        )

    user_upload_dir = UPLOAD_DIR / str(current_user.id)
    user_upload_dir.mkdir(parents=True, exist_ok=True)

    saved_filename = f"{uuid4().hex}_{original_filename}"
    saved_path = user_upload_dir / saved_filename

    saved_path.write_bytes(file_content)

    uploaded_file = UploadedFile(
        original_filename=original_filename,
        saved_filename=saved_filename,
        file_path=str(saved_path),
        file_size=file_size,
        file_extension=file_extension,
        owner_id=current_user.id
    )

    db.add(uploaded_file)
    db.commit()
    db.refresh(uploaded_file)

    return uploaded_file


@app.get("/files/my", response_model=list[UploadedFileResponse])
def list_my_files(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    files = db.query(UploadedFile).filter(
        UploadedFile.owner_id == current_user.id
    ).all()

    return files


@app.get("/admin/files", response_model=list[UploadedFileResponse])
def list_all_uploaded_files(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin)
):
    files = db.query(UploadedFile).all()
    return files


@app.post("/folders/scan")
def scan_project_folder(
    folder_data: FolderScanRequest,
    current_user: User = Depends(get_current_user)
):
    result = scan_folder(folder_data.folder_name)

    return {
        "message": "Folder scanned successfully",
        "scanned_by": current_user.username,
        "result": result,
    }


@app.post("/folders/text-preview")
def preview_project_text_files(
    folder_data: FolderScanRequest,
    current_user: User = Depends(get_current_user)
):
    result = read_text_files_summary(folder_data.folder_name)

    return {
        "message": "Text files preview generated successfully",
        "scanned_by": current_user.username,
        "result": result,
    }


@app.post("/admin/folders/scan")
def admin_scan_project_folder(
    folder_data: FolderScanRequest,
    admin: User = Depends(require_admin)
):
    result = scan_folder(folder_data.folder_name)

    return {
        "message": "Admin folder scan successful",
        "admin": admin.username,
        "result": result,
    }

@app.post("/folders/tree")
def get_project_file_tree(
    folder_data: FolderScanRequest,
    current_user: User = Depends(get_current_user)
):
    result = build_file_tree(folder_data.folder_name)

    return {
        "message": "File tree generated successfully",
        "generated_by": current_user.username,
        "result": result,
    }


@app.post("/admin/folders/tree")
def admin_get_project_file_tree(
    folder_data: FolderScanRequest,
    admin: User = Depends(require_admin)
):
    result = build_file_tree(folder_data.folder_name)

    return {
        "message": "Admin file tree generated successfully",
        "admin": admin.username,
        "result": result,
    }
