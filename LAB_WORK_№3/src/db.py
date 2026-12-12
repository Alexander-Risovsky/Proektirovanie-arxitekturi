from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from .models import Base


def make_sessions(url: str):
    engine = create_engine(url, pool_pre_ping=True)
    if engine.dialect.name == 'sqlite':
        @event.listens_for(engine, 'connect')
        def enable_fk(connection, _):
            connection.execute('PRAGMA foreign_keys=ON')
    return sessionmaker(engine, expire_on_commit=False)


def init_db(sessions):
    Base.metadata.create_all(sessions.kw['bind'])
