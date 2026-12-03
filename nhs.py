import serial
import time
import sys
import os
import json
import pprint
import random
import config
import traceback
import signal
from funcoes import *

# Variaveis de controle
pkt_info = None
send_extended = 0
temposleep = 0
encerrar = False

def encerrar_servico(signum, frame):
    global encerrar
    encerrar = True

signal.signal(signal.SIGTERM, encerrar_servico)

try:
    if (os.path.exists(config.arquivolog)):
        os.unlink(config.arquivolog)        
    ser = None
    i = 0
    tempodecorrido = 0
    temposleep = 0
    mqttenviado = config.mqtt_interval
    lastdp = time.time()
    pkt = None
    pkt_info = None
    # Abre a porta Serial
    ser = serial.Serial(config.device, baudrate=config.baudrate, parity=config.parity, stopbits=config.stopbits, rtscts=config.rtscts, exclusive=config.exclusive)
    while (not encerrar):
        # Verifica se houve o timeout de leitura. Caso tenha, zera todos os dados
        lastread = time.time() - lastdp
        if (lastread > config.timeout):
            slog("Timeout de leitura. Ultima leitura a %d segundos atras, em %s. Zerando contadores..." % (lastread,time.strftime("%d/%m/%Y %H:%M:%S",time.localtime(lastdp))))
            if (config.ativaNUT):
                nut(None)
            if (config.ativaJSON):
                js(None)
            # Zero temposleep. Pode estar muito alto
            temposleep = 0
            if (ser.isOpen()):
                if (config.modo_envio_inicializacao == 0):
                    enviapacote(ser,random.randint(0,2))
                elif (config.modo_envio_inicializacao == 1):
                    enviapacote(ser,0)
                elif (config.modo_envio_inicializacao == 2):
                    enviapacote(ser,1)
                elif (config.modo_envio_inicializacao == 3):
                    enviapacote(ser,2)
        if (ser.isOpen() == False):
            ser = serial.Serial(config.device, baudrate=config.baudrate, parity=config.parity, stopbits=config.stopbits, rtscts=config.rtscts, exclusive=config.exclusive)
            slog("Serial estava fechada. Reabrindo...")
        else:
            if (i == 0):
                # Nenhuma interacao foi feita. Vou encerrar o envio de dados anteriores e inicializar novamente
                enviapacote(ser,3)
                time.sleep(config.temposleepread)
                enviapacote(ser,4)
                slog(f"Encerrando envio de pacotes para reiniciar comunicacao")
                if (config.modo_envio_inicializacao == 0):
                    enviapacote(ser,0)
                    time.sleep(config.temposleepread)
                    enviapacote(ser,1)
                    time.sleep(config.temposleepread)
                    enviapacote(ser,2)
                elif (config.modo_envio_inicializacao == 1):
                    enviapacote(ser,0)
                elif (config.modo_envio_inicializacao == 2):
                    enviapacote(ser,1)
                elif (config.modo_envio_inicializacao == 3):
                    enviapacote(ser,2)
                slog(f"Reinicializacao de comunicacao concluida.")
            dadoswaiting = ser.in_waiting
            if (dadoswaiting > 0):
                while (dadoswaiting > 0 and not encerrar):
                    ch = ser.read(1)
                    dp = criadatapacket(ch)
                    if (dp):
                        # Vejo o tempo que demorou para montar esse datapacket
                        pkt = None
                        tempodecorrido = 0
                        if (lastdp):
                            tempodecorrido = time.time() - lastdp
                        temposleep = tempodecorrido
                        pkt = tratar_datapacket(dp,tempodecorrido,pkt_infonobreak = pkt_info)
                        lastdp = time.time()
                        if ((pkt) and (pkt["checksum_OK"])):
                            if (pkt["tipo_pacote"] == 'S'):
                                # Carrega com as informacoes do nobreak
                                pkt_info = pkt
                                slog(f"Pacote de hardware recebido: {pkt_info}")
                            else:
                                if (pkt_info):
                                    # Se tem pacote de hardware, vamos em frente
                                    pkt["nome"] = config.nome
                                    pkt["ultimaleitura"] = time.time()
                                    pkt["ultimaleitura_fmt"] = time.strftime("%d/%m/%Y %H:%M:%S",time.localtime(pkt["ultimaleitura"]))
                                    # Com os dados do teu nobreak, fizemos algumas mudancas no pacote de retorno
                                    # Vamos calcular por exemplo tua potencia atual do nobreak, o percentual da tua potencia atual em relacao a potencia nominal
                                    # E tambem a autonomia do nobreak
                                    try:
                                        infoups = upsinfo[pkt_info["modelo"]]
                                    except:
                                        infoups = None
                                    if (infoups):
                                        pkt["descricaomodelo"] = infoups["upsdesc"]
                                        pkt["potencia_nominal"] = infoups["VA"]
                                    else:
                                        pkt["descricaomodelo"] = config.descricaomodelo
                                        pkt["potencia_nominal"] = config.potencia_nominal
                                    # Havia aqui uma linha que trocava sempre a potencia da tabela pela do config.py.
                                    # Agora a do config.py so vale quando o modelo nao esta na tabela
                                    # Potencia Aparente - Essa vai ser a potencia em Watts que voce vai ter
                                    # Usava a potencia do config.py mesmo com o modelo na tabela, e saia mais W do que VA
                                    pkt["potencia_aparente"] = pkt["potencia_nominal"] * config.fator_conversao
                                    pkt["fator_conversao"] = config.fator_conversao
                                    if (config.numero_baterias):
                                        pkt["numero_baterias"] = config.numero_baterias
                                    else:
                                        pkt["numero_baterias"] = pkt_info["numero_de_baterias"]
                                    pkt["ah"] = config.ah
                                    pkt["tensao_bateria"] = config.tensao_bateria
                                    # Calculo da potencia atual
                                    pkt["potencia_nominal_atual"] = pkt["potencia_nominal"] * (pkt["POTRMS"] / 100)
                                    pkt["potencia_aparente_atual"] =  pkt["potencia_aparente"] * (pkt["POTRMS"] / 100)
                                    pkt["amperagem_saida"] = 0
                                    if (config.tensao_bateria > 0):
                                        pkt["amperagem_saida"] = pkt["potencia_aparente_atual"] / config.tensao_bateria
                                    # Calculo da autonomia
                                    # Calculo Basico: 
                                    # Potencia sendo consumida em Watts / Corrente da Bateria = Corrente Atual
                                    # Duracao da bateria = Ampere-Hora da Bateria / Corrente Atual
                                    # Portanto
                                    # Duracao da bateria = (Ampere-Hora da Bateria / (Potencia sendo consumida em Watts / Tensao da Bateria) * 3600) para dar em segundos
                                    # Outra conta que passaram
                                    # Duracao da Bateria = ((Ampere-Hora da Bateria * Tensão da Bateria em V * fator_conversao) / Consumo em Watts) * 3600
                                    #pkt["autonomia"] = (ah / pkt["amperagem_saida"]) * 3600
                                    if (pkt["potencia_aparente_atual"] > 0):
                                        pkt["autonomia"] = (((config.ah * config.tensao_bateria * config.fator_conversao) / pkt["potencia_aparente_atual"]) * 3600) * pkt["numero_baterias"]
                                    else:
                                        pkt["autonomia"] = (((config.ah * config.tensao_bateria * config.fator_conversao)) * 3600) * pkt["numero_baterias"]
                                    if (pkt["valores_status"]["modo_bateria"] == 'S'):
                                        pkt["sautonomia"] = segundos_para_tempo(pkt["autonomia"])
                                    else:
                                        pkt["sautonomia"] = "NOBREAK ONLINE"
                                    if (pkt["valores_status"]["saida_em_220_V"] == 'S'):
                                        pkt["tensao_saida"] = pkt_info["tensao_de_saida_220_V"]
                                    else:
                                        pkt["tensao_saida"] = pkt_info["tensao_de_saida_120_V"]
                                    # A sobretensao e a subtensao sao limites da ENTRADA. Estavam seguindo o indicador de SAIDA
                                    # em 220V, e um nobreak com entrada em 220V e saida em 120V ficava com os limites de 120V
                                    if (pkt["valores_status"]["entrada_em_220_V"] == 'S'):
                                        pkt["sobretensao"] = pkt_info["sobretensao_em_220_V"]
                                        pkt["subtensao"] = pkt_info["subtensao_em_220_V"]
                                    else:
                                        pkt["sobretensao"] = pkt_info["sobretensao_em_120_V"]
                                        pkt["subtensao"] = pkt_info["subtensao_em_120_V"]
                                    # Eficiencia do nobreak: tensao de entrada / tensao de saida
                                    pkt["eficiencia"] = (pkt["VACOUTRMS"] * pkt["VACINRMS"]) / 100
                                    atualizarmaximos(pkt)
                                    # Agora para frente comecamos a fazer os PROCESSAMENTOS dos pacotes
                                    if (config.ativaNUT):
                                        nut(pkt)
                                    if (config.ativaJSON):
                                        js(pkt)
                                    if (config.ativaMQTT):
                                        # Para nao sobrecarregar o mqtt, eh bom enviar os dados em uma frequencia menor
                                        if (mqttenviado >= config.mqtt_interval):
                                            slog(f"Enviando pacote para MQTT. Intervalo de envio de pacotes: {config.mqtt_interval}. Enviando pacote {i}.")
                                            mqtt(pkt,config.nome,subtopico=config.nome)
                                            mqttenviado = 0
                                        else:
                                            mqttenviado = mqttenviado + 1
                                    if (config.ativaBD):
                                        bd(pkt)
                    # pkt_info precisa estar fora do laco principal do pacote por que se travar nao envia mais pacotes de inicializacao
                    if (pkt_info == None):
                        # Ainda nao foi inicializado o sistema e/ou nao recebi o pacote de hardware. Tentando enviar para receber os dados
                        if ((i % config.pacotesenvio) == 0):
                            if (send_extended < 4):
                                enviapacote(ser,2)
                                send_extended = send_extended + 1
                            else:
                                enviapacote(ser,random.randint(0,2))
                            slog(f"Pacote de hardware ainda nao recebido. Enviando string de inicializacao a cada {config.pacotesenvio} pacotes.")
                    dadoswaiting = ser.in_waiting
        time.sleep(temposleep)
        i = i + 1
except Exception as inst:
    slog("Houve uma excecao:\r\n\r\n%s\r\n--------------\r\n%s\r\n--------------" % (inst, traceback.format_exc()))       
finally:
    slog("Enviando pacote de finalizacao...")
    if (ser):
        enviapacote(ser,3)
        time.sleep(config.temposleepread)
        enviapacote(ser,4)
        ser.close()
        slog("Pacote enviado e serial finalizada.")
    else:
        slog("Serial nao estava aberto. Finalizando mesmo assim.")
    # Envia pacotes vazios para indicar fim da leitura
    if (config.ativaNUT):
        nut(None)
    if (config.ativaJSON):
        js(None)