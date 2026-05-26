"""Testes das regras que distinguem uma HBSS de um armazenamento agregado."""

# Pytest confere potencias reduzidas sem depender de igualdade binaria exata.
import pytest

# O cenario principal fornece limites declarados na metodologia.
from hbssop_validation.config import carregar_configuracao
# Os pedidos tipados simulam mensagens ja validadas pelo protocolo.
from hbssop_validation.models import SolicitacaoSuporte, SolicitacaoTroca
# A estacao contem as regras de inventario, inversor e troca.
from hbssop_validation.station import EstacaoHibrida


def test_absorcao_com_pv_e_aceita_no_ponto_de_rede() -> None:
    """Demonstra que o inversor hibrido compensa PV para seguir ordem AP."""

    # Cada teste recebe uma estacao nova para nao acumular energia de outro ensaio.
    config = carregar_configuracao()
    # O controlador inicia com cartuchos prontos e descarregados conforme configuracao.
    estacao = EstacaoHibrida(config.station)
    # O alvo de +8 kW com PV de 8 kW exige carga de 15 kW incluindo carga auxiliar.
    pedido = SolicitacaoSuporte("AP", "ABSORB", 8.0, 30 * 60, 6)
    # A avaliacao usa a geracao maxima definida para o cenario AP.
    resposta = estacao.avaliar_suporte(pedido, config.station.pv_peak_kw)
    # O inversor possui exatamente a potencia requerida e deve aceitar o contrato.
    assert resposta.status == "ACCEPTED"
    # O alvo retornado permanece igual ao alvo solicitado no ponto de conexao.
    assert resposta.accepted_grid_power_kw == pytest.approx(8.0)


def test_trocas_preservam_reserva_e_bloqueiam_descarga_excedente() -> None:
    """Demonstra que a regra de swapping prevalece sobre injecao de energia."""

    # O inventario inicial possui doze baterias prontas e reserva minima igual a seis.
    config = carregar_configuracao()
    # A estacao nova inicia sem qualquer violacao anterior.
    estacao = EstacaoHibrida(config.station)
    # Seis usuarios podem retirar exatamente o excedente acima da reserva.
    for indice in range(6):
        # Cada usuario devolve cartucho com baixo SoC, que nao repoe estoque pronto.
        pedido_troca = SolicitacaoTroca(
            f"SWAP-{indice}",
            f"USER-{indice}",
            f"RETURNED-{indice}",
            0.35,
        )
        # A regra aceita retiradas enquanto ainda restam seis baterias READY.
        assert estacao.executar_troca(pedido_troca, 6).status == "ACCEPTED"
    # Uma setima retirada consumiria a reserva explicitamente protegida.
    excedente = SolicitacaoTroca("SWAP-EXTRA", "USER-X", "RETURNED-X", 0.35)
    # A rejeicao comprova a aplicacao da restricao de inventario.
    assert estacao.executar_troca(excedente, 6).status == "REJECTED"
    # Sem baterias prontas excedentes, uma ordem IP nao pode ser executada.
    pedido_ip = SolicitacaoSuporte("IP", "INJECT", -8.0, 30 * 60, 6)
    # A avaliacao deve associar a impossibilidade diretamente a reserva de swapping.
    resposta = estacao.avaliar_suporte(pedido_ip, 0.0)
    # A ordem e rejeitada em vez de descarregar cartuchos reservados.
    assert resposta.status == "REJECTED"
    # O motivo e a evidencia semantica usada na resposta HBSSOP.
    assert resposta.reason == "SWAP_RESERVE"


def test_ordem_muito_acima_do_inversor_e_rejeitada() -> None:
    """Demonstra que INVALID_DISPATCH nao e convertido em atuacao perigosa."""

    # O mesmo equipamento de 15 kW deve avaliar o pedido extremo.
    config = carregar_configuracao()
    # Uma estacao isolada garante que a rejeicao independe do historico.
    estacao = EstacaoHibrida(config.station)
    # Exportar 40 kW ultrapassa amplamente a capacidade declarada.
    pedido = SolicitacaoSuporte("INVALID", "INJECT", -40.0, 30 * 60, 6)
    # A ausencia de PV nao modifica a natureza impossivel da solicitacao.
    resposta = estacao.avaliar_suporte(pedido, 0.0)
    # A resposta segura deve impedir que a simulacao inicie despacho.
    assert resposta.status == "REJECTED"
    # O codigo de causa conecta a rejeicao ao limite nominal do inversor.
    assert resposta.reason == "INVERTER_LIMIT"

