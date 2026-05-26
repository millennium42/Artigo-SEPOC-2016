"""Geracao das figuras finais da validacao para inclusao no artigo."""

# Matplotlib precisa de backend nao interativo para funcionar em CI e WSL sem tela.
import matplotlib

# O backend Agg gera arquivos sem abrir janela grafica no computador do pesquisador.
matplotlib.use("Agg")

# Pyplot fornece a construcao das quatro figuras publicadas pelo experimento.
import matplotlib.pyplot as plt
# Path garante nomes e diretorios consistentes para PNG e PDF.
from pathlib import Path

# ResultadoCenario contem curvas fisicas; linhas de protocolo contem overhead.
from .models import ResultadoCenario


def _resultado_hbssop(resultados: list[ResultadoCenario], cenario: str) -> ResultadoCenario:
    """Recupera a serie HBSSOP principal correspondente a uma figura."""

    # A busca seleciona a curva do protocolo proposto, e nao a repeticao baseline.
    for resultado in resultados:
        # O par cenario/protocolo identifica de forma unica uma execucao.
        if resultado.scenario == cenario and resultado.protocol == "HBSSOP":
            # O resultado encontrado possui todas as amostras para a figura.
            return resultado
    # Ausencia de resultado significa que o pipeline nao executou o cenario obrigatorio.
    raise ValueError(f"Resultado HBSSOP ausente para {cenario}")


def _salvar(figura: plt.Figure, diretorio: Path, nome: str) -> None:
    """Salva cada figura em formato vetorial e raster com a mesma composicao."""

    # O diretorio e criado na primeira execucao em uma clonagem limpa.
    diretorio.mkdir(parents=True, exist_ok=True)
    # PDF preserva vetores e textos para incorporacao em artigo cientifico.
    figura.savefig(diretorio / f"{nome}.pdf", bbox_inches="tight")
    # PNG facilita inspecao rapida e visualizacao no aplicativo.
    figura.savefig(diretorio / f"{nome}.png", dpi=220, bbox_inches="tight")
    # Fechar a figura evita acumular memoria durante a execucao de todos os graficos.
    plt.close(figura)


def _plotar_potencia(
    resultado: ResultadoCenario,
    diretorio: Path,
    nome: str,
    titulo: str,
) -> None:
    """Desenha alvo, potencia medida, inversor e PV para um despacho."""

    # O eixo temporal usa minutos para corresponder ao horizonte descrito no artigo.
    minutos = [amostra.minute for amostra in resultado.samples]
    # Cada vetor e extraido da mesma telemetria transmitida pelo protocolo.
    alvo = [amostra.target_grid_power_kw for amostra in resultado.samples]
    # A potencia medida confirma o atendimento no ponto de conexao da rede.
    medida = [amostra.measured_grid_power_kw for amostra in resultado.samples]
    # O inversor explica como a estacao compensou PV e carga auxiliar.
    inversor = [amostra.inverter_power_kw for amostra in resultado.samples]
    # A geracao local permite interpretar corretamente o cenario de absorcao.
    pv = [amostra.pv_power_kw for amostra in resultado.samples]
    # Uma figura compacta cabe em coluna larga de artigo de conferencia.
    figura, eixo = plt.subplots(figsize=(7.2, 3.8))
    # A linha alvo tracejada destaca a ordem recebida do EMS.
    eixo.plot(minutos, alvo, "--", linewidth=2.0, label="Grid power target")
    # A linha medida evidencia se o inversor seguiu a ordem.
    eixo.plot(minutos, medida, linewidth=2.0, label="Measured grid power")
    # A potencia do inversor expoe o elemento hibrido validado no trabalho.
    eixo.plot(minutos, inversor, linewidth=1.5, label="Hybrid inverter power")
    # O perfil PV registra a contribuicao renovavel durante o despacho.
    eixo.plot(minutos, pv, linewidth=1.5, label="PV generation")
    # Um eixo zero torna visual a diferenca entre importacao e exportacao.
    eixo.axhline(0.0, color="black", linewidth=0.8)
    # Titulo em ingles deixa o arquivo pronto para a versao final do artigo.
    eixo.set_title(titulo)
    # O eixo horizontal informa a escala temporal usada na simulacao.
    eixo.set_xlabel("Time (min)")
    # O eixo vertical utiliza a mesma unidade das ordens transmitidas.
    eixo.set_ylabel("Active power (kW)")
    # Grade discreta auxilia leitura sem sobrepor as curvas.
    eixo.grid(True, alpha=0.25)
    # A legenda distingue ordem, resposta fisica e fontes energeticas.
    eixo.legend(loc="best", fontsize=8)
    # Salvar nos dois formatos materializa a evidencia do cenario.
    _salvar(figura, diretorio, nome)


