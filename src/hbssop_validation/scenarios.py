"""Execucao dos cenarios equivalentes em HBSSOP e na referencia OCPP 2.1."""

# Asyncio permite que a simulacao use o WebSocket real sem esperar minutos reais.
import asyncio
# JSON decodifica frames HBSSOP e OCPP recebidos no socket.
import json
# Dataclass descreve um cenario de forma compacta e reproduzivel.
from dataclasses import dataclass
# Path direciona traces para a pasta regeneravel de resultados.
from pathlib import Path
# Any permite armazenar respostas dos dois formatos no estado da sessao.
from typing import Any

# A configuracao define a mesma estacao para ambos os protocolos.
from .config import ConfiguracaoExperimento
# Funcoes HBSSOP constroem os frames especializados avaliados no artigo.
from .hbssop_messages import (
    criar_envelope,
    ler_solicitacao_suporte,
    ler_solicitacao_troca,
    mensagem_conclusao,
    mensagem_resposta_suporte,
    mensagem_resposta_troca,
    mensagem_solicitacao_suporte,
    mensagem_solicitacao_troca,
    mensagem_telemetria,
    serializar_compacto,
)
# As metricas sao calculadas antes de publicar o relatorio final HBSSOP.
from .metrics import calcular_resumo_cenario
# As estruturas de dominio carregam ordens e resultados sem depender de fio.
from .models import (
    RegistroMensagem,
    ResultadoCenario,
    RespostaSuporte,
    SolicitacaoSuporte,
    SolicitacaoTroca,
)
# O adaptador OCPP produz somente mensagens oficiais necessarias ao baseline.
from .ocpp_reference import (
    criar_call,
    criar_call_result,
    garantir_schemas_ocpp,
    payload_battery_swap,
    payload_meter_values,
    payload_notify_charging_limit,
    payload_request_battery_swap,
    payload_set_charging_profile,
    payload_transaction_started,
    serializar_ocpp_compacto,
)
# EstacaoHibrida garante as mesmas regras fisicas para HBSSOP e OCPP.
from .station import EstacaoHibrida
# O canal e o trace medem mensagens realmente atravessadas em loopback.
from .transport import CanalWebSocketLocal, RegistradorTrace


@dataclass(frozen=True)
class EspecificacaoCenario:
    """Entradas deterministicas de um ensaio de suporte a rede."""

    # Nome exibido em tabelas e nomes de arquivos.
    nome: str
    # Modo semantico da ordem enviada ao controlador.
    modo: str
    # Potencia desejada no ponto de conexao da rede.
    alvo_rede_kw: float
    # Geracao PV constante durante a curta janela de despacho.
    pv_kw: float
    # Duracao executada em minutos.
    duracao_minutos: int
    # Minutos nos quais usuarios solicitam swapping durante o despacho.
    minutos_troca: tuple[int, ...] = ()


class ContadorSequencia:
    """Gera identificadores crescentes sem usar tempo real ou aleatoriedade."""

    def __init__(self) -> None:
        """Inicia a primeira mensagem na posicao zero."""

        # O contador e incrementado antes de cada criacao de frame.
        self.valor = 0

    def proximo(self) -> int:
        """Retorna a proxima sequencia unica dentro do cenario."""

        # Incrementar mantem a ordem de mensagens visivel tambem nos UUIDs.
        self.valor += 1
        # O numero e entregue ao construtor do protocolo correspondente.
        return self.valor


def cenarios_padrao(config: ConfiguracaoExperimento) -> list[EspecificacaoCenario]:
    """Define os quatro experimentos tecnicos requeridos no plano aprovado."""

    # A duracao vem do JSON para manter a escala alteravel sem editar codigo.
    duracao = config.simulation.dispatch_duration_minutes
    # Cada cenario isola uma hipotese da validacao do protocolo.
    return [
        # Absorcao com PV exige que o inversor converta energia local e da rede em carga.
        EspecificacaoCenario("AP_PV", "ABSORB", 8.0, config.station.pv_peak_kw, duracao),
        # Injecao no pico utiliza baterias prontas excedentes sem demanda fotovoltaica.
        EspecificacaoCenario("IP_PEAK", "INJECT", -8.0, 0.0, duracao),
        # Quatro trocas precoces reduzem a energia que pode sustentar o despacho elevado.
        EspecificacaoCenario("IP_WITH_SWAPS", "INJECT", -12.0, 0.0, duracao, (1, 2, 3, 4)),
        # A solicitacao excessiva deve ser recusada antes de produzir energia insegura.
        EspecificacaoCenario("INVALID_DISPATCH", "INJECT", -40.0, 0.0, duracao),
    ]


