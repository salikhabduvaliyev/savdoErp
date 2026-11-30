from django.contrib.auth.models import AbstractUser
from django.db import models

from apps.core.tenancy import TenantModel

from . import access


class Role(TenantModel):
    code = models.SlugField(max_length=40)
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=300, blank=True)
    permissions = models.JSONField(default=dict, help_text="accounts/access.py daraxti: {kalit: {view, create, edit, ..., scope}}")
    own_department_only = models.BooleanField(
        default=False, editable=False, help_text="Eskirgan: endi \"Bo'lim ekrani\" ko'rish doirasi (production.board) bilan"
    )
    is_system = models.BooleanField(default=False, help_text="Tizim roli — o'chirib bo'lmaydi")

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["company", "code"], name="uniq_role_code"),
            models.UniqueConstraint(fields=["company", "name"], name="uniq_role_name"),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.permissions = access.normalize(self.permissions, self.own_department_only)
        self.own_department_only = False  # doiraga aylantirildi
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = {*kwargs["update_fields"], "permissions", "own_department_only"}
        super().save(*args, **kwargs)


class User(AbstractUser):
    """Foydalanuvchi. company=None — platforma admini (superuser)."""

    company = models.ForeignKey("core.Company", null=True, blank=True, on_delete=models.CASCADE, related_name="users")
    role = models.ForeignKey(Role, null=True, blank=True, on_delete=models.PROTECT, related_name="users")
    extra_roles = models.ManyToManyField(Role, blank=True, related_name="extra_users",
                                         help_text="Qo'shimcha rollar: bitta xodim bir nechta vazifani bajarsa — huquqlar qo'shiladi")
    accounts = models.ManyToManyField("finance.Account", blank=True, related_name="users",
                                      help_text="Ko'radigan va ishlatadigan kassalar (bo'sh — hammasi)")
    is_owner = models.BooleanField(default=False, help_text="Kompaniya egasi (ro'yxatdan o'tgan) — barcha huquqlar")
    branches = models.ManyToManyField("core.Branch", blank=True, related_name="users",
                                      help_text="Ruxsat etilgan filiallar (bo'sh — hammasi)")
    department = models.ForeignKey(
        "production.Department", null=True, blank=True, on_delete=models.SET_NULL, related_name="users"
    )
    phone = models.CharField(max_length=32, blank=True)
    avatar = models.FileField(upload_to="avatars/", null=True, blank=True, help_text="Profil rasmi")
    password_vault = models.TextField(blank=True, editable=False,
                                      help_text="Joriy parol, shifrlangan (platforma admini ko'radi) — accounts/vault.py")
    preferences = models.JSONField(default=dict, blank=True, help_text="Mavzu, til, jadval ustunlari...")

    def set_password(self, raw_password):
        super().set_password(raw_password)
        from .vault import seal

        self.password_vault = seal(raw_password) if raw_password else ""

    @property
    def full_name(self):
        emp = getattr(self, "employee", None)
        if emp:
            return emp.full_name
        return self.get_full_name() or self.username

    @property
    def role_code(self):
        return self.role.code if self.role_id else None

    @property
    def is_platform_admin(self):
        return self.is_superuser and not self.company_id

    def all_roles(self):
        """Asosiy va qo'shimcha rollar."""
        rows = {self.role_id: self.role} if self.role_id else {}
        if self.pk:
            rows.update((r.pk, r) for r in self.extra_roles.all())
        return list(rows.values())

    @property
    def perms_tree(self):
        """Hamma rollar bo'yicha yakuniy huquqlar; bitta so'rov davomida bir marta hisoblanadi (activate_tenant yangilaydi)."""
        if "_perms_tree" not in self.__dict__:
            self.__dict__["_perms_tree"] = access.merge([access.normalize(r.permissions, r.own_department_only) for r in self.all_roles()])
        return self.__dict__["_perms_tree"]

    def reset_access(self):
        for k in ("_perms_tree", "_account_ids", "_is_admin"):
            self.__dict__.pop(k, None)

    def _perm(self, key):
        if key not in access.NODES:
            raise KeyError(f"Noma'lum huquq kaliti: {key} (accounts/access.py)")
        return access.full() if self.is_owner else self.perms_tree[key]

    def can(self, key, action="view"):
        if not self.company_id:
            return False
        return bool(self._perm(key).get(action))

    def can_view(self, key):
        return self.can(key, "view")

    def can_edit(self, key):
        return self.can(key, "edit")

    def scope(self, key):
        return self._perm(key).get("scope", "all")

    @property
    def is_company_admin(self):
        """Foydalanuvchi va rollarni boshqaradi: kompaniya egasi yoki Direktor roli (standart rol).
        "admin" — eski Administrator roli xodimga berilgan kompaniyalar uchun (migratsiya 0011)."""
        if "_is_admin" not in self.__dict__:
            self.__dict__["_is_admin"] = bool(self.company_id) and (self.is_owner or any(r.code in ("director", "admin") for r in self.all_roles()))
        return self.__dict__["_is_admin"]

    @property
    def permissions_map(self):
        return {k: dict(self._perm(k)) for k in access.KEYS}

    def account_ids(self):
        """Ruxsat etilgan kassalar: None — hammasi (cheklanmagan yoki kompaniya egasi)."""
        if "_account_ids" not in self.__dict__:
            ids = [] if self.is_owner or not self.pk else list(self.accounts.values_list("id", flat=True))
            self.__dict__["_account_ids"] = ids or None
        return self.__dict__["_account_ids"]

    def allowed_branch_ids(self):
        """None — cheklovsiz (hamma filial)."""
        ids = list(self.branches.values_list("id", flat=True))
        return ids or None


class LoginFailure(models.Model):
    """Xato kirish urinishi (accounts/limits.py) — bir kundan keyin o'chiriladi."""

    username = models.CharField(max_length=150)
    ip = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["username", "created_at"]), models.Index(fields=["ip", "created_at"])]
