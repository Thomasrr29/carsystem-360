"""Listas cerradas. Se escriben igual en la API, en las pantallas, en Make y en Power BI."""

from typing import Literal

TipoCliente = Literal["Taller", "Particular"]
Canal = Literal["WhatsApp", "Llamada", "Mostrador", "Correo", "Campaña", "Web"]
Rol = Literal["asesor", "gerencia"]
Resultado = Literal["ganada", "perdida"]

TIPOS_CLIENTE = ("Taller", "Particular")
CANALES = ("WhatsApp", "Llamada", "Mostrador", "Correo", "Campaña", "Web")
ROLES = ("asesor", "gerencia")

ESTADO_RESPONDIDA = "respondida"
ESTADO_ESPERANDO = "esperando asesor"
ESTADO_CONFIRMADA = "confirmada"
ESTADOS = (ESTADO_RESPONDIDA, ESTADO_ESPERANDO, ESTADO_CONFIRMADA, "ganada", "perdida")

MOTIVOS_GANADA = ("Rapidez de respuesta", "Precio", "Disponibilidad", "Confianza", "Otro")
MOTIVOS_PERDIDA = (
    "Precio",
    "Sin existencias",
    "Tiempo de respuesta",
    "Compró en otro lado",
    "Ya no lo necesita",
    "Otro",
)
