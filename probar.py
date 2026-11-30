"""
Prueba el bot en tu computadora, sin WhatsApp ni Twilio.
No envía nada. Pon este archivo junto a app.py y ejecuta:  python probar.py
"""
import os
import sys
from unittest.mock import MagicMock

# Se simulan las librerías y las claves: no hace falta instalar nada
for m in ("flask", "twilio", "twilio.rest", "twilio.twiml",
          "twilio.twiml.messaging_response", "twilio.request_validator", "dotenv"):
    sys.modules[m] = MagicMock()
for v in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN",
          "TWILIO_WHATSAPP_NUMBER", "OWNER_WHATSAPP_NUMBER"):
    os.environ[v] = "prueba"
os.environ["ARCHIVO_LEADS"] = "leads_prueba.csv"
sys.dont_write_bytecode = True

import app

app.avisar_dueno = lambda texto: print(f"\n--- AVISO AL DUEÑO ---\n{texto}\n----------------------")

print("Escribe como si fueras el cliente (empieza con: hola). Para terminar: salir\n")
while True:
    try:
        texto = input("Tú: ").strip()
    except (EOFError, KeyboardInterrupt):
        break
    if texto.lower() == "salir":
        break
    if texto:
        print(f"\nBot: {app.procesar('whatsapp:+520000000000', texto)}\n")
