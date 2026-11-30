import time
import random
import threading
import tkinter as tk
import paho.mqtt.client as mqtt

# Configurações do Broker MQTT (Docker local)
BROKER = "127.0.0.1"
PORT = 1883

TOPIC_TEMP = "casa/sensor/temperatura"
TOPIC_HUM = "casa/sensor/umidade"
TOPIC_ESQUENTAR_SET = "casa/simulacao/esquentar/set"
TOPIC_ESQUENTAR_ESTADO = "casa/simulacao/esquentar/estado"

# Variável global de estado
modo = "normal"
executando = True

def atualizar_interface():
    """Atualiza a cor e o texto do botão na janela gráfica."""
    if janela_aberta:
        if modo == "anomalia":
            btn_esquentar.config(
                text="🔥 ESQUENTAR: ON\n(Gerando > 29°C)",
                bg="#d9534f",
                fg="white",
                activebackground="#c9302c"
            )
            lbl_status.config(text="Modo atual: ANOMALIA (Onda de Calor)", fg="#d9534f")
        else:
            btn_esquentar.config(
                text="❄️ ESQUENTAR: OFF\n(Normal: 22°C a 28°C)",
                bg="#5bc0de",
                fg="black",
                activebackground="#31b0d5"
            )
            lbl_status.config(text="Modo atual: NORMAL", fg="#2b2b2b")

def definir_modo(novo_modo, publicar_mqtt=True):
    global modo
    modo = novo_modo
    print(f"\n>>> Modo alterado para: {modo.upper()} <<<")
    if publicar_mqtt:
        payload = "ON" if modo == "anomalia" else "OFF"
        client.publish(TOPIC_ESQUENTAR_ESTADO, payload, retain=True)
    atualizar_interface()

def alternar_modo():
    """Chamado quando você clica no botão da tela."""
    novo = "anomalia" if modo == "normal" else "normal"
    definir_modo(novo, publicar_mqtt=True)

# Callbacks MQTT
def on_connect(client, userdata, flags, rc):
    if rc == 0:
        print("Conectado ao broker MQTT com sucesso!")
        client.subscribe(TOPIC_ESQUENTAR_SET)
        client.publish(TOPIC_ESQUENTAR_ESTADO, "OFF", retain=True)
    else:
        print(f"Falha na conexão. Código: {rc}")

def on_message(client, userdata, msg):
    """Permite ativar o botão 'Esquentar' também pelo painel do Home Assistant."""
    if msg.topic == TOPIC_ESQUENTAR_SET:
        payload = msg.payload.decode("utf-8").strip().upper()
        novo_modo = "anomalia" if payload == "ON" else "normal"
        definir_modo(novo_modo, publicar_mqtt=False)
        client.publish(TOPIC_ESQUENTAR_ESTADO, payload, retain=True)

client = mqtt.Client()
client.on_connect = on_connect
client.on_message = on_message
client.connect(BROKER, PORT, 60)
client.loop_start()

def loop_publicacao():
    """Thread em segundo plano que envia os dados a cada 5 segundos."""
    while executando:
        if modo == "normal":
            temp = round(random.uniform(22.0, 28.0), 1)
            hum = round(random.uniform(40.0, 60.0), 1)
        else:
            # Começa de 29.0 a 36.0 para garantir a transição de gatilho no HA
            temp = round(random.uniform(29.0, 36.0), 1)
            hum = round(random.uniform(20.0, 35.0), 1)

        client.publish(TOPIC_TEMP, temp)
        client.publish(TOPIC_HUM, hum)

        if janela_aberta:
            lbl_leitura.config(text=f"Último envio: {temp}°C | {hum}%")

        print(f"[{time.strftime('%H:%M:%S')}] Enviado -> Temp: {temp}°C | Hum: {hum}% (Modo: {modo})")
        time.sleep(5)

# ==========================================
# CRIAÇÃO DA TELA GRÁFICA (TKINTER)
# ==========================================
janela = tk.Tk()
janela.title("Controle do Sensor Virtual")
janela.geometry("320x200")
janela.resizable(False, False)
janela.attributes("-topmost", True)  # Mantém a janelinha sempre visível no topo
janela_aberta = True

lbl_status = tk.Label(janela, text="Modo atual: NORMAL", font=("Segoe UI", 10, "bold"))
lbl_status.pack(pady=(15, 5))

btn_esquentar = tk.Button(
    janela,
    text="❄️ ESQUENTAR: OFF\n(Normal: 22°C a 28°C)",
    font=("Segoe UI", 12, "bold"),
    width=24,
    height=3,
    bg="#5bc0de",
    command=alternar_modo,
    cursor="hand2"
)
btn_esquentar.pack(pady=10)

lbl_leitura = tk.Label(janela, text="Aguardando primeiro envio...", font=("Segoe UI", 9))
lbl_leitura.pack(pady=5)

def ao_fechar():
    global executando, janela_aberta
    janela_aberta = False
    executando = False
    client.loop_stop()
    client.disconnect()
    janela.destroy()

janela.protocol("WM_DELETE_WINDOW", ao_fechar)

# Inicia a thread de leituras do sensor e abre a janela
threading.Thread(target=loop_publicacao, daemon=True).start()
janela.mainloop()