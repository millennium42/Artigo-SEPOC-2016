"""Controlador da estacao que aplica despacho e troca sobre baterias individuais."""

# Mean calcula a estatistica de SoC usada diretamente nos graficos do artigo.
from statistics import mean

# A configuracao fixa limites fisicos comuns aos protocolos comparados.
from .config import ConfiguracaoEstacao
# O inversor concentra o balanco entre rede, PV, carga auxiliar e baterias.
from .inverter import InversorHibrido
# Os modelos tipados evitam que uma mensagem altere o inventario de forma ambigua.
from .models import (
    AmostraTelemetria,
    Bateria,
    EstadoBateria,
    RespostaSuporte,
    RespostaTroca,
    SolicitacaoSuporte,
    SolicitacaoTroca,
)


class EstacaoHibrida:
    """Modelo operacional da HBSS independente do protocolo de comunicacao."""

    def __init__(self, config: ConfiguracaoEstacao) -> None:
        """Constroi inventario inicial e inversor a partir de um cenario publicado."""

        # A configuracao e mantida na instancia para todas as verificacoes de seguranca.
        self.config = config
        # O inversor usa apenas limites nominais, enquanto a estacao informa energia disponivel.
        self.inversor = InversorHibrido(
            config.inverter_max_charge_kw,
            config.inverter_max_discharge_kw,
        )
        # A lista materializa cada cartucho para provar que ha reserva para swapping.
        self.baterias = self._criar_inventario_inicial()
        # As contagens de violacao sao invariantes observaveis da validacao.
        self.soc_violations = 0
        # Uma violacao de reserva invalidaria a principal reivindicacao da HBSS.
        self.reserve_violations = 0

    def _criar_inventario_inicial(self) -> list[Bateria]:
        """Cria baterias prontas e descarregadas segundo o arquivo de configuracao."""

        # O acumulador permite atribuir estado e SoC de forma deterministica por slot.
        inventario: list[Bateria] = []
        # Cada slot representa um cartucho removivel individual no modelo.
        for indice in range(self.config.battery_count):
            # Os primeiros cartuchos fornecem estoque inicial para trocas e injecao.
            pronta = indice < self.config.initial_ready_batteries
            # O SoC alto identifica uma bateria apta a sair da estacao.
            soc = self.config.initial_ready_soc if pronta else self.config.initial_depleted_soc
            # O estado espelha o criterio que o controlador usara durante selecao.
            estado = EstadoBateria.READY if pronta else EstadoBateria.DEPLETED
            # O identificador estavel torna rastreavel qual bateria foi trocada.
            bateria = Bateria(
                battery_id=f"BAT-{indice + 1:03d}",
                slot_id=indice + 1,
                capacity_kwh=self.config.battery_capacity_kwh,
                soc=soc,
                state=estado,
            )
            # Acrescentar a bateria completa o inventario observavel do slot.
            inventario.append(bateria)
        # O inventario novo e reutilizado em cada protocolo para comparacao justa.
        return inventario

    def baterias_prontas(self) -> list[Bateria]:
        """Lista baterias que ainda podem ser entregues a usuarios."""

        # O estado READY e a unica condicao operacional de elegibilidade de troca.
        return [bateria for bateria in self.baterias if bateria.state == EstadoBateria.READY]

    def estatisticas_soc(self) -> tuple[float, float, float]:
        """Calcula minimo, media e maximo do inventario atualmente dentro da estacao."""

        # Cartuchos nos slots formam o conjunto energetico acompanhado no experimento.
        valores = [bateria.soc for bateria in self.baterias]
        # As tres estatisticas sao suficientes para mostrar limites e tendencia de carga.
        return min(valores), mean(valores), max(valores)

    def _candidatas_para_carga(self) -> list[Bateria]:
        """Seleciona baterias que ainda possuem espaco para armazenar energia."""

        # Ordenar por SoC menor primeiro recupera baterias descarregadas antes das prontas.
        return sorted(
            [
                bateria
                for bateria in self.baterias
                if bateria.state != EstadoBateria.OUT_FOR_SWAP
                and bateria.soc < self.config.soc_max
            ],
            key=lambda bateria: bateria.soc,
        )

    def _candidatas_para_descarga(self, reserva_minima: int) -> list[Bateria]:
        """Seleciona somente baterias prontas excedentes a reserva de swapping."""

        # Baterias ja comprometidas com injecao continuam utilizaveis ate SoC_min.
        comprometidas = [
            bateria
            for bateria in self.baterias
            if bateria.state == EstadoBateria.DISCHARGING
            and bateria.soc > self.config.soc_min
        ]
        # Baterias prontas sao ordenadas por maior SoC para exportar o estoque mais forte.
        prontas = sorted(self.baterias_prontas(), key=lambda bateria: bateria.soc, reverse=True)
        # Somente o excedente acima da reserva pode participar do suporte a rede.
        quantidade_liberada = max(0, len(prontas) - reserva_minima)
        # Cartuchos comprometidos nao contam mais como READY e nao reduzem a reserva restante.
        return comprometidas + prontas[:quantidade_liberada]

    def _energia_carga_ac_kwh(self) -> float:
        """Soma a energia AC que o inventario pode absorver antes do SoC maximo."""

        # A soma inclui perdas de carga calculadas individualmente para cada cartucho.
        return sum(
            bateria.energia_disponivel_carga_kwh(
                self.config.soc_max,
                self.config.eta_charge,
            )
            for bateria in self._candidatas_para_carga()
        )

    def _energia_descarga_ac_kwh(self, reserva_minima: int) -> float:
        """Soma a energia AC exportavel sem usar a reserva destinada a trocas."""

        # A soma nao considera cartuchos reservados implicitamente pela quantidade minima.
        return sum(
            bateria.energia_disponivel_descarga_kwh(
                self.config.soc_min,
                self.config.eta_discharge,
            )
            for bateria in self._candidatas_para_descarga(reserva_minima)
        )

    def avaliar_suporte(
        self,
        pedido: SolicitacaoSuporte,
        pv_kw: float,
        duracao_restante_segundos: int | None = None,
    ) -> RespostaSuporte:
        """Aceita, reduz ou rejeita uma ordem conforme potencia, energia e reserva."""

        # Uma reavaliacao apos troca utiliza apenas o tempo que ainda falta executar.
        duracao = (
            duracao_restante_segundos
            if duracao_restante_segundos is not None
            else pedido.duration_seconds
        )
        # A duracao deve ser positiva para que energia e potencia tenham significado.
        if duracao <= 0:
            # Uma requisicao temporal invalida e recusada antes de qualquer atuacao fisica.
            return RespostaSuporte(pedido.dispatch_id, "REJECTED", 0.0, "INVALID_REQUEST")
        # O sinal da potencia deve concordar com a semantica declarada pelo protocolo.
        if (pedido.mode == "ABSORB" and pedido.target_grid_power_kw < 0.0) or (
            pedido.mode == "INJECT" and pedido.target_grid_power_kw > 0.0
        ):
            # A rejeicao evita que um erro de integracao inverta o servico contratado.
            return RespostaSuporte(pedido.dispatch_id, "REJECTED", 0.0, "INVALID_REQUEST")
        # Modos nao especificados nao sao interpretados implicitamente pelo controlador.
        if pedido.mode not in {"ABSORB", "INJECT"}:
            # A resposta padronizada permite que o EMS corrija a ordem enviada.
            return RespostaSuporte(pedido.dispatch_id, "REJECTED", 0.0, "INVALID_REQUEST")
        # Converter a duracao para horas permite obter potencia sustentavel a partir de energia.
        duracao_horas = duracao / 3600.0
        # O setpoint na bateria e derivado do alvo no ponto de conexao e da geracao local.
        requerida_inversor = self.inversor.potencia_inversor_requerida(
            pedido.target_grid_power_kw,
            pv_kw,
            self.config.auxiliary_load_kw,
        )
        # Ordens grosseiramente acima do equipamento sao recusadas em vez de mascaradas.
        if requerida_inversor > 2.0 * self.config.inverter_max_charge_kw or requerida_inversor < (
            -2.0 * self.config.inverter_max_discharge_kw
        ):
            # Este comportamento alimenta o teste de rejeicao do cenario invalido.
            return RespostaSuporte(pedido.dispatch_id, "REJECTED", 0.0, "INVERTER_LIMIT")
        # Potencia positiva exige espaco de carga no inventario.
        if requerida_inversor >= 0.0:
            # A potencia energetica media evita aceitar uma carga impossivel pela duracao.
            potencia_energetica = self._energia_carga_ac_kwh() / duracao_horas
            # O inversor e o inventario atuam como limites simultaneos.
            potencia_viavel = min(
                requerida_inversor,
                self.config.inverter_max_charge_kw,
                potencia_energetica,
            )
            # O motivo diferencia saturacao de hardware de falta de espaco energetico.
            motivo = (
                "INVERTER_LIMIT"
                if self.config.inverter_max_charge_kw < requerida_inversor
                else "INSUFFICIENT_SOC"
            )
        # Potencia negativa exige energia das baterias que excedem a reserva.
        else:
            # A energia liberavel exclui as baterias protegidas para atendimento ao usuario.
            energia_viavel = self._energia_descarga_ac_kwh(pedido.minimum_ready_batteries)
            # A potencia sustentavel distribui essa energia por toda a duracao contratada.
            potencia_energetica = energia_viavel / duracao_horas
            # O modulo limita a descarga; o sinal negativo e recolocado no comando final.
            modulo_viavel = min(
                abs(requerida_inversor),
                self.config.inverter_max_discharge_kw,
                potencia_energetica,
            )
            # A potencia aplicada permanece negativa porque se trata de injecao.
            potencia_viavel = -modulo_viavel
            # Sem excedente READY, a causa da reducao e a obrigacao de preservar trocas.
            motivo = (
                "SWAP_RESERVE"
                if not self._candidatas_para_descarga(pedido.minimum_ready_batteries)
                or energia_viavel < abs(requerida_inversor) * duracao_horas
                else "INVERTER_LIMIT"
            )
        # Reconverter potencia do inversor informa ao EMS o alvo atingivel na rede.
        alvo_viavel_rede = (
            self.config.auxiliary_load_kw + potencia_viavel - pv_kw
        )
        # Uma tolerancia numerica curta evita marcar como reduzida uma diferenca de ponto flutuante.
        if abs(alvo_viavel_rede - pedido.target_grid_power_kw) <= 1e-9:
            # O setpoint completo pode ser cumprido sem comprometer os invariantes.
            return RespostaSuporte(pedido.dispatch_id, "ACCEPTED", alvo_viavel_rede)
        # Quando existe alguma capacidade, o controlador devolve o limite realmente executavel.
        if abs(potencia_viavel) > 1e-9:
            # DERATED torna explicita a perda de flexibilidade causada por limite ou troca.
            return RespostaSuporte(pedido.dispatch_id, "DERATED", alvo_viavel_rede, motivo)
        # Ausencia total de potencia viavel impede a execucao do pedido.
        return RespostaSuporte(pedido.dispatch_id, "REJECTED", 0.0, motivo)

    def executar_troca(self, pedido: SolicitacaoTroca, reserva_minima: int) -> RespostaTroca:
        """Atende uma troca somente quando uma bateria pode sair sem quebrar a reserva."""

        # O inventario atual e consultado no instante exato do pedido do usuario.
        prontas = sorted(self.baterias_prontas(), key=lambda bateria: bateria.soc, reverse=True)
        # Uma saida somente e permitida se ainda restar a reserva apos a operacao.
        if len(prontas) <= reserva_minima:
            # O motivo explicita que a troca perdeu prioridade por falta de estoque protegido.
            return RespostaTroca(pedido.swap_id, "REJECTED", reason="NO_READY_BATTERY")
        # A bateria com maior SoC fornece ao usuario o melhor atendimento disponivel.
        entregue = prontas[0]
        # Guardar dados de saida antes de substituir o cartucho retornado no mesmo slot.
        identificador_entregue = entregue.battery_id
        # O SoC de saida comprova que somente baterias prontas foram entregues.
        soc_entregue = entregue.soc
        # A bateria devolvida passa a ocupar o slot livre deixado pela bateria fornecida.
        entregue.battery_id = pedido.incoming_battery_id
        # O SoC recebido passa a determinar energia e disponibilidade futuras.
        entregue.soc = min(self.config.soc_max, max(self.config.soc_min, pedido.incoming_soc))
        # Uma bateria tipicamente descarregada deixa de ser elegivel ate ser recarregada.
        entregue.state = (
            EstadoBateria.READY if entregue.soc >= self.config.soc_ready else EstadoBateria.DEPLETED
        )
        # A resposta registra o atendimento bem sucedido para o trace protocolar.
        return RespostaTroca(
            pedido.swap_id,
            "ACCEPTED",
            outgoing_battery_id=identificador_entregue,
            outgoing_soc=soc_entregue,
        )

    def _aplicar_potencia_as_baterias(
        self,
        potencia_inversor_kw: float,
        passo_segundos: int,
        reserva_minima: int,
    ) -> None:
        """Distribui a potencia aplicada apenas entre baterias elegiveis."""

        # A potencia residual e reduzida conforme cartuchos atingem seus limites.
        residual = potencia_inversor_kw
        # Potencia positiva percorre as baterias com maior necessidade de carga.
        if potencia_inversor_kw > 0.0:
            # O conjunto elegivel ja esta ordenado por menor SoC.
            candidatas = self._candidatas_para_carga()
            # Carga e distribuida ate consumir o comando ou saturar todos os cartuchos.
            for bateria in candidatas:
                # O passo em horas converte energia livre em limite de potencia do passo.
                passo_horas = passo_segundos / 3600.0
                # A potencia maxima local impede ultrapassar SoC_max neste passo.
                limite = bateria.energia_disponivel_carga_kwh(
                    self.config.soc_max,
                    self.config.eta_charge,
                ) / passo_horas
                # Somente a parcela ainda requerida e enviada a este cartucho.
                aplicada = min(residual, limite)
                # A equacao da bateria incorpora perdas e atualiza o estado operacional.
                bateria.aplicar_potencia(
                    aplicada,
                    passo_segundos,
                    self.config.eta_charge,
                    self.config.eta_discharge,
                    self.config.soc_min,
                    self.config.soc_max,
                    self.config.soc_ready,
                )
                # O residual decresce para que a soma nao ultrapasse a potencia do inversor.
                residual -= aplicada
                # Nao e necessario iterar quando toda a carga ja foi distribuida.
                if residual <= 1e-9:
                    # A interrupcao reduz trabalho sem alterar o balanco energetico.
                    break
        # Potencia negativa percorre apenas o excedente de baterias prontas.
        elif potencia_inversor_kw < 0.0:
            # O conjunto exclui automaticamente as baterias reservadas para troca.
            candidatas = self._candidatas_para_descarga(reserva_minima)
            # A potencia solicitada e manipulada como modulo durante a divisao.
            restante_descarga = abs(residual)
            # Cada bateria pronta pode contribuir ate atingir SoC_min ou consumir o comando.
            for bateria in candidatas:
                # O passo em horas converte energia exportavel em limite instantaneo.
                passo_horas = passo_segundos / 3600.0
                # O limite considera as perdas do caminho bateria para rede.
                limite = bateria.energia_disponivel_descarga_kwh(
                    self.config.soc_min,
                    self.config.eta_discharge,
                ) / passo_horas
                # A descarga distribuida nao supera a necessidade restante do inversor.
                aplicada = min(restante_descarga, limite)
                # O sinal negativo informa ao modelo que energia esta saindo da bateria.
                bateria.aplicar_potencia(
                    -aplicada,
                    passo_segundos,
                    self.config.eta_charge,
                    self.config.eta_discharge,
                    self.config.soc_min,
                    self.config.soc_max,
                    self.config.soc_ready,
                )
                # Abaixo do limiar READY, o cartucho segue conectado ao servico ate SoC_min.
                if bateria.soc > self.config.soc_min and bateria.state == EstadoBateria.DEPLETED:
                    # DISCHARGING distingue energia comprometida da reserva pronta para usuarios.
                    bateria.state = EstadoBateria.DISCHARGING
                # Subtrair a parcela aplicada preserva o limite total de descarga.
                restante_descarga -= aplicada
                # Encerrar cedo evita tocar baterias adicionais quando o alvo foi atendido.
                if restante_descarga <= 1e-9:
                    # A interrupcao preserva cartuchos prontos que nao precisam ser usados.
                    break

    def executar_passo(
        self,
        minute: int,
        target_grid_kw: float,
        pv_kw: float,
        passo_segundos: int,
        reserva_minima: int,
    ) -> AmostraTelemetria:
        """Executa um passo fisico e devolve os valores que seriam telemetrizados."""

        # A energia livre convertida pelo passo fornece o limite instantaneo de carga.
        carga_disponivel_kw = self._energia_carga_ac_kwh() / (passo_segundos / 3600.0)
        # A energia fora da reserva convertida pelo passo fornece o limite instantaneo de descarga.
        descarga_disponivel_kw = self._energia_descarga_ac_kwh(reserva_minima) / (
            passo_segundos / 3600.0
        )
        # O inversor determina a potencia executada apos aplicar todos os limites.
        resultado = self.inversor.despachar(
            target_grid_kw,
            pv_kw,
            self.config.auxiliary_load_kw,
            carga_disponivel_kw,
            descarga_disponivel_kw,
        )
        # A potencia executada altera SoC individualmente e torna o fluxo energetico verificavel.
        self._aplicar_potencia_as_baterias(
            resultado.applied_inverter_kw,
            passo_segundos,
            reserva_minima,
        )
        # Verificar limites apos a atualizacao transforma premissas em metricas auditaveis.
        if any(
            bateria.soc < self.config.soc_min - 1e-9
            or bateria.soc > self.config.soc_max + 1e-9
            for bateria in self.baterias
        ):
            # Qualquer ocorrencia invalida e contabilizada para falhar os testes.
            self.soc_violations += 1
        # A reserva e verificada apos a atuacao porque descarga pode alterar elegibilidade.
        if len(self.baterias_prontas()) < reserva_minima:
            # Qualquer falta de bateria pronta viola o requisito distintivo da HBSS.
            self.reserve_violations += 1
        # As estatisticas compactam o inventario sem esconder seus limites.
        soc_minimo, soc_medio, soc_maximo = self.estatisticas_soc()
        # A amostra sera usada tanto na telemetria quanto nos graficos do artigo.
        return AmostraTelemetria(
            minute=minute,
            target_grid_power_kw=target_grid_kw,
            measured_grid_power_kw=resultado.measured_grid_kw,
            inverter_power_kw=resultado.applied_inverter_kw,
            pv_power_kw=pv_kw,
            ready_batteries=len(self.baterias_prontas()),
            soc_min=soc_minimo,
            soc_mean=soc_medio,
            soc_max=soc_maximo,
        )
