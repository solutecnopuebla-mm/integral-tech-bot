"""
Bot de WhatsApp por reglas (SIN IA) para Integral TECH.
Funciona como un menú: el cliente elige un servicio, responde unas
preguntas y al final te llega un resumen por WhatsApp.
"""
import csv
import os
import time
from datetime import datetime, timedelta, timezone
from flask import Flask, request
from twilio.rest import Client
from twilio.twiml.messaging_response import MessagingResponse
from twilio.request_validator import RequestValidator
from dotenv import load_dotenv

load_dotenv()
app = Flask(__name__)

twilio = Client(os.environ["TWILIO_ACCOUNT_SID"], os.environ["TWILIO_AUTH_TOKEN"])
BOT_NUMBER = os.environ["TWILIO_WHATSAPP_NUMBER"]    # whatsapp:+14155238886
OWNER_NUMBER = os.environ["OWNER_WHATSAPP_NUMBER"]   # whatsapp:+52221XXXXXXX

# URL pública de tu webhook (https://.../whatsapp). Si la defines, el bot
# rechaza mensajes que no vengan de Twilio.
PUBLIC_URL = os.getenv("PUBLIC_URL", "")
validador = RequestValidator(os.environ["TWILIO_AUTH_TOKEN"])

ARCHIVO_LEADS = os.getenv("ARCHIVO_LEADS", "leads.csv")
CADUCIDAD = 12 * 60 * 60   # una conversación abandonada se reinicia a las 12 h
ZONA_MX = timezone(timedelta(hours=-6))

# ---------------------------------------------------------------
# TEXTOS Y PREGUNTAS (aquí puedes editar todo lo que dice el bot)
# ---------------------------------------------------------------
SERVICIOS = {
    "1": {
        "nombre": "Desarrollo web",
        "preguntas": [
            ("Tipo de sitio", "¿Qué tipo de sitio necesitas? (informativo, tienda en línea o sistema a medida)"),
            ("Dominio/hosting", "¿Ya tienes dominio y hosting?"),
            ("Fecha deseada", "¿Para cuándo lo necesitas?"),
        ],
    },
    "2": {
        "nombre": "Cámaras de seguridad",
        "preguntas": [
            ("Lugar", "¿La instalación es para casa o negocio?"),
            ("Cantidad de cámaras", "¿Cuántas cámaras necesitas aproximadamente?"),
            ("Zona", "¿En qué colonia o zona de Puebla estás?"),
            ("Ver desde celular", "¿Quieres poder ver las cámaras desde tu celular? (sí/no)"),
        ],
    },
    "3": {
        "nombre": "Impresiones 3D",
        "preguntas": [
            ("Archivo", "¿Ya tienes el archivo (STL) o solo la idea?"),
            ("Material", "¿Qué material prefieres? (PLA, PETG, resina, no sé)"),
            ("Tamaño", "¿De qué tamaño aproximado es la pieza?"),
            ("Cantidad", "¿Cuántas piezas necesitas?"),
        ],
    },
    "4": {
        "nombre": "Mantenimiento de PC o redes",
        "preguntas": [
            ("Problema", "¿Qué falla o necesidad tienes?"),
            ("Equipos", "¿Cuántos equipos son?"),
            ("Modalidad", "¿Prefieres servicio a domicilio o en taller?"),
            ("Zona", "¿En qué colonia o zona de Puebla estás?"),
        ],
    },
}

BIENVENIDA = (
    "¡Hola! 👋 Soy el asistente de *Integral TECH* (Puebla).\n"
    "¿En qué servicio te podemos ayudar?\n\n"
    "1️⃣ Desarrollo web\n"
    "2️⃣ Cámaras de seguridad\n"
    "3️⃣ Impresiones 3D\n"
    "4️⃣ Mantenimiento de PC o redes\n"
    "5️⃣ Hablar con un asesor\n\n"
    "Responde con el número de la opción."
)

AYUDA = "\n\n(Escribe *menú* para volver al inicio o *asesor* para hablar con una persona.)"

