from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.utils.deprecation import MiddlewareMixin
from django.views.generic import DetailView, ListView


class RatesAccessMiddleware(MiddlewareMixin):
    """Require an explicit role; new application endpoints default to logist only."""

    def process_view(self, request, view_func, view_args, view_kwargs):
        match = request.resolver_match
        if match.namespace == 'admin':
            # Staff permissions must not provide a second write path for commerce.
            if (request.user.is_staff and not request.user.is_superuser
                    and request.user.groups.filter(name='commerce').exists()):
                raise PermissionDenied
            return
        if match.namespace != 'rates' or match.url_name in ('login', 'logout'):
            return
        if match.url_name.startswith('api_'):
            # Внешний API аутентифицируется токеном (rates/api.py), не сессией.
            return
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())

        roles = set(request.user.groups.values_list('name', flat=True))
        request.can_edit = request.user.is_superuser or ('logist' in roles and 'commerce' not in roles)
        if request.can_edit:
            return
        if 'commerce' not in roles:
            raise PermissionDenied

        # Calculator POST only recalculates or exports, never saves rates.
        if match.url_name == 'route_calculator':
            return
        view_class = getattr(view_func, 'view_class', None)
        if (request.method in ('GET', 'HEAD', 'OPTIONS') and view_class
                and issubclass(view_class, (ListView, DetailView))):
            return
        raise PermissionDenied
