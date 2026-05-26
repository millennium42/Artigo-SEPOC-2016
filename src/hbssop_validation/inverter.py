"""Modelo simples de inversor hibrido bidirecional conectado ao barramento AC."""

# Dataclass representa um resultado de despacho sem estado oculto.
from dataclasses import dataclass


@dataclass(frozen=True)
class ResultadoInversor:
    """Potencias solicitada, aplicada e observada no ponto de conexao."""

    # Potencia AC pedida ao inversor para cumprir o alvo da rede.
    requested_inverter_kw: float
    # Potencia AC realmente permitida por limites fisicos e energeticos.
    applied_inverter_kw: float
    # Potencia final vista pela rede apos PV e carga auxiliar.
    measured_grid_kw: float


class InversorHibrido:
    """Converte um setpoint de rede em potencia de bateria bidirecional."""

    def __init__(self, max_charge_kw: float, max_discharge_kw: float) -> None:
        """Armazena limites nominais independentes para carga e descarga."""

        # O limite positivo restringe a energia absorvida para carregar baterias.
        self.max_charge_kw = max_charge_kw
        # O limite negativo e armazenado como modulo para facilitar saturacao.
        self.max_discharge_kw = max_discharge_kw

    @staticmethod
    def potencia_inversor_requerida(
        target_grid_kw: float,
        pv_kw: float,
        auxiliary_load_kw: float,
    ) -> float:
        """Calcula potencia AC do inversor a partir do balanco no ponto de conexao."""

        # Da equacao P_grid = P_load + P_inverter - P_pv, isolamos P_inverter.
        return target_grid_kw - auxiliary_load_kw + pv_kw

    def despachar(
        self,
        target_grid_kw: float,
        pv_kw: float,
        auxiliary_load_kw: float,
        available_charge_kw: float,
        available_discharge_kw: float,
    ) -> ResultadoInversor:
        """Satura o despacho solicitado pelos limites do equipamento e das baterias."""

        # Primeiro calculamos o comando ideal que cumpriria exatamente o alvo da rede.
        solicitada = self.potencia_inversor_requerida(target_grid_kw, pv_kw, auxiliary_load_kw)
        # O teto de carga combina potencia nominal e espaco energetico no inventario.
        limite_carga = min(self.max_charge_kw, available_charge_kw)
        # O teto de descarga combina potencia nominal e energia liberavel sem consumir reserva.
        limite_descarga = min(self.max_discharge_kw, available_discharge_kw)
        # A saturacao unica impede carga ou descarga alem dos limites simultaneamente.
        aplicada = min(limite_carga, max(-limite_descarga, solicitada))
        # Reaplicar o balanco calcula a potencia que um medidor no ponto de rede observaria.
        medida = auxiliary_load_kw + aplicada - pv_kw
        # O resultado guarda tanto a tentativa quanto o valor fisicamente executado.
        return ResultadoInversor(solicitada, aplicada, medida)

