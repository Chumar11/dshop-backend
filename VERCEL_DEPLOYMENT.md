# Vercel deployment

The repository uses Vercel's zero-configuration Django support. Because
`manage.py` is at the repository root and `dshopdash/wsgi.py` is standard, do
not add `vercel.json`, an `api/` wrapper, or a second WSGI entry point.

## Local setup (PowerShell)

```powershell
if (!(Test-Path -LiteralPath .\settings.ini)) {
    Copy-Item -LiteralPath .\settings.ini.example -Destination .\settings.ini
}

.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py check
python manage.py migrate --plan
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py runserver
```

Replace every `replace-*` and `YOUR_*` value in the ignored `settings.ini`
before running Django. Generate a secret with:

```powershell
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

## `SETTINGS_INI_CONTENT` for Vercel

Paste the following as a multiline value with no surrounding quotes and no
literal `\n` escape sequences. Replace the credential placeholders in the
Vercel dashboard; never commit the completed value.

```ini
[DJANGO_SETTINGS]
SECRET_KEY=
DEBUG=false
ALLOWED_HOSTS=.vercel.app
CSRF_TRUSTED_ORIGINS=https://*.vercel.app,https://YOUR_FRONTEND_DOMAIN
CORS_ALLOWED_ORIGINS=https://YOUR_FRONTEND_DOMAIN

[DATABASE_SETTINGS]
ENGINE=django.db.backends.postgresql
NAME=postgres
USER=postgres.ymydzlcikqvrueurxtja
PASSWORD=REPLACE_WITH_SUPABASE_DATABASE_PASSWORD
HOST=aws-0-ap-northeast-1.pooler.supabase.com
PORT=6543
SSL=true
DISABLE_PREPARED_STATEMENTS=true
CONN_MAX_AGE=0

[STORAGE_SETTINGS]
STORAGE_PROVIDER=supabase

[AWS_STORAGE]
ACCESS_KEY_ID=unused
SECRET_ACCESS_KEY=unused
BUCKET_NAME=unused
REGION_NAME=ap-northeast-1
ENDPOINT_URL=
ADDRESSING_STYLE=virtual
QUERYSTRING_AUTH=false

[SUPABASE_STORAGE]
ACCESS_KEY_ID=REPLACE_WITH_SUPABASE_S3_ACCESS_KEY_ID
SECRET_ACCESS_KEY=REPLACE_WITH_SUPABASE_S3_SECRET_ACCESS_KEY
BUCKET_NAME=dshop-media
REGION_NAME=ap-northeast-1
ENDPOINT_URL=https://ymydzlcikqvrueurxtja.storage.supabase.co/storage/v1/s3
CUSTOM_DOMAIN=ymydzlcikqvrueurxtja.supabase.co/storage/v1/object/public/dshop-media
```

The S3 credentials come from Supabase Dashboard > Storage > S3 Connection.
They are not the anon key, service-role key, or database password. The
`dshop-media` bucket must be public for unsigned browser URLs to work.

## Required Vercel environment variables

Add these under Project > Settings > Environment Variables for both Preview
and Production, then redeploy:

```text
SETTINGS_INI_CONTENT=<the complete multiline INI above>
DJANGO_SECRET_KEY=<a new strong random Django secret>
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=.vercel.app,api.YOUR_DOMAIN
CSRF_TRUSTED_ORIGINS=https://*.vercel.app,https://YOUR_FRONTEND_DOMAIN,https://api.YOUR_DOMAIN
CORS_ALLOWED_ORIGINS=https://YOUR_FRONTEND_DOMAIN
```

Do not add `VERCEL`; Vercel provides it automatically. CORS origins must be
complete origins (`https://host`) and should not contain paths or trailing
slashes. Add every separately deployed React origin as a comma-separated
entry.

## Create/update Supabase tables with Django migrations

Run migrations once from a trusted local or CI environment, not during every
Vercel build:

```powershell
.\venv\Scripts\Activate.ps1
python manage.py check
python manage.py showmigrations
python manage.py migrate --plan
python manage.py migrate
```

For schema migrations, Supabase recommends its Direct connection (port 5432)
or Session Pooler from the local machine when available. The deployed Vercel
runtime should continue using Transaction Pooler port 6543. If the direct
IPv6 endpoint is unavailable locally, temporarily use the Session Pooler host
and port shown by Supabase Dashboard > Connect, run `migrate`, then retain the
6543 settings in `SETTINGS_INI_CONTENT` for Vercel.

## Git and deployment

```powershell
git status --short
git diff --check
git add .gitignore .python-version settings.ini.example VERCEL_DEPLOYMENT.md requirements.txt dshopdash/settings.py spare_parts/serializers.py
git add -u -- supabase/.temp
git commit -m "Prepare Django backend for Vercel"
git push origin HEAD
```

Then import the GitHub repository in Vercel, leave Root Directory as `.`, and
let Vercel detect Django. Add the variables above before the first deployment.
A push to the production branch deploys automatically. CLI alternatives are:

```powershell
npx vercel link
npx vercel
npx vercel --prod
```

After deployment, test `/`, `/admin/login/`, one authenticated API endpoint,
and one API response containing an image/file URL.

## Common errors

- `DJANGO_SECRET_KEY is required on Vercel`: add it to the same Vercel
  environment as the deployment and redeploy.
- `SETTINGS_INI_CONTENT is required`, `cannot be empty`, or `Invalid
  settings.ini`: paste the raw complete INI as a multiline value without outer
  quotes or escaped newlines, then redeploy.
- `getaddrinfo failed`: the database `HOST` is invalid. Copy the Transaction
  Pooler host from Supabase Dashboard > Connect; do not use an HTTP URL.
- `password authentication failed`: use the pooler username (normally
  `postgres.PROJECT_REF`) and the database password, not a Supabase API key.
- Prepared-statement/pooler errors: keep port `6543`,
  `DISABLE_PREPARED_STATEMENTS=true`, and `CONN_MAX_AGE=0`.
- SSL errors: keep `SSL=true`; this maps to Psycopg `sslmode=require`.
- Django `400 Bad Request`: ensure `.vercel.app` or the exact custom API host is
  in `DJANGO_ALLOWED_HOSTS`.
- CORS or CSRF `403`: include the exact React origin, including `https://`, in
  both the appropriate CORS/CSRF variable and redeploy.
- Broken media URLs: verify `dshop-media` is public, `CUSTOM_DOMAIN` has no URL
  scheme, and its path ends in `/storage/v1/object/public/dshop-media`.
- Static `404`: confirm the build ran Django static collection and that
  `STATIC_ROOT` is `staticfiles`; uploaded media is not part of static files.
- Migration tables missing: run `python manage.py migrate` against Supabase;
  migrations are intentionally not executed by a request handler.

Celery, Celery Beat, and Flower remain installed and unchanged. Persistent
workers and schedulers do not run as ordinary Vercel request functions; run
them on a worker-capable service if they are still needed. The three Shopify
scheduled syncs already migrated to Supabase Edge Functions are separate from
the Django Vercel deployment.