def _pedido_suporte(
    especificacao: EspecificacaoCenario,
    config: ConfiguracaoExperimento,
) -> SolicitacaoSuporte:
    """Cria uma ordem comum para os dois protocolos comparados."""

    # Converter minutos para segundos define a energia necessaria para cumprir a ordem.
    duracao_segundos = especificacao.duracao_minutos * 60
    # O objeto comum impede que HBSSOP e OCPP recebam hipoteses diferentes.
    return SolicitacaoSuporte(
        dispatch_id=f"DISPATCH-{especificacao.nome}",
        mode=especificacao.modo,
        target_grid_power_kw=especificacao.alvo_rede_kw,
        duration_seconds=duracao_segundos,
        minimum_ready_batteries=config.station.minimum_ready_batteries,
    )


def _pedido_troca(especificacao: EspecificacaoCenario, minuto: int) -> SolicitacaoTroca:
    """Cria a troca concorrente associada a um minuto determinado."""

    # Identificadores deterministas tornam traces de protocolos comparaveis.
    return SolicitacaoTroca(
        swap_id=f"SWAP-{especificacao.nome}-{minuto:02d}",
        user_token=f"USER-{minuto:02d}",
        incoming_battery_id=f"RETURNED-{minuto:02d}",
        incoming_soc=0.35,
    )


