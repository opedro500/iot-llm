import time
import json
import logging
import threading
from collections import deque
import paho.mqtt.client as mqtt
import ollama

# ==========================================
# 1. CONFIGURAÇÕES E LOG DE AUDITORIA
# ==========================================
BROKER = "127.0.0.1"
PORT = 1883
MODELO = "qwen2.5:7b"  # Ou "hermes3"

# Configuração do Log de Auditoria (Seção 6)
logging.basicConfig(
    filename="auditoria.log",
    level=logging.INFO,
    format="%(asctime)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    encoding="utf-8"
)

def registrar_auditoria(pedido, ferramenta, resultado):
    msg = f"PEDIDO: '{pedido}' | TOOL: {ferramenta} | EXECUÇÃO: {resultado}"
    print(f"[AUDITORIA] {msg}")
    logging.info(msg)

# ==========================================
# 2. ESTADO EM MEMÓRIA E SEGURANÇA
# ==========================================
estado_sensores = {"temperatura": 25.0, "umidade": 50.0}
historico_sensores = {
    "temperatura": deque(maxlen=720),
    "umidade": deque(maxlen=720)
}
estado_dispositivos = {
    "ventilador": "OFF",
    "lampada": "OFF",
    "bomba": "OFF"
}
alertas_personalizados = []

# Segurança: Allowlist estrita de tópicos MQTT permitidos
TOPICOS_DISPOSITIVOS = {
    "ventilador": "casa/dispositivo/ventilador",
    "lampada": "casa/dispositivo/lampada",
    "bomba": "casa/dispositivo/bomba"
}

# Segurança: Controle de Confirmação ("SIM") e Rate Limit
acao_pendente = None
historico_mensagens = deque(maxlen=20)
LIMITE_MSG_POR_MINUTO = 6
TEMPO_MAX_BOMBA_SEGUNDOS = 60  # Desliga a bomba sozinha após 1 min por segurança

# ==========================================
# 3. DEFINIÇÃO DAS 5 FERRAMENTAS (TOOLS)
# ==========================================
def ler_sensor(nome: str) -> str:
    """Retorna o valor atual APENAS de sensores ambientais ('temperatura' ou 'umidade'). Não use para dispositivos."""
    nome_limpo = nome.lower().strip()
    if "temp" in nome_limpo:
        return f"Temperatura atual: {estado_sensores['temperatura']}°C"
    elif "umid" in nome_limpo or "hum" in nome_limpo:
        return f"Umidade atual: {estado_sensores['umidade']}%"
    elif "ambos" in nome_limpo or "todos" in nome_limpo or "sensor" in nome_limpo:
        return f"Temperatura: {estado_sensores['temperatura']}°C | Umidade: {estado_sensores['umidade']}%"
    else:
        return (f"Erro: '{nome}' não é um sensor de leitura contínua. "
                f"Os únicos sensores disponíveis são 'temperatura' e 'umidade'. "
                f"Se quiser saber se um aparelho está ligado ou desligado, use a ferramenta listar_dispositivos.")

def consultar_historico(sensor: str, minutos: int = 60) -> str:
    """Retorna média, mínimo, máximo e tendência dos últimos minutos (máximo de 60 minutos / 1 hora) APENAS para 'temperatura' ou 'umidade'. Dispositivos não possuem histórico."""
    s_limpo = sensor.lower().strip()
    if "temp" in s_limpo:
        chave = "temperatura"
        unidade = "°C"
    elif "umid" in s_limpo or "hum" in s_limpo:
        chave = "umidade"
        unidade = "%"
    else:
        return (f"Operação inválida: Não existe histórico registrado para '{sensor}'. "
                f"O histórico só está disponível para os sensores de 'temperatura' e 'umidade'.")

    try:
        minutos_pedidos = int(minutos)
    except (TypeError, ValueError):
        minutos_pedidos = 60

    aviso_limite = ""
    if minutos_pedidos <= 0:
        minutos_efetivos = 60
    elif minutos_pedidos > 60:
        minutos_efetivos = 60
        aviso_limite = f"Aviso: o histórico em memória guarda no máximo 1 hora (60 min); o período pedido ({minutos_pedidos} min) excede esse limite. "
    else:
        minutos_efetivos = minutos_pedidos

    agora = time.time()
    corte = agora - (minutos_efetivos * 60)
    leituras = [(ts, v) for ts, v in historico_sensores[chave] if ts >= corte]

    if not leituras:
        return f"Ainda não há dados suficientes no histórico de {chave}."

    dados = [v for _, v in leituras]
    segundos_reais = int(leituras[-1][0] - leituras[0][0])
    if segundos_reais < 60:
        janela_real = f"{segundos_reais}s"
    else:
        janela_real = f"{round(segundos_reais / 60, 1)} min"

    media = round(sum(dados) / len(dados), 1)
    minimo = min(dados)
    maximo = max(dados)
    tendencia = "estável"
    if len(dados) >= 2:
        if dados[-1] > dados[0] + 0.5:
            tendencia = "subindo"
        elif dados[-1] < dados[0] - 0.5:
            tendencia = "caindo"

    return (f"{aviso_limite}Histórico de {chave} (dados reais dos últimos {janela_real} - {len(dados)} leituras): "
            f"Média: {media}{unidade}, Mín: {minimo}{unidade}, Máx: {maximo}{unidade}, Tendência: {tendencia}.")

