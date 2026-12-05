require('dotenv').config();
const { Client, LocalAuth } = require('whatsapp-web.js');
const qrcode = require('qrcode-terminal');
const mqtt = require('mqtt');

const mqttClient = mqtt.connect(process.env.MQTT_BROKER);
const MEU_NUMERO = process.env.MEU_NUMERO;

// Começa vazio e aprende automaticamente na 1ª mensagem que você enviar
let meuChatId = null;
let botPronto = false;

const waClient = new Client({
    authStrategy: new LocalAuth({
        dataPath: 'C:/temp/wwebjs_auth'
    }),
    puppeteer: {
        headless: true,
        channel: 'chrome',
        args: ['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage']
    }
});

waClient.on('qr', (qr) => {
    qrcode.generate(qr, { small: true });
    console.log('Escaneie o QR Code acima com o seu WhatsApp.');
});

waClient.on('ready', () => {
    mqttClient.subscribe('bot/saida');

    setTimeout(() => {
        botPronto = true;
        console.log('Bot conectado! Aguardando a 1ª mensagem no seu chat pessoal para vincular...');
        waClient.sendMessage(
            MEU_NUMERO,
            '⚙️ *Bot IoT Iniciado!* Envie uma primeira mensagem nesta conversa para ativar o controle.'
        );
    }, 3000);
});

waClient.on('message_create', async (msg) => {
    // 1. Ignora sincronização inicial, grupos, status e mensagens de terceiros
    if (!botPronto || !msg.fromMe) return;
    if (msg.from.includes('@g.us') || msg.to.includes('@g.us') || msg.from === 'status@broadcast') return;

    const texto = (msg.body || '').trim();
    if (!texto) return;

    // 2. Anti-Loop: Ignora as próprias mensagens automáticas geradas pelo sistema
    if (texto.startsWith('🚨') || texto.startsWith('🤖') || texto.startsWith('⚙️')) return;

    // 3. Captura o ID na 1ª mensagem de teste enviada por você
    if (!meuChatId) {
        meuChatId = msg.to;
        console.log(`🔒 Chat pessoal vinculado com sucesso (${meuChatId})!`);
    }

    // 4. Allowlist: Só aceita mensagens enviadas dentro do chat vinculado
    if (msg.to !== meuChatId) return;

    // 5. Mecanismo de Fallback: Comandos diretos começando com "/"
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
                    waClient.sendMessage(MEU_NUMERO, `⚙️ [Fallback] ${chave.toUpperCase()} ligado diretamente via MQTT.`);
                    return;
                } else if (comando.startsWith('/desligar')) {
                    mqttClient.publish(`casa/dispositivo/${topico}/set`, 'OFF', { retain: true });
                    mqttClient.publish(`casa/dispositivo/${topico}/estado`, 'OFF', { retain: true });
                    waClient.sendMessage(MEU_NUMERO, `⚙️ [Fallback] ${chave.toUpperCase()} desligado diretamente via MQTT.`);
                    return;
                }
            }
        }
    }

    // 6. Fluxo Normal: Envia para o Agente LLM
    console.log(`Mensagem encaminhada para o Agente LLM: ${texto}`);
    mqttClient.publish('bot/entrada', texto);
});

mqttClient.on('message', (topic, message) => {
    if (topic === 'bot/saida') {
        const alerta = message.toString();
        console.log(`Repassando para o WhatsApp: ${alerta}`);
        waClient.sendMessage(MEU_NUMERO, alerta);
    }
});

waClient.initialize();