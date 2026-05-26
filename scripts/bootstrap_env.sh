#!/usr/bin/env bash
# Este script prepara um ambiente isolado para tornar os experimentos reproduziveis.
set -euo pipefail

# O diretorio raiz e calculado a partir da localizacao deste script para funcionar em qualquer terminal.
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# O ambiente virtual permanece dentro do projeto e e ignorado pelo Git.
VENV_DIR="${ROOT_DIR}/.venv"
# O instalador oficial temporario e usado porque o Python deste ambiente nao inclui ensurepip.
GET_PIP_FILE="${VENV_DIR}/get-pip.py"

# Um ambiente sem pip pode ser criado mesmo em instalacoes Debian/WSL sem o pacote python3-venv completo.
python3 -m venv --without-pip "${VENV_DIR}"
# O script publicado pelo projeto PyPA instala pip somente dentro do ambiente recem-criado.
curl -fsSL "https://bootstrap.pypa.io/get-pip.py" -o "${GET_PIP_FILE}"
# O interpretador isolado executa o bootstrap, sem modificar os pacotes globais do sistema.
"${VENV_DIR}/bin/python" "${GET_PIP_FILE}"
# O instalador temporario deixa de ser necessario apos o bootstrap.
rm -f "${GET_PIP_FILE}"
# O pacote autoral e suas dependencias de teste sao instalados em modo editavel para desenvolvimento.
"${VENV_DIR}/bin/python" -m pip install -e "${ROOT_DIR}[dev]"

# A mensagem final registra os comandos exatos que reproduzem validacao e testes.
printf 'Ambiente pronto. Execute:\n  %s/bin/python -m hbssop_validation.cli run-all\n  %s/bin/python -m pytest\n' "${VENV_DIR}" "${VENV_DIR}"

