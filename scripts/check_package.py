"""Loads the Lambda package the way AWS does: only its own files, none from this project."""

from googleapiclient.discovery import build
from httplib2 import Http

from daily_ops.config import load_settings
from daily_ops.lambda_handlers import check_handler, run_handler
from daily_ops.services import local_today
from seeder.lambda_handler import advance_handler

for name, version in [("gmail", "v1"), ("drive", "v3"), ("sheets", "v4")]:
    build(name, version, http=Http(), static_discovery=True)  # reads a file, calls nobody
handlers = [run_handler, check_handler, advance_handler]
print("Package loads:", [h.__name__ for h in handlers], local_today(load_settings()))
