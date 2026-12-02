#!/usr/bin/env bash
set -e
python -c "from core import db; db.init_db(); print('migrations applied')"