def executar_acionamento_mqtt(dispositivo: str, payload: str):
    """Publica exclusivamente nos tópicos da Allowlist."""
    topico_base = TOPICOS_DISPOSITIVOS[dispositivo]
    mqtt_client.publish(f"{topico_base}/set", payload, retain=True)
    mqtt_client.publish(f"{topico_base}/estado", payload, retain=True)
    estado_dispositivos[dispositivo] = payload

def controlar_dispositivo(nome: str, acao: str) -> str:
    """Altera o estado (liga ou desliga) de um dispositivo ('ventilador', 'lampada', 'bomba'). NUNCA use para consultar o estado atual."""
    global acao_pendente
    nome_limpo = nome.lower().strip()
    if "vent" in nome_limpo:
        disp = "ventilador"
    elif "lamp" in nome_limpo or "lâmp" in nome_limpo or "luz" in nome_limpo:
        disp = "lampada"
    elif "bomb" in nome_limpo or "água" in nome_limpo or "agua" in nome_limpo:
        disp = "bomba"
    else:
        return f"Erro: Dispositivo '{nome}' não está na allowlist (permitidos: ventilador, lampada, bomba)."

    acao_limpa = acao.lower().strip()
    
    # Validação estrita da ação para evitar desligamento acidental
    if acao_limpa in ["ligar", "on", "ativar", "true", "ligado", "1"]:
        payload = "ON"
    elif acao_limpa in ["desligar", "off", "desativar", "false", "desligado", "0"]:
        payload = "OFF"
    else:
        # Se o LLM tentou passar acao="estado" ou "status", não toca no MQTT e devolve o estado real!
        return (f"Nenhuma alteração feita. O estado atual de {disp} é {estado_dispositivos[disp]}. "
                f"(Para alterar, especifique claramente 'ligar' ou 'desligar').")

    # SEGURANÇA: Ação sensível exige confirmação explícita
    if disp == "bomba" and payload == "ON":
        acao_pendente = {"dispositivo": "bomba", "payload": "ON"}
        return "CONFIRMACAO_NECESSARIA: A bomba d'água é um dispositivo crítico. Confirma ligar a bomba por 1 min? Responda SIM."

    executar_acionamento_mqtt(disp, payload)
    verbo = "ligado(a)" if payload == "ON" else "desligado(a)"
    return f"Sucesso: {disp.capitalize()} foi {verbo}."

def criar_alerta(sensor: str, condicao: str, valor: float) -> str:
    """Registra um limiar personalizado de alerta APENAS para 'temperatura' ou 'umidade' (ex: temperatura > 28)."""
    s_limpo = sensor.lower().strip()
    if "temp" in s_limpo:
        chave = "temperatura"
    elif "umid" in s_limpo or "hum" in s_limpo:
        chave = "umidade"
    else:
        return f"Erro: Não é possível criar alerta para '{sensor}'. Escolha 'temperatura' ou 'umidade'."

    cond = ">" if ("maior" in condicao or ">" in condicao or "acima" in condicao) else "<"
    alertas_personalizados.append({"sensor": chave, "condicao": cond, "valor": float(valor), "disparado": False})
    return f"Alerta registrado: avisarei quando {chave} for {cond} {valor}."

