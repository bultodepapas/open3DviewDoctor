"""What a session tells the application. Every reason has one fixed sentence per language."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

EventKind = Literal[
    "assistant_text", "tool_call", "tool_result", "approval_needed", "error", "done"
]


@dataclass(frozen=True)
class Event:
    """``data`` holds only what JSON can hold."""

    kind: EventKind
    data: dict[str, Any] = field(default_factory=dict)


#: reason -> (whether ``resume()`` may succeed later with nothing changed, English, Spanish)
_REASONS: dict[str, tuple[bool, str, str]] = {
    # from the provider
    "auth": (
        False,
        "The provider did not accept the API key.",
        "El proveedor no aceptó la clave de API.",
    ),
    "permission": (
        False,
        "The provider does not allow this key to do this.",
        "El proveedor no permite esta operación con esta clave.",
    ),
    "billing": (
        False,
        "The provider account has no credit left or has reached a spending limit.",
        "La cuenta del proveedor no tiene saldo o llegó a un límite de gasto.",
    ),
    # A ChatGPT plan in place of a key: the sentences above would speak of a key that is not there.
    "sign_in_needed": (
        False,
        "Nobody is signed in with ChatGPT, or the sign-in has ended. Sign in again in the settings.",
        (
            "Nadie ha iniciado sesión con ChatGPT, o la sesión terminó. Vuelva a iniciarla en los "
            "ajustes."
        ),
    ),
    "plan_limit": (
        True,
        (
            "Usage limit reached. It may be the limit of the ChatGPT plan or the one set for this "
            "application. Look at both in the settings of ChatGPT, under Usage."
        ),
        (
            "Se alcanzó el límite de uso. Puede ser el del plan de ChatGPT o el fijado para esta "
            "aplicación. Revise ambos en los ajustes de ChatGPT, en Uso."
        ),
    ),
    "plan_not_allowed": (
        False,
        (
            "OpenAI does not let this application use the plan of this ChatGPT account. Trying again "
            "does not help. Allow it when signing in, or choose another provider."
        ),
        (
            "OpenAI no permite que esta aplicación use el plan de esta cuenta de ChatGPT. Reintentar "
            "no ayuda. Permítalo al iniciar sesión o elija otro proveedor."
        ),
    ),
    "model_not_found": (
        False,
        "The provider does not offer this model to this key, or the address is wrong.",
        "El proveedor no ofrece este modelo a esta clave, o la dirección es incorrecta.",
    ),
    "model_needs_other_api": (
        False,
        (
            "This model cannot use tools through the interface that this program speaks. Choose "
            "another model."
        ),
        (
            "Este modelo no puede usar herramientas con la interfaz que usa este programa. Elija "
            "otro modelo."
        ),
    ),
    "rejected_request": (
        False,
        "The provider rejected the request as not valid for this model.",
        "El proveedor rechazó la solicitud porque no es válida para este modelo.",
    ),
    "context_too_long": (
        False,
        "The conversation is too long for this model. Start a new one.",
        "La conversación es demasiado larga para este modelo. Empiece una nueva.",
    ),
    "refusal": (
        False,
        "The provider's model declined to answer.",
        "El modelo del proveedor se negó a responder.",
    ),
    "rate_limit": (
        True,
        "The provider received too many requests. Wait a moment and try again.",
        "El proveedor recibió demasiadas solicitudes. Espere un momento e intente de nuevo.",
    ),
    "overloaded": (
        True,
        "The provider is overloaded. Try again later.",
        "El proveedor está sobrecargado. Intente de nuevo más tarde.",
    ),
    "timeout": (
        True,
        "No answer came in time.",
        "La respuesta no llegó a tiempo.",
    ),
    "unreachable": (
        True,
        "The provider could not be reached.",
        "No se pudo conectar con el proveedor.",
    ),
    "provider_error": (
        True,
        "The provider had an error of its own.",
        "El proveedor tuvo un error propio.",
    ),
    "malformed_reply": (
        True,
        "The answer did not have the documented form, so it was not used.",
        "La respuesta no tenía la forma documentada, así que no se usó.",
    ),
    "empty_reply": (
        True,
        "The model gave an empty answer.",
        "El modelo dio una respuesta vacía.",
    ),
    "reply_cut_off": (
        True,
        "The answer was cut off at its length limit, so it was not used.",
        "La respuesta se cortó al llegar a su límite de longitud, así que no se usó.",
    ),
    "standin_busy": (
        True,
        "Another session is using this exchange folder.",
        "Otra sesión está usando esta carpeta de intercambio.",
    ),
    "exchange_failed": (
        False,
        "The exchange folder cannot be written or read.",
        "No se puede escribir o leer la carpeta de intercambio.",
    ),
    # from this program
    "personal_data_not_allowed": (
        False,
        (
            "This provider may be used with public and synthetic studies only, and this workspace "
            "offers a personal one. Nothing was sent."
        ),
        (
            "Este proveedor solo se puede usar con estudios públicos o sintéticos, y este espacio de "
            "trabajo ofrece uno personal. No se envió nada."
        ),
    ),
    "private_text": (
        False,
        (
            "The message holds the API key or the location of a study on this machine. Nothing was "
            "sent."
        ),
        (
            "El mensaje contiene la clave de API o la ubicación de un estudio en este equipo. No se "
            "envió nada."
        ),
    ),
    "empty_message": (False, "The message is empty.", "El mensaje está vacío."),
    "message_too_long": (False, "The message is too long.", "El mensaje es demasiado largo."),
    "max_tool_rounds": (
        True,
        (
            "The model used all the steps that one turn may take. Continue, or ask something more "
            "specific."
        ),
        (
            "El modelo usó todos los pasos que permite un turno. Continúe, o pregunte algo más "
            "concreto."
        ),
    ),
    "nothing_to_resume": (
        False,
        "There is nothing to continue.",
        "No hay nada que continuar.",
    ),
    "busy": (
        False,
        "The previous message is still being answered.",
        "Todavía se está respondiendo el mensaje anterior.",
    ),
    "audit_unavailable": (
        False,
        "The audit log cannot be written, so nothing more is sent.",
        "No se puede escribir el registro de auditoría, así que no se envía nada más.",
    ),
    "internal_error": (
        False,
        "The program had an error of its own.",
        "El programa tuvo un error propio.",
    ),
}

#: The fixed sentences, for an application that shows them.
REASONS: dict[str, dict[str, str]] = {k: {"en": v[1], "es": v[2]} for k, v in _REASONS.items()}


def is_retryable(reason: str) -> bool:
    return _REASONS[reason][0]


def error_event(reason: str, *, status: int | None = None, code: str | None = None) -> Event:
    data: dict[str, Any] = {
        "reason": reason,
        "text": dict(REASONS[reason]),
        "retry": is_retryable(reason),
    }
    if status is not None:
        data["status"] = status
    if code is not None:
        data["code"] = code
    return Event("error", data)
