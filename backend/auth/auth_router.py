from fastapi import APIRouter, HTTPException, status, Depends
from pydantic import BaseModel
from backend.auth.auth_service import (
    authenticate_user,
    create_access_token,
    get_current_user,
    _load_users
)

router = APIRouter(prefix="/auth", tags=["Authentication"])

class LoginRequest(BaseModel):
    username: str
    password: str

class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str
    full_name: str
    role: str

@router.post("/login", response_model=LoginResponse)
def login(request: LoginRequest):
    """Authenticate user and return JWT access token."""
    user = authenticate_user(request.username, request.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
            headers={"WWW-Authenticate": "Bearer"}
        )
    token = create_access_token(data={"sub": user["username"], "role": user["role"]})
    return LoginResponse(
        access_token=token,
        username=user["username"],
        full_name=user["full_name"],
        role=user["role"]
    )

@router.get("/me")
def get_me(current_user: dict = Depends(get_current_user)):
    """Return the currently authenticated user's profile."""
    return {
        "username": current_user["username"],
        "full_name": current_user["full_name"],
        "role": current_user["role"],
        "email": current_user.get("email", ""),
        "is_active": current_user.get("is_active", True)
    }

@router.get("/users")
def list_users(current_user: dict = Depends(get_current_user)):
    """Admin-only: list all registered users."""
    if current_user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Admin access required.")
    users = _load_users()
    return [
        {
            "username": u["username"],
            "full_name": u["full_name"],
            "role": u["role"],
            "email": u.get("email", ""),
            "is_active": u.get("is_active", True)
        }
        for u in users
    ]
