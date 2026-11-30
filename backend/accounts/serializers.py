from django.contrib.auth import password_validation
from rest_framework import serializers

from core.media import media_url

from .models import User, phone_validator
from .services import normalize_phone

SIGNUP_ROLES = [User.Role.STUDENT, User.Role.COMPANY]


class MeSerializer(serializers.ModelSerializer):
    is_admin = serializers.BooleanField(source="is_platform_admin", read_only=True)
    has_password = serializers.SerializerMethodField()
    unread_notifications = serializers.SerializerMethodField()
    profile = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "email", "phone", "full_name", "role", "is_admin", "email_verified", "phone_verified",
                  "email_notifications", "has_password", "unread_notifications", "profile", "date_joined"]
        read_only_fields = fields

    def get_has_password(self, obj):
        return obj.has_usable_password()

    def get_unread_notifications(self, obj):
        return obj.notifications.filter(is_read=False).count()

    def get_profile(self, obj):
        if obj.is_student and hasattr(obj, "student_profile"):
            sp = obj.student_profile
            return {"type": "student", "id": str(sp.id), "completion": sp.completion, "photo": media_url(sp.photo)}
        if obj.is_company and hasattr(obj, "company_profile"):
            cp = obj.company_profile
            return {"type": "company", "id": str(cp.id), "name": cp.name, "slug": cp.slug,
                    "is_verified": cp.is_verified, "is_suspended": cp.is_suspended, "logo": media_url(cp.logo)}
        return None


class RoleFieldsMixin(serializers.Serializer):
    full_name = serializers.CharField(max_length=150)
    role = serializers.ChoiceField(choices=SIGNUP_ROLES)
    company_name = serializers.CharField(max_length=150, required=False, allow_blank=True)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if attrs.get("role") == User.Role.COMPANY and not (attrs.get("company_name") or "").strip():
            raise serializers.ValidationError({"company_name": "Please enter your company name."})
        attrs["full_name"] = attrs["full_name"].strip()
        return attrs


class RegisterSerializer(RoleFieldsMixin):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("An account with this email already exists. Try signing in.")
        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)
        candidate = User(email=attrs["email"], full_name=attrs["full_name"])
        try:
            password_validation.validate_password(attrs["password"], candidate)
        except Exception as exc:
            raise serializers.ValidationError({"password": list(exc.messages)})
        return attrs


class ChooseRoleSerializer(RoleFieldsMixin):
    pass


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(trim_whitespace=False)


class PhoneSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=20)

    def validate_phone(self, value):
        phone = normalize_phone(value)
        phone_validator(phone)
        return phone


class OTPVerifySerializer(PhoneSerializer):
    code = serializers.RegexField(r"^\d{6}$", error_messages={"invalid": "Enter the 6-digit code."})


class GoogleSerializer(serializers.Serializer):
    credential = serializers.CharField(max_length=4096)


class EmailSerializer(serializers.Serializer):
    email = serializers.EmailField()


class TokenSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=512)


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField(max_length=64)
    token = serializers.CharField(max_length=128)
    password = serializers.CharField(trim_whitespace=False)


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False)
    new_password = serializers.CharField(trim_whitespace=False)


class SettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["full_name", "email_notifications"]
