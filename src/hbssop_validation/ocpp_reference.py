"""Adaptador experimental OCPP 2.1 usado como referencia comparativa.

Este modulo nao implementa uma pilha OCPP certificavel. Ele produz apenas os
fluxos oficiais necessarios para repetir os mesmos experimentos fisicos do
HBSSOP e valida seus payloads contra os schemas publicados pela OCA.
"""

# BytesIO permite abrir o ZIP interno de schemas sem escrever pacotes oficiais no Git.
from io import BytesIO
# JSON le e escreve os payloads no formato OCPP-J.
import json
# Path organiza o cache local excluido do versionamento.
from pathlib import Path
# urllib baixa o pacote oficial sem adicionar uma dependencia HTTP ao prototipo.
from urllib.request import urlopen
# ZipFile extrai seletivamente os schemas requeridos pela comparacao.
from zipfile import ZipFile

# Jsonschema verifica se o adaptador respeita a forma oficial publicada.
from jsonschema import validate

# O caminho da raiz define onde manter o cache regeneravel da norma.
from .config import RAIZ_PROJETO
# O relogio e os identificadores HBSSOP tambem sao usados para comparacao deterministica.
from .hbssop_messages import id_mensagem, instante_simulado
# Amostras do modelo fornecem os valores enviados em MeterValues.
from .models import AmostraTelemetria, RespostaTroca, SolicitacaoSuporte, SolicitacaoTroca


# Este endpoint e o pacote OCPP 2.1 Edition 2 disponibilizado publicamente pela OCA.
URL_PACOTE_OCPP = "https://openchargealliance.org/download/f6531d9fc45e3603186edb68e78b11c281b260f71af967330aaa611bda4888da"
# O cache e local porque os schemas mantem autoria e licenca da Open Charge Alliance.
DIRETORIO_SCHEMA_PADRAO = RAIZ_PROJETO / ".cache" / "ocpp21"
# O diretorio interno e fixado pela distribuicao oficial baixada.
PREFIXO_SCHEMA_ZIP = "OCPP-2.1_part3_JSON_schemas/"
# Somente mensagens realmente exercitadas pelo artigo sao extraidas.
SCHEMAS_NECESSARIOS = (
    "RequestBatterySwapRequest.json",
    "RequestBatterySwapResponse.json",
    "BatterySwapRequest.json",
    "BatterySwapResponse.json",
    "TransactionEventRequest.json",
    "TransactionEventResponse.json",
    "SetChargingProfileRequest.json",
    "SetChargingProfileResponse.json",
    "NotifyChargingLimitRequest.json",
    "NotifyChargingLimitResponse.json",
    "MeterValuesRequest.json",
    "MeterValuesResponse.json",
)


def garantir_schemas_ocpp(diretorio: Path | None = None) -> Path:
    """Baixa e extrai schemas oficiais quando ainda nao existirem no cache."""

    # O chamador pode redirecionar o cache em testes sem alterar o comportamento padrao.
    destino = diretorio if diretorio is not None else DIRETORIO_SCHEMA_PADRAO
    # O cache e considerado completo somente quando todos os arquivos requeridos existem.
    if all((destino / nome).exists() for nome in SCHEMAS_NECESSARIOS):
        # Reutilizar os arquivos evita download em toda repeticao do experimento.
        return destino
    # O diretorio e criado apenas para artefatos regeneraveis e ignorados pelo Git.
    destino.mkdir(parents=True, exist_ok=True)
    # A URL oficial devolve um ZIP que contem documentacao e outro ZIP para schemas.
    with urlopen(URL_PACOTE_OCPP, timeout=60) as resposta:
        # Ler os bytes integralmente preserva o pacote oficial sem transformacoes.
        pacote_bytes = resposta.read()
    # O primeiro ZIP e aberto em memoria porque apenas um membro interessa ao codigo.
    with ZipFile(BytesIO(pacote_bytes)) as pacote_externo:
        # O arquivo interno contem os JSON Schemas oficiais usados na validacao.
        schema_zip_bytes = pacote_externo.read("OCPP-2.1_all_files/OCPP-2.1_part3_JSON_schemas.zip")
    # O ZIP interno e aberto em memoria para copiar somente o subconjunto necessario.
    with ZipFile(BytesIO(schema_zip_bytes)) as pacote_schemas:
        # Cada arquivo permanece byte a byte igual ao documento publicado.
        for nome in SCHEMAS_NECESSARIOS:
            # A leitura busca o caminho oficial dentro da pasta distribuida.
            conteudo = pacote_schemas.read(PREFIXO_SCHEMA_ZIP + nome)
            # A escrita do cache e deliberadamente fora de arquivos rastreados no Git.
            (destino / nome).write_bytes(conteudo)
    # O caminho retornado e reutilizado pelo validador e pelos testes.
    return destino


