"""Testes do modelo minimo de bateria que fundamenta a validacao energetica."""

# Pytest oferece assercoes aproximadas apropriadas para operacoes de ponto flutuante.
import pytest

# Bateria e EstadoBateria sao as unidades fisicas elementares da simulacao.
from hbssop_validation.models import Bateria, EstadoBateria


def test_carga_aumenta_soc_com_eficiencia_sem_ultrapassar_limite() -> None:
    """Confirma a equacao de carga e a protecao de SoC maximo."""

    # A bateria inicia descarregada para representar um cartucho recebido por swapping.
    bateria = Bateria("BAT-TEST", 1, 3.0, 0.40, EstadoBateria.DEPLETED)
    # Aplicar 3 kW AC por uma hora deve armazenar 2,85 kWh antes do limite superior.
    bateria.aplicar_potencia(3.0, 3600, 0.95, 0.95, 0.20, 0.95, 0.80)
    # A saturacao em 95% prova que a carga nunca excede o limite operacional.
    assert bateria.soc == pytest.approx(0.95)
    # Uma bateria saturada torna-se elegivel para atender o usuario.
    assert bateria.state == EstadoBateria.READY


def test_descarga_reduz_soc_e_respeita_limite_inferior() -> None:
    """Confirma a equacao de injecao e a protecao contra descarga excessiva."""

    # Uma bateria pronta inicia com energia suficiente para suporte a rede.
    bateria = Bateria("BAT-TEST", 1, 3.0, 0.90, EstadoBateria.READY)
    # Uma descarga muito longa tentaria atravessar SoC minimo sem saturacao.
    bateria.aplicar_potencia(-15.0, 3600, 0.95, 0.95, 0.20, 0.95, 0.80)
    # O modelo interrompe energia no limite fisico explicitado no artigo.
    assert bateria.soc == pytest.approx(0.20)
    # O cartucho deixa de ser oferecido para troca apos perder SoC suficiente.
    assert bateria.state == EstadoBateria.DEPLETED


def test_energia_exportavel_inclui_perda_de_descarga() -> None:
    """Confirma que energia disponivel na rede e menor que energia DC interna."""

    # O cartucho possui 70% de faixa utilizavel acima do limite inferior.
    bateria = Bateria("BAT-TEST", 1, 3.0, 0.90, EstadoBateria.READY)
    # A energia AC e 0,70 vezes 3 kWh vezes a eficiencia de descarga.
    assert bateria.energia_disponivel_descarga_kwh(0.20, 0.95) == pytest.approx(1.995)

