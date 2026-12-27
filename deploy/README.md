# Running COMSC4 with Docker

The deployment files are this folder, `Dockerfile`, `.dockerignore`,
`compose.yaml`, `.gitignore` and `.gitlab-ci.yml`. Everything else is the app as
its author ships it: to update the app, replace the other files and keep these.

## Run locally

```bash
docker compose up --build
```

Open http://localhost:8022. The first start creates the default accounts
(`admin` / `1234`, see `seed_initial_comsc4_data` in `core/services.py`). Data is
kept in `./.data`.

## Production

The infrastructure repo's `compose.yaml` runs the image CI builds from
`develop` (`oonsurascience-server:latest`) behind APISIX, on port 8888.

### Data

Everything the app writes goes to `/app/data`
(`/mnt/hd/apps/a0022-computing-science-4/data` on the server):

| Path | Content |
|---|---|
| `db.sqlite3` | database |
| `media/` | uploads: profile photos, activity and lesson files |
| `backups/`, `audit_logs/` | the app's backups and logs |
| `.secret_key` | Django secret key, generated when `DJANGO_SECRET_KEY` is not set |

On every start the container applies migrations and runs the app's seed, as
the app's `run.sh` does. The seed adds what is missing: default accounts, score
rules, classrooms, and the students in `students_data.csv` when the current
academic year has none yet. It also sets the demo student `99999` back to
password `1234` and turns password login back on for `admin` and `teacher`.

To start from an existing database instead, put its `db.sqlite3` (and `media/`)
in the data folder before the first start.

### Settings

| Variable | Default | Notes |
|---|---|---|
| `DJANGO_SECRET_KEY` | generated, kept in `.secret_key` | |
| `DJANGO_ALLOWED_HOSTS` | `*` | comma separated |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | GitHub Codespaces hosts | only for origins other than the site itself |
| `DJANGO_SECURE_COOKIES` | `0` | `1` once the site is served only over HTTPS |
| `DJANGO_DEBUG` | `0` | |
| `DJANGO_LOG_LEVEL` | `WARNING` | |

### What deploy/ changes

`deploy/settings.py` loads `comsc4/settings.py` and changes only what the
container needs: data paths in `/app/data`, DEBUG off, WhiteNoise for
`/static/`, `/media/` served by `deploy/urls.py`, HTTPS detected from APISIX's
`X-Forwarded-Proto`, errors logged to the container output.
`deploy/middleware.py` takes the client address from APISIX (`X-Real-IP`), so
the attendance IP check sees the student's address and cannot be fooled by a
client-sent `X-Forwarded-For`.

The server is waitress, with the same settings the DSCOMPOSN app uses.
