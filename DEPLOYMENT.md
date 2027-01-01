# Deploy PrepX

Use a Linux web service with Python 3.13, PostgreSQL, a TLS endpoint, and an SMTP provider. The included Procfile starts Gunicorn. Use Django's development server only for local work.

## 1. Configure the service

Set variables through the host's secret manager. The project loads an optional local `.env` without overriding process environment variables. Replace all example values. Keep one stable, randomly generated `DJANGO_SECRET_KEY` across instances. Never reuse development credentials.

| Variable | Production configuration |
| --- | --- |
| `DJANGO_DEBUG` | `false`. This enables secure session and CSRF cookies, HTTPS redirection and HSTS by default. |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hostnames, such as `app.example.org,www.example.org`. Omit protocols and paths. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Comma-separated trusted origins including scheme and any nonstandard port, such as `https://app.example.org`. |
| `DATABASE_URL` | PostgreSQL connection URL including the provider's TLS settings. For example, `postgresql://user:password@db.example.org:5432/prepx?sslmode=require`. URL-encode credentials. An empty or absent URL falls back to `db.sqlite3`, which can be lost on ephemeral hosts. |
| `STATIC_ROOT` | Optional build output directory. Defaults to `staticfiles` under the project root. Keep it separate from `static` and use the same location at build time and runtime. |
| `PORT` | HTTP port assigned by the host for Gunicorn. |

Use a canonical public HTTPS hostname for PDF downloads. The PDF embeds a verification URL based on the request's host and scheme. Redirect aliases at the edge and keep existing verification URLs reachable after domain changes.

### TLS and proxy configuration

- `SECURE_SSL_REDIRECT` defaults to `true` when debug is off. Route health checks over HTTPS or configure the proxy correctly.
- Set `DJANGO_TRUST_PROXY_SSL_HEADER=true` only if the trusted proxy strips incoming `X-Forwarded-Proto` headers, sets the correct value, and blocks direct client access to the backend. A misconfigured proxy can cause redirect loops.
- HSTS starts at `SECURE_HSTS_SECONDS=3600`. Use `0` during TLS commissioning if necessary. Raise it after testing HTTPS and recovery. `SECURE_HSTS_INCLUDE_SUBDOMAINS` and `SECURE_HSTS_PRELOAD` default to `false`. Enable them only after verifying the full domain policy. Review warnings from `check --deploy` in that context.

### Email

Django 6.1 uses `MAILERS`. `EMAIL_BACKEND` selects the backend through the environment. Local debug mode defaults to console output. Production defaults to `django.core.mail.backends.smtp.EmailBackend`. Set `EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` and, if necessary, `EMAIL_TIMEOUT` in seconds. The default timeout is 15 seconds.

For STARTTLS use `EMAIL_PORT=587`, `EMAIL_USE_TLS=true` and `EMAIL_USE_SSL=false`. For implicit TLS use `EMAIL_PORT=465`, `EMAIL_USE_TLS=false` and `EMAIL_USE_SSL=true`. Never enable both. Verify the sender with your provider and test password reset delivery to a controlled mailbox. In-app notifications are stored separately.

## 2. Build and release

Back up the target database and confirm that it can be restored. Review the migration plan. Run migrations once per release before serving requests with the new code.

```sh
python -m pip install -r requirements.txt
python -m pip check
python manage.py check
python manage.py check --deploy
python manage.py collectstatic --noinput
python manage.py migrate --plan
python manage.py migrate --noinput
```

WhiteNoise serves collected assets with compression. Rebuild assets after changes. The certificate migration copies the profile, topic, and subject names available at migration time. Older names cannot be reconstructed if they were already changed. Back up before reversing this migration because reversal drops the snapshot and revocation fields.

For a new database, run `python manage.py createsuperuser`. Follow the [seed guide](QUESTION_SEED_GUIDE.md) if the bundled catalog is required. For an existing installation, inspect `python manage.py backfill_results --dry-run` before using `python manage.py backfill_results`. Run tests in development or CI with a separate database and local debug configuration.

```sh
gunicorn config.wsgi:application --bind 0.0.0.0:$PORT
```

## 3. Verify and recover

1. Verify HTTP redirects to HTTPS, the login page loads, and `/static/css/app.css` returns CSS. Check cookies, CSRF-protected forms and password reset delivery.
2. Check student, approved teacher and administrator access. Test a practice save, resume, submit and result. Verify that a lower score cannot unlock a new level.
3. Publish a teacher exam, join with the key, submit, end the exam and open the participant's result. Confirm answer review stays hidden until closure.
4. Download a test certificate as its owner. Scan its QR code, verify the uppercase UUID in a signed-out browser, and check that another student cannot download it. Test permanent revocation only on a disposable staging record.
5. Monitor application errors, database capacity, backups and mail delivery. For a failed release, stop writes, revert the application to a compatible version and restore the pre-release backup when needed. Reconcile subsequent writes and revocations before reopening access.

Removing an SQLite backup from Git's index leaves earlier commits intact. If private records or secrets were ever published, assess exposure, rotate affected credentials, and coordinate any history cleanup separately.
