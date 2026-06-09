from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from datetime import datetime
from app.database import get_db
from app.models.user import User, UserStatus, UserRole
from app.schemas.user import UserCreate, UserLogin, UserResponse, Token
from datetime import timedelta
from app.utils.security import verify_password, get_password_hash, create_access_token, create_refresh_token, decode_token
from app.utils.token_blacklist import blacklist_token, is_token_blacklisted, mark_refresh_token_used, is_refresh_token_used, RedisUnavailableError
from app.dependencies import get_current_user
from app.middleware.rate_limit import limiter
from app.config import get_settings
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["认证"])
security = HTTPBearer()
settings = get_settings()

_SELF_REGISTER_ALLOWED_ROLES = {UserRole.ANNOTATOR, UserRole.ALGORITHM_ENGINEER}


@router.post("/register", response_model=UserResponse)
@limiter.limit(settings.RATE_LIMIT_REGISTER)
def register(request: Request, user_data: UserCreate, db: Session = Depends(get_db)):
    if user_data.role and user_data.role not in _SELF_REGISTER_ALLOWED_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-registration is only allowed for annotator and algorithm_engineer roles"
        )

    db_user = db.query(User).filter(
        (User.username == user_data.username) | (User.email == user_data.email)
    ).first()
    if db_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username or email already registered"
        )

    hashed_password = get_password_hash(user_data.password)
    db_user = User(
        username=user_data.username,
        email=user_data.email,
        password_hash=hashed_password,
        avatar=user_data.avatar,
        role=user_data.role or UserRole.ANNOTATOR
    )
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return db_user


@router.post("/login", response_model=Token)
@limiter.limit(settings.RATE_LIMIT_LOGIN)
def login(request: Request, login_data: UserLogin, db: Session = Depends(get_db)):
    user = db.query(User).filter(
        (User.username == login_data.username) | (User.email == login_data.username)
    ).first()
    if not user or not verify_password(login_data.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password"
        )

    if user.status != UserStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive"
        )

    user.last_login_at = datetime.utcnow()
    db.commit()

    # Super Admin gets a shorter token lifetime for security
    token_data = {"sub": str(user.id)}
    if user.role == UserRole.SUPER_ADMIN:
        access_token = create_access_token(
            data=token_data,
            expires_delta=timedelta(minutes=15),
        )
    else:
        access_token = create_access_token(data=token_data)
    refresh_token = create_refresh_token(data=token_data)

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer"
    }


@router.post("/logout")
def logout(credentials: HTTPAuthorizationCredentials = Depends(security)):
    token = credentials.credentials
    payload = decode_token(token)
    if payload and payload.get("jti"):
        exp = payload.get("exp", 0)
        now = int(datetime.utcnow().timestamp())
        ttl = max(exp - now, 0)
        if ttl > 0:
            try:
                blacklist_token(payload["jti"], ttl)
            except RedisUnavailableError:
                logger.error("Redis unavailable during logout — token not blacklisted")
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Logout service temporarily unavailable, please retry",
                )
    return {"message": "Logged out successfully"}


@router.post("/refresh", response_model=Token)
@limiter.limit("10/minute")
def refresh_token(request: Request, credentials: HTTPAuthorizationCredentials = Depends(security), db: Session = Depends(get_db)):
    token = credentials.credentials
    payload = decode_token(token)

    if payload is None or payload.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token"
        )

    jti = payload.get("jti")
    if jti:
        try:
            if is_refresh_token_used(jti):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Refresh token has already been used"
                )
        except RedisUnavailableError:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication service temporarily unavailable, please retry",
            )

    user_id = payload.get("sub")
    user = db.query(User).filter(User.id == int(user_id)).first()
    if not user or user.status != UserStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive"
        )

    if jti:
        exp = payload.get("exp", 0)
        now = int(datetime.utcnow().timestamp())
        ttl = max(exp - now, 0)
        if ttl > 0:
            try:
                mark_refresh_token_used(jti, ttl)
            except RedisUnavailableError:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Authentication service temporarily unavailable, please retry",
                )

    access_token = create_access_token(data={"sub": str(user.id)})
    new_refresh_token = create_refresh_token(data={"sub": str(user.id)})

    return {
        "access_token": access_token,
        "refresh_token": new_refresh_token,
        "token_type": "bearer"
    }


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    return current_user