def _plotar_inventario(resultado: ResultadoCenario, diretorio: Path) -> None:
    """Demonstra SoC e estoque pronto durante injecao concorrente com trocas."""

    # Os minutos sao comuns a curvas energeticas e ao estoque operacional.
    minutos = [amostra.minute for amostra in resultado.samples]
    # Valores de SoC sao convertidos para percentual para leitura editorial.
    soc_minimo = [amostra.soc_min * 100.0 for amostra in resultado.samples]
    # A media demonstra tendencia energetica geral do inventario.
    soc_medio = [amostra.soc_mean * 100.0 for amostra in resultado.samples]
    # O maximo evidencia cartuchos ainda plenamente carregados.
    soc_maximo = [amostra.soc_max * 100.0 for amostra in resultado.samples]
    # O estoque READY prova que as trocas nao consumiram a reserva protegida.
    prontas = [amostra.ready_batteries for amostra in resultado.samples]
    # Dois eixos separam percentual de SoC e numero discreto de baterias.
    figura, eixo_soc = plt.subplots(figsize=(7.2, 4.0))
    # A faixa sombreada mostra a dispersao energetica do inventario.
    eixo_soc.fill_between(minutos, soc_minimo, soc_maximo, alpha=0.18, label="SoC range")
    # A media facilita perceber descarga durante a ordem IP.
    eixo_soc.plot(minutos, soc_medio, linewidth=2.0, label="Mean SoC")
    # O eixo esquerdo mede a condicao energetica das baterias.
    eixo_soc.set_ylabel("State of charge (%)")
    # O eixo compartilhado localiza as trocas precoces no despacho.
    eixo_soc.set_xlabel("Time (min)")
    # A grade guia comparacao entre queda do SoC e estoque.
    eixo_soc.grid(True, alpha=0.25)
    # O segundo eixo exibe contagem operacional sem converter para percentual.
    eixo_prontas = eixo_soc.twinx()
    # Degraus sao apropriados porque uma troca muda o estoque discretamente.
    eixo_prontas.step(minutos, prontas, where="post", linewidth=2.0, color="tab:red", label="Ready batteries")
    # O rotulo explicita que essa contagem suporta a tese de battery swapping.
    eixo_prontas.set_ylabel("Ready batteries")
    # O titulo conecta o grafico ao cenario que causa reducao do despacho.
    eixo_soc.set_title("Inventory preservation during grid injection and battery swaps")
    # Combinar legendas de dois eixos evita informacoes fragmentadas.
    linhas_soc, rotulos_soc = eixo_soc.get_legend_handles_labels()
    # Recuperar a serie de estoque permite exibi-la na mesma caixa de legenda.
    linhas_prontas, rotulos_prontas = eixo_prontas.get_legend_handles_labels()
    # A legenda conjunta documenta tanto variaveis energeticas quanto operacionais.
    eixo_soc.legend(linhas_soc + linhas_prontas, rotulos_soc + rotulos_prontas, loc="best", fontsize=8)
    # A figura e persistida com nome previamente definido no plano.
    _salvar(figura, diretorio, "inventory_under_swaps")


