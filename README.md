# HBSSOP: validacao simulada de uma Hybrid Battery Swapping Station

Este repositorio contem o prototipo experimental do trabalho **HBSSOP: A Communication Protocol for Hybrid Battery Swapping Stations with Grid Support Capabilities**. Ele foi criado para demonstrar, de forma reprodutivel, duas afirmacoes delimitadas:

1. Ordens HBSSOP de absorcao e injecao de potencia podem ser executadas por uma estacao de troca de baterias com inversor hibrido, respeitando `SoC`, potencia e reserva minima para clientes.
2. Para esse fluxo especializado, o HBSSOP transporta explicitamente despacho e restricao de inventario; a referencia OCPP 2.1 precisa representar a reserva minima por `customData` para executar o mesmo experimento.

O prototipo **nao** afirma que OCPP seja incapaz de operar battery swapping ou bidirecionalidade. OCPP 2.1 inclui esses recursos. A contribuicao avaliada e a especializacao do enlace entre um EMS/operador e o controlador de uma HBSS.

## Preparacao

O ambiente WSL identificado para este projeto possui Python 3.12, mas nao possui `pip` nem `ensurepip`. O bootstrap cria um ambiente local sem modificar a instalacao global:

```bash
bash scripts/bootstrap_env.sh
.venv/bin/python -m hbssop_validation.cli run-all
.venv/bin/python -m pytest
```

Antes da primeira simulacao, o comando baixa o pacote oficial **OCPP 2.1 Edition 2** e extrai somente os schemas usados pelo comparador para `.cache/ocpp21/`. Esses arquivos permanecem fora do versionamento porque pertencem a Open Charge Alliance.

O projeto desativa a captura de saida do `pytest` porque, neste ambiente WSL sobre volume Windows, o arquivo temporario da captura pode desaparecer durante o encerramento da sessao de teste.

## Arquitetura validada

```mermaid
flowchart LR
    EMS["EMS / Grid Operator"] -->|"HBSSOP: AP/IP and swap requests"| CTRL["HBSS Controller"]
    CTRL -->|"Active power setpoint"| INV["Hybrid Bidirectional Inverter"]
    PV["PV Generation"] --> INV
    INV <--> BAT["Individual Swappable Batteries"]
    INV <--> GRID["Distribution Grid"]
    CTRL -->|"Telemetry and completion"| EMS
```

A referencia OCPP executa o mesmo modelo fisico. Ela usa os fluxos `S02-S04` (`RequestBatterySwap`, `BatterySwap` e telemetria de recarga) e `Q06` (`ChargingStationExternalConstraints` com `ExternalSetpoint`) descritos no OCPP 2.1.

## Modelo fisico

O cenario principal usa 24 baterias removiveis de `3 kWh`, inversor bidirecional de `15 kW`, fotovoltaico de pico `8 kW`, carga auxiliar de `1 kW` e reserva minima de seis baterias prontas. Cada bateria possui estado e `SoC` proprios, portanto o ensaio representa uma BSS e nao somente uma bateria estacionaria agregada.

A convencao de potencia no ponto de conexao e:

```text
P_grid > 0 : energia absorvida da rede
P_grid < 0 : energia injetada na rede
P_grid = P_load + P_inverter - P_pv
```

O `SoC` de cada bateria e atualizado a cada minuto:

```text
carga:    SoC(k+1) = SoC(k) + eta_charge * P_charge * dt / C
descarga: SoC(k+1) = SoC(k) - P_discharge * dt / (eta_discharge * C)
```

Uma bateria pronta somente pode ser descarregada para suporte a rede quando permanecerem pelo menos `minimum_ready_batteries` disponiveis para trocas.

## Cenarios

| Cenario | Ordem | Objetivo |
| --- | --- | --- |
| `AP_PV` | Absorver `+8 kW` sob PV elevado | Demonstrar carga controlada e rastreamento |
| `IP_PEAK` | Injetar `-8 kW` | Demonstrar descarga e exportacao |
| `IP_WITH_SWAPS` | Injetar `-12 kW` junto a quatro trocas | Demonstrar reducao do despacho para preservar reserva |
| `INVALID_DISPATCH` | Solicitar `-40 kW` | Demonstrar rejeicao segura |

Cada cenario e repetido para HBSSOP e para o adaptador OCPP. O transporte e identico, um WebSocket local, e os bytes medidos correspondem a serializacao JSON compacta efetivamente enviada.

## Artefatos produzidos

Uma execucao cria:

```text
results/data/scenario_summary.csv
results/data/protocol_comparison.csv
results/logs/message_trace_*.jsonl
results/figures/power_tracking_ap.pdf|png
results/figures/power_tracking_ip.pdf|png
results/figures/inventory_under_swaps.pdf|png
results/figures/protocol_overhead.pdf|png
```

As figuras possuem rotulos em ingles para serem incorporadas ao artigo. O codigo e os testes sao documentados em portugues para facilitar auditoria metodologica.

## Limites cientificos

- O inversor hibrido e as baterias sao simulados; nao ha ensaio de hardware.
- O adaptador OCPP valida mensagens contra schemas oficiais, mas nao constitui certificacao OCPP.
- Autenticacao criptografica, tarifacao, seguranca e interoperabilidade comercial nao sao comparadas.
- O arquivo `configs/scenario_scaled_thesis.json` apenas escala parametros inspirados na tese de referencia; os graficos principais utilizam o cenario menor para expor claramente o comportamento protocolar.

## Fontes normativas

- [Open Charge Alliance - OCPP 2.1](https://openchargealliance.org/protocols/ocpp-protocols/ocpp-2-1/)
- [Open Charge Alliance - downloads oficiais OCPP](https://openchargealliance.org/my-oca/ocpp/)
