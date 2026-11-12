require('dotenv').config();

const { Client, LocalAuth } = require('whatsapp-web.js');
const qrcode = require('qrcode-terminal');
const mqtt = require('mqtt');

// 1. Configuração do MQTT
const mqttClient = mqtt.connect(process.env.MQTT_BROKER);

// 2. Camada de Segurança: Allowlist
const MEU_NUMERO = process.env.MEU_NUMERO; 
const MEU_LID = process.env.MEU_LID;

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

let horaInicio = Math.floor(Date.now() / 1000);

waClient.on('ready', () => {
    horaInicio = Math.floor(Date.now() / 1000); // Atualiza o timestamp exato em que ficou pronto
    console.log('Bot do WhatsApp conectado e pronto!');
    
    mqttClient.subscribe('bot/saida', (err) => {
        if (!err) {
            console.log('Escutando mensagens do Home Assistant/Agente no tópico: bot/saida');
        }
    });
});

// Verifica se o destinatário é exatamente o seu número ou o seu @lid pessoal
const ehMeuChatPessoal = (id) => {
    return id === MEU_NUMERO || id === MEU_LID;
};

// 4. Fluxo: WhatsApp -> MQTT (Estritamente no chat "Você")
waClient.on('message_create', async (msg) => {
    if (msg.timestamp < (horaInicio - 10)) return;
    if (msg.from.includes('@g.us') || msg.to.includes('@g.us') || msg.from === 'status@broadcast') return;

    if (msg.fromMe && ehMeuChatPessoal(msg.to)) {
        const texto = msg.body.trim();

        if (texto.startsWith('🚨') || texto.startsWith('🤖') || texto.startsWith('⚙️')) return;

        if (texto.startsWith('/')) {
            const comando = texto.toLowerCase();
            const mapaDispositivos = {
                'ventilador': 'ventilador',
                'lampada': 'lampada',
                'lâmpada': 'lampada',
                'bomba': 'bomba'
            };

            for (const [chave, topico] of Object.entries(mapaDispositivos)) {
                if (comando.includes(chave)) {
                    if (comando.startsWith('/ligar')) {
                        mqttClient.publish(`casa/dispositivo/${topico}/set`, 'ON', { retain: true });
                        mqttClient.publish(`casa/dispositivo/${topico}/estado`, 'ON', { retain: true });
                        waClient.sendMessage(MEU_NUMERO, `⚙️ ${chave.toUpperCase()} ligado diretamente via MQTT.`);
                        return;
                    } else if (comando.startsWith('/desligar')) {
                        mqttClient.publish(`casa/dispositivo/${topico}/set`, 'OFF', { retain: true });
                        mqttClient.publish(`casa/dispositivo/${topico}/estado`, 'OFF', { retain: true });
                        waClient.sendMessage(MEU_NUMERO, `⚙️ ${chave.toUpperCase()} desligado diretamente via MQTT.`);
                        return;
                    }
                }
            }
        }

        console.log(`Mensagem encaminhada para a IA: ${texto}`);
        mqttClient.publish('bot/entrada', texto);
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