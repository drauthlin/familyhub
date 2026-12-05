"""Context processor: the theme for this request, worked out only if a template asks."""

from django.utils.functional import SimpleLazyObject

from hub.themes import resolver


def theme(request):
    return {"theme_info": SimpleLazyObject(lambda: resolver.for_request(request))}
