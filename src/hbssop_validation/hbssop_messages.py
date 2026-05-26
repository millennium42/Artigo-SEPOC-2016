"""Mensagens HBSSOP compactas e validaveis usadas no enlace EMS-estacao."""

# JSON fornece a forma de fio medida na comparacao de sobrecarga.
import json
# UUID5 cria identificadores reproduziveis a partir do cenario e da sequencia.
import uuid
# Datetime permite representar o relogio simulado em ISO-8601.
from datetime import datetime, timedelta, timezone
# Any descreve o payload flexivel sem perder verificacao posterior por schema.
from typing import Any

# Jsonschema transforma erros de mensagem em rejeicoes verificaveis nos testes.
from jsonschema import validate

# Os tipos do dominio convertem mensagens recebidas em comandos do controlador.
from .models import (
    AmostraTelemetria,
    RespostaSuporte,
    RespostaTroca,
    SolicitacaoSuporte,
    SolicitacaoTroca,
)


# O instante base fixo torna traces e contagens de bytes identicos entre execucoes.
INSTANTE_BASE = datetime(2026, 5, 26, 12, 0, tzinfo=timezone.utc)
# O namespace fixo permite gerar UUIDs validos sem usar aleatoriedade experimental.
NAMESPACE_MENSAGENS = uuid.UUID("7d64dc48-1310-48ca-9dd8-a3d17e86d3dc")


