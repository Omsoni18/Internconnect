from django.db import transaction

from .models import User


@transaction.atomic
def assign_role(user, role, company_name=""):
    """Set the user's role once and create the matching profile."""
    from companies.models import CompanyProfile
    from students.models import StudentProfile

    if user.role and user.role != role:
        raise ValueError("Role is already set and cannot be changed.")
    user.role = role
    user.save(update_fields=["role"])
    if role == User.Role.STUDENT:
        StudentProfile.objects.get_or_create(user=user)
    elif role == User.Role.COMPANY:
        CompanyProfile.objects.get_or_create(user=user, defaults={"name": company_name.strip() or user.get_full_name()})
    return user
