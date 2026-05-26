"""Testes dos contratos JSON que formam o protocolo HBSSOP proposto."""

# Jsonschema expoe a excecao esperada para payload fora do contrato publicado.
from jsonschema import ValidationError
# Pytest verifica explicitamente que comandos invalidos sao recusados.
import pytest

# Construtores e validadores sao a fronteira wire-level do protocolo.
from hbssop_validation.hbssop_messages import (
    criar_envelope,
    ler_solicitacao_suporte,
    mensagem_solicitacao_suporte,
    serializar_compacto,
    validar_envelope,
)
# O pedido tipado define os dados tecnicos enviados pelo EMS.
from hbssop_validation.models import SolicitacaoSuporte


def test_pedido_suporte_transporta_reserva_como_campo_nativo() -> None:
    """Confirma o campo HBSS que fundamenta a comparacao com OCPP."""

    # A ordem contem potencia de injecao e inventario minimo simultaneamente.
    pedido = SolicitacaoSuporte("D-1", "INJECT", -8.0, 1800, 6)
    # O construtor aplica schema e envelope antes da transmissao.
    mensagem = mensagem_solicitacao_suporte(pedido, "IP_PEAK", 1)
    # O payload deve expor a reserva sem extensao de fornecedor.
    assert mensagem["payload"]["minimum_ready_batteries"] == 6
    # A mensagem recebida deve reconstruir o mesmo comando fisico.
    assert ler_solicitacao_suporte(mensagem) == pedido
    # A serializacao compacta nao inclui espacos editoriais que inflariam bytes.
    assert " " not in serializar_compacto(mensagem)


def test_payload_com_soc_invalido_e_rejeitado_antes_do_modelo() -> None:
    """Confirma que entrada fora da faixa nao alcanca as baterias."""

    # Um SoC acima de um representaria cartucho impossivel no sistema.
    payload = {
        "swap_id": "S-1",
        "user_token": "U-1",
        "incoming_battery_id": "B-1",
        "incoming_soc": 1.5,
    }
    # O schema de SwapRequest deve negar o dado antes de criar envelope valido.
    with pytest.raises(ValidationError):
        # A chamada e o ponto unico de validacao de mensagens produzidas localmente.
        criar_envelope("SwapRequest", payload, "IP", 1, 1)


def test_versao_desconhecida_nao_e_aceita() -> None:
    """Confirma que a estacao nao aplica comandos de protocolo nao negociado."""

    # Uma ordem valida e criada primeiro para isolar apenas o erro de versao.
    mensagem = mensagem_solicitacao_suporte(
        SolicitacaoSuporte("D-1", "ABSORB", 8.0, 1800, 6),
        "AP_PV",
        1,
    )
    # Alterar a versao simula incompatibilidade de integracao no enlace.
    mensagem["version"] = "2.0"
    # O controlador deve recusar o envelope antes de interpretar potencia.
    with pytest.raises(ValueError):
        # A verificacao explicita protege a semantica da versao estudada.
        validar_envelope(mensagem)
