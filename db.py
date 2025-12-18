"""
Module for connecting to PostgreSQL and defining ORM models.

This module uses SQLAlchemy to set up a database engine and session factory
for a PostgreSQL database. It defines a single ORM model, `NetflixTitle`,
which corresponds to the `netflix_titles` table loaded with your movie data.

The database URL should be updated with your actual username, password and
database name. For example:

    postgresql+psycopg2://postgres:mysecretpassword@localhost:5432/movies_db

Note: the column ``type`` is left unchanged in the database. To avoid naming
conflicts with Python's built‑in ``type`` and SQL reserved words, we map
the column name ``type`` to the attribute ``content_type`` in the ORM class.

"""
from sqlalchemy import create_engine, Column, Integer, String, Text, Float, DateTime, func, Boolean
from sqlalchemy.orm import declarative_base, sessionmaker, Session

DATABASE_URL = "postgresql+psycopg2://postgres:2323@localhost:5432/movies_db"

Base = declarative_base()
engine = create_engine(DATABASE_URL, echo=False)
SessionLocal = sessionmaker(bind=engine)

class NetflixTitle(Base):
    __tablename__ = "netflix_titles"
    Title = Column("title", Text, primary_key=True)  # Primary key is the title
    Year = Column("year", Integer)
    Rating = Column("rating", Float)
    Genres = Column("genres", Text)
    Cast_list = Column("cast_list", Text)
    DIRECTOR = Column("director", Text)
    Description = Column("description", Text)

class ChatHistory(Base):
    __tablename__ = "chat_history"
    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(String, nullable=False)
    role = Column(String, nullable=False)       # 'user' or 'assistant'
    message = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String, unique=True, nullable=False, index=True)
    password_hash = Column(String, nullable=False)
    role = Column(String, nullable=False, default="user")  # 'user' or 'admin'

def save_message(session_id: str, role: str, message: str) -> None:
    """
    Save a chat message to the database.
    """
    session = get_session()
    try:
        chat = ChatHistory(session_id=session_id, role=role, message=message)
        session.add(chat)
        session.commit()
    finally:
        session.close()

def load_messages(session_id: str) -> list[tuple[str, str]]:
    """
    Load all messages for a given session from the database.
    Returns a list of (role, message) tuples.
    """
    session = get_session()
    try:
        rows = (session.query(ChatHistory)
                .filter_by(session_id=session_id)
                .order_by(ChatHistory.id.asc())
                .all())
        return [(row.role, row.message) for row in rows]
    finally:
        session.close()

def get_session() -> Session:
    """
    Get a new database session.
    Remember to close the session after use.
    """
    return SessionLocal()

# Create database tables (including the new User table) if they do not exist
Base.metadata.create_all(bind=engine)