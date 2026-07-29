# create virtual environment
pip -m venv venv
source venv/bin/activate

# install Django
pip install Django==5.2.*
pip install -r requirements.txt

# create new app
django-admin startproject dshop_app

# start app
python manage.py runserver 0.0.0.0:8000
python3 manage.py show_urls

# connect to postgres on remote host
psql -h dbHostname -p 5432 -U dbUser -d dbName


# run celery worker
celery -A dshopdash -l INFO events
celery -A dshopdash inspect active
celery -A dshopdash inspect registered
celery -A dshopdash inspect scheduled

# celery -A dshopdash worker --beat --scheduler django --loglevel=info
celery -A dshopdash beat -l info --scheduler django_celery_beat.schedulers:DatabaseScheduler
celery -A dshopdash worker -l INFO -Q celery -n worker.shopify.%h
celery -A dshopdash flower      # preview-url  http://localhost:5555/