# Cada payload e intencionalmente pequeno para representar apenas a funcao tecnica estudada.
SCHEMAS_PAYLOAD: dict[str, dict[str, Any]] = {
    # CapabilitiesReport torna capacidades fisicas visiveis ao EMS antes de pedidos.
    "CapabilitiesReport": {
        "type": "object",
        "required": ["inverter_max_charge_kw", "inverter_max_discharge_kw", "pv_peak_kw", "slots", "modes"],
        "properties": {
            "inverter_max_charge_kw": {"type": "number", "minimum": 0},
            "inverter_max_discharge_kw": {"type": "number", "minimum": 0},
            "pv_peak_kw": {"type": "number", "minimum": 0},
            "slots": {"type": "integer", "minimum": 1},
            "soc_min": {"type": "number"},
            "soc_max": {"type": "number"},
            "modes": {"type": "array", "items": {"enum": ["ABSORB", "INJECT", "SWAP"]}},
        },
        "additionalProperties": False,
    },
    # GridSupportRequest concentra alvo energetico e restricao nativa de inventario.
    "GridSupportRequest": {
        "type": "object",
        "required": [
            "dispatch_id",
            "mode",
            "target_grid_power_kw",
            "duration_seconds",
            "minimum_ready_batteries",
        ],
        "properties": {
            "dispatch_id": {"type": "string"},
            "mode": {"enum": ["ABSORB", "INJECT"]},
            "target_grid_power_kw": {"type": "number"},
            "duration_seconds": {"type": "integer", "exclusiveMinimum": 0},
            "minimum_ready_batteries": {"type": "integer", "minimum": 0},
        },
        "additionalProperties": False,
    },
    # GridSupportResponse informa explicitamente a reducao causada por seguranca operacional.
    "GridSupportResponse": {
        "type": "object",
        "required": ["dispatch_id", "status", "accepted_grid_power_kw"],
        "properties": {
            "dispatch_id": {"type": "string"},
            "status": {"enum": ["ACCEPTED", "DERATED", "REJECTED"]},
            "accepted_grid_power_kw": {"type": "number"},
            "reason": {
                "type": ["string", "null"],
                "enum": ["INVERTER_LIMIT", "INSUFFICIENT_SOC", "SWAP_RESERVE", "INVALID_REQUEST", None],
            },
        },
        "additionalProperties": False,
    },
    # SwapRequest registra a bateria devolvida para atualizar o inventario energetico.
    "SwapRequest": {
        "type": "object",
        "required": ["swap_id", "user_token", "incoming_battery_id", "incoming_soc"],
        "properties": {
            "swap_id": {"type": "string"},
            "user_token": {"type": "string"},
            "incoming_battery_id": {"type": "string"},
            "incoming_soc": {"type": "number", "minimum": 0.0, "maximum": 1.0},
        },
        "additionalProperties": False,
    },
    # SwapResponse prova que a reserva pode negar uma operacao concorrente.
    "SwapResponse": {
        "type": "object",
        "required": ["swap_id", "status"],
        "properties": {
            "swap_id": {"type": "string"},
            "status": {"enum": ["ACCEPTED", "REJECTED"]},
            "outgoing_battery_id": {"type": ["string", "null"]},
            "outgoing_soc": {"type": ["number", "null"]},
            "reason": {"type": ["string", "null"], "enum": ["NO_READY_BATTERY", None]},
        },
        "additionalProperties": False,
    },
    # TelemetryReport carrega as variaveis necessarias para auditar a execucao fisica.
    "TelemetryReport": {
        "type": "object",
        "required": [
            "dispatch_id",
            "minute",
            "target_grid_power_kw",
            "measured_grid_power_kw",
            "inverter_power_kw",
            "pv_power_kw",
            "ready_batteries",
            "soc_min",
            "soc_mean",
            "soc_max",
        ],
        "properties": {
            "dispatch_id": {"type": "string"},
            "minute": {"type": "integer", "minimum": 0},
            "target_grid_power_kw": {"type": "number"},
            "measured_grid_power_kw": {"type": "number"},
            "inverter_power_kw": {"type": "number"},
            "pv_power_kw": {"type": "number"},
            "ready_batteries": {"type": "integer", "minimum": 0},
            "soc_min": {"type": "number"},
            "soc_mean": {"type": "number"},
            "soc_max": {"type": "number"},
        },
        "additionalProperties": False,
    },
    # CompletionReport sumariza a evidencia quantitativa produzida ao final.
    "CompletionReport": {
        "type": "object",
        "required": [
            "dispatch_id",
            "energy_imported_kwh",
            "energy_exported_kwh",
            "mean_tracking_error_pct",
            "accepted_swaps",
            "soc_violations",
            "reserve_violations",
        ],
        "properties": {
            "dispatch_id": {"type": "string"},
            "energy_imported_kwh": {"type": "number"},
            "energy_exported_kwh": {"type": "number"},
            "mean_tracking_error_pct": {"type": "number"},
            "accepted_swaps": {"type": "integer", "minimum": 0},
            "soc_violations": {"type": "integer", "minimum": 0},
            "reserve_violations": {"type": "integer", "minimum": 0},
        },
        "additionalProperties": False,
    },
}


def instante_simulado(minuto: int) -> str:
    """Produz timestamp ISO-8601 deterministico para um minuto de simulacao."""

    # Somar minutos ao marco fixo evita que horarios reais alterem tamanho das mensagens.
    instante = INSTANTE_BASE + timedelta(minutes=minuto)
    # O formato padrao com UTC deixa a temporalidade interpretavel por qualquer cliente.
    return instante.isoformat().replace("+00:00", "Z")


def id_mensagem(cenario: str, protocolo: str, sequencia: int) -> str:
    """Gera UUID reproduzivel para correlacionar traces e respostas."""

    # UUID5 usa hash nominal e continua obedecendo a representacao UUID exigida no fio.
    return str(uuid.uuid5(NAMESPACE_MENSAGENS, f"{cenario}:{protocolo}:{sequencia}"))


def criar_envelope(
    action: str,
    payload: dict[str, Any],
    cenario: str,
    sequencia: int,
    minuto: int,
) -> dict[str, Any]:
    """Cria e valida uma mensagem HBSSOP completa."""

    # Falhar para uma acao desconhecida evita inventar mensagens fora da especificacao proposta.
    if action not in SCHEMAS_PAYLOAD:
        # ValueError comunica erro de autoria/configuracao, e nao falha fisica da estacao.
        raise ValueError(f"Acao HBSSOP desconhecida: {action}")
    # O schema especifico verifica campos obrigatorios e dominios de valores.
    validate(instance=payload, schema=SCHEMAS_PAYLOAD[action])
    # O envelope comum identifica versao, mensagem, instante e acao no WebSocket.
    return {
        "version": "1.0",
        "message_id": id_mensagem(cenario, "HBSSOP", sequencia),
        "timestamp": instante_simulado(minuto),
        "action": action,
        "payload": payload,
    }


