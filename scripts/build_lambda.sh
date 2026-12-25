#!/usr/bin/env bash
# Collects the code and its libraries in build/lambda. Terraform zips and uploads that folder.
set -euo pipefail
cd "$(dirname "$0")/.."

rm -rf build/lambda
mkdir -p build
uv export --quiet --frozen --no-dev --no-emit-project --output-file build/requirements.txt
# Wheels for Lambda's Linux, whatever computer this runs on.
uv pip install --quiet --requirement build/requirements.txt --target build/lambda \
  --python-version 3.12 --python-platform x86_64-manylinux_2_28 --only-binary :all:
cp -r src/daily_ops src/seeder build/lambda/

# google-api-python-client carries descriptions of every Google API. Three are used here.
find build/lambda/googleapiclient/discovery_cache/documents -name '*.json' \
  ! -name gmail.v1.json ! -name drive.v3.json ! -name sheets.v4.json -delete
find build/lambda -name __pycache__ -type d -prune -exec rm -rf {} +
du -sh build/lambda
