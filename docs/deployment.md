# Deployment

AgriTask is deployable as a **single Django process** behind a WSGI server.
All apps share one database; no microservices. Background jobs are optional
(synchronous by default).

## Deployment modes

| Mode | Use case | Web | DB | Media | Payments |
|---|---|---|---|---|---|
| **Local dev** | Demo / hackathon | `runserver` | SQLite | `media/` | stub |
| **Small production** | Single VPS | gunicorn + nginx | PostgreSQL | local disk | sandbox → production |
| **Containerized** | Any cloud | gunicorn in Docker | managed PostgreSQL | S3 | production |

---

## 1. Local dev

```
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver

No .env needed. Everything defaults to stub. Good for demos.

2. Small VPS (Ubuntu 22.04)
Install system deps

sudo apt update
sudo apt install -y python3-venv python3-pip nginx postgresql postgresql-contrib git
Create DB

sudo -u postgres psql <<'SQL'
CREATE USER agritask WITH PASSWORD 'change-me';
CREATE DATABASE agritask OWNER agritask;
ALTER USER agritask CREATEDB;
SQL
Deploy

git clone https://github.com/eKidenge/agritask.git /srv/agritask
cd /srv/agritask
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install psycopg2-binary gunicorn
.env
dotenv
DEBUG=False
SECRET_KEY=<paste a fresh 64-char random string>
ALLOWED_HOSTS=api.yourdomain.com
DATABASE_URL=postgres://agritask:change-me@localhost:5432/agritask

MPESA_ENV=production
MPESA_CONSUMER_KEY=…
MPESA_CONSUMER_SECRET=…
MPESA_SHORTCODE=…
MPESA_PASSKEY=…
MPESA_CALLBACK_URL=https://api.yourdomain.com/api/v1/payments/mpesa/stk/callback/
MPESA_B2C_INITIATOR=…
MPESA_B2C_SECURITY_CREDENTIAL=…
MPESA_B2C_CALLBACK_URL=https://api.yourdomain.com/api/v1/payments/mpesa/b2c/result/

PAYOUT_MODE=mpesa
DATASET_HASH_SALT=<another random string>
Apply

python manage.py migrate --noinput
python manage.py collectstatic --noinput
python manage.py createsuperuser
Systemd unit — /etc/systemd/system/agritask.service
ini
[Unit]
Description=AgriTask Django
After=network.target

[Service]
User=agritask
Group=www-data
WorkingDirectory=/srv/agritask
Environment="PATH=/srv/agritask/.venv/bin"
ExecStart=/srv/agritask/.venv/bin/gunicorn \
    --workers 3 \
    --bind 127.0.0.1:8001 \
    --timeout 60 \
    --access-logfile /var/log/agritask/access.log \
    --error-logfile /var/log/agritask/error.log \
    agritask.wsgi:application
Restart=always

[Install]
WantedBy=multi-user.target
Nginx — /etc/nginx/sites-available/agritask
nginx
server {
    listen 80;
    server_name api.yourdomain.com;

    client_max_body_size 20M;

    location /static/ { alias /srv/agritask/staticfiles/; }
    location /media/  { alias /srv/agritask/media/; }

    location / {
        proxy_pass http://127.0.0.1:8001;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}

sudo ln -s /etc/nginx/sites-available/agritask /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo systemctl enable --now agritask
Add HTTPS with certbot:


sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d api.yourdomain.com
3. Docker (production)
Dockerfile
dockerfile
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libpq-dev curl && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt gunicorn psycopg2-binary

COPY . .
RUN python manage.py collectstatic --noinput

EXPOSE 8000
CMD ["gunicorn", "agritask.wsgi:application", \
     "--workers", "3", "--bind", "0.0.0.0:8000", "--timeout", "60"]
docker-compose.yml
yaml
version: "3.9"
services:
  db:
    image: postgres:16
    environment:
      POSTGRES_USER: agritask
      POSTGRES_PASSWORD: change-me
      POSTGRES_DB: agritask
    volumes:
      - pgdata:/var/lib/postgresql/data
    ports: ["5432:5432"]

  web:
    build: .
    env_file: .env
    depends_on: [db]
    ports: ["8000:8000"]
    volumes:
      - media:/app/media

volumes:
  pgdata:
  media:
docker compose up -d --build
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
Environment variables reference
Name	Default	Purpose
DEBUG	True	Django debug
SECRET_KEY	insecure dev key	must be set in prod
ALLOWED_HOSTS	localhost,127.0.0.1	Comma separated
DATABASE_URL	SQLite	PostgreSQL DSN
MPESA_ENV	stub	stub / sandbox / production
MPESA_CONSUMER_KEY	""	Daraja
MPESA_CONSUMER_SECRET	""	Daraja
MPESA_SHORTCODE	174379	Paybill / Till
MPESA_PASSKEY	""	Daraja
MPESA_CALLBACK_URL	https://yourdomain/…	
MPESA_B2C_INITIATOR	""	B2C
MPESA_B2C_SECURITY_CREDENTIAL	""	B2C
MPESA_B2C_CALLBACK_URL	https://yourdomain/…	
PAYOUT_MODE	wallet	wallet / mpesa
PLATFORM_FEE_PCT	0.10	
SMS_ENV	stub	stub / africastalking
AT_USERNAME, AT_API_KEY	""	Africa's Talking
DATASET_HASH_SALT	change-me-in-prod	pseudonymization salt
Post-deploy checklist
□ python manage.py check --deploy — clean
□ DEBUG=False and SECRET_KEY rotated
□ ALLOWED_HOSTS set to real domain
□ python manage.py migrate applied
□ python manage.py collectstatic done
□ Superuser created
□ M-Pesa sandbox callbacks tested (curl the callback endpoint)
□ python manage.py shell -c "from apps.audit.services import verify_chain; print(verify_chain())" — clean
□ media/ directory exists, writable by the app user
□ Backups scheduled (pg_dump cron)
Backups
# Postgres
pg_dump -Fc -U agritask agritask > /backup/agritask-$(date +%F).dump

# Media
tar czf /backup/media-$(date +%F).tgz -C /srv/agritask media/
Retention: 30 daily, 12 monthly. Restore:

pg_restore -d agritask -U agritask --clean /backup/agritask-YYYY-MM-DD.dump
tar xzf /backup/media-YYYY-MM-DD.tgz -C /srv/agritask
Scaling notes
Stateless web — session-free (JWT), safe behind a load balancer.

Media — move to S3 before horizontal scaling.

DB — PostgreSQL with a read replica for /analytics/* is enough for 10k DAU.

Async — Celery + Redis is the drop-in for payouts, notifications, AI inference.

Rate limiting — add django-ratelimit or a gateway (nginx limit_req).