async def executar_hbssop(
    especificacao: EspecificacaoCenario,
    config: ConfiguracaoExperimento,
    diretorio_logs: Path,
) -> tuple[ResultadoCenario, list[RegistroMensagem]]:
    """Executa um cenario HBSSOP com recepcao real das ordens via WebSocket."""

    # Uma estacao nova impede que energia de outro cenario altere este resultado.
    estacao = EstacaoHibrida(config.station)
    # A ordem comum contem potencia, duracao e reserva nativa no protocolo proposto.
    pedido = _pedido_suporte(especificacao, config)
    # A sequencia gera envelopes reproduziveis para comandos, telemetria e respostas.
    sequencia = ContadorSequencia()
    # O resultado acumula apenas comportamento fisico da execucao HBSSOP.
    resultado = ResultadoCenario(especificacao.nome, "HBSSOP", "REJECTED")
    # O trace captura bytes de todo frame realmente enviado pelo socket.
    trace = RegistradorTrace("HBSSOP", especificacao.nome)
    # O estado mutavel conecta respostas recebidas ao laco de simulacao.
    estado: dict[str, Any] = {"alvo_atual": 0.0, "resposta": None}

    async def manipular(acao: str, mensagem: Any) -> list[tuple[str, Any]]:
        """Interpreta comandos HBSSOP recebidos pela estacao simulada."""

        # O pedido de suporte inicia ou atualiza o setpoint fisico da estacao.
        if acao == "GridSupportRequest":
            # A mensagem e validada e convertida somente depois de chegar ao servidor.
            comando = ler_solicitacao_suporte(mensagem)
            # A estacao calcula potencia viavel com PV e inventario atuais.
            resposta = estacao.avaliar_suporte(comando, especificacao.pv_kw)
            # Guardar a decisao permite executar exatamente a potencia aceita.
            estado["resposta"] = resposta
            # Um pedido recusado nao gera qualquer atuacao no inversor.
            estado["alvo_atual"] = (
                resposta.accepted_grid_power_kw if resposta.status != "REJECTED" else 0.0
            )
            # A resposta transmitida prova que a ordem foi recebida e interpretada.
            return [
                (
                    "GridSupportResponse",
                    mensagem_resposta_suporte(
                        resposta,
                        especificacao.nome,
                        sequencia.proximo(),
                        0,
                    ),
                )
            ]
        # Um SwapRequest modifica inventario enquanto uma ordem pode estar ativa.
        if acao == "SwapRequest":
            # A validacao impede entrada de uma bateria com SoC fora do contrato.
            troca = ler_solicitacao_troca(mensagem)
            # A regra operacional aceita a troca apenas mantendo a reserva exigida.
            resposta_troca = estacao.executar_troca(
                troca,
                pedido.minimum_ready_batteries,
            )
            # A metrica distingue atendimento do usuario de rejeicao por estoque.
            if resposta_troca.status == "ACCEPTED":
                # Uma troca aceita demonstra operacao simultanea ao suporte.
                resultado.accepted_swaps += 1
            else:
                # Uma troca negada permanece visivel na avaliacao funcional.
                resultado.rejected_swaps += 1
            # A resposta via socket conclui o fluxo de swapping proposto.
            return [
                (
                    "SwapResponse",
                    mensagem_resposta_troca(
                        resposta_troca,
                        especificacao.nome,
                        sequencia.proximo(),
                        int(mensagem["payload"]["swap_id"].rsplit("-", 1)[-1]),
                    ),
                )
            ]
        # Nenhuma outra mensagem deve comandar o modelo fisico neste experimento.
        return []

    # O canal usa JSON compacto para a medicao declarada no protocolo proposto.
    async with CanalWebSocketLocal(
        "HBSSOP",
        especificacao.nome,
        serializar_compacto,
        json.loads,
        manipular,
        trace,
    ) as canal:
        # A solicitacao e recebida pelo handler da estacao antes da resposta chegar ao EMS.
        await canal.solicitar(
            "GridSupportRequest",
            mensagem_solicitacao_suporte(
                pedido,
                especificacao.nome,
                sequencia.proximo(),
            ),
        )
        # Recuperar a resposta recebida define se existe janela fisica a executar.
        resposta_inicial: RespostaSuporte = estado["resposta"]
        # O status inicial compoe a coluna principal da tabela de conformidade.
        resultado.dispatch_status = resposta_inicial.status
        # Somente ordens com alguma potencia viavel produzem telemetria temporal.
        if resposta_inicial.status != "REJECTED":
            # Cada minuto aplica potencia e emite uma amostra no enlace.
            for minuto in range(especificacao.duracao_minutos):
                # Pedidos concorrentes sao transmitidos antes da atuacao daquele minuto.
                if minuto in especificacao.minutos_troca:
                    # O usuario devolve uma bateria descarregada enquanto o servico esta ativo.
                    troca = _pedido_troca(especificacao, minuto)
                    # A resposta do controlador comprova se o atendimento foi possivel.
                    await canal.solicitar(
                        "SwapRequest",
                        mensagem_solicitacao_troca(
                            troca,
                            especificacao.nome,
                            sequencia.proximo(),
                            minuto,
                        ),
                    )
                    # O tempo restante atualiza a energia sustentavel depois da retirada.
                    restante = (especificacao.duracao_minutos - minuto) * 60
                    # A reavaliacao usa a ordem original para detectar reducao por inventario.
                    resposta_atualizada = estacao.avaliar_suporte(
                        pedido,
                        especificacao.pv_kw,
                        restante,
                    )
                    # Uma reducao nova precisa ser notificada ao EMS antes do proximo passo.
                    if (
                        resposta_atualizada.status == "DERATED"
                        and abs(
                            resposta_atualizada.accepted_grid_power_kw
                            - float(estado["alvo_atual"])
                        )
                        > 1e-9
                    ):
                        # O alvo passa a representar somente potencia fisicamente sustentavel.
                        estado["alvo_atual"] = resposta_atualizada.accepted_grid_power_kw
                        # O status final registra que swapping restringiu o suporte originalmente aceito.
                        resultado.dispatch_status = "DERATED"
                        # A estacao publica a reducao no mesmo canal que recebeu a ordem.
                        await canal.publicar_estacao(
                            "GridSupportResponse",
                            mensagem_resposta_suporte(
                                resposta_atualizada,
                                especificacao.nome,
                                sequencia.proximo(),
                                minuto,
                            ),
                        )
                # O passo fisico executa o alvo vigente e respeita limite de reserva.
                amostra = estacao.executar_passo(
                    minuto,
                    float(estado["alvo_atual"]),
                    especificacao.pv_kw,
                    config.simulation.step_seconds,
                    pedido.minimum_ready_batteries,
                )
                # Guardar a amostra fornece entrada exata dos graficos e metricas.
                resultado.samples.append(amostra)
                # Publicar telemetria mostra que o EMS observa o cumprimento da ordem.
                await canal.publicar_estacao(
                    "TelemetryReport",
                    mensagem_telemetria(
                        pedido.dispatch_id,
                        amostra,
                        especificacao.nome,
                        sequencia.proximo(),
                    ),
                )
        # Os contadores de seguranca sao copiados apos todas as atuacoes fisicas.
        resultado.soc_violations = estacao.soc_violations
        # A ausencia de quebra da reserva constitui criterio de aceitacao do artigo.
        resultado.reserve_violations = estacao.reserve_violations
        # O resumo e calculado antes de gerar a mensagem final de comprovacao.
        resumo = calcular_resumo_cenario(resultado, config.simulation.step_seconds)
        # HBSSOP envia conclusao tecnica explicita sem reconstruir eventos anteriores.
        await canal.publicar_estacao(
            "CompletionReport",
            mensagem_conclusao(
                {
                    "dispatch_id": pedido.dispatch_id,
                    "energy_imported_kwh": resumo["energy_imported_kwh"],
                    "energy_exported_kwh": resumo["energy_exported_kwh"],
                    "mean_tracking_error_pct": resumo["mean_tracking_error_pct"],
                    "accepted_swaps": resultado.accepted_swaps,
                    "soc_violations": resultado.soc_violations,
                    "reserve_violations": resultado.reserve_violations,
                },
                especificacao.nome,
                sequencia.proximo(),
                especificacao.duracao_minutos,
            ),
        )
    # Cada trace e persistido fora do Git para ser auditado junto ao CSV resultante.
    trace.escrever_jsonl(diretorio_logs / f"message_trace_hbssop_{especificacao.nome.lower()}.jsonl")
    # O retorno permite gerar comparacao e graficos apos executar todos os cenarios.
    return resultado, trace.registros


