"""Testes do adaptador OCPP 2.1 contra schemas oficiais obtidos da OCA."""

# A resposta de troca representa o resultado fisico usado no fluxo S03.
from hbssop_validation.models import RespostaTroca, SolicitacaoSuporte, SolicitacaoTroca
# Os construtores validam automaticamente cada payload antes de gerar OCPP-J.
from hbssop_validation.ocpp_reference import (
    criar_call,
    garantir_schemas_ocpp,
    payload_battery_swap,
    payload_request_battery_swap,
    payload_set_charging_profile,
)


def test_perfil_externo_ocpp_exige_customdata_para_reserva() -> None:
    """Confirma a extensao medida como diferenca de expressividade."""

    # Schemas sao baixados da fonte oficial ou reutilizados do cache local.
    schemas = garantir_schemas_ocpp()
    # A ordem inclui a reserva especifica da operacao de swapping.
    pedido = SolicitacaoSuporte("D-1", "INJECT", -8.0, 1800, 6)
    # O payload Q06 guarda a reserva em campo extensivel de fornecedor.
    payload = payload_set_charging_profile(pedido, 0)
    # A criacao do CALL valida toda a estrutura contra SetChargingProfileRequest.
    chamada = criar_call("SetChargingProfile", payload, "IP_PEAK", 1, schemas)
    # A presenca do customData documenta que nao e campo nativo do perfil OCPP.
    assert chamada[3]["chargingProfile"]["customData"]["minimumReadyBatteries"] == 6


def test_fluxo_battery_swap_ocpp_e_valido_para_entrada_e_saida() -> None:
    """Confirma os eventos S02/S03 usados no baseline de swapping."""

    # O cache oficial fornece os schemas de RequestBatterySwap e BatterySwap.
    schemas = garantir_schemas_ocpp()
    # O usuario devolve uma bateria com baixo estado de carga.
    troca = SolicitacaoTroca("S-1", "USER-1", "RETURNED-1", 0.35)
    # A estacao forneceu uma bateria pronta apos avaliar a reserva.
    resposta = RespostaTroca("S-1", "ACCEPTED", "BAT-001", 0.90)
    # O request remoto deve obedecer ao contrato novo do OCPP 2.1.
    criar_call("RequestBatterySwap", payload_request_battery_swap(troca, 10), "SWAP", 1, schemas)
    # BatteryIn informa cartucho devolvido e respectivo SoC.
    criar_call("BatterySwap", payload_battery_swap(troca, resposta, 10, "BatteryIn", 1), "SWAP", 2, schemas)
    # BatteryOut informa cartucho pronto retirado do slot.
    criar_call("BatterySwap", payload_battery_swap(troca, resposta, 10, "BatteryOut", 1), "SWAP", 3, schemas)

