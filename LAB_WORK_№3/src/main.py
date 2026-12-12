import os
from .api import create_app
from .tasks import publish, sessions_from_env

app = create_app(sessions_from_env(), publish, os.environ['PO_TOKEN'])