def _validar_payload(
    action: str,
    payload: dict,
    sufixo: str,
    diretorio_schemas: Path,
) -> None:
    """Valida payload OCPP em relacao ao schema de request ou response."""

    # O nome do schema segue diretamente a convencao publicada no pacote oficial.
    arquivo_schema = diretorio_schemas / f"{action}{sufixo}.json"
    # Abrir em UTF-8 preserva campos textuais e metadados da especificacao.
    with arquivo_schema.open("r", encoding="utf-8") as fluxo:
        # O objeto JSON contem restricoes oficiais para a mensagem em teste.
        schema = json.load(fluxo)
    # jsonschema levanta erro caso nosso baseline use um campo invalido.
    validate(instance=payload, schema=schema)


def criar_call(
    action: str,
    payload: dict,
    cenario: str,
    sequencia: int,
    diretorio_schemas: Path,
) -> list:
    """Cria um CALL OCPP-J no formato [2, uniqueId, action, payload]."""

    # O payload e validado antes de ser contado como mensagem comparavel.
    _validar_payload(action, payload, "Request", diretorio_schemas)
    # O identificador UUID e deterministico para tornar os traces reproduziveis.
    unique_id = id_mensagem(cenario, "OCPP", sequencia)
    # O tipo numerico 2 corresponde a uma chamada no transporte JSON OCPP-J.
    return [2, unique_id, action, payload]


def criar_call_result(
    action: str,
    unique_id: str,
    payload: dict,
    diretorio_schemas: Path,
) -> list:
    """Cria um CALLRESULT OCPP-J no formato [3, uniqueId, payload]."""

    # A resposta oficial tambem deve satisfazer seu schema antes de trafegar.
    _validar_payload(action, payload, "Response", diretorio_schemas)
    # O tipo numerico 3 correlaciona a resposta ao uniqueId da chamada.
    return [3, unique_id, payload]


def serializar_ocpp_compacto(mensagem: list) -> str:
    """Produz exatamente os bytes JSON contabilizados na comparacao."""

    # Ordenar chaves dentro dos payloads garante resultados repetiveis.
    return json.dumps(mensagem, ensure_ascii=True, separators=(",", ":"), sort_keys=True)


def payload_set_charging_profile(pedido: SolicitacaoSuporte, minuto: int) -> dict:
    """Representa despacho externo pela operacao Q06 do OCPP 2.1."""

    # O customData registra a restricao HBSS ausente dos campos nativos do perfil.
    custom_data = {
        "vendorId": "org.hbssop.validation",
        "minimumReadyBatteries": pedido.minimum_ready_batteries,
        "hbssDispatchId": pedido.dispatch_id,
    }
    # O perfil externo atua sobre EVSE zero, isto e, a potencia agregada da estacao.
    return {
        "evseId": 0,
        "chargingProfile": {
            "id": 100 + minuto,
            "stackLevel": 1,
            "chargingProfilePurpose": "ChargingStationExternalConstraints",
            "chargingProfileKind": "Dynamic",
            "chargingSchedule": [
                {
                    "id": 100 + minuto,
                    "duration": pedido.duration_seconds,
                    "chargingRateUnit": "W",
                    "chargingSchedulePeriod": [
                        {
                            "startPeriod": 0,
                            "setpoint": pedido.target_grid_power_kw * 1000.0,
                            "operationMode": "ExternalSetpoint",
                        }
                    ],
                }
            ],
            "customData": custom_data,
        },
    }


