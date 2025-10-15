#!/usr/bin/env bash
set -e
python3 -m pip install -r requirements.txt
if [ ! -f .env ]; then cp .env.example .env; fi
export $(grep -v '^#' .env | xargs) || true
python3 app.py
