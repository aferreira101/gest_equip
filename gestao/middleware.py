from django.conf import settings

class NoCacheMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        # Verifica se o utilizador está autenticado
        if request.user.is_authenticated:
            # Obtém os prefixos de URL estáticos e media das settings
            # para evitar hardcoding de strings como "/static/"
            static_url = getattr(settings, "STATIC_URL", "/static/")
            media_url = getattr(settings, "MEDIA_URL", "/media/")

            # Se o pedido NÃO for para ficheiros estáticos ou media
            if not request.path.startswith(static_url) and not request.path.startswith(media_url):
                response["Cache-Control"] = "no-cache, no-store, must-revalidate"
                response["Pragma"] = "no-cache"
                response["Expires"] = "0"

        return response