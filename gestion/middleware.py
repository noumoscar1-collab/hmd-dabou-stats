"""Middleware de développement : évite la mise en cache des pages et des styles.

Sans cela, un navigateur peut continuer à afficher un ancien CSS après une modification
et donner l'impression que rien n'a changé.
"""


class NoCacheDevMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response["Pragma"] = "no-cache"
        response["Expires"] = "0"
        return response