def validar_envelope(mensagem: dict[str, Any]) -> None:
    """Confere envelope recebido e o payload correspondente antes de atuar."""

    # Campos do envelope sao verificados explicitamente para rejeitar mensagens incompletas.
    for campo in ("version", "message_id", "timestamp", "action", "payload"):
        # Ausencia de qualquer campo impede correlacao segura de comando e resposta.
        if campo not in mensagem:
            # ValueError sera convertido em resposta invalida pela camada de aplicacao.
            raise ValueError(f"Campo ausente no envelope HBSSOP: {campo}")
    # Apenas a versao experimental publicada pode conduzir os cenarios.
    if mensagem["version"] != "1.0":
        # Uma versao desconhecida nao pode assumir as mesmas regras sem negociacao.
        raise ValueError("Versao HBSSOP nao suportada")
    # A acao recebida seleciona o contrato de payload que precisa ser satisfeito.
    acao = mensagem["action"]
    # Uma acao desconhecida e impedida antes de alcancar o modelo energetico.
    if acao not in SCHEMAS_PAYLOAD:
        # O erro torna observavel a ausencia de comportamento implicito.
        raise ValueError(f"Acao HBSSOP desconhecida: {acao}")
    # Validar o payload protege o controlador contra valores fora das hipoteses.
    validate(instance=mensagem["payload"], schema=SCHEMAS_PAYLOAD[acao])


def serializar_compacto(mensagem: Any) -> str:
    """Serializa JSON sem espacos para medir a sobrecarga efetiva no fio."""

    # Separadores compactos removem formatacao editorial da metrica de comunicacao.
    return json.dumps(mensagem, ensure_ascii=True, separators=(",", ":"), sort_keys=True)


def mensagem_solicitacao_suporte(
    pedido: SolicitacaoSuporte,
    cenario: str,
    sequencia: int,
    minuto: int = 0,
) -> dict[str, Any]:
    """Converte a ordem do dominio em GridSupportRequest."""

    # O payload explicita a reserva no mesmo comando que transporta potencia e duracao.
    payload = {
        "dispatch_id": pedido.dispatch_id,
        "mode": pedido.mode,
        "target_grid_power_kw": pedido.target_grid_power_kw,
        "duration_seconds": pedido.duration_seconds,
        "minimum_ready_batteries": pedido.minimum_ready_batteries,
    }
    # O envelope validado e a forma transmitida do comando do EMS.
    return criar_envelope("GridSupportRequest", payload, cenario, sequencia, minuto)


def ler_solicitacao_suporte(mensagem: dict[str, Any]) -> SolicitacaoSuporte:
    """Interpreta GridSupportRequest recebido pelo controlador."""

    # A validacao deve ocorrer antes de converter campos em comando fisico.
    validar_envelope(mensagem)
    # O payload validado permite construcao direta sem regras ocultas.
    payload = mensagem["payload"]
    # O objeto tipado sera avaliado pelas restricoes de inversor e inventario.
    return SolicitacaoSuporte(
        dispatch_id=payload["dispatch_id"],
        mode=payload["mode"],
        target_grid_power_kw=payload["target_grid_power_kw"],
        duration_seconds=payload["duration_seconds"],
        minimum_ready_batteries=payload["minimum_ready_batteries"],
    )