def _plotar_overhead(linhas: list[dict[str, object]], diretorio: Path) -> None:
    """Compara mensagens e bytes dos fluxos HBSSOP e OCPP por cenario."""

    # A lista de cenarios mantem a ordem logica da narrativa experimental.
    cenarios = ["AP_PV", "IP_PEAK", "IP_WITH_SWAPS", "INVALID_DISPATCH"]
    # A posicao numerica serve como centro para barras lado a lado.
    posicoes = list(range(len(cenarios)))
    # A largura menor que metade evita sobreposicao entre protocolos.
    largura = 0.36
    # Um indice simples recupera a linha correspondente a cada par medido.
    indice = {
        (str(linha["scenario"]), str(linha["protocol"])): linha
        for linha in linhas
    }
    # Valores HBSSOP sao lidos na mesma ordem fixa dos cenarios.
    mensagens_hb = [int(indice[(cenario, "HBSSOP")]["messages"]) for cenario in cenarios]
    # Valores OCPP representam o baseline normativo executado.
    mensagens_ocpp = [int(indice[(cenario, "OCPP 2.1")]["messages"]) for cenario in cenarios]
    # Bytes HBSSOP medem o custo textual efetivo no enlace.
    bytes_hb = [int(indice[(cenario, "HBSSOP")]["bytes_utf8"]) for cenario in cenarios]
    # Bytes OCPP medem o mesmo custo no transporte identico.
    bytes_ocpp = [int(indice[(cenario, "OCPP 2.1")]["bytes_utf8"]) for cenario in cenarios]
    # Dois paineis impedem que escalas de bytes escondam diferencas de mensagens.
    figura, (eixo_mensagens, eixo_bytes) = plt.subplots(1, 2, figsize=(10.0, 3.8))
    # As barras deslocadas para esquerda apresentam o protocolo proposto.
    eixo_mensagens.bar([p - largura / 2 for p in posicoes], mensagens_hb, largura, label="HBSSOP")
    # As barras deslocadas para direita apresentam a referencia.
    eixo_mensagens.bar([p + largura / 2 for p in posicoes], mensagens_ocpp, largura, label="OCPP 2.1")
    # O painel esquerdo responde quantos frames cada fluxo demanda.
    eixo_mensagens.set_title("Transmitted messages")
    # O rotulo vertical especifica a unidade discreta.
    eixo_mensagens.set_ylabel("Messages")
    # O eixo nominal identifica a causa de cada overhead.
    eixo_mensagens.set_xticks(posicoes, cenarios, rotation=25, ha="right")
    # A grade horizontal facilita comparacao entre barras vizinhas.
    eixo_mensagens.grid(axis="y", alpha=0.25)
    # A legenda e suficiente em apenas um painel.
    eixo_mensagens.legend(fontsize=8)
    # O painel direito repete a comparacao sobre bytes UTF-8.
    eixo_bytes.bar([p - largura / 2 for p in posicoes], bytes_hb, largura, label="HBSSOP")
    # O baseline usa os mesmos limites visuais, mas valores independentes.
    eixo_bytes.bar([p + largura / 2 for p in posicoes], bytes_ocpp, largura, label="OCPP 2.1")
    # O titulo informa que a serializacao, e nao memoria interna, esta medida.
    eixo_bytes.set_title("Compact JSON traffic")
    # Bytes UTF-8 sao a metrica de volume definida no plano.
    eixo_bytes.set_ylabel("Bytes transmitted")
    # Os mesmos rotulos tornam os dois paineis diretamente comparaveis.
    eixo_bytes.set_xticks(posicoes, cenarios, rotation=25, ha="right")
    # A grade mantem legibilidade para diferencas elevadas em swapping.
    eixo_bytes.grid(axis="y", alpha=0.25)
    # O titulo geral amarra os paineis a afirmacao protocolar do artigo.
    figura.suptitle("Protocol overhead for equivalent HBSS operations")
    # Ajustar margens reduz corte de rotulos longos na exportacao.
    figura.tight_layout()
    # O arquivo final incorpora a evidencia comparativa principal.
    _salvar(figura, diretorio, "protocol_overhead")


def gerar_figuras(
    resultados: list[ResultadoCenario],
    comparacao_protocolos: list[dict[str, object]],
    diretorio: Path,
) -> None:
    """Gera as quatro figuras obrigatorias apos concluir as simulacoes."""

    # A absorcao sob PV demonstra o caminho de carga do inversor hibrido.
    _plotar_potencia(
        _resultado_hbssop(resultados, "AP_PV"),
        diretorio,
        "power_tracking_ap",
        "Power absorption under local PV generation",
    )
    # A injecao no pico demonstra descarga e exportacao bidirecional.
    _plotar_potencia(
        _resultado_hbssop(resultados, "IP_PEAK"),
        diretorio,
        "power_tracking_ip",
        "Grid power injection by swappable batteries",
    )
    # A concorrencia com trocas evidencia a restricao especifica da HBSS.
    _plotar_inventario(_resultado_hbssop(resultados, "IP_WITH_SWAPS"), diretorio)
    # O overhead compara mensagens efetivamente transmitidas no mesmo enlace.
    _plotar_overhead(comparacao_protocolos, diretorio)
