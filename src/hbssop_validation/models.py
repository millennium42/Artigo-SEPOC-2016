"""Estruturas de dados do dominio da estacao e dos resultados experimentais."""

# Dataclass reduz codigo incidental e torna os traces faceis de serializar.
from dataclasses import asdict, dataclass, field
# Enum impede combinacoes de estado escritas incorretamente nos experimentos.
from enum import Enum
# Any descreve mensagens JSON sem impor um protocolo especifico ao registrador.
from typing import Any


class EstadoBateria(str, Enum):
    """Estados observaveis de um cartucho removivel dentro da HBSS."""

    # A bateria ultrapassou o limiar e esta disponivel para uma troca.
    READY = "READY"
    # A bateria esta abaixo do limiar de entrega e aguarda carga.
    DEPLETED = "DEPLETED"
    # A bateria recebe energia do inversor neste passo.
    CHARGING = "CHARGING"
    # A bateria fornece energia ao inversor neste passo.
    DISCHARGING = "DISCHARGING"
    # A bateria foi separada para proteger a reserva operacional.
    RESERVED = "RESERVED"
    # A bateria foi entregue a um usuario e saiu do inventario interno.
    OUT_FOR_SWAP = "OUT_FOR_SWAP"


@dataclass
class Bateria:
    """Modelo energetico minimo de uma bateria individual e intercambiavel."""

    # Identificador rastreavel utilizado nos eventos de troca.
    battery_id: str
    # Slot fisico/logico ocupado pela bateria na estacao.
    slot_id: int
    # Energia nominal usada na equacao de estado de carga.
    capacity_kwh: float
    # Estado de carga normalizado entre zero e um.
    soc: float
    # Estado operacional usado para selecionar carga, descarga ou troca.
    state: EstadoBateria

    def energia_disponivel_descarga_kwh(self, soc_min: float, eta_discharge: float) -> float:
        """Retorna energia AC exportavel sem ultrapassar o SoC minimo."""

        # Somente a parcela acima do limite inferior pode sair da bateria.
        energia_dc = max(0.0, self.soc - soc_min) * self.capacity_kwh
        # A eficiencia reduz a energia que efetivamente chega ao barramento AC.
        return energia_dc * eta_discharge

    def energia_disponivel_carga_kwh(self, soc_max: float, eta_charge: float) -> float:
        """Retorna energia AC absorvivel antes de atingir o SoC maximo."""

        # A lacuna ate o limite superior e a energia efetivamente armazenavel.
        energia_dc = max(0.0, soc_max - self.soc) * self.capacity_kwh
        # Dividir pela eficiencia calcula a energia exigida no lado AC.
        return energia_dc / eta_charge

    def aplicar_potencia(
        self,
        potencia_ac_kw: float,
        passo_segundos: int,
        eta_charge: float,
        eta_discharge: float,
        soc_min: float,
        soc_max: float,
        soc_ready: float,
    ) -> None:
        """Atualiza o SoC usando potencia AC positiva para carga e negativa para descarga."""

        # Converter segundos para horas permite multiplicar diretamente potencia por tempo.
        passo_horas = passo_segundos / 3600.0
        # Potencia positiva representa energia importada pelo inversor para carregar.
        if potencia_ac_kw > 0.0:
            # A energia armazenada e menor que a energia AC devido a perdas de carga.
            delta_kwh = potencia_ac_kw * eta_charge * passo_horas
            # A variacao de SoC e a energia armazenada dividida pela capacidade nominal.
            self.soc = min(soc_max, self.soc + delta_kwh / self.capacity_kwh)
            # Uma bateria que ainda nao atingiu o limiar permanece em carga.
            self.state = EstadoBateria.READY if self.soc >= soc_ready else EstadoBateria.CHARGING
        # Potencia negativa representa entrega de energia ao barramento AC.
        elif potencia_ac_kw < 0.0:
            # A bateria fornece mais energia DC que a entregue em AC devido a perdas.
            delta_kwh = abs(potencia_ac_kw) * passo_horas / eta_discharge
            # O limite inferior evita que a simulacao use energia fisicamente proibida.
            self.soc = max(soc_min, self.soc - delta_kwh / self.capacity_kwh)
            # Ao cair abaixo do limiar, a bateria deixa imediatamente de atender trocas.
            self.state = EstadoBateria.READY if self.soc >= soc_ready else EstadoBateria.DEPLETED


