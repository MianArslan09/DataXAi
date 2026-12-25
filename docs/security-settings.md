# Security Settings and Rollout

Author: M Arslan Ahmad
Date: 2026-12-22
Scope: Security Gates 1 to 3. Evidence and status: [implementation](PROJECT_STATE.md#2026-12-22--security-gates-1-to-3) and [rollout](PROJECT_STATE.md#2026-12-24--security-rollout-and-worker-rebuild).

## 1. Security Gate 1: secrets and database access

| Rule | Where |
| --- | --- |
| The dev and prod settings refuse a `DJANGO_SECRET_KEY` that is missing, shorter than 50 characters or published in this repository. | `config/secret_checks.py` |
| The prod settings also refuse a missing or published `POSTGRES_PASSWORD`. Docker Compose stops if it is not set. | `config/secret_checks.py`, `docker-compose.yml` |
| `.env.example` leaves both values blank. | `.env.example` |
| Both databases and Redis are published on `127.0.0.1` only. | `docker-compose.yml` |
| The development server answers this computer only, because debug pages show internal details. | `config/middleware.py` |

`python -m scripts.set_private_secrets --env-file <path>` replaces published values with private ones. It never prints them.

## 2. Security Gate 2: limits

Failed logins are counted in 15-minute windows, on the API and the Django admin login page. Successful logins are not counted.

| Limit | Failed logins per window |
| --- | --- |
| One account from one address | 10 |
| One address, any account | 50 |
| One account, any address | 100 |

- The API answers `429 login_limited` with a `Retry-After` header. The admin page shows its usual login error.
- Counts are kept in Redis (`REDIS_CACHE_URL`). If Redis is down, each Django process counts in its own memory.
- `TRUSTED_PROXY_COUNT` is 0 unless our own proxy sets `X-Forwarded-For`. Compose sets it to 1 for `web`, which runs behind nginx.

| Upload setting | Default | Answer |
| --- | --- | --- |
| `SUBMISSIONS_DAILY_MAX_UPLOADS` | 50 per user in 24 hours | `429 upload_limit_reached` |
| `SUBMISSIONS_DAILY_MAX_BYTES` | 1 GiB per user in 24 hours | `429 upload_limit_reached` |
| `SUBMISSIONS_MIN_FREE_BYTES` | 2 GiB must stay free on the disk | `507 storage_full` |

## 3. Security Gate 3: sessions

- `POST /api/auth/logout/` with `{"refresh": "<token>"}` cancels that session. The frontend calls it on "Sign out".
- Each renewal replaces the refresh token and cancels the old one.
- A password change ends every session of the account.
- The worker deletes expired token records every hour.
- The tables come from the installed `rest_framework_simplejwt.token_blacklist` app. **Apply its migrations before starting the new code, or logins fail.**

## 4. Known limits

- After signing out, an access token that was already issued works until it expires, at most 5 minutes later.
- Someone who fails often enough from several addresses can lock an account out for up to 15 minutes.
- Refresh tokens are stored in the database until they expire. Treat database backups as sensitive.
- Redis has no password. The owner accepts this risk while it is published on `127.0.0.1` only.
- HTTPS is not set up. Do this before anyone uses the system from another computer (Volume 15).

## 5. Rollout on the owner's computer

**Finished on 2026-12-24.** The steps are kept for reference.

Run these in `D:\dataxai` after the change is merged and `main` is up to date. Make sure no import is running, and stop Django first. Data volumes are kept throughout. **Never use `docker compose down -v`.**

1. Stop the worker, then back up the database outside the repository.

   ```powershell
   docker compose -p dataxai stop worker
   docker compose -p dataxai exec -T db pg_dump -U dataxai -Fc -f /tmp/before-security.dump dataxai
   docker compose -p dataxai cp db:/tmp/before-security.dump D:\DataXAi-Archive\before-security.dump
   ```

2. Create the private key and database password.

   ```powershell
   .\dataxaienv\Scripts\python.exe -m scripts.set_private_secrets --env-file D:\dataxai\.env
   ```

3. In `D:\dataxai\.env`, set `POSTGRES_HOST=127.0.0.1` and `REDIS_CACHE_URL=redis://127.0.0.1:6379/1`.

4. Recreate the database and Redis containers with the closed ports, then check them. Ports 5432, 5433 and 6379 must all show `127.0.0.1`.

   ```powershell
   docker compose -p dataxai up -d --no-deps --no-build db source_db cache
   docker ps --format "{{.Names}} {{.Ports}}"
   ```

5. Create the session tables.

   ```powershell
   .\dataxaienv\Scripts\python.exe manage.py migrate token_blacklist
   ```

6. Start the worker from its existing image, then start Django and sign in again.

   ```powershell
   docker compose -p dataxai up -d --no-deps --no-build worker
   ```

7. As a separate approved step, rebuild the worker image and keep the old one. Until then the worker neither enforces Gate 1 nor deletes expired token records. Check free space on C: first, because the build can make Docker's storage file about 6 GB bigger.

   ```powershell
   docker tag dataxai-worker dataxai-worker:before-security
   docker compose -p dataxai build worker
   docker compose -p dataxai up -d --no-deps worker
   ```

Other folders with their own `.env` keep the old values. Do not run Compose or Django from them afterwards.
