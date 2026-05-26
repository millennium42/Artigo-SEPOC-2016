"""Carregamento tipado dos parametros usados na validacao experimental.

Os parametros ficam em JSON para permitir que um leitor altere a escala da
estacao sem editar as equacoes ou as regras operacionais do simulador.
"""

# A biblioteca json le configuracoes portaveis sem introduzir dependencia externa.
import json
# Dataclasses tornam explicito quais parametros formam a hipotese experimental.
from dataclasses import dataclass
# Path resolve arquivos a partir da raiz do projeto em Linux ou Windows.
from pathlib import Path


# A raiz e calculada a partir deste modulo instalado sob src/hbssop_validation.
RAIZ_PROJETO = Path(__file__).resolve().parents[2]
# O cenario menor e o padrao porque produz graficos claros e execucao rapida.
CONFIG_PADRAO = RAIZ_PROJETO / "configs" / "scenario_default.json"


@dataclass(frozen=True)
class ConfiguracaoEstacao:
    """Parametros fisicos e operacionais de uma estacao hibrida."""

    # Quantidade de cartuchos removiveis disponiveis nos slots da estacao.
    battery_count: int
    # Energia nominal de cada cartucho, em kWh.
    battery_capacity_kwh: float
    # Quantidade inicialmente elegivel para ser entregue em trocas.
    initial_ready_batteries: int
    # Estado de carga inicial das baterias prontas, em fracao de 0 a 1.
    initial_ready_soc: float
    # Estado de carga inicial das baterias ainda indisponiveis.
    initial_depleted_soc: float
    # Limite inferior que protege a bateria durante descarga.
    soc_min: float
    # Limiar a partir do qual uma bateria pode atender um usuario.
    soc_ready: float
    # Limite superior que encerra ou restringe a carga.
    soc_max: float
    # Inventario pronto que nunca deve ser consumido por suporte a rede.
    minimum_ready_batteries: int
    # Potencia maxima de carga do inversor, em kW no lado AC.
    inverter_max_charge_kw: float
    # Potencia maxima de descarga do inversor, em kW no lado AC.
    inverter_max_discharge_kw: float
    # Pico de geracao fotovoltaica disponibilizado ao modelo.
    pv_peak_kw: float
    # Consumo auxiliar permanente da estacao.
    auxiliary_load_kw: float
    # Eficiencia usada ao armazenar energia durante carga.
    eta_charge: float
    # Eficiencia usada ao exportar energia durante descarga.
    eta_discharge: float


@dataclass(frozen=True)
class ConfiguracaoSimulacao:
    """Parametros temporais aplicados igualmente aos dois protocolos."""

    # Duracao de cada passo discreto, em segundos.
    step_seconds: int
    # Horizonte maximo disponibilizado para os experimentos.
    horizon_minutes: int
    # Duracao padrao de uma ordem de suporte a rede.
    dispatch_duration_minutes: int


@dataclass(frozen=True)
class ConfiguracaoExperimento:
    """Agrupamento da estacao e da discretizacao temporal."""

    # Parametros do equipamento e do inventario.
    station: ConfiguracaoEstacao
    # Parametros que controlam a simulacao.
    simulation: ConfiguracaoSimulacao


def carregar_configuracao(caminho: Path | str | None = None) -> ConfiguracaoExperimento:
    """Carrega um cenario JSON e o converte em estruturas imutaveis.

    Args:
        caminho: Arquivo desejado; quando ausente usa o cenario principal.

    Returns:
        Configuracao pronta para construir uma estacao nova por cenario.
    """

    # A escolha padrao evita que chamadas da CLI dependam do diretorio corrente.
    arquivo = Path(caminho) if caminho is not None else CONFIG_PADRAO
    # A codificacao UTF-8 permite documentar os JSONs sem depender da localidade.
    with arquivo.open("r", encoding="utf-8") as fluxo:
        # O dicionario intermediario preserva exatamente os parametros publicados.
        dados = json.load(fluxo)
    # A dataclass falha cedo caso um parametro obrigatorio tenha sido omitido.
    estacao = ConfiguracaoEstacao(**dados["station"])
    # A discretizacao recebe o mesmo tratamento tipado da estacao.
    simulacao = ConfiguracaoSimulacao(**dados["simulation"])
    # O retorno imutavel impede mudanca acidental entre HBSSOP e OCPP.
    return ConfiguracaoExperimento(station=estacao, simulation=simulacao)

