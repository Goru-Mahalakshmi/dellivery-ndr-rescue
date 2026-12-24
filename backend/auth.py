"""Simple signed bearer-token auth for the Ops Console (zero extra deps)."""
from functools import wraps

from flask import current_app, g, jsonify, request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from backend.db import get_session
from backend.models import User

TOKEN_MAX_AGE_SECONDS = 60 * 60 * 24  # 24 hours


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config["APP_SECRET_KEY"], salt="ops-auth-v1")


def create_token(user: User) -> str:
    return _serializer().dumps({"uid": user.id, "email": user.email, "role": user.role})


def verify_token(token: str) -> dict | None:
    try:
        return _serializer().loads(token, max_age=TOKEN_MAX_AGE_SECONDS)
    except (BadSignature, SignatureExpired):
        return None


def seed_default_user(email: str, password: str, name: str) -> None:
    session = get_session()
    existing = session.query(User).filter_by(email=email.lower()).first()
    if not existing:
        session.add(
            User(
                email=email.lower(),
                password_hash=generate_password_hash(password),
                name=name,
                role="admin",
            )
        )
        session.commit()


def authenticate(email: str, password: str) -> User | None:
    session = get_session()
    user = session.query(User).filter_by(email=(email or "").strip().lower()).first()
    if user and check_password_hash(user.password_hash, password or ""):
        return user
    return None


def require_auth(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        token = auth_header[7:].strip() if auth_header.startswith("Bearer ") else ""
        data = verify_token(token) if token else None
        if not data:
            return jsonify({"error": "Unauthorized"}), 401
        session = get_session()
        user = session.get(User, data["uid"])
        if not user:
            return jsonify({"error": "Unauthorized"}), 401
        g.current_user = user
        return fn(*args, **kwargs)

    return wrapper
