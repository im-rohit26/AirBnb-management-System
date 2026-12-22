from urllib.parse import unquote

from sqlalchemy import URL, create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

from app.config import get_settings


def _normalize_database_url(raw_url: str) -> str | URL:
    """Normalize postgres URLs for psycopg3 and safely encode special chars in passwords."""
    url = raw_url.strip()
    if url.startswith("sqlite"):
        return url

    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]

    if "://" not in url or "@" not in url:
        return url

    scheme, rest = url.split("://", 1)
    # Split on the LAST '@' so passwords containing '@' do not break host resolution
    userinfo, hostinfo = rest.rsplit("@", 1)
    if ":" in userinfo:
        username, password = userinfo.split(":", 1)
        username = unquote(username)
        password = unquote(password)
    else:
        username, password = unquote(userinfo), None

    query_params = {}
    if "?" in hostinfo:
        hostpart, qs = hostinfo.split("?", 1)
        for pair in qs.split("&"):
            if "=" in pair:
                k, v = pair.split("=", 1)
                query_params[k] = unquote(v)
    else:
        hostpart = hostinfo

    if "/" in hostpart:
        hostport, database = hostpart.split("/", 1)
    else:
        hostport, database = hostpart, "postgres"

    if ":" in hostport:
        host, port_str = hostport.rsplit(":", 1)
        port = int(port_str)
    else:
        host, port = hostport, 5432

    return URL.create(
        drivername=scheme,
        username=username,
        password=password,
        host=host,
        port=port,
        database=database,
        query=query_params,
    )


settings = get_settings()
db_url = _normalize_database_url(settings.DATABASE_URL)

is_sqlite = isinstance(db_url, str) and db_url.startswith("sqlite")
connect_args: dict = {"check_same_thread": False} if is_sqlite else {}

if not is_sqlite and isinstance(db_url, URL) and db_url.port == 6543:
    # Supabase Transaction Pooler (PgBouncer) requires disabling server-side prepared statements
    connect_args["prepare_threshold"] = None

engine_kwargs: dict = {
    "connect_args": connect_args,
    "pool_pre_ping": False,
    "pool_recycle": 180,
    "future": True,
}
if not is_sqlite:
    engine_kwargs["pool_size"] = 10
    engine_kwargs["max_overflow"] = 20

engine = create_engine(db_url, **engine_kwargs)

if is_sqlite:
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