async def executar_ocpp(
    especificacao: EspecificacaoCenario,
    config: ConfiguracaoExperimento,
    diretorio_logs: Path,
) -> tuple[ResultadoCenario, list[RegistroMensagem]]:
    """Executa o mesmo cenario pelo adaptador OCPP 2.1 validado por schema."""

    # O conjunto oficial e baixado uma vez e reutilizado pelas mensagens do baseline.
    schemas = garantir_schemas_ocpp()
    # Uma estacao nova torna a comparacao independente da execucao HBSSOP anterior.
    estacao = EstacaoHibrida(config.station)
    # A mesma ordem abstrata orienta tanto o payload OCPP quanto o modelo fisico.
    pedido_original = _pedido_suporte(especificacao, config)
    # O contador atribui uniqueIds deterministicos aos CALLs OCPP.
    sequencia = ContadorSequencia()
    # O resultado usa o mesmo formato de metricas da proposta HBSSOP.
    resultado = ResultadoCenario(especificacao.nome, "OCPP 2.1", "REJECTED")
    # O trace medira overhead OCPP-J no mesmo enlace WebSocket.
    trace = RegistradorTrace("OCPP 2.1", especificacao.nome)
    # O estado liga cada CALL recebido ao comando abstrato que o originou.
    estado: dict[str, Any] = {
        "pedido_pendente": pedido_original,
        "troca_pendente": None,
        "resposta_suporte": None,
        "resposta_troca": None,
        "alvo_atual": 0.0,
    }

    async def manipular(acao: str, mensagem: Any) -> list[tuple[str, Any]]:
        """Aplica CALLs OCPP recebidos no controlador de referencia."""

        # SetChargingProfile transporta o setpoint externo descrito pelo fluxo Q06.
        if acao == "SetChargingProfile":
            # O pedido pendente guarda a interpretacao HBSS comum que sera executada.
            pedido_atual: SolicitacaoSuporte = estado["pedido_pendente"]
            # A avaliacao fisica e identica a usada no protocolo proposto.
            resposta = estacao.avaliar_suporte(pedido_atual, especificacao.pv_kw)
            # O estado interno preserva potencia eventualmente reduzida pelo inventario.
            estado["resposta_suporte"] = resposta
            # Nenhuma potencia e aplicada quando o perfil foi rejeitado.
            estado["alvo_atual"] = (
                resposta.accepted_grid_power_kw if resposta.status != "REJECTED" else 0.0
            )
            # OCPP responde Accepted ou Rejected; DERATED e refletido por novo perfil.
            status_ocpp = "Rejected" if resposta.status == "REJECTED" else "Accepted"
            # O CALLRESULT satisfaz o schema oficial do SetChargingProfile.
            resposta_ocpp = criar_call_result(
                "SetChargingProfile",
                mensagem[1],
                {"status": status_ocpp},
                schemas,
            )
            # A resposta imediata conclui o comando recebido pelo WebSocket.
            return [("SetChargingProfileResponse", resposta_ocpp)]
        # RequestBatterySwap representa a autorizacao remota de troca em S02.
        if acao == "RequestBatterySwap":
            # O pedido concreto foi armazenado antes do CALL chegar ao controlador.
            troca: SolicitacaoTroca = estado["troca_pendente"]
            # A mesma regra de reserva decide se a troca e operacionalmente aceitavel.
            resposta_troca = estacao.executar_troca(
                troca,
                pedido_original.minimum_ready_batteries,
            )
            # Guardar a decisao permite emitir BatteryIn e BatteryOut somente se atendida.
            estado["resposta_troca"] = resposta_troca
            # As contagens fisicas sao iguais as registradas no percurso HBSSOP.
            if resposta_troca.status == "ACCEPTED":
                # Uma troca atendida sera detalhada pelos eventos S03 e S04.
                resultado.accepted_swaps += 1
            else:
                # A rejeicao demonstra prioridade da reserva tambem no baseline.
                resultado.rejected_swaps += 1
            # O status OCPP usa capitalizacao especificada pelo schema oficial.
            payload_resposta = {
                "status": "Accepted" if resposta_troca.status == "ACCEPTED" else "Rejected"
            }
            # Quando a reserva impede a troca, o motivo oficial documenta a falta.
            if resposta_troca.status != "ACCEPTED":
                # statusInfo torna a rejeicao interpretavel por um CSMS.
                payload_resposta["statusInfo"] = {"reasonCode": "NoBatteryAvailable"}
            # O CALLRESULT retorna a decisao ao ator que iniciou S02.
            return [
                (
                    "RequestBatterySwapResponse",
                    criar_call_result(
                        "RequestBatterySwap",
                        mensagem[1],
                        payload_resposta,
                        schemas,
                    ),
                )
            ]
        # CALLRESULT recebido em confirmacoes nao precisa comandar o inversor.
        return []

    # O OCPP-J usa vetores JSON compactos no mesmo transporte fisico da proposta.
    async with CanalWebSocketLocal(
        "OCPP 2.1",
        especificacao.nome,
        serializar_ocpp_compacto,
        json.loads,
        manipular,
        trace,
    ) as canal:
        # O EMS expressa o primeiro setpoint por um ChargingStationExternalConstraints.
        call_setpoint = criar_call(
            "SetChargingProfile",
            payload_set_charging_profile(pedido_original, 0),
            especificacao.nome,
            sequencia.proximo(),
            schemas,
        )
        # A recepcao do CALL pelo servidor aplica a mesma verificacao fisica da HBSS.
        await canal.solicitar("SetChargingProfile", call_setpoint)
        # A decisao interna revela ACCEPTED, DERATED ou REJECTED para nossa tabela comum.
        resposta_inicial: RespostaSuporte = estado["resposta_suporte"]
        # O status comparavel nao e limitado ao vocabulario de resposta OCPP.
        resultado.dispatch_status = resposta_inicial.status
        # O perfil aceito por fonte externa e reportado ao CSMS segundo Q06.
        if resposta_inicial.status != "REJECTED":
            # NotifyChargingLimit registra que um EMS originou o controle aplicado.
            call_limite = criar_call(
                "NotifyChargingLimit",
                payload_notify_charging_limit(pedido_original),
                especificacao.nome,
                sequencia.proximo(),
                schemas,
            )
            # A estacao envia o CALL na direcao do sistema central.
            await canal.publicar_estacao("NotifyChargingLimit", call_limite)
            # O CSMS confirma a mensagem, acrescendo overhead do fluxo normativo.
            await canal.confirmar_ao_servidor(
                criar_call_result("NotifyChargingLimit", call_limite[1], {}, schemas)
            )
            # Cada minuto repete exatamente a atuacao fisica executada em HBSSOP.
            for minuto in range(especificacao.duracao_minutos):
                # Trocas concorrentes percorrem o fluxo remoto S02 antes de alterar energia.
                if minuto in especificacao.minutos_troca:
                    # A mesma bateria retornada preserva igualdade das condicoes experimentais.
                    troca = _pedido_troca(especificacao, minuto)
                    # Armazenar o objeto permite ao handler associar o CALL ao modelo fisico.
                    estado["troca_pendente"] = troca
                    # Um requestId inteiro associa BatteryIn e BatteryOut no padrao.
                    request_id = minuto + 1000
                    # A solicitacao remota inicia o swap no controlador de referencia.
                    call_swap = criar_call(
                        "RequestBatterySwap",
                        payload_request_battery_swap(troca, request_id),
                        especificacao.nome,
                        sequencia.proximo(),
                        schemas,
                    )
                    # A estacao decide aceite pela mesma reserva minima usada no HBSSOP.
                    await canal.solicitar("RequestBatterySwap", call_swap)
                    # Recuperar a resposta define se eventos de bateria realmente ocorreram.
                    resposta_troca = estado["resposta_troca"]
                    # Somente uma troca aceita produz os eventos oficiais S03 e S04.
                    if resposta_troca.status == "ACCEPTED":
                        # Encontrar o cartucho retornado revela o slot ocupado apos a troca.
                        slot = next(
                            bateria.slot_id
                            for bateria in estacao.baterias
                            if bateria.battery_id == troca.incoming_battery_id
                        )
                        # BatteryIn registra o cartucho descarregado recebido.
                        call_in = criar_call(
                            "BatterySwap",
                            payload_battery_swap(troca, resposta_troca, request_id, "BatteryIn", slot),
                            especificacao.nome,
                            sequencia.proximo(),
                            schemas,
                        )
                        # O CSMS recebe a entrada conforme a sequencia S03.
                        await canal.publicar_estacao("BatterySwap", call_in)
                        # A resposta vazia e requerida pelo schema da confirmacao.
                        await canal.confirmar_ao_servidor(
                            criar_call_result("BatterySwap", call_in[1], {}, schemas)
                        )
                        # BatteryOut registra a bateria pronta entregue ao usuario.
                        call_out = criar_call(
                            "BatterySwap",
                            payload_battery_swap(troca, resposta_troca, request_id, "BatteryOut", slot),
                            especificacao.nome,
                            sequencia.proximo(),
                            schemas,
                        )
                        # O CSMS recebe a saida correlacionada pelo mesmo requestId.
                        await canal.publicar_estacao("BatterySwap", call_out)
                        # A confirmacao fecha a dupla de eventos de swapping.
                        await canal.confirmar_ao_servidor(
                            criar_call_result("BatterySwap", call_out[1], {}, schemas)
                        )
                        # TransactionEvent Started registra que a bateria recebida entra em carga.
                        call_transacao = criar_call(
                            "TransactionEvent",
                            payload_transaction_started(troca, slot, minuto),
                            especificacao.nome,
                            sequencia.proximo(),
                            schemas,
                        )
                        # O evento materializa o inicio do fluxo de recarga S04.
                        await canal.publicar_estacao("TransactionEvent", call_transacao)
                        # A resposta confirma que a sessao de recarga foi observada.
                        await canal.confirmar_ao_servidor(
                            criar_call_result("TransactionEvent", call_transacao[1], {}, schemas)
                        )
                    # Reavaliar energia disponivel apos a retirada protege o mesmo invariante.
                    restante = (especificacao.duracao_minutos - minuto) * 60
                    # A avaliacao usa tempo restante para identificar a necessidade de reducao.
                    resposta_atualizada = estacao.avaliar_suporte(
                        pedido_original,
                        especificacao.pv_kw,
                        restante,
                    )
                    # Uma reducao e materializada como novo perfil externo no OCPP.
                    if (
                        resposta_atualizada.status == "DERATED"
                        and abs(
                            resposta_atualizada.accepted_grid_power_kw
                            - float(estado["alvo_atual"])
                        )
                        > 1e-9
                    ):
                        # O pedido reduzido representa exatamente o alvo HBSSOP atualizado.
                        pedido_reduzido = SolicitacaoSuporte(
                            dispatch_id=pedido_original.dispatch_id,
                            mode=pedido_original.mode,
                            target_grid_power_kw=resposta_atualizada.accepted_grid_power_kw,
                            duration_seconds=restante,
                            minimum_ready_batteries=pedido_original.minimum_ready_batteries,
                        )
                        # O handler avaliara este novo perfil em vez da ordem inicial.
                        estado["pedido_pendente"] = pedido_reduzido
                        # A tabela final marca que a capacidade foi reduzida pela concorrencia.
                        resultado.dispatch_status = "DERATED"
                        # O novo perfil e o mecanismo OCPP de atualizar o alvo externo.
                        call_reduzido = criar_call(
                            "SetChargingProfile",
                            payload_set_charging_profile(pedido_reduzido, minuto),
                            especificacao.nome,
                            sequencia.proximo(),
                            schemas,
                        )
                        # O CALL aplica o setpoint que sera executado nos passos seguintes.
                        await canal.solicitar("SetChargingProfile", call_reduzido)
                # Executar o alvo vigente fornece a mesma curva fisica para comparacao.
                amostra = estacao.executar_passo(
                    minuto,
                    float(estado["alvo_atual"]),
                    especificacao.pv_kw,
                    config.simulation.step_seconds,
                    pedido_original.minimum_ready_batteries,
                )
                # O resultado interno alimenta metricas independentes da verbosidade OCPP.
                resultado.samples.append(amostra)
                # MeterValues transporta potencia importada/exportada e SoC agregado.
                call_medicao = criar_call(
                    "MeterValues",
                    payload_meter_values(amostra),
                    especificacao.nome,
                    sequencia.proximo(),
                    schemas,
                )
                # A medicao e publicada no mesmo WebSocket usado por HBSSOP.
                await canal.publicar_estacao("MeterValues", call_medicao)
                # A resposta vazia completa o fluxo de telemetria oficial.
                await canal.confirmar_ao_servidor(
                    criar_call_result("MeterValues", call_medicao[1], {}, schemas)
                )
        # As violacoes sao coletadas independentemente do vocabulario protocolar.
        resultado.soc_violations = estacao.soc_violations
        # A mesma regra de reserva e exigida para considerar a equivalencia funcional.
        resultado.reserve_violations = estacao.reserve_violations
    # O trace OCPP documenta mensagens, extensao e bytes usados no baseline.
    trace.escrever_jsonl(diretorio_logs / f"message_trace_ocpp_{especificacao.nome.lower()}.jsonl")
    # O retorno compartilha o formato comum das tabelas e graficos.
    return resultado, trace.registros