def listar_dispositivos() -> str:
    """Consulta e mostra a lista de dispositivos existentes na casa (ventilador, lampada, bomba) e se estão ligados (ON) ou desligados (OFF)."""
    resumo = ", ".join([f"{k.capitalize()}: {v}" for k, v in estado_dispositivos.items()])
    return f"Estado atual dos dispositivos: {resumo}."

MAPA_TOOLS = {
    "ler_sensor": ler_sensor,
    "consultar_historico": consultar_historico,
    "controlar_dispositivo": controlar_dispositivo,
    "criar_alerta": criar_alerta,
    "listar_dispositivos": listar_dispositivos
}

TOOLS_OLLAMA = [ler_sensor, consultar_historico, controlar_dispositivo, criar_alerta, listar_dispositivos]

# ==========================================
# 4. PROCESSAMENTO DO AGENTE LLM
# ==========================================
PROMPT_SISTEMA = (
    "Você é o assistente inteligente de uma casa conectada via Home Assistant. "
    "Responda sempre em português do Brasil de forma curta e amigável para WhatsApp. "
    "Regras estritas de ferramentas:\n"
    "1. Para saber se aparelhos (ventilador, lâmpada, bomba) estão ligados ou desligados, use SEMPRE 'listar_dispositivos'. "
    "NUNCA chame 'controlar_dispositivo' a menos que o usuário peça explicitamente para ligar ou desligar algo.\n"
    "2. 'consultar_historico' e 'ler_sensor' servem APENAS para 'temperatura' e 'umidade'. "
    "O histórico em memória guarda no máximo 1 hora (60 minutos); sempre informe ao usuário o período real retornado pela ferramenta e avise se ele pedir mais de 1 hora. "
    "Dispositivos como ventilador, lâmpada e bomba NÃO possuem histórico. Se o usuário pedir histórico de um dispositivo, explique educadamente que só há histórico para temperatura e umidade.\n"
    "3. Não acione nenhuma tool por conta própria."
)

def processar_mensagem_usuario(texto_usuario: str):
    global acao_pendente

    # 1. Segurança: Rate Limiting (limite de mensagens por minuto)
    agora = time.time()
    historico_mensagens.append(agora)
    msgs_ultimo_minuto = [t for t in historico_mensagens if agora - t < 60]
    if len(msgs_ultimo_minuto) > LIMITE_MSG_POR_MINUTO:
        registrar_auditoria(texto_usuario, "BLOQUEIO_RATE_LIMIT", "Limite excedido")
        mqtt_client.publish("bot/saida", "🤖 [Segurança] Muitas mensagens em sequência. Aguarde alguns segundos.")
        return

    # 2. Segurança: Tratamento de confirmação pendente ("SIM")
    if acao_pendente:
        if texto_usuario.strip().upper() == "SIM":
            disp = acao_pendente["dispositivo"]
            executar_acionamento_mqtt(disp, "ON")
            acao_pendente = None
            registrar_auditoria(texto_usuario, "CONFIRMACAO_APROVADA", f"{disp} ligado com timer de {TEMPO_MAX_BOMBA_SEGUNDOS}s")
            mqtt_client.publish("bot/saida", f"🤖 Confirmado! Bomba d'água ligada. Por segurança, ela será desligada automaticamente em {TEMPO_MAX_BOMBA_SEGUNDOS} segundos.")

            # Timer de limite máximo de acionamento
            def desligar_por_tempo():
                if estado_dispositivos["bomba"] == "ON":
                    executar_acionamento_mqtt("bomba", "OFF")
                    registrar_auditoria("TIMER_SEGURANCA", "auto_off", "Bomba desligada por limite de tempo")
                    mqtt_client.publish("bot/saida", "🤖 [Segurança] Tempo máximo atingido. A bomba d'água foi desligada automaticamente.")

            threading.Timer(TEMPO_MAX_BOMBA_SEGUNDOS, desligar_por_tempo).start()
            return
        else:
            acao_pendente = None
            registrar_auditoria(texto_usuario, "CONFIRMACAO_CANCELADA", "Ação abortada pelo usuário")
            mqtt_client.publish("bot/saida", "🤖 Acionamento da bomba cancelado.")
            return

    # 3. Chamada ao Modelo Local via Ollama
    mensagens = [
        {"role": "system", "content": PROMPT_SISTEMA},
        {"role": "user", "content": texto_usuario}
    ]

    try:
        resposta = ollama.chat(model=MODELO, messages=mensagens, tools=TOOLS_OLLAMA)
        msg_ia = resposta["message"]

        if msg_ia.get("tool_calls"):
            mensagens.append(msg_ia)
            for call in msg_ia["tool_calls"]:
                nome_func = call["function"]["name"]
                args = call["function"]["arguments"]

                if nome_func in MAPA_TOOLS:
                    resultado_tool = MAPA_TOOLS[nome_func](**args)
                    registrar_auditoria(texto_usuario, f"{nome_func}({args})", resultado_tool)

                    # Se a tool exigiu confirmação de segurança, envia direto sem segunda rodada
                    if resultado_tool.startswith("CONFIRMACAO_NECESSARIA:"):
                        aviso = resultado_tool.replace("CONFIRMACAO_NECESSARIA: ", "")
                        mqtt_client.publish("bot/saida", f"🤖 ⚠️ {aviso}")
                        return

                    mensagens.append({"role": "tool", "content": str(resultado_tool)})

            resposta_final = ollama.chat(model=MODELO, messages=mensagens)
            texto_final = resposta_final["message"]["content"]
        else:
            texto_final = msg_ia.get("content", "Não entendi o pedido.")
            registrar_auditoria(texto_usuario, "NENHUMA_TOOL", texto_final)

        mqtt_client.publish("bot/saida", f"🤖 {texto_final}")

    except Exception as e:
        registrar_auditoria(texto_usuario, "ERRO_LLM", str(e))
        mqtt_client.publish("bot/saida", "🤖 [Erro] O Agente LLM está indisponível. Use comandos diretos como /ligar ventilador.")

