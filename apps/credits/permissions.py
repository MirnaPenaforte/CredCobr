def can_view_credits(user):
    return bool(
        user.is_authenticated
        and (user.is_superuser or user.role in {"administrator", "manager"})
    )
