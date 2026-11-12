require('dotenv').config();

const { Client, LocalAuth } = require('whatsapp-web.js');
const qrcode = require('qrcode-terminal');
const mqtt = require('mqtt');

// 1. Configuração do MQTT
const mqttClient = mqtt.connect(process.env.MQTT_BROKER);

// 2. Camada de Segurança: Allowlist
const MEU_NUMERO = process.env.MEU_NUMERO; 

// 3. Configuração do WhatsApp
const waClient = new Client({
    authStrategy: new LocalAuth(), // Salva a sessão na pasta .wwebjs_auth para não pedir QR Code toda hora
    puppeteer: {
        args: ['--no-sandbox', '--disable-setuid-sandbox']
    }
});

waClient.on('qr', (qr) => {
    qrcode.generate(qr, { small: true });
    console.log('Escaneie o QR Code acima com o seu WhatsApp (preferencialmente um chip secundário).');
});

waClient.on('ready', () => {
    console.log('Bot do WhatsApp conectado e pronto!');
    
    // Subscreve o tópico de saída assim que o WA conectar
    mqttClient.subscribe('bot/saida', (err) => {
        if (!err) {
            console.log('Escutando mensagens do Home Assistant/Agente no tópico: bot/saida');
        }
    });
});

// 4. Fluxo: WhatsApp -> MQTT (Lê qualquer mensagem criada no seu celular)
waClient.on('message_create', async (msg) => {

    if (msg.from === MEU_NUMERO || msg.to === MEU_NUMERO) {
        
        if (msg.body.includes('ALERTA AUTOMÁTICO')) return;

        console.log(`Mensagem do chefe capturada: ${msg.body}`);
        mqttClient.publish('bot/entrada', msg.body);
        
    } else {
        console.log(`Ignorado por segurança: ${msg.from}`);
    }
});

// 5. Fluxo: MQTT -> WhatsApp (Bot recebe alertas/respostas e manda para você)
mqttClient.on('message', (topic, message) => {
    if (topic === 'bot/saida') {
        const alerta = message.toString();
        console.log(`Repassando para o WhatsApp: ${alerta}`);
        waClient.sendMessage(MEU_NUMERO, alerta);
    }
});

waClient.initialize();