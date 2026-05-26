"""Calculo e persistencia das metricas quantitativas do artigo."""

# CSV oferece saidas simples de importar em planilhas ou no editor do artigo.
import csv
# Path cria diretorios de resultados sem depender do shell.
from pathlib import Path

# ResultadoCenario e RegistroMensagem carregam amostras e trafego medido.
from .models import RegistroMensagem, ResultadoCenario


def calcular_resumo_cenario(resultado: ResultadoCenario, passo_segundos: int) -> dict[str, object]:
    """Calcula energia, erro de rastreamento e invariantes de um cenario."""

    # A duracao em horas transforma potencia amostrada em energia por soma discreta.
    passo_horas = passo_segundos / 3600.0
    # Importacao contabiliza somente potencias positivas observadas na rede.
    energia_importada = sum(
        max(0.0, amostra.measured_grid_power_kw) * passo_horas
        for amostra in resultado.samples
    )
    # Exportacao contabiliza modulo das potencias negativas observadas na rede.
    energia_exportada = sum(
        max(0.0, -amostra.measured_grid_power_kw) * passo_horas
        for amostra in resultado.samples
    )
    # Cada erro e normalizado pelo alvo vigente, inclusive depois de uma reducao segura.
    erros = [
        abs(amostra.measured_grid_power_kw - amostra.target_grid_power_kw)
        / max(abs(amostra.target_grid_power_kw), 1e-9)
        * 100.0
        for amostra in resultado.samples
    ]
    # Uma ordem rejeitada pode nao produzir amostras; nesse caso erro e zero por definicao.
    erro_medio = sum(erros) / len(erros) if erros else 0.0
    # O dicionario contem exatamente as colunas persistidas e citaveis no artigo.
    return {
        "scenario": resultado.scenario,
        "protocol": resultado.protocol,
        "dispatch_status": resultado.dispatch_status,
        "energy_imported_kwh": round(energia_importada, 6),
        "energy_exported_kwh": round(energia_exportada, 6),
        "mean_tracking_error_pct": round(erro_medio, 6),
        "accepted_swaps": resultado.accepted_swaps,
        "rejected_swaps": resultado.rejected_swaps,
        "soc_violations": resultado.soc_violations,
        "reserve_violations": resultado.reserve_violations,
        "final_ready_batteries": (
            resultado.samples[-1].ready_batteries if resultado.samples else ""
        ),
    }


def resumir_protocolo(registros: list[RegistroMensagem]) -> list[dict[str, object]]:
    """Agrupa quantidade de mensagens e bytes por protocolo e cenario."""

    # O acumulador usa tupla protocolo/cenario como chave da tabela comparativa.
    acumulado: dict[tuple[str, str], dict[str, object]] = {}
    # Cada frame atravessado participa uma unica vez da soma de overhead.
    for registro in registros:
        # A chave separa as barras que serao apresentadas no grafico.
        chave = (registro.protocol, registro.scenario)
        # A primeira mensagem inicializa contadores e a informacao de extensao.
        if chave not in acumulado:
            # OCPP exige customData para a restricao de reserva; HBSSOP possui campo nativo.
            acumulado[chave] = {
                "protocol": registro.protocol,
                "scenario": registro.scenario,
                "messages": 0,
                "bytes_utf8": 0,
                "inventory_constraint_representation": (
                    "customData extension" if registro.protocol == "OCPP 2.1" else "native field"
                ),
            }
        # Cada registro e uma mensagem emitida em alguma direcao do WebSocket.
        acumulado[chave]["messages"] = int(acumulado[chave]["messages"]) + 1
        # Bytes sao somados na serializacao compacta efetivamente transmitida.
        acumulado[chave]["bytes_utf8"] = int(acumulado[chave]["bytes_utf8"]) + registro.bytes_utf8
    # Ordenar por cenario e protocolo deixa CSV e grafico reproduziveis.
    return sorted(acumulado.values(), key=lambda linha: (str(linha["scenario"]), str(linha["protocol"])))


def escrever_csv(arquivo: Path, linhas: list[dict[str, object]]) -> None:
    """Escreve uma tabela somente quando existem linhas experimentais."""

    # Nao ha tabela cientifica valida sem ao menos uma execucao.
    if not linhas:
        # ValueError falha cedo se o pipeline for chamado sem cenarios.
        raise ValueError("Nao ha linhas para escrever no CSV")
    # O diretorio de dados e criado durante uma execucao em ambiente limpo.
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    # As colunas seguem a primeira linha porque todas sao construidas pelas mesmas funcoes.
    colunas = list(linhas[0].keys())
    # newline vazio evita linhas duplicadas ao abrir o CSV em sistemas diferentes.
    with arquivo.open("w", encoding="utf-8", newline="") as fluxo:
        # DictWriter preserva nomes explicitos em vez de depender de ordem posicional.
        escritor = csv.DictWriter(fluxo, fieldnames=colunas)
        # O cabecalho torna cada arquivo interpretavel sem consultar o codigo.
        escritor.writeheader()
        # As linhas representam execucoes finais, nao amostras intermediarias.
        escritor.writerows(linhas)

