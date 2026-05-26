"""Transporte WebSocket local e registro das mensagens efetivamente trafegadas."""

# Asyncio coordena cliente e servidor locais sem tempo real desnecessario na simulacao.
import asyncio
# JSON Lines e produzido com a mesma serializacao usada para auditar mensagens.
import json
# Path direciona cada trace para o diretorio de resultados.
from pathlib import Path
# Awaitable e Callable tornam explicito o contrato do manipulador da estacao.
from typing import Any, Awaitable, Callable

# A API asyncio do websockets evita dependencias de servidores externos.
from websockets.asyncio.client import connect
# Serve cria um endpoint local efemero para a estacao simulada.
from websockets.asyncio.server import Server, ServerConnection, serve

# RegistroMensagem documenta direcao, tamanho e conteudo de cada transmissao.
from .models import RegistroMensagem


# O manipulador devolve pares acao/mensagem que a estacao respondera ao remetente.
Manipulador = Callable[[str, Any], Awaitable[list[tuple[str, Any]]]]
# A serializacao varia entre envelope HBSSOP e vetor OCPP-J.
Serializador = Callable[[Any], str]
# O decodificador reconstrui a mensagem recebida no endpoint oposto.
Decodificador = Callable[[str], Any]


class RegistradorTrace:
    """Acumula mensagens recebidas no fio para calcular overhead e auditoria."""

    def __init__(self, protocolo: str, cenario: str) -> None:
        """Inicia um trace vazio associado a uma unica execucao."""

        # O nome do protocolo identifica a serie que aparecera na comparacao.
        self.protocolo = protocolo
        # O cenario diferencia fluxos AP, IP, concorrencia e rejeicao.
        self.cenario = cenario
        # A lista preserva ordem temporal das mensagens realmente transmitidas.
        self.registros: list[RegistroMensagem] = []

    def registrar(self, direcao: str, acao: str, mensagem: Any, bruto: str) -> None:
        """Registra uma mensagem apos envio bem sucedido no WebSocket."""

        # Codificar em UTF-8 mede exatamente os bytes relevantes do JSON transmitido.
        tamanho = len(bruto.encode("utf-8"))
        # O registro une dado qualitativo e quantitativo para tabelas e inspecao manual.
        registro = RegistroMensagem(
            protocol=self.protocolo,
            scenario=self.cenario,
            direction=direcao,
            action=acao,
            bytes_utf8=tamanho,
            message=mensagem,
        )
        # Acrescentar na ordem de envio permite reconstruir o fluxo protocolar.
        self.registros.append(registro)

    def escrever_jsonl(self, arquivo: Path) -> None:
        """Persiste o trace completo em JSON Lines para auditoria do experimento."""

        # O diretorio e criado porque resultados sao regenerados em uma instalacao limpa.
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        # UTF-8 e escolhido para manter nomes e campos de forma portavel.
        with arquivo.open("w", encoding="utf-8") as fluxo:
            # Cada linha corresponde a uma mensagem individual transmitida.
            for registro in self.registros:
                # A serializacao legivel do log nao afeta a metrica ja capturada no envio.
                linha = json.dumps(registro.como_dict(), ensure_ascii=True, sort_keys=True)
                # O caractere de quebra torna o arquivo compativel com ferramentas JSONL.
                fluxo.write(linha + "\n")


