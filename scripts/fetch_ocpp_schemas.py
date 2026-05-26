"""Baixa apenas os schemas OCPP 2.1 necessarios para a validacao local."""

# Sys permite incluir src no caminho quando o pacote ainda nao foi instalado.
import sys
# Path calcula a raiz relativa ao script invocado pelo pesquisador.
from pathlib import Path

# A raiz aponta para a pasta que contem src e o cache ignorado pelo Git.
RAIZ = Path(__file__).resolve().parents[1]
# Inserir src permite executar este script antes do bootstrap editavel.
sys.path.insert(0, str(RAIZ / "src"))

# A funcao importada preserva a logica unica de download e extracao seletiva.
from hbssop_validation.ocpp_reference import garantir_schemas_ocpp  # noqa: E402


def main() -> None:
    """Materializa o cache local e informa sua localizacao."""

    # O download so ocorre se algum schema exigido ainda estiver ausente.
    diretorio = garantir_schemas_ocpp()
    # O caminho impresso permite inspecionar os documentos oficiais extraidos.
    print(f"Schemas OCPP 2.1 disponiveis em: {diretorio}")


# O script e executavel diretamente durante preparacao do experimento.
if __name__ == "__main__":
    # A funcao principal mantem importacao livre de efeitos colaterais.
    main()

