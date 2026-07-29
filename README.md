# DShop Dash

DShop Dash is a comprehensive Django-based web application for managing spare parts inventory, orders, RMAs, and shipping logistics. It integrates deeply with Shopify for e-commerce operations and uses AWS S3 for media storage.

## Features

- **Inventory Management**: Manage spare parts, SKUs, containers, and special parts with detailed tracking.
- **Order Processing**: Handle orders, RMAs, and shipping workflows.
- **Shopify Integration**: Sync products, orders, and RMAs with Shopify stores.
- **User Management**: Authentication and user sessions with permissions.
- **Dashboard**: Central monitoring and analytics.
- **Asynchronous Tasks**: Celery-based task queue for background processing.
- **File Storage**: AWS S3 integration for media and file uploads.
- **API**: RESTful API built with Django Rest Framework.
- **Frontend**: Hybrid architecture with Django templates and Vue.js components.

## Technical Stack

### Backend
- **Framework**: Django 5.2.5
- **Python Version**: 3.12.3
- **Database**: PostgreSQL
- **API**: Django Rest Framework 3.16.1
- **Task Queue**: Celery 5.5.3 with Redis broker
- **Storage**: AWS S3 (boto3)
- **Monitoring**: Prometheus
- **WSGI Server**: Gunicorn

### Frontend
- **Templates**: Django Templates with Bootstrap 5
- **JavaScript**: Vue.js for interactive modules
- **Build Tool**: Vite (CORS configured for port 5173)

### Key Dependencies
- django-celery-beat
- django-cors-headers
- django-storages
- pillow (for image processing)
- psycopg3 (PostgreSQL adapter)

## Installation

### Prerequisites
- Python 3.12.3
- PostgreSQL
- Redis
- AWS S3 account (for media storage)
- Shopify API credentials (for integration)

### Setup
1. Clone the repository:
   ```bash
   git clone <repository-url>
   cd dshop_app
   ```

2. Create and activate virtual environment:
   ```bash
   python -m venv venv3
   source venv3/bin/activate  # On Windows: venv3\Scripts\activate
   ```

3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

4. Configure environment:
   - Copy `settings.ini` and update with your credentials
   - Set up PostgreSQL database
   - Configure AWS S3 settings
   - Set up Redis for Celery

5. Run migrations:
   ```bash
   python manage.py migrate
   ```

6. Create superuser:
   ```bash
   python manage.py createsuperuser
   ```

7. Collect static files:
   ```bash
   python manage.py collectstatic
   ```

## Usage

### Development
1. Start Redis server
2. Run Celery worker:
   ```bash
   celery -A dshopdash worker -l info
   ```
3. Run Django development server:
   ```bash
   python manage.py runserver
   ```
4. For frontend development with Vite:
   ```bash
   # In a separate terminal
   cd frontend  # Assuming frontend directory exists
   npm run dev
   ```

### Production
- Use Gunicorn for serving
- Configure Celery beat for scheduled tasks
- Set up monitoring with Prometheus

## API Documentation

The API endpoints are available at `/api/` and documented using Django Rest Framework's browsable API.

Key endpoints:
- `/api/spare-parts/`: Spare parts management
- `/api/orders/`: Order processing
- `/api/rma/`: RMA handling
- `/api/dashboard/`: Dashboard data

## Deployment

The project includes a `Procfile` for Heroku deployment. For other platforms:

1. Set environment variables
2. Configure database and Redis
3. Run migrations
4. Collect static files
5. Start Gunicorn server
6. Configure Celery workers

## Project Structure

```
dshop_app/
├── accounts/          # User authentication
├── dashboard/         # Central dashboard and Shopify integration
├── dshopdash/         # Main Django project settings
├── filterhistory/     # Search/filter tracking
├── mos/               # MOS module
├── orders/            # Order management
├── rma/               # RMA processing
├── spare_parts/       # Spare parts inventory
├── special_parts/     # Special parts handling
├── sku/               # SKU management
├── shipping/          # Shipping logistics
├── statuses/          # Status tracking
├── users/             # User management
├── warehouses/        # Warehouse management
├── static/            # Static files
├── templates/         # Django templates
├── media/             # Media files
├── requirements.txt   # Python dependencies
├── manage.py          # Django management script
├── Procfile           # Deployment configuration
└── settings.ini       # Configuration file
```

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests if applicable
5. Submit a pull request

## License

[Specify license if applicable]

## Contact

For support or inquiries, contact the development team.</content>
<parameter name="filePath">/home/dell/app_dshop/dshop_app/README.md