# Palabras que reinician o piden asesor en cualquier momento
PALABRAS_REINICIO = {"menu", "menú", "reiniciar", "cancelar", "inicio"}
PALABRAS_ASESOR = {"asesor", "humano", "persona", "urgente", "urgencia"}
PALABRAS_PRECIO = ("precio", "costo", "cuesta", "cuanto sale", "cuánto sale",
                   "cuanto cobra", "cuánto cobra", "cotiz")

AVISO_PRECIO = ("Las cotizaciones las hace un asesor de forma personalizada. "
                "Con tus datos se agiliza 👇")
CONFIRMA_ASESOR = "Listo, un asesor de Integral TECH te contactará lo antes posible. 🙌"

# ---------------------------------------------------------------
# MEMORIA DE CONVERSACIONES (en RAM; se pierde si se reinicia)
# ---------------------------------------------------------------
sesiones = {}


def nueva_sesion():
    return {"paso": "MENU", "servicio": None, "idx": 0, "datos": {}}


def limpiar(texto):
    """Minúsculas y sin signos alrededor: '¡Menú!' -> 'menú', '1.' -> '1'."""
    return texto.lower().replace("\ufe0f", "").replace("\u20e3", "").strip(" .,;:!¡?¿*()")


def pregunta_precio(texto):
    return any(p in texto.lower() for p in PALABRAS_PRECIO)


def guardar_lead(tipo, telefono, detalle):
    """Respaldo en archivo, por si el aviso de WhatsApp no llega."""
    try:
        nuevo = not os.path.exists(ARCHIVO_LEADS)
        with open(ARCHIVO_LEADS, "a", newline="", encoding="utf-8-sig" if nuevo else "utf-8") as f:
            w = csv.writer(f)
            if nuevo:
                w.writerow(["Fecha", "Tipo", "WhatsApp", "Detalle"])
            # El apóstrofo evita que Excel ejecute texto del cliente como fórmula
            if detalle.startswith(("=", "+", "-", "@")):
                detalle = "'" + detalle
            fecha = datetime.now(ZONA_MX).strftime("%Y-%m-%d %H:%M")
            w.writerow([fecha, tipo, telefono, detalle])
    except OSError as e:
        print("No se pudo guardar el lead:", e)


def pedir_asesor(s, telefono):
    detalle = resumen(s) if s["servicio"] else "(Aún no elegía servicio)"
    guardar_lead("Pide asesor", telefono, detalle)
    avisar_dueno(f"🙋 UN CLIENTE PIDE UN ASESOR\nWhatsApp: {telefono}\n\n{detalle}")
    s["paso"] = "FIN"
    return CONFIRMA_ASESOR


def avisar_dueno(texto):
    try:
        twilio.messages.create(from_=BOT_NUMBER, to=OWNER_NUMBER, body=texto)
    except Exception as e:
        print("No se pudo avisar al dueño:", e)


def resumen(s):
    lineas = [f"Servicio: {SERVICIOS[s['servicio']]['nombre']}"]
    for k, v in s["datos"].items():
        lineas.append(f"{k}: {v}")
    return "\n".join(lineas)