async def executar_todos_os_cenarios(
    config: ConfiguracaoExperimento,
    diretorio_logs: Path,
) -> tuple[list[ResultadoCenario], list[RegistroMensagem]]:
    """Executa HBSSOP e OCPP para todas as entradas experimentais."""

    # A colecao de resultados sera persistida na tabela de conformidade.
    resultados: list[ResultadoCenario] = []
    # A colecao de frames alimentara a comparacao de overhead.
    registros: list[RegistroMensagem] = []
    # Cada cenario e executado nos dois protocolos antes de avancar ao seguinte.
    for especificacao in cenarios_padrao(config):
        # HBSSOP produz a serie principal e as figuras de aplicacao.
        resultado_hbssop, trace_hbssop = await executar_hbssop(
            especificacao,
            config,
            diretorio_logs,
        )
        # OCPP repete a fisica com o fluxo normativo de referencia.
        resultado_ocpp, trace_ocpp = await executar_ocpp(
            especificacao,
            config,
            diretorio_logs,
        )
        # Os resultados sao guardados na mesma ordem usada nas tabelas.
        resultados.extend([resultado_hbssop, resultado_ocpp])
        # Os frames agregados permitem somar mensagens e bytes por grupo.
        registros.extend(trace_hbssop + trace_ocpp)
    # A CLI utiliza ambos os conjuntos para dados e graficos.
    return resultados, registros


def executar_todos_os_cenarios_sincrono(
    config: ConfiguracaoExperimento,
    diretorio_logs: Path,
) -> tuple[list[ResultadoCenario], list[RegistroMensagem]]:
    """Oferece uma entrada sincrona simples para CLI e testes."""

    # asyncio.run cria e fecha o loop de eventos para uma execucao completa.
    return asyncio.run(executar_todos_os_cenarios(config, diretorio_logs))