def payload_notify_charging_limit(pedido: SolicitacaoSuporte) -> dict:
    """Representa o relatorio ao CSMS exigido quando um EMS altera o setpoint."""

    # O Q06 determina que a origem do limite externo seja reportada como EMS.
    return {
        "evseId": 0,
        "chargingLimit": {"chargingLimitSource": "EMS"},
        "chargingSchedule": [
            {
                "id": 1,
                "duration": pedido.duration_seconds,
                "chargingRateUnit": "W",
                "chargingSchedulePeriod": [
                    {
                        "startPeriod": 0,
                        "setpoint": pedido.target_grid_power_kw * 1000.0,
                        "operationMode": "ExternalSetpoint",
                    }
                ],
            }
        ],
    }


def payload_request_battery_swap(pedido: SolicitacaoTroca, request_id: int) -> dict:
    """Cria a solicitacao remota S02 enviada para iniciar swapping."""

    # O token identifica o usuario apenas para correlacionar o experimento.
    return {
        "idToken": {"idToken": pedido.user_token, "type": "Central"},
        "requestId": request_id,
    }


def payload_battery_swap(
    pedido: SolicitacaoTroca,
    resposta: RespostaTroca,
    request_id: int,
    event_type: str,
    slot_id: int,
) -> dict:
    """Cria BatteryIn ou BatteryOut conforme o fluxo S03."""

    # BatteryIn descreve a bateria retornada; BatteryOut descreve a fornecida.
    if event_type == "BatteryIn":
        # O SoC recebido e convertido de fracao para percentual exigido pelo schema.
        identificador = pedido.incoming_battery_id
        # A entrada informa a energia residual do cartucho devolvido.
        soc_percentual = pedido.incoming_soc * 100.0
    else:
        # A saida somente e emitida quando a troca foi efetivamente aceita.
        identificador = resposta.outgoing_battery_id or "NONE"
        # O valor zero nao sera utilizado em fluxo aceito, mas mantem tipo deterministico.
        soc_percentual = (resposta.outgoing_soc or 0.0) * 100.0
    # O payload segue os campos obrigatorios do novo evento BatterySwap OCPP 2.1.
    return {
        "eventType": event_type,
        "requestId": request_id,
        "idToken": {"idToken": pedido.user_token, "type": "Central"},
        "batteryData": [
            {
                "evseId": slot_id,
                "serialNumber": identificador,
                "soC": soc_percentual,
                "soH": 100.0,
            }
        ],
    }


def payload_transaction_started(pedido: SolicitacaoTroca, slot_id: int, minuto: int) -> dict:
    """Inicia o rastreamento de carga da bateria inserida conforme S04."""

    # TransactionEvent registra que a bateria inserida agora pode ser recarregada.
    return {
        "eventType": "Started",
        "timestamp": instante_simulado(minuto),
        "triggerReason": "CablePluggedIn",
        "seqNo": 0,
        "transactionInfo": {"transactionId": f"charge-{pedido.swap_id}"},
        "evse": {"id": slot_id},
        "idToken": {"idToken": "", "type": "NoAuthorization"},
    }


def payload_meter_values(amostra: AmostraTelemetria) -> dict:
    """Telemetriza potencia e SoC agregado em forma nativa do OCPP."""

    # Importacao e exportacao sao separadas porque OCPP disponibiliza dois measurands.
    potencia_importada = max(0.0, amostra.measured_grid_power_kw) * 1000.0
    # O modulo positivo representa potencia exportada quando P_grid e negativo.
    potencia_exportada = max(0.0, -amostra.measured_grid_power_kw) * 1000.0
    # SoC medio e apresentado em percentual para coincidir com a representacao OCPP.
    soc_percentual = amostra.soc_mean * 100.0
    # EVSE zero mede o ponto agregado da estacao hibrida.
    return {
        "evseId": 0,
        "meterValue": [
            {
                "timestamp": instante_simulado(amostra.minute),
                "sampledValue": [
                    {
                        "value": potencia_importada,
                        "measurand": "Power.Active.Import",
                        "unitOfMeasure": {"unit": "W"},
                    },
                    {
                        "value": potencia_exportada,
                        "measurand": "Power.Active.Export",
                        "unitOfMeasure": {"unit": "W"},
                    },
                    {
                        "value": soc_percentual,
                        "measurand": "SoC",
                        "unitOfMeasure": {"unit": "Percent"},
                    },
                ],
            }
        ],
    }