def procesar(sender, texto):
    t = texto.strip()
    low = limpiar(t)
    telefono = sender.replace("whatsapp:", "")
    s = sesiones.get(sender)
    if s and time.time() - s.get("ultimo", 0) > CADUCIDAD:
        s = None
    es_nueva = s is None or s["paso"] == "FIN"

    # Después de terminar, un "gracias" no debe reabrir el menú
    if s and s["paso"] == "FIN" and low in ("gracias", "muchas gracias", "ok", "va", "sale"):
        return "¡Con gusto! 😊 Si necesitas algo más, escribe *menú*."

    if es_nueva or low in PALABRAS_REINICIO:
        s = sesiones[sender] = nueva_sesion()
        s["ultimo"] = time.time()
        if low not in PALABRAS_ASESOR:
            return BIENVENIDA

    s["ultimo"] = time.time()

    # Pedir asesor en cualquier momento
    if low in PALABRAS_ASESOR:
        return pedir_asesor(s, telefono)

    paso = s["paso"]

    # --- MENÚ ---
    if paso == "MENU":
        if low == "5":
            return pedir_asesor(s, telefono)
        if low in SERVICIOS:
            t = low
            s["servicio"] = t
            s["paso"] = "PREGUNTAS"
            s["idx"] = 0
            nombre = SERVICIOS[t]["nombre"]
            return (f"Perfecto, *{nombre}*. Te haré unas preguntas rápidas.\n\n"
                    f"{SERVICIOS[t]['preguntas'][0][1]}{AYUDA}")
        if pregunta_precio(t) or "cuanto" in low or "cuánto" in low:
            return AVISO_PRECIO + "\n\n" + BIENVENIDA
        return "No entendí esa opción 😅. Responde con un número del 1 al 5.\n\n" + BIENVENIDA

    # --- PREGUNTAS DEL SERVICIO ---
    if paso == "PREGUNTAS":
        preguntas = SERVICIOS[s["servicio"]]["preguntas"]
        etiqueta = preguntas[s["idx"]][0]
        # Si pregunta por precios, no se guarda como respuesta: se repite la pregunta
        if pregunta_precio(t) and "?" in t:
            return AVISO_PRECIO + "\n\n" + preguntas[s["idx"]][1]
        s["datos"][etiqueta] = t
        s["idx"] += 1
        if s["idx"] < len(preguntas):
            return preguntas[s["idx"]][1]
        s["paso"] = "NOMBRE"
        return "¡Gracias! ¿Cuál es tu nombre?"

    # --- NOMBRE ---
    if paso == "NOMBRE":
        if pregunta_precio(t) and "?" in t:
            return AVISO_PRECIO + "\n\n¿Cuál es tu nombre?"
        s["datos"]["Nombre"] = t
        s["paso"] = "CONTACTO"
        return "Mucho gusto, {}. ¿En qué horario prefieres que te contactemos?".format(t.split()[0].title())

    # --- CONTACTO ---
    if paso == "CONTACTO":
        s["datos"]["Horario de contacto"] = t
        s["paso"] = "CONFIRMAR"
        return ("Esto es lo que tengo:\n\n"
                f"{resumen(s)}\n\n"
                "¿Es correcto?\n1️⃣ Sí, enviar\n2️⃣ No, empezar de nuevo")

    # --- CONFIRMACIÓN ---
    if paso == "CONFIRMAR":
        if low in ("1", "si", "sí", "correcto", "ok"):
            guardar_lead("Nuevo lead", telefono, resumen(s))
            avisar_dueno(f"🔔 NUEVO LEAD - Integral TECH\n\n{resumen(s)}\nWhatsApp: {telefono}")
            s["paso"] = "FIN"
            return ("¡Listo! ✅ Un asesor de Integral TECH te contactará para darte "
                    "una cotización formal. ¡Gracias por escribirnos!")
        if low in ("2", "no"):
            sesiones[sender] = {**nueva_sesion(), "ultimo": time.time()}
            return "Sin problema, empecemos de nuevo.\n\n" + BIENVENIDA
        return "Responde *1* para enviar o *2* para empezar de nuevo."

    sesiones[sender] = nueva_sesion()
    return BIENVENIDA


@app.route("/whatsapp", methods=["POST"])
def whatsapp_webhook():
    sender = request.form.get("From", "")
    texto = (request.form.get("Body") or "").strip()
    if PUBLIC_URL and not validador.validate(
            PUBLIC_URL, request.form, request.headers.get("X-Twilio-Signature", "")):
        return "No autorizado", 403
    resp = MessagingResponse()
    if sender and texto:
        resp.message(procesar(sender, texto))
    elif sender:
        # Foto, audio, archivo o ubicación sin texto
        resp.message("Por ahora solo puedo leer texto ✍️. Escríbeme tu respuesta, "
                     "o escribe *asesor* para enviar archivos a una persona.")
    return str(resp), 200, {"Content-Type": "application/xml"}


@app.route("/", methods=["GET"])
def health():
    return "Integral TECH bot activo ✅"


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 5000)))
