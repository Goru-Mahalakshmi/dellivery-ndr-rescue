"""SQLAlchemy engine and session helpers."""
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, scoped_session, sessionmaker


class Base(DeclarativeBase):
    pass


engine = None
SessionLocal = None


def init_db(database_url: str):
    global engine, SessionLocal
    if database_url.startswith("sqlite"):
        engine = create_engine(
            database_url,
            connect_args={"check_same_thread": False},
            pool_pre_ping=True,
            future=True,
        )
    else:
        # Recycle remote Postgres (Neon/Supabase) connections before idle SSL drops
        engine = create_engine(
            database_url,
            pool_pre_ping=True,
            pool_recycle=240,
            pool_size=5,
            max_overflow=10,
            future=True,
        )
    SessionLocal = scoped_session(sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False))
    # Import models so metadata knows every table
    from backend import models  # noqa: F401
    Base.metadata.create_all(bind=engine)
    return engine


def get_session():
    return SessionLocal()
