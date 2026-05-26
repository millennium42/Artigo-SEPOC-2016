"""Teste de aceitacao que executa sockets, tabelas e figuras do artigo."""

# CSV le as tabelas produzidas sem introduzir dependencia tabular adicional.
import csv
# Path ajuda a conferir todos os artefatos no diretorio temporario de teste.
from pathlib import Path

# O comando interno e o mesmo percurso exposto pela CLI documentada.
from hbssop_validation.cli import executar_validacao
# A configuracao padrao e a base declarada para as figuras principais.
from hbssop_validation.config import CONFIG_PADRAO


def test_pipeline_completo_produz_evidencias_sem_violacoes(tmp_path: Path) -> None:
    """Confirma que uma execucao unica satisfaz os criterios de aceitacao."""

    # O destino temporario impede que o teste dependa de resultados anteriores.
    destino = tmp_path / "results"
    # A execucao inclui download/cache de schemas, WebSockets, CSVs e figuras.
    executar_validacao(CONFIG_PADRAO, destino)
    # A tabela de cenarios e a fonte numerica das conclusoes funcionais.
    resumo_path = destino / "data" / "scenario_summary.csv"
    # A tabela de protocolo e a fonte do grafico de overhead.
    comparacao_path = destino / "data" / "protocol_comparison.csv"
    # Ambos os arquivos devem existir apos a chamada unica publicada.
    assert resumo_path.exists()
    # A comparacao deve existir para fundamentar HBSSOP versus OCPP.
    assert comparacao_path.exists()
    # Abrir o resumo permite conferir invariantes em todas as execucoes.
    with resumo_path.open("r", encoding="utf-8", newline="") as fluxo:
        # Cada linha combina um dos quatro cenarios com um protocolo.
        linhas = list(csv.DictReader(fluxo))
    # Quatro cenarios vezes dois protocolos devem ser avaliados.
    assert len(linhas) == 8
    # A prova fisica requer zero violacao de SoC em todos os percursos.
    assert all(int(linha["soc_violations"]) == 0 for linha in linhas)
    # A prova de swapping requer zero violacao da reserva minima.
    assert all(int(linha["reserve_violations"]) == 0 for linha in linhas)
    # A concorrencia deve reduzir o servico, expondo a restricao no resultado.
    assert any(
        linha["scenario"] == "IP_WITH_SWAPS"
        and linha["protocol"] == "HBSSOP"
        and linha["dispatch_status"] == "DERATED"
        for linha in linhas
    )
    # Cada figura planejada deve ser gerada em vetor e raster.
    for nome in (
        "power_tracking_ap",
        "power_tracking_ip",
        "inventory_under_swaps",
        "protocol_overhead",
    ):
        # PDF e a forma preferida para publicacao no artigo.
        assert (destino / "figures" / f"{nome}.pdf").exists()
        # PNG facilita a inspecao imediata das evidencias produzidas.
        assert (destino / "figures" / f"{nome}.png").exists()
    # Cada cenario/protocolo deve manter trace de mensagens transmitidas.
    assert len(list((destino / "logs").glob("message_trace_*.jsonl"))) == 8
