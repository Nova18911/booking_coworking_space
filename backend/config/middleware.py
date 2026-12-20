"""Обработка необработанных ошибок в API: вместо HTML-страницы Django возвращаем JSON."""
import logging

from django.conf import settings
from django.http import JsonResponse

logger = logging.getLogger("coworking.api")


class ApiErrorMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        if not request.path.startswith("/api/"):
            return None   # для остальных адресов работает стандартная обработка Django

        logger.error("Ошибка в %s %s", request.method, request.path, exc_info=exception)

        if settings.DEBUG:
            detail = f"{type(exception).__name__}: {exception}"
        else:
            detail = "Внутренняя ошибка сервера"
        return JsonResponse({"detail": detail}, status=500)