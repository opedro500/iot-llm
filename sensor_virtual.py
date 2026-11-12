import time
import random
import paho.mqtt.client as mqtt

BROKER = "127.0.0.1"
PORT = 1883

TOPIC_TEMP = "casa/sensor/temperatura"
TOPIC_HUM = "casa/sensor/umidade"

def on_connect(client, userdata, flags, rc):
    if rc == 0:
        print("Conectado ao broker MQTT com sucesso!")
    else:
        print(f"Falha na conexão. Código de erro: {rc}")

def on_disconnect(client, userdata, rc):
    print("Desconectado do broker MQTT.")

# Configuração do Cliente
client = mqtt.Client()
client.on_connect = on_connect
client.on_disconnect = on_disconnect

print(f"Tentando conectar ao broker MQTT em {BROKER}:{PORT}...")
try:
    client.connect(BROKER, PORT, 60)
except Exception as e:
    print(f"Erro ao conectar: {e}")
    exit(1)

client.loop_start()

print("Iniciando simulação do sensor. Pressione Ctrl+C para parar.")

# MODO DE FUNCIONAMENTO
# "normal" -> 22°C a 28°C
# "anomalia" -> 31°C a 36°C (Dispara o alerta do HA)
modo = "anomalia" 

try:
    while True:
        if modo == "normal":
            temp = round(random.uniform(22.0, 28.0), 1)
            hum = round(random.uniform(40.0, 60.0), 1)
        else:
            temp = round(random.uniform(29.0, 36.0), 1)
            hum = round(random.uniform(20.0, 35.0), 1)

        client.publish(TOPIC_TEMP, temp)
        client.publish(TOPIC_HUM, hum)

        print(f"[{time.strftime('%H:%M:%S')}] Enviado -> Temp: {temp}°C | Hum: {hum}% (Modo: {modo})")
        
        time.sleep(5)
        
except KeyboardInterrupt:
    print("\nSimulação terminada pelo utilizador.")
finally:
    client.loop_stop()
    client.disconnect()