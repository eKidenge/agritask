import uuid
from django.db import models
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.utils import timezone
from django.core.validators import RegexValidator


phone_validator = RegexValidator(
    regex=r'^\+?254\d{9}$',
    message='Phone must be a valid Kenyan number, e.g. +254712345678 or 254712345678.'
)


class Role(models.TextChoices):
    FARMER = 'FARMER', 'Farmer'
    WORKER = 'WORKER', 'Worker'
    ORGANIZATION = 'ORGANIZATION', 'Organization'
    FIELD_SUPERVISOR = 'FIELD_SUPERVISOR', 'Field Supervisor'
    ADMIN = 'ADMIN', 'Admin'
    ANALYST = 'ANALYST', 'Analyst'


class UserManager(BaseUserManager):
    """Custom manager because we use phone as the login identifier."""

    def create_user(self, phone, password=None, **extra_fields):
        if not phone:
            raise ValueError('Phone number is required.')
        extra_fields.setdefault('is_active', True)
        user = self.model(phone=phone, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        # Ensure `roles` always contains the primary role.
        user.sync_roles(save=True)
        return user

    def create_superuser(self, phone, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('role', Role.ADMIN)
        if extra_fields.get('is_staff') is not True:
            raise ValueError('Superuser must have is_staff=True.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('Superuser must have is_superuser=True.')
        return self.create_user(phone, password, **extra_fields)

    def farmers(self):
        return self.get_queryset().filter(role=Role.FARMER)

    def workers(self):
        return self.get_queryset().filter(role=Role.WORKER)

    def organizations(self):
        return self.get_queryset().filter(role=Role.ORGANIZATION)

    def admins(self):
        return self.get_queryset().filter(role=Role.ADMIN)


class User(AbstractBaseUser, PermissionsMixin):
    """
    Single custom user model. Role distinguishes farmer/worker/org/etc.
    A user can act as both farmer and worker (profiles hold role-specific data).
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    phone = models.CharField(max_length=15, unique=True, validators=[phone_validator])
    email = models.EmailField(blank=True, null=True)
    full_name = models.CharField(max_length=150, blank=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.WORKER)

    # Every role the user holds. Always includes `role` as element 0.
    # Enables dual roles (e.g. FARMER + WORKER on the same account).
    roles = models.JSONField(
        default=list, blank=True,
        help_text='All roles held by this user. Must contain `role`.',
    )

    # Auth flags
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    is_phone_verified = models.BooleanField(default=False)

    # Audit
    date_joined = models.DateTimeField(default=timezone.now)
    last_login_ip = models.GenericIPAddressField(blank=True, null=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = 'phone'
    REQUIRED_FIELDS = []

    class Meta:
        db_table = 'accounts_user'
        ordering = ['-date_joined']
        indexes = [
            models.Index(fields=['role']),
            models.Index(fields=['is_active']),
        ]

    def __str__(self):
        return f"{self.phone} ({self.role})"

    # ---- Convenience role helpers ----
    @property
    def is_farmer(self):
        return self.has_role(Role.FARMER)

    @property
    def is_worker(self):
        return self.has_role(Role.WORKER)

    @property
    def is_organization(self):
        return self.has_role(Role.ORGANIZATION)

    @property
    def is_field_supervisor(self):
        return self.has_role(Role.FIELD_SUPERVISOR)

    @property
    def is_admin_role(self):
        return self.has_role(Role.ADMIN) or self.is_superuser

    # ---- Dual-role helpers ----
    def has_role(self, *roles):
        current = set(self.roles or [])
        current.add(self.role)
        return bool(current.intersection(roles))

    def add_role(self, role_name, *, save=True):
        current = list(self.roles or [])
        if self.role not in current:
            current.insert(0, self.role)
        if role_name not in current:
            current.append(role_name)
        self.roles = current
        if save:
            self.save(update_fields=['roles', 'updated_at'])

    def remove_role(self, role_name, *, save=True):
        if role_name == self.role:
            return
        current = [r for r in (self.roles or []) if r != role_name]
        self.roles = current
        if save:
            self.save(update_fields=['roles', 'updated_at'])

    def sync_roles(self, *, save=True):
        current = list(self.roles or [])
        rest = [r for r in current if r != self.role]
        self.roles = [self.role] + rest
        if save:
            self.save(update_fields=['roles', 'updated_at'])

    # ---- Auth helpers ----
    def mark_login(self, *, ip=None):
        self.last_login = timezone.now()
        self.last_login_ip = ip
        self.save(update_fields=['last_login', 'last_login_ip'])


class UserSession(models.Model):
    """Tracks issued refresh tokens per device for revocation."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sessions')
    refresh_token_jti = models.CharField(max_length=255, unique=True)
    device_info = models.CharField(max_length=255, blank=True)
    ip_address = models.GenericIPAddressField(blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'accounts_user_session'
        ordering = ['-created_at']

    def __str__(self):
        return f"Session {self.id} for {self.user.phone}"


class OTPCode(models.Model):
    """
    One-time codes for phone verification, passwordless login, and reset.
    Codes are hashed (SHA-256); plaintext never stored.
    """
    class Purpose(models.TextChoices):
        LOGIN = 'LOGIN', 'Login'
        VERIFY_PHONE = 'VERIFY_PHONE', 'Verify Phone'
        RESET_PASSWORD = 'RESET_PASSWORD', 'Reset Password'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='otp_codes')
    purpose = models.CharField(max_length=20, choices=Purpose.choices)
    code_hash = models.CharField(max_length=128)
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=5)
    consumed_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'accounts_otp'
        ordering = ['-created_at']
        indexes = [models.Index(fields=['user', 'purpose', 'expires_at'])]

    def __str__(self):
        return f'OTP<{self.user_id} {self.purpose}>'

    def is_usable(self):
        return (
            self.consumed_at is None
            and self.attempts < self.max_attempts
            and self.expires_at > timezone.now()
        )


class OrganizationProfile(models.Model):
    """Role-specific profile for ORGANIZATION users (auto-created by signal)."""
    class OrgType(models.TextChoices):
        COOPERATIVE = 'COOP', 'Cooperative'
        NGO = 'NGO', 'NGO'
        AGRIBUSINESS = 'AGRI', 'Agribusiness'
        GOVERNMENT = 'GOV', 'Government Agency'
        RESEARCH = 'RESEARCH', 'Research Institution'
        OTHER = 'OTHER', 'Other'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name='organization_profile',
    )
    legal_name = models.CharField(max_length=200)
    org_type = models.CharField(max_length=20, choices=OrgType.choices,
                                default=OrgType.OTHER)
    registration_number = models.CharField(max_length=80, blank=True)
    kra_pin = models.CharField(max_length=40, blank=True)

    county = models.CharField(max_length=60, blank=True)
    sub_county = models.CharField(max_length=60, blank=True)
    physical_address = models.TextField(blank=True)

    contact_person_name = models.CharField(max_length=120, blank=True)
    contact_person_phone = models.CharField(max_length=20, blank=True)

    is_verified = models.BooleanField(default=False)
    verified_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'accounts_organization_profile'

    def __str__(self):
        return f'Org<{self.legal_name or self.user_id}>'