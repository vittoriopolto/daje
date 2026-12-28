"""Chi può fare cosa: l'atleta si allena, il trainer prepara le schede, l'admin ha il backoffice.

Ogni persona può avere più ruoli insieme.
"""

from functools import wraps

from django.core.exceptions import PermissionDenied


def _richiede(controllo):
    def decoratore(vista):
        @wraps(vista)
        def protetta(request, *args, **kwargs):
            if not controllo(request.user):
                raise PermissionDenied
            return vista(request, *args, **kwargs)

        return protetta

    return decoratore


solo_atleta = _richiede(lambda u: u.ruolo_atleta)
solo_trainer = _richiede(lambda u: u.ruolo_trainer)
gestisce_catalogo = _richiede(lambda u: u.ruolo_trainer or u.is_staff)