def mensagem_resposta_suporte(
    resposta: RespostaSuporte,
    cenario: str,
    sequencia: int,
    minuto: int,
) -> dict[str, Any]:
    """Converte a decisao da estacao em GridSupportResponse."""

    # O motivo pode ser nulo quando toda a potencia foi aceita.
    payload = {
        "dispatch_id": resposta.dispatch_id,
        "status": resposta.status,
        "accepted_grid_power_kw": resposta.accepted_grid_power_kw,
        "reason": resposta.reason,
    }
    # A resposta segue o mesmo envelope para ser contabilizada no enlace.
    return criar_envelope("GridSupportResponse", payload, cenario, sequencia, minuto)


def mensagem_solicitacao_troca(
    pedido: SolicitacaoTroca,
    cenario: str,
    sequencia: int,
    minuto: int,
) -> dict[str, Any]:
    """Converte pedido concorrente de usuario em SwapRequest."""

    # A bateria devolvida e seu SoC determinam o novo inventario apos aceite.
    payload = {
        "swap_id": pedido.swap_id,
        "user_token": pedido.user_token,
        "incoming_battery_id": pedido.incoming_battery_id,
        "incoming_soc": pedido.incoming_soc,
    }
    # O pedido via fio permite observar seu custo durante um despacho ativo.
    return criar_envelope("SwapRequest", payload, cenario, sequencia, minuto)


def ler_solicitacao_troca(mensagem: dict[str, Any]) -> SolicitacaoTroca:
    """Interpreta SwapRequest recebido pelo controlador."""

    # Verificar schema impede que um SoC invalido entre no inventario.
    validar_envelope(mensagem)
    # A extracao ocorre somente depois da validacao da semantica de troca.
    payload = mensagem["payload"]
    # O objeto tipado e entregue a regra que preserva a reserva minima.
    return SolicitacaoTroca(
        swap_id=payload["swap_id"],
        user_token=payload["user_token"],
        incoming_battery_id=payload["incoming_battery_id"],
        incoming_soc=payload["incoming_soc"],
    )


def mensagem_resposta_troca(
    resposta: RespostaTroca,
    cenario: str,
    sequencia: int,
    minuto: int,
) -> dict[str, Any]:
    """Converte resultado operacional em SwapResponse."""

    # Campos nulos continuam presentes para tornar tamanhos de resposta auditaveis.
    payload = {
        "swap_id": resposta.swap_id,
        "status": resposta.status,
        "outgoing_battery_id": resposta.outgoing_battery_id,
        "outgoing_soc": resposta.outgoing_soc,
        "reason": resposta.reason,
    }
    # O envelope da resposta circula pelo mesmo WebSocket que o despacho.
    return criar_envelope("SwapResponse", payload, cenario, sequencia, minuto)


def mensagem_telemetria(
    dispatch_id: str,
    amostra: AmostraTelemetria,
    cenario: str,
    sequencia: int,
) -> dict[str, Any]:
    """Converte uma amostra fisica em TelemetryReport."""

    # Arredondar reduz ruido textual sem alterar conclusoes das metricas calculadas antes.
    payload = {
        "dispatch_id": dispatch_id,
        "minute": amostra.minute,
        "target_grid_power_kw": round(amostra.target_grid_power_kw, 6),
        "measured_grid_power_kw": round(amostra.measured_grid_power_kw, 6),
        "inverter_power_kw": round(amostra.inverter_power_kw, 6),
        "pv_power_kw": round(amostra.pv_power_kw, 6),
        "ready_batteries": amostra.ready_batteries,
        "soc_min": round(amostra.soc_min, 6),
        "soc_mean": round(amostra.soc_mean, 6),
        "soc_max": round(amostra.soc_max, 6),
    }
    # O minuto da amostra tambem define seu timestamp no envelope.
    return criar_envelope("TelemetryReport", payload, cenario, sequencia, amostra.minute)


def mensagem_conclusao(
    payload: dict[str, Any],
    cenario: str,
    sequencia: int,
    minuto: int,
) -> dict[str, Any]:
    """Cria CompletionReport a partir das metricas finais calculadas."""

    # O schema garante que a conclusao contenha todos os indicadores declarados no artigo.
    return criar_envelope("CompletionReport", payload, cenario, sequencia, minuto)
