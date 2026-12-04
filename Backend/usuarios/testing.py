from django.contrib.auth import get_user_model
from django.utils.text import slugify


def authorizer_id(name):
    user, _ = get_user_model().objects.get_or_create(
        username=f"autorizante-{slugify(name)}"[:150], defaults={"first_name": name},
    )
    return user.pk
