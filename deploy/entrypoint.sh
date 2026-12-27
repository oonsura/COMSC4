#!/bin/sh
# Prepare the data volume and the database, then start the server.
set -e

mkdir -p "$DATA_DIR/media" "$DATA_DIR/backups" "$DATA_DIR/audit_logs"

# Same start-up steps as the app's run.sh: apply migrations, then create the
# default accounts, classrooms and students (students_data.csv) if missing.
python manage.py migrate --noinput
python manage.py shell -c "from core.services import seed_initial_comsc4_data; seed_initial_comsc4_data(); print('Initial COMSC4 data ready')"

exec "$@"
