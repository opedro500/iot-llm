# IoT + LLM — Casa Inteligente Controlada via WhatsApp

Projeto de automação residencial simulada que integra **MQTT (Eclipse Mosquitto)**, **Home Assistant**, **WhatsApp (`whatsapp-web.js`)** e um **Agente LLM local (Ollama com `qwen2.5:7b`)** com *tool calling*, travas de segurança e log de auditoria.

Através de mensagens em linguagem natural no WhatsApp, é possível consultar sensores ambientais, analisar histórico e tendências, controlar dispositivos, configurar alertas personalizados e receber notificações automáticas de anomalias.

---

## Pré-requisitos

- **Docker**
- **Node.js** (v18+)
- **Python** (3.10+)
- **[Ollama](https://ollama.com/)** instalado localmente
- **Google Chrome** instalado no sistema (utilizado pelo `whatsapp-web.js` via Puppeteer)
- Uma conta do **WhatsApp** para autenticação via QR Code

---

## Instalação e Configuração

### 1. Clonar o repositório
```bash
git clone https://github.com/opedro500/iot-llm.git
cd iot-llm
```

### 2. Configurar variáveis de ambiente
Crie um arquivo `.env` na raiz do projeto a partir do `.env.example`:

```bash
cp .env.example .env
```

Edite o `.env` com o seu número do WhatsApp (formato `55` + `DDD` + número sem o 9 extra, se aplicável, + `@c.us`) e o endereço do broker MQTT:

```env
MEU_NUMERO=558499999999@c.us
MQTT_BROKER=mqtt://127.0.0.1:1883
```

> **Nota sobre a sessão do WhatsApp:** no arquivo `bot.js`, o `LocalAuth` está configurado com `dataPath: 'C:/temp/wwebjs_auth'`. Se estiver no Linux/macOS ou quiser salvar a sessão em outro diretório, ajuste esse caminho em `bot.js`.

### 3. Instalar dependências Node.js
Como o projeto utiliza o Google Chrome já instalado no sistema (`channel: 'chrome'` no `bot.js`), pule o download do Chromium embutido do Puppeteer ao instalar as dependências:

**Windows (PowerShell):**
```powershell
$env:PUPPETEER_SKIP_DOWNLOAD="true"; npm install
```

**Linux / macOS / Git Bash:**
```bash
PUPPETEER_SKIP_DOWNLOAD=true npm install
```

### 4. Instalar dependências Python
```bash
pip install -r requirements.txt
```

### 5. Baixar o modelo no Ollama
```bash
ollama pull qwen2.5:7b
```

---

## Como Rodar

Siga a ordem abaixo utilizando terminais separados para os serviços em Python e Node.js:

### 1. Subir o Mosquitto e o Home Assistant (Docker)
```bash
docker compose up -d
```
- **Broker MQTT**: disponível em `127.0.0.1:1883`
- **Home Assistant**: acesse `http://localhost:8123` no navegador. Na primeira execução, conclua o cadastro inicial e adicione a integração **MQTT** (*Configurações → Dispositivos e Serviços → Adicionar Integração → MQTT*) apontando para o broker (`mosquitto`, porta `1883`).
- **Importar o Dashboard**: no Home Assistant, abra seu painel **"Mapa"** → clique em **Editar painel** (ícone de lápis) → menu de 3 pontos (canto superior direito) → **Editor de configuração bruto** → cole o conteúdo de `ha_config/dashboard.yaml` e salve.

### 2. Iniciar o Sensor Virtual
```bash
python sensor_virtual.py
```
Uma janela gráfica será aberta exibindo as leituras enviadas a cada 5 segundos e o botão **ESQUENTAR** para alternar entre:
- **Modo Normal**: `22.0°C – 28.0°C` | `40.0% – 60.0%`
- **Modo Anomalia (Onda de Calor)**: `29.0°C – 36.0°C` | `20.0% – 35.0%`

### 3. Iniciar o Agente LLM
Em outro terminal (com o Ollama em execução):
```bash
python agente_llm.py
```

### 4. Iniciar o Bot do WhatsApp
Em outro terminal:
```bash
node bot.js
```
1. Escaneie o **QR Code** exibido no terminal usando o WhatsApp (*Aparelhos conectados → Conectar um aparelho*).
2. Assim que conectar, você receberá a mensagem:
   `⚙️ Bot IoT Iniciado! Envie uma primeira mensagem nesta conversa para ativar o controle.`
3. Envie qualquer mensagem na conversa com você mesmo para vincular o chat pessoal ao bot.

> **Solução de problemas (Windows):** se aparecer o erro `EBUSY: resource busy or locked` ao iniciar o `bot.js`, significa que a sessão anterior do WhatsApp expirou ou foi desconectada e o Chromium manteve arquivos travados. Apague a pasta `C:\temp\wwebjs_auth` e rode `node bot.js` novamente para gerar um novo QR Code.

---

## Exemplos de Uso no WhatsApp

### Conversa natural (via Agente LLM)
- *"Qual a temperatura e umidade agora?"*
- *"Me mostra o histórico da temperatura"*
- *"Quais dispositivos estão ligados?"*
- *"Liga o ventilador"* / *"Desliga a lâmpada"*
- *"Me avise se a temperatura passar de 30 graus"*
- *"Ativa o modo dormir"* → liga o ventilador, desliga a lâmpada e bloqueia a bomba d'água (sincronizado com o Home Assistant).
- *"Vê a temperatura e, se já passou de 25°, liga o ventilador"* → exemplo de comando composto (*multi-tool*).
- *"Liga a bomba d'água"* → no modo normal, o bot pedirá confirmação (`SIM`) com desligamento automático em 60s; no modo dormir, a ação é bloqueada.

### Comandos diretos (Fallback sem LLM)
Funcionam mesmo se o `agente_llm.py` ou o Ollama estiverem desligados:
- `/ligar ventilador` / `/desligar ventilador`
- `/ligar lampada` / `/desligar lampada`
- `/ligar bomba` / `/desligar bomba`

### Testando alertas automáticos
Com tudo rodando, clique no botão **ESQUENTAR** na janela do `sensor_virtual.py`. Assim que a temperatura passar de `29.9°C`, a automação do Home Assistant enviará um alerta automático diretamente para o seu WhatsApp.

---

## Encerrando os Containers

Para parar o Home Assistant e o Mosquitto:
```bash
docker compose down
```

---

### Estrutura de Arquivos

| Arquivo / Pasta | Descrição |
| :--- | :--- |
| `docker-compose.yml` | Sobe os containers do **Home Assistant** (`:8123`) e do **Eclipse Mosquitto** (`:1883`). |
| `sensor_virtual.py` | Simulador de sensores de temperatura e umidade com interface gráfica (`tkinter`) e botão **Esquentar** para simular ondas de calor. |
| `agente_llm.py` | Agente inteligente conectado ao MQTT e ao Ollama. Expõe 6 ferramentas ao modelo (incluindo Modo Dormir e suporte multi-tool), aplica regras de segurança e registra auditoria. |
| `requirements.txt` | Dependências Python do projeto (`paho-mqtt` e `ollama`). |
| `bot.js` | Ponte entre o WhatsApp e o MQTT, com vinculação automática ao seu chat pessoal, proteção anti-loop e comandos diretos de fallback. |
| `ha_config/configuration.yaml` | Declaração dos sensores (`Temperatura Virtual`, `Umidade Virtual`) e switches (`Ventilador`, `Lâmpada`, `Bomba d'água`, `Modo Dormir`) no Home Assistant via MQTT. |
| `ha_config/automations.yaml` | Automação fixa do Home Assistant que publica um alerta em `bot/saida` quando a temperatura ultrapassa `29.9°C`. |
| `ha_config/dashboard.yaml` | Configuração exportada do dashboard Lovelace do Home Assistant (pronta para importação via editor bruto). |
| `mosquitto/config/mosquitto.conf` | Configuração do broker MQTT na porta `1883` com acesso anônimo habilitado para ambiente local. |
| `.env.example` | Modelo de variáveis de ambiente utilizadas pelo `bot.js`. |
| `RELATORIO.pdf` / `RELATORIO.md` | Relatório final do projeto com arquitetura, ferramentas, decisões de segurança e uso responsável de IA. |
| `auditoria.log` | Arquivo gerado em tempo de execução com o histórico de pedidos, chamadas de ferramentas e eventos de segurança. |
