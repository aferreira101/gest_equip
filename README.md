# Gestão de Equipamentos (Equipment Management System)

A comprehensive Django-based equipment management system designed to track and manage equipment across warehouses and users, with QR code support and movement history tracking.

## Features

- **Equipment Management**
  - Complete equipment catalog with categories, serial numbers, and acquisition dates
  - QR code generation for each piece of equipment
  - Multiple equipment states: Available, In Use, Maintenance, Retired, Archived
  - Equipment search and filtering by name, serial number, or description

- **Movement Tracking**
  - Track equipment movements between warehouses and users
  - Equipment movement request system with approval workflow
  - Movement history for audit trails
  - Pending movement notifications

- **User Roles**
  - **Regular Users**: Can view equipment under their responsibility and manage movement requests
  - **Staff/Administrators**: Full access to all equipment, warehouses, and system management

- **Warehouse Management**
  - Multiple warehouse support
  - Equipment assignment to warehouses
  - Warehouse-level equipment tracking

- **Authentication & Security**
  - User login/logout system
  - Role-based access control
  - Permission-based equipment management

## Tech Stack

- **Backend**: Django 4.x
- **Database**: SQLite (can be configured for PostgreSQL/MySQL)
- **Frontend**: Django Templates with HTML/CSS
- **Additional Libraries**:
  - Django ORM for database operations
  - Pillow (PIL) for image processing
  - QRCode library for QR code generation

## Project Structure

```
gest_equip/
├── gestao/                    # Main Django app
│   ├── models.py             # Database models
│   ├── views.py              # View logic
│   ├── forms.py              # Django forms
│   ├── urls.py               # URL routing
│   ├── admin.py              # Django admin configuration
│   ├── middleware.py         # Custom middleware
│   ├── migrations/           # Database migrations
│   ├── templates/            # HTML templates
│   │   ├── base.html
│   │   ├── home.html
│   │   ├── authentication/   # Login/logout templates
│   │   ├── equipamentos/     # Equipment templates
│   │   └── movimentos/       # Movement templates
│   ├── static/               # Static files (CSS, JS)
│   └── tests/                # Test files
├── mysite/                   # Django project settings
│   ├── settings.py           # Project settings
│   ├── urls.py               # Main URL configuration
│   └── wsgi.py               # WSGI configuration
├── manage.py                 # Django management script
└── db.sqlite3               # SQLite database
```

## Database Models

### Core Models

- **Equipamento**: Represents a piece of equipment with properties like name, serial number, category, state, QR code
- **Armazem**: Warehouse/storage location entity
- **Categoria**: Equipment category classification
- **Movimento**: Equipment movement history and requests
- **EstadoEquipamento**: Equipment state choices (Available, In Use, Maintenance, Retired, Archived)
- **EstadoMovimento**: Movement state choices (Pending, Accepted, Rejected, Completed)

## Installation

### Prerequisites

- Python 3.8 or higher
- pip (Python package manager)

### Steps

1. **Clone or navigate to the project**:

   ```bash
   cd gest_equip
   ```

2. **Create a virtual environment**:

   ```bash
   python -m venv venv
   ```

3. **Activate the virtual environment**:
   - On Windows:

     ```bash
     venv\Scripts\activate
     ```

   - On macOS/Linux:

     ```bash
     source venv/bin/activate
     ```

4. **Install dependencies**:

   ```bash
   pip install django pillow qrcode
   ```

5. **Run migrations** (create database tables):

   ```bash
   python manage.py migrate
   ```

6. **Create a superuser** (admin account):

   ```bash
   python manage.py createsuperuser
   ```

7. **Collect static files** (for production):

   ```bash
   python manage.py collectstatic
   ```

## Usage

### Starting the Development Server

```bash
python manage.py runserver
```

The application will be available at `http://localhost:8000/`

### Accessing the Application

1. **Login**: Navigate to the login page and enter your credentials
2. **Home Page**: View your equipment and pending movement requests
3. **Equipment List** (Staff only): Browse all equipment with filtering and search options
4. **Equipment Details**: View detailed information including movement history
5. **Create Movements**: Request equipment transfers

### Admin Interface

Access Django's admin interface at `http://localhost:8000/admin/` with your superuser account to manage:

- Users and permissions
- Equipment
- Warehouses
- Categories
- Movements

## Running Tests

```bash
python manage.py test gestao
```

This will run all tests in the `gestao/tests/` directory.

## Development Features

- **Custom QuerySets**: Optimized database queries with prefetch_related and select_related
- **Search Functionality**: Full-text search across equipment attributes
- **Equipment Filtering**: Filter by state, category, warehouse, responsible user/warehouse
- **No-Cache Middleware**: Custom middleware to prevent caching issues during development
- **Custom Template Tags**: Custom Django template tags in `templatetags/my_tags.py`

## Configuration

### Settings

Key Django settings in `mysite/settings.py`:

- `DEBUG`: Set to `False` for production
- `ALLOWED_HOSTS`: Configure for your domain in production
- `DATABASES`: Database configuration (default: SQLite)
- `INSTALLED_APPS`: Registered Django applications
- `MIDDLEWARE`: Middleware stack
- `TEMPLATES`: Template configuration

### Database Configuration

Default SQLite configuration can be changed to PostgreSQL or MySQL by modifying `DATABASES` in `settings.py`.

## Production Deployment

Before deploying to production:

1. Set `DEBUG = False` in settings
2. Generate a new `SECRET_KEY`
3. Configure `ALLOWED_HOSTS` with your domain
4. Set up a production database (PostgreSQL recommended)
5. Configure static file serving (WhiteNoise or reverse proxy)
6. Enable HTTPS
7. Set up a production WSGI server (Gunicorn, uWSGI)
8. Configure environment variables for sensitive settings

## Contributing

When making changes:
s
- Follow Django best practices
- Add tests for new features
- Update migrations for model changes
- Document complex logic

## Troubleshooting

### Migration Issues

```bash
python manage.py migrate --fake-initial
```

### Static Files Not Loading

```bash
python manage.py collectstatic --clear
```

### Database Errors

```bash
python manage.py flush  # WARNING: Deletes all data
python manage.py migrate
```

## Contact

For questions or support, contact the project maintainer.
