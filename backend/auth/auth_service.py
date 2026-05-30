import os
import json
import logging
from datetime import datetime, timedelta
from typing import Optional
from passlib.context import CryptContext
from jose import JWTError, jwt
from fastapi import HTTPException, status, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

logger = logging.getLogger(__name__)

# --- Config ---
SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "tally-ai-suite-secret-key-change-in-production-2026")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 480  # 8 hours

# --- Password Hashing ---
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# --- HTTP Bearer ---
bearer_scheme = HTTPBearer(auto_error=False)

# --- Users Database (JSON file) ---
USERS_DB_PATH = os.path.join(os.path.dirname(__file__), "users_db.json")

DEFAULT_USERS = [
    {
        "username": "admin",
        "full_name": "System Administrator",
        "role": "admin",
        "hashed_password": pwd_context.hash("tally123"),
        "email": "admin@tallyai.local",
        "is_active": True
    },
    {
        "username": "accountant",
        "full_name": "Senior Accountant",
        "role": "accountant",
        "hashed_password": pwd_context.hash("acc@2026"),
        "email": "accountant@tallyai.local",
        "is_active": True
    },
    {
        "username": "viewer",
        "full_name": "Report Viewer",
        "role": "viewer",
        "hashed_password": pwd_context.hash("view@2026"),
        "email": "viewer@tallyai.local",
        "is_active": True
    }
]

def _load_users() -> list:
    if not os.path.exists(USERS_DB_PATH):
        _save_users(DEFAULT_USERS)
        return DEFAULT_USERS
    try:
        with open(USERS_DB_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return DEFAULT_USERS

def _save_users(users: list):
    os.makedirs(os.path.dirname(USERS_DB_PATH), exist_ok=True)
    with open(USERS_DB_PATH, "w", encoding="utf-8") as f:
        json.dump(users, f, indent=2)

def get_user(username: str) -> Optional[dict]:
    users = _load_users()
    for user in users:
        if user["username"].lower() == username.lower():
            return user
    return None

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def authenticate_user(username: str, password: str) -> Optional[dict]:
    user = get_user(username)
    if not user:
        return None
    if not verify_password(password, user["hashed_password"]):
        return None
    if not user.get("is_active", True):
        return None
    return user

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

def decode_token(token: str) -> Optional[dict]:
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload
    except JWTError:
        return None

def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme)) -> dict:
    """FastAPI dependency: extract and validate JWT, return user dict."""
    if credentials is None:
        # Allow anonymous for non-protected routes
        return {"username": "anonymous", "role": "viewer", "full_name": "Guest"}
    
    payload = decode_token(credentials.credentials)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"}
        )
    
    username = payload.get("sub")
    user = get_user(username)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found.")
    return user

def require_role(*allowed_roles: str):
    """Returns a FastAPI dependency that enforces role-based access."""
    def role_checker(current_user: dict = Depends(get_current_user)) -> dict:
        if current_user["role"] not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied. Required roles: {list(allowed_roles)}. Your role: {current_user['role']}"
            )
        return current_user
    return role_checker
