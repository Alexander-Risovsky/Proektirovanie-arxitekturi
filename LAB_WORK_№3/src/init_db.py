import os
from .db import make_sessions, init_db

if __name__ == '__main__':
    init_db(make_sessions(os.environ['DATABASE_URL']))
