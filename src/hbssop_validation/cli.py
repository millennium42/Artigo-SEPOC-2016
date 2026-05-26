"""Interface de linha de comando para executar e validar todo o experimento."""

# Argparse fornece comando reproduzivel sem depender de notebook interativo.
import argparse
# Path resolve configuracoes e diretorios informados pelo pesquisador.
from pathlib import Path

# A configuracao principal ou escalada e carregada por funcao tipada.
from .config import CONFIG_PADRAO, RAIZ_PROJETO, carregar_configuracao
# As tabelas quantitativas sao geradas apos as execucoes em ambos os protocolos.
from .metrics import calcular_resumo_cenario, escrever_csv, resumir_protocolo
# O adaptador baixa schemas oficiais antes da primeira validacao OCPP.
from .ocpp_reference import garantir_schemas_ocpp
# As figuras sao derivadas exatamente das amostras e contagens persistidas.
from .plotting import gerar_figuras
# A funcao sincrona encapsula o loop WebSocket dos quatro cenarios.
from .scenarios import executar_todos_os_cenarios_sincrono


# Resultados permanecem em pasta regeneravel, mas acessivel para o artigo.
RESULTADOS_PADRAO = RAIZ_PROJETO / "results"


def _validar_criterios(linhas: list[dict[str, object]]) -> None:
    """Falha a execucao caso os invariantes cientificos definidos sejam violados."""

    # Cada linha representa um protocolo sob um cenario completo.
    for linha in linhas:
        # Cenarios executados devem preservar limites de estado de carga.
        if int(linha["soc_violations"]) != 0:
            # A excecao impede publicar graficos que escondam uma violacao fisica.
            raise RuntimeError(f"Violacao de SoC encontrada: {linha}")
        # Nenhum protocolo pode conquistar potencia sacrificando a reserva de swap.
        if int(linha["reserve_violations"]) != 0:
            # A excecao materializa a principal regra de seguranca da HBSS.
            raise RuntimeError(f"Violacao de reserva encontrada: {linha}")
        # Somente ordens executadas possuem rastreamento significativo para avaliar.
        if linha["dispatch_status"] != "REJECTED" and float(linha["mean_tracking_error_pct"]) > 5.0:
            # Um erro elevado contradiria a aplicacao funcional reivindicada.
            raise RuntimeError(f"Erro de rastreamento acima de 5%: {linha}")


def executar_validacao(config_path: Path, resultados_dir: Path) -> None:
    """Executa modelos, protocolos, metricas, figuras e verificacoes finais."""

    # A configuracao sera aplicada igualmente ao percurso HBSSOP e ao OCPP.
    config = carregar_configuracao(config_path)
    # O diretorio de dados guarda tabelas prontas para analise estatistica.
    diretorio_dados = resultados_dir / "data"
    # O diretorio de logs preserva cada mensagem enviada no enlace.
    diretorio_logs = resultados_dir / "logs"
    # O diretorio de figuras oferece PDF para artigo e PNG para inspecao.
    diretorio_figuras = resultados_dir / "figures"
    # Baixar schemas antes de iniciar evita interromper uma serie no meio da execucao.
    garantir_schemas_ocpp()
    # A simulacao executa todos os cenarios com sockets locais reais.
    resultados, registros = executar_todos_os_cenarios_sincrono(config, diretorio_logs)
    # Cada resultado fisico e reduzido a uma linha citavel na secao de resultados.
    linhas_cenarios = [
        calcular_resumo_cenario(resultado, config.simulation.step_seconds)
        for resultado in resultados
    ]
    # Os traces reais sao agrupados por protocolo e situacao experimental.
    linhas_protocolos = resumir_protocolo(registros)
    # Validar antes de escrever figuras impede consolidar evidencia inconsistente.
    _validar_criterios(linhas_cenarios)
    # O CSV operacional relata energia, erro, trocas e invariantes.
    escrever_csv(diretorio_dados / "scenario_summary.csv", linhas_cenarios)
    # O CSV protocolar relata mensagens, bytes e necessidade de extensao.
    escrever_csv(diretorio_dados / "protocol_comparison.csv", linhas_protocolos)
    # As quatro figuras sao produzidas das mesmas estruturas persistidas nos CSVs.
    gerar_figuras(resultados, linhas_protocolos, diretorio_figuras)
    # A saida textual permite confirmar rapidamente onde estao os artefatos.
    print(f"Validacao concluida: {resultados_dir}")
    # O resumo curto registra quantas execucoes participaram da tabela.
    print(f"Cenarios/protocolos avaliados: {len(linhas_cenarios)}")
    # O resumo curto registra quantos frames fundamentam o overhead.
    print(f"Mensagens transmitidas: {len(registros)}")


def construir_parser() -> argparse.ArgumentParser:
    """Monta os argumentos publicos aceitos pela ferramenta experimental."""

    # A descricao informa a finalidade sem esconder que se trata de simulacao.
    parser = argparse.ArgumentParser(description="Executa a validacao simulada do HBSSOP.")
    # Subcomandos permitem acrescentar rotinas futuras sem mudar o comando publicado.
    subcomandos = parser.add_subparsers(dest="command", required=True)
    # run-all e o unico comando necessario para regenerar toda a evidencia.
    executar = subcomandos.add_parser("run-all", help="Executa cenarios, tabelas e figuras.")
    # Um cenario alternativo possibilita escala da tese sem editar o prototipo.
    executar.add_argument(
        "--config",
        type=Path,
        default=CONFIG_PADRAO,
        help="Arquivo JSON de configuracao do experimento.",
    )
    # Um destino alternativo ajuda testes e repeticoes sem sobrescrever resultados principais.
    executar.add_argument(
        "--results-dir",
        type=Path,
        default=RESULTADOS_PADRAO,
        help="Diretorio de saida para CSVs, traces e figuras.",
    )
    # O parser concluido sera reutilizado pela funcao main.
    return parser


def main() -> None:
    """Processa argumentos e despacha a execucao solicitada."""

    # O parser centraliza valores padrao documentados no README.
    parser = construir_parser()
    # Os argumentos sao avaliados apenas quando o modulo roda como programa.
    argumentos = parser.parse_args()
    # O comando publicado executa o pipeline integral de validacao.
    if argumentos.command == "run-all":
        # Caminhos informados sao repassados sem mutacao de seus arquivos de entrada.
        executar_validacao(argumentos.config, argumentos.results_dir)


# Esta condicao permite usar tanto `python -m` quanto importacao em testes.
if __name__ == "__main__":
    # A CLI e iniciada apenas quando solicitada explicitamente pelo pesquisador.
    main()

