from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models
from django.db.models.functions import Lower


class PrepXUserManager(UserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault('role', 'admin')
        return super().create_superuser(username, email, password, **extra_fields)

    async def acreate_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault('role', 'admin')
        return await super().acreate_superuser(username, email, password, **extra_fields)



class User(AbstractUser):
    objects = PrepXUserManager()

    class Meta(AbstractUser.Meta):
        constraints = [
            models.UniqueConstraint(
                Lower('email'), condition=~models.Q(email=''), name='unique_nonempty_email_ci',
            ),
        ]

    @property
    def approval_revoked(self):
        return self.role == 'teacher' and not self.is_approved


    ROLE_CHOICES = (
        ('admin', 'Admin'),
        ('teacher', 'Teacher'),
        ('student', 'Student'),
    )

    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default='student')

    is_approved = models.BooleanField(
        default=True,
        help_text="Teachers require admin approval before activation."
    )

    def __str__(self):
        return f"{self.username} ({self.role})"