# ==========================================
# 5. CALLBACKS MQTT E LOOP PRINCIPAL
# ==========================================
def verificar_alertas_personalizados():
    for alerta in alertas_personalizados:
        if alerta["disparado"]:
            continue
        valor_atual = estado_sensores[alerta["sensor"]]
        if (alerta["condicao"] == ">" and valor_atual > alerta["valor"]) or \
           (alerta["condicao"] == "<" and valor_atual < alerta["valor"]):
            alerta["disparado"] = True
            mqtt_client.publish("bot/saida", f"🚨 [Alerta Personalizado] {alerta['sensor'].capitalize()} atingiu {valor_atual} (limite: {alerta['condicao']} {alerta['valor']})!")

def on_connect(client, userdata, flags, rc):
    print("Agente LLM conectado ao Broker MQTT!")
    client.subscribe("casa/sensor/temperatura")
    client.subscribe("casa/sensor/umidade")
    client.subscribe("casa/dispositivo/+/estado")
    client.subscribe("bot/entrada")

def on_message(client, userdata, msg):
    topico = msg.topic
    payload = msg.payload.decode("utf-8").strip()

    if topico == "casa/sensor/temperatura":
        val = float(payload)
        estado_sensores["temperatura"] = val
        historico_sensores["temperatura"].append((time.time(), val))
        verificar_alertas_personalizados()
    elif topico == "casa/sensor/umidade":
        val = float(payload)
        estado_sensores["umidade"] = val
        historico_sensores["umidade"].append((time.time(), val))
        verificar_alertas_personalizados()
    elif topico.startswith("casa/dispositivo/") and topico.endswith("/estado"):
        partes = topico.split("/")
        if len(partes) == 4:
            estado_dispositivos[partes[2]] = payload
    elif topico == "bot/entrada":
        print(f"\n[WhatsApp -> Agente] Mensagem recebida: {payload}")
        threading.Thread(target=processar_mensagem_usuario, args=(payload,)).start()

mqtt_client = mqtt.Client()
mqtt_client.on_connect = on_connect
mqtt_client.on_message = on_message

print(f"Iniciando Agente LLM com modelo local '{MODELO}'...")
mqtt_client.connect(BROKER, PORT, 60)
mqtt_client.loop_forever()