@dataclass(frozen=True)
class SolicitacaoSuporte:
    """Ordem externa de absorcao ou injecao de potencia pela HBSS."""

    # Identificador compartilhado por solicitacao, telemetria e encerramento.
    dispatch_id: str
    # Modo semantico do pedido: ABSORB importa energia e INJECT exporta.
    mode: str
    # Setpoint desejado no ponto de conexao; positivo importa e negativo exporta.
    target_grid_power_kw: float
    # Duracao total solicitada para calcular viabilidade energetica.
    duration_seconds: int
    # Reserva minima exigida pelo operador durante o servico.
    minimum_ready_batteries: int


@dataclass(frozen=True)
class RespostaSuporte:
    """Decisao da estacao sobre uma solicitacao de suporte."""

    # Identificador que correlaciona a decisao com a solicitacao.
    dispatch_id: str
    # Resultado operacional: ACCEPTED, DERATED ou REJECTED.
    status: str
    # Potencia que a estacao consegue seguir com seguranca.
    accepted_grid_power_kw: float
    # Codigo curto que explica limitacao ou rejeicao.
    reason: str | None = None


@dataclass(frozen=True)
class SolicitacaoTroca:
    """Solicitacao de um usuario que entrega uma bateria descarregada."""

    # Identificador que correlaciona pedido e resposta.
    swap_id: str
    # Token tecnico simples; autenticacao real esta fora deste prototipo.
    user_token: str
    # Identificador da bateria que entra no slot apos a troca.
    incoming_battery_id: str
    # SoC informado para a bateria devolvida pelo usuario.
    incoming_soc: float


@dataclass(frozen=True)
class RespostaTroca:
    """Resultado da tentativa de retirar uma bateria pronta."""

    # Identificador do pedido atendido ou recusado.
    swap_id: str
    # Resultado tecnico da operacao.
    status: str
    # Identificador da bateria fornecida, quando houve aceite.
    outgoing_battery_id: str | None = None
    # SoC da bateria fornecida, quando houve aceite.
    outgoing_soc: float | None = None
    # Codigo de rejeicao quando a reserva impede a troca.
    reason: str | None = None


@dataclass(frozen=True)
class AmostraTelemetria:
    """Amostra temporal usada para metricas e figuras da validacao."""

    # Minuto relativo ao inicio do despacho.
    minute: int
    # Alvo efetivamente vigente apos eventuais reducoes.
    target_grid_power_kw: float
    # Potencia medida pelo modelo no ponto de conexao.
    measured_grid_power_kw: float
    # Potencia AC executada pelo inversor.
    inverter_power_kw: float
    # Geracao fotovoltaica observada no passo.
    pv_power_kw: float
    # Quantidade de baterias ainda elegiveis para troca.
    ready_batteries: int
    # Estatisticas de SoC que demonstram preservacao do inventario.
    soc_min: float
    soc_mean: float
    soc_max: float


@dataclass
class ResultadoCenario:
    """Resultado agregado de um cenario executado por um protocolo."""

    # Nome estavel do experimento.
    scenario: str
    # Protocolo submetido ao mesmo modelo fisico.
    protocol: str
    # Estado final da ordem principal.
    dispatch_status: str
    # Amostras acumuladas durante a janela de despacho.
    samples: list[AmostraTelemetria] = field(default_factory=list)
    # Quantidade de trocas aceitas no intervalo.
    accepted_swaps: int = 0
    # Quantidade de trocas negadas no intervalo.
    rejected_swaps: int = 0
    # Contagem de violacoes que deve permanecer igual a zero.
    soc_violations: int = 0
    # Contagem de violacoes da reserva que deve permanecer igual a zero.
    reserve_violations: int = 0


@dataclass(frozen=True)
class RegistroMensagem:
    """Mensagem realmente transmitida, mantida para contagem auditavel."""

    # Protocolo ao qual o payload pertence.
    protocol: str
    # Cenario que originou a mensagem.
    scenario: str
    # Origem e destino tornam visivel quem enviou a informacao.
    direction: str
    # Acao semantica usada nas tabelas do artigo.
    action: str
    # Quantidade de bytes UTF-8 transmitidos no WebSocket.
    bytes_utf8: int
    # Mensagem JSON preservada para auditoria.
    message: Any

    def como_dict(self) -> dict[str, Any]:
        """Converte o registro para escrita em JSON Lines."""

        # asdict preserva todos os campos sem impor serializacao manual fragil.
        return asdict(self)

