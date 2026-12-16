import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Crea o actualiza un usuario staff/superuser desde STAFF_USERNAME y STAFF_PASSWORD."

    def handle(self, *args, **options):
        username = os.environ.get("STAFF_USERNAME", "").strip()
        password = os.environ.get("STAFF_PASSWORD", "")
        email = os.environ.get("STAFF_EMAIL", "").strip()
        if not username or not password:
            self.stdout.write("STAFF_USERNAME/STAFF_PASSWORD no definidos; se omite.")
            return

        User = get_user_model()
        user, created = User.objects.get_or_create(username=username)
        if email:
            user.email = email
        user.is_staff = True
        user.is_superuser = True
        user.set_password(password)
        user.save()
        action = "creado" if created else "actualizado"
        self.stdout.write(self.style.SUCCESS(f"Usuario staff {action}: {username}"))
