# Use a lightweight Python image as the application base.
FROM python:3.14-slim

# Prevent Python from creating unnecessary bytecode files.
ENV PYTHONDONTWRITEBYTECODE=1

# Display Python output immediately in Docker logs.
ENV PYTHONUNBUFFERED=1

# Load the Docker-specific Django settings, which use MySQL.
ENV DJANGO_SETTINGS_MODULE=news_project.docker_settings

# Set the application working directory inside the container.
WORKDIR /app

# Copy the dependency list before the application source code.
# This allows Docker to reuse the dependency installation layer.
COPY requirements.txt .

# Upgrade pip and install the application dependencies.
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# Copy the Django application into the container.
COPY . .

# Document the port used by the Django development server.
EXPOSE 8000

# Apply database migrations before starting the Django server.
# MySQL readiness is managed by the Docker Compose health check.
CMD ["sh", "-c", "python manage.py migrate --noinput && python manage.py runserver 0.0.0.0:8000"]
