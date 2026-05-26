"""Executa todos os experimentos mesmo antes de instalar o pacote em modo editavel."""

# Sys permite disponibilizar o pacote local a partir da arvore src.
import sys
# Path calcula caminhos independentes do diretorio atual do terminal.
from pathlib import Path

# A raiz do repositorio contem configuracoes e pasta padrao de resultados.
RAIZ = Path(__file__).resolve().parents[1]
# O pacote pode ser importado diretamente depois que dependencias forem instaladas.
sys.path.insert(0, str(RAIZ / "src"))

# A funcao publica concentra validacao, CSVs e figuras no mesmo percurso da CLI.
from hbssop_validation.cli import executar_validacao  # noqa: E402


def main() -> None:
    """Executa a configuracao principal e grava os resultados padrao."""

    # O arquivo principal e pequeno e foi desenhado para compor as figuras publicadas.
    config = RAIZ / "configs" / "scenario_default.json"
    # A pasta results armazena somente artefatos regeneraveis da execucao.
    resultados = RAIZ / "results"
    # A mesma funcao usada pela CLI impede divergencia entre modos de execucao.
    executar_validacao(config, resultados)


# O wrapper oferece uma chamada direta conveniente a partir da raiz.
if __name__ == "__main__":
    # Iniciar o pipeline produz todos os CSVs, traces e graficos definidos.
    main()

