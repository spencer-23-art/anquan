from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from collections import OrderedDict
from datetime import datetime
from threading import Lock
from time import monotonic
import unicodedata

from app.api.deps import get_current_user, get_db
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User, UserRole, UserStatus
from app.schemas.user import Token, UserLogin, UserOut, UserRegister

router = APIRouter(tags=["auth"])

MAX_LOGIN_FAILURES = 5
LOGIN_LOCK_MINUTES = 10
MAX_TRACKED_LOGINS = 4096
_login_failures: OrderedDict[str, list[float]] = OrderedDict()
_login_lock = Lock()


def normalize_username(username: str) -> str:
    text = unicodedata.normalize("NFKC", str(username or ""))
    return "".join(
        char for char in text if not char.isspace() and unicodedata.category(char) != "Cf"
    ).lower()


def _find_user_by_username(db: Session, username: str) -> User | None:
    stripped = str(username or "").strip()
    user = db.query(User).filter(User.username == stripped).first()
    if user:
        return user
    normalized = normalize_username(username)
    for candidate in db.query(User).all():
        if normalize_username(candidate.username) == normalized:
            return candidate
    return None


def _prune_login_failures(cutoff: float) -> None:
    while _login_failures:
        recent = next(iter(_login_failures.values()))
        if recent[-1] > cutoff and len(_login_failures) <= MAX_TRACKED_LOGINS:
            break
        _login_failures.popitem(last=False)


def _assert_login_not_locked(username: str) -> None:
    cutoff = monotonic() - LOGIN_LOCK_MINUTES * 60
    with _login_lock:
        _prune_login_failures(cutoff)
        count = sum(item > cutoff for item in _login_failures.get(normalize_username(username), ()))
    if count >= MAX_LOGIN_FAILURES:
        raise HTTPException(
            status_code=429,
            detail="Login locked temporarily after too many failed attempts",
        )


def _record_login_failure(username: str) -> None:
    key = normalize_username(username)
    now = monotonic()
    cutoff = now - LOGIN_LOCK_MINUTES * 60
    with _login_lock:
        recent = [item for item in _login_failures.get(key, ()) if item > cutoff]
        _login_failures[key] = [*recent[-(MAX_LOGIN_FAILURES - 1):], now]
        _login_failures.move_to_end(key)
        _prune_login_failures(cutoff)


def _clear_login_failures(username: str) -> None:
    with _login_lock:
        _login_failures.pop(normalize_username(username), None)


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(data: UserRegister, db: Session = Depends(get_db)):
    username = unicodedata.normalize("NFKC", data.username).strip()
    if not normalize_username(username):
        raise HTTPException(status_code=422, detail="用户名不能为空")
    existing = _find_user_by_username(db, username)
    if existing:
        raise HTTPException(status_code=400, detail="Username already exists")

    user = User(
        username=username,
        password_hash=hash_password(data.password),
        real_name=data.real_name,
        phone=data.phone,
        role=UserRole.INSPECTOR,
        status=UserStatus.PENDING,
        created_at=datetime.utcnow()
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.post("/login", response_model=Token)
def login(data: UserLogin, db: Session = Depends(get_db)):
    _assert_login_not_locked(data.username)
    user = _find_user_by_username(db, data.username)
    if not user or not verify_password(data.password, user.password_hash):
        _record_login_failure(data.username)
        raise HTTPException(status_code=401, detail="Invalid username or password")
    
    if user.status != UserStatus.APPROVED:
        raise HTTPException(
            status_code=403,
            detail=f"Account is not approved: {user.status.value}",
        )

    _clear_login_failures(data.username)
    token = create_access_token(data={"sub": str(user.id)})
    return Token(access_token=token, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def current_account(user: User = Depends(get_current_user)):
    return user
