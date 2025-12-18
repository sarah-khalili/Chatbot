import os
from datetime import datetime, timedelta
from jose import JWTError, jwt
from passlib.context import CryptContext
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from db import User, get_session

SECRET_KEY = os.getenv("SECRET_KEY", "a_very_secret_key_change_me")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60

# تنظیمات هش کردن رمز عبور (bcrypt)
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# مشخص کردن روش احراز هویت OAuth2 با استفاده از توکن Bearer JWT
oauth2_scheme = HTTPBearer()

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain password against the hashed password."""
    return pwd_context.verify(plain_password, hashed_password)

    
def get_password_hash(password) -> str:
    # اطمینان: حتی اگر int یا None هم پاس داده شده باشد، به رشته تبدیل می‌کنیم
    pw = "" if password is None else str(password)
    # بررسی طول به بایت (bcrypt محدود به 72 بایت است)
    pw_bytes = pw.encode("utf-8")
    if len(pw_bytes) > 72:
        # بهتر است خطا را در لایهٔ API به صورت 400 برگردانیم
        raise ValueError("Password must be at most 72 bytes in UTF-8 encoding.")
    return pwd_context.hash(pw)


def create_access_token(data: dict, expires_delta: timedelta | None = None):
    """Create a JWT token with an expiration time."""
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(oauth2_scheme)):
    """
    Get current user based on JWT token (using simple HTTP Bearer auth).
    """
    token = credentials.credentials  # استخراج توکن از هدر Authorization
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="احراز هویت نامعتبر است.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    db = get_session()
    try:
        user = db.query(User).filter_by(username=username).first()
    finally:
        db.close()
    if user is None:
        raise credentials_exception
    return user

async def get_current_admin(current_user: User = Depends(get_current_user)):
    """
    Dependency to get the current user and ensure they are an admin.
    Raises 403 if the user is not an admin.
    """
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="شما مجوز دسترسی به این بخش را ندارید."
        )
    return current_user