class CanalWebSocketLocal:
    """Canal duplex que exerce mensagens reais entre EMS e estacao em loopback."""

    def __init__(
        self,
        protocolo: str,
        cenario: str,
        serializador: Serializador,
        decodificador: Decodificador,
        manipulador: Manipulador,
        registrador: RegistradorTrace,
    ) -> None:
        """Configura codec, aplicacao receptora e trace antes de abrir o socket."""

        # O protocolo e usado apenas para descricao; a forma de fio vem do codec.
        self.protocolo = protocolo
        # O cenario e mantido para mensagens de erro interpretaveis durante testes.
        self.cenario = cenario
        # Serializar antes do envio e indispensavel para calcular bytes reais.
        self.serializador = serializador
        # Decodificar depois da recepcao simula a fronteira da aplicacao.
        self.decodificador = decodificador
        # O manipulador representa o controlador instalado na estacao.
        self.manipulador = manipulador
        # O registrador recebe somente pacotes que atravessaram o WebSocket.
        self.registrador = registrador
        # O servidor sera preenchido durante entrada no contexto assincrono.
        self.servidor: Server | None = None
        # O socket do servidor permite publicar telemetria espontanea da estacao.
        self.socket_estacao: ServerConnection | None = None
        # O socket do cliente representa EMS ou CSMS no experimento.
        self.socket_ems: Any | None = None
        # O evento garante que ambas as extremidades estejam conectadas antes do uso.
        self.conectado = asyncio.Event()

    async def __aenter__(self) -> "CanalWebSocketLocal":
        """Abre servidor local em porta livre e conecta o cliente experimental."""

        # O servidor escolhe porta livre para evitar dependencia do ambiente do leitor.
        self.servidor = await serve(self._receber_na_estacao, "127.0.0.1", 0)
        # O socket criado pelo sistema operacional revela a porta efetivamente usada.
        porta = self.servidor.sockets[0].getsockname()[1]
        # O EMS abre o mesmo tipo de enlace para HBSSOP e OCPP.
        self.socket_ems = await connect(f"ws://127.0.0.1:{porta}")
        # Aguardar o handler evita publicar telemetria antes de existir receptor.
        await self.conectado.wait()
        # O proprio canal e retornado para os cenarios transmitirem mensagens.
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        """Fecha ambas as pontas para que testes nao deixem tarefas pendentes."""

        # O cliente e encerrado primeiro para finalizar o iterador do servidor.
        if self.socket_ems is not None:
            # Fechar de forma assincrona conclui corretamente o handshake WebSocket.
            await self.socket_ems.close()
        # O servidor precisa parar de aceitar conexoes ao final de cada cenario.
        if self.servidor is not None:
            # close inicia o encerramento sem descartar frames ja entregues.
            self.servidor.close()
            # wait_closed impede que uma execucao termine com tarefas ativas.
            await self.servidor.wait_closed()

    async def _receber_na_estacao(self, websocket: ServerConnection) -> None:
        """Recebe comandos do EMS e envia respostas produzidas pelo controlador."""

        # Guardar a conexao habilita telemetria iniciada pela estacao no mesmo canal.
        self.socket_estacao = websocket
        # Liberar o cliente informa que a sessao duplex esta pronta.
        self.conectado.set()
        # Cada frame recebido representa uma mensagem tecnica completa do experimento.
        async for bruto in websocket:
            # O protocolo opera apenas sobre texto JSON; bytes nao sao emitidos neste prototipo.
            texto = str(bruto)
            # A desserializacao ocorre no lado receptor, como ocorreria em uma estacao real.
            mensagem = self.decodificador(texto)
            # Respostas OCPP CALLRESULT enviadas pelo EMS nao acionam nova decisao fisica.
            if isinstance(mensagem, list) and mensagem and mensagem[0] == 3:
                # A acao ja e fornecida pelo metodo que envia essa confirmacao.
                continue
            # A acao do envelope HBSSOP ou do CALL OCPP identifica a operacao recebida.
            acao = mensagem["action"] if isinstance(mensagem, dict) else mensagem[2]
            # O registro ocorre na recepcao do comando, portanto ele atravessou o enlace.
            self.registrador.registrar("EMS->STATION", acao, mensagem, texto)
            # O controlador interpreta a mensagem e devolve zero ou mais respostas.
            respostas = await self.manipulador(acao, mensagem)
            # Cada resposta e transmitida antes de a proxima ordem ser tratada.
            for acao_resposta, resposta in respostas:
                # O codec do protocolo define a representacao efetivamente medida.
                bruto_resposta = self.serializador(resposta)
                # O envio ocorre pelo mesmo socket bidirecional recebido pela estacao.
                await websocket.send(bruto_resposta)
                # Registrar apos enviar torna a metrica correspondente ao frame emitido.
                self.registrador.registrar(
                    "STATION->EMS",
                    acao_resposta,
                    resposta,
                    bruto_resposta,
                )

    async def solicitar(self, acao: str, mensagem: Any) -> Any:
        """Envia comando EMS-estacao e aguarda sua unica resposta imediata."""

        # O socket necessariamente foi conectado pelo contexto assincrono.
        if self.socket_ems is None:
            # Erro de uso impede que uma mensagem seja contada sem transmissao real.
            raise RuntimeError("Canal WebSocket ainda nao conectado")
        # A forma compacta e identica a contabilizada pela estacao na recepcao.
        bruto = self.serializador(mensagem)
        # Enviar o comando representa a chegada efetiva de uma ordem ao controlador.
        await self.socket_ems.send(bruto)
        # A resposta imediata confirma aceite, reducao ou rejeicao.
        bruto_resposta = await self.socket_ems.recv()
        # O cliente interpreta a resposta para o cenario continuar sua execucao.
        return self.decodificador(str(bruto_resposta))

    async def publicar_estacao(self, acao: str, mensagem: Any) -> None:
        """Envia telemetria ou chamada iniciada pela estacao ao EMS/CSMS."""

        # Publicacao requer que o handler servidor tenha recebido sua conexao.
        if self.socket_estacao is None or self.socket_ems is None:
            # O erro protege contra traces artificiais sem socket ativo.
            raise RuntimeError("Canal WebSocket ainda nao conectado")
        # Serializar aqui mede exatamente a telemetria que chega ao controlador externo.
        bruto = self.serializador(mensagem)
        # A estacao emite o frame na direcao inversa aos comandos de despacho.
        await self.socket_estacao.send(bruto)
        # Receber no EMS garante que o frame foi transportado antes de registra-lo.
        recebido = await self.socket_ems.recv()
        # O conteudo recebido e decodificado para detectar erros de transporte nos testes.
        decodificado = self.decodificador(str(recebido))
        # O trace registra a forma decodificada que efetivamente alcancou o EMS.
        self.registrador.registrar("STATION->EMS", acao, decodificado, bruto)

    async def confirmar_ao_servidor(self, mensagem: Any) -> None:
        """Envia CALLRESULT OCPP sem exigir outra resposta, completando um fluxo oficial."""

        # Confirmacoes so sao usadas depois que o canal ja publicou uma chamada da estacao.
        if self.socket_ems is None:
            # Sem socket, uma resposta OCPP nao teria destinatario real.
            raise RuntimeError("Canal WebSocket ainda nao conectado")
        # A resposta usa o mesmo codec compacto das demais mensagens de referencia.
        bruto = self.serializador(mensagem)
        # O EMS/CSMS confirma recebimento da chamada enviada pela estacao.
        await self.socket_ems.send(bruto)
        # A confirmacao conta no overhead mesmo sem acionar regra energetica.
        self.registrador.registrar("EMS->STATION", "CallResult", mensagem, bruto)
        # Ceder controle permite ao handler consumir a confirmacao antes do encerramento.
        await asyncio.sleep(0)
