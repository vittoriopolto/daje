"""Chi può fare cosa: utente si allena, trainer prepara le schede. Una persona può essere entrambi."""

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


solo_utente = _richiede(lambda u: u.ruolo_utente)
solo_trainer = _richiede(lambda u: u.ruolo_trainer)
gestisce_catalogo = _richiede(lambda u: u.ruolo_trainer or u.is_staff)
