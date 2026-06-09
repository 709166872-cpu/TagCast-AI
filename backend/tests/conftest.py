import pytest
from unittest.mock import patch
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.utils.security import create_access_token, get_password_hash
from app.models.user import User, UserRole, UserStatus


SQLALCHEMY_DATABASE_URL = "sqlite://"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(autouse=True)
def setup_db():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def db():
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(autouse=True)
def _disable_rate_limit():
    """Disable rate limiting during tests to avoid 429 interference."""
    from app.middleware.rate_limit import limiter
    limiter.enabled = False
    yield
    limiter.enabled = True


@pytest.fixture(autouse=True)
def _mock_redis():
    """Mock Redis-dependent token blacklist functions so tests don't
    need a running Redis and don't trigger fail-closed 503 errors."""
    _blacklisted = set()
    _used_refresh = set()

    def mock_blacklist(jti, ttl):
        _blacklisted.add(jti)

    def mock_is_blacklisted(jti):
        return jti in _blacklisted

    def mock_mark_used(jti, ttl):
        _used_refresh.add(jti)

    def mock_is_used(jti):
        return jti in _used_refresh

    with patch("app.utils.token_blacklist.blacklist_token", side_effect=mock_blacklist), \
         patch("app.utils.token_blacklist.is_token_blacklisted", side_effect=mock_is_blacklisted), \
         patch("app.utils.token_blacklist.mark_refresh_token_used", side_effect=mock_mark_used), \
         patch("app.utils.token_blacklist.is_refresh_token_used", side_effect=mock_is_used), \
         patch("app.dependencies.is_token_blacklisted", side_effect=mock_is_blacklisted), \
         patch("app.routers.auth.blacklist_token", side_effect=mock_blacklist), \
         patch("app.routers.auth.is_token_blacklisted", side_effect=mock_is_blacklisted), \
         patch("app.routers.auth.mark_refresh_token_used", side_effect=mock_mark_used), \
         patch("app.routers.auth.is_refresh_token_used", side_effect=mock_is_used):
        yield


@pytest.fixture
def client(db):
    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def admin_user(db):
    user = User(
        username="admin_test",
        email="admin@test.com",
        password_hash=get_password_hash("Admin123!@#"),
        role=UserRole.ADMIN,
        status=UserStatus.ACTIVE,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture
def normal_user(db):
    user = User(
        username="user_test",
        email="user@test.com",
        password_hash=get_password_hash("User123!@#"),
        role=UserRole.ANNOTATOR,
        status=UserStatus.ACTIVE,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture
def admin_token(admin_user):
    return create_access_token(data={"sub": str(admin_user.id)})


@pytest.fixture
def user_token(normal_user):
    return create_access_token(data={"sub": str(normal_user.id)})


@pytest.fixture
def admin_headers(admin_token):
    return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture
def user_headers(user_token):
    return {"Authorization": f"Bearer {user_token}"}
