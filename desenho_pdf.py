"""Olha o desenho de um campo do PDF e diz se ele mostra algo além da moldura.

Um número pode ser desenhado com traços ou retângulos, sem nenhuma letra, e aí
não há texto para ler. A ideia para descobrir: o fundo e a borda de um campo só
têm linhas na beirada dele, e elas vão de uma ponta à outra. Se tudo o que foi
pintado é assim, o meio tem uma cor só, e não há nada escondido ali.

Na dúvida, a resposta é sempre "mostra": melhor um aviso a mais do que um a menos.
"""

import math
import re
from dataclasses import dataclass, replace

from pypdf.errors import PyPdfError
from pypdf.generic import ByteStringObject, ContentStream, TextStringObject

# Os comandos do PDF têm nomes curtos. Estes são os que importam aqui.
MOSTRA_IMAGEM = {b"Do", b"sh", b"INLINE IMAGE"}
MOSTRA_TEXTO = {b"Tj", b"TJ", b"'", b'"'}
PREENCHE = {b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*"}
CONTORNA = {b"S", b"s", b"B", b"B*", b"b", b"b*"}
FECHA = PREENCHE | {b"s"}  # ligam a ponta final à inicial
COR_DO_FUNDO = {b"g", b"rg", b"k", b"sc", b"scn", b"cs"}
# Cor do traço, tipo de letra, começo e fim de um trecho: não mudam a forma do
# que é pintado.
SEM_EFEITO = set(
    b"G RG K SC SCN CS J j i ri BT ET Tf Td TD Tm T* TL Tc Tw Tz Ts Tr "
    b"BMC BDC EMC MP DP".split()
)
GROSSURA_MAXIMA = 3  # em pontos; um traço mais grosso já pode formar uma figura
TRACEJADO_MAXIMO = 6  # em pontos; mais que isso, pode sobrar um pedaço só
MARCA_MAXIMA = 40  # em pontos; uma caixa de marcar costuma ter de 8 a 20
PEDACOS = 64  # em quantos pontos cada linha é conferida
# Em uma fonte, uma letra só que vale por várias: <00320025> quer dizer "2%".
VALE_POR_VARIAS = re.compile(rb"<\s*(?:[0-9A-Fa-f]\s*){5,}>")
# O que pode dar errado em um desenho malfeito.
ERROS = (
    *(PyPdfError, IndexError, KeyError, AttributeError, TypeError),
    *(ValueError, ZeroDivisionError, OverflowError),
)


@dataclass(frozen=True)
class Caneta:
    """Como o PDF está pintando neste momento."""

    matriz: tuple = (1, 0, 0, 1, 0, 0)  # posição e tamanho
    grossura: float = 1
    tracejado: float = 0  # o maior pedaço ou intervalo; zero é linha cheia
    escura: bool = True  # a cor do preenchimento
    estranha: bool = False  # usa algo que este programa não conhece


def pegar(dicionario, chave, padrao=None):
    """Como .get(), mas segue a referência quando o valor está em outro lugar
    do PDF. Com .get(), viria só o endereço, e não o valor."""
    return dicionario[chave] if chave in dicionario else padrao


def desenha_algo(desenho, lugar, contar_letras=True, caixa_de_marcar=False):
    """Diz se o desenho mostra algo além do fundo e da borda do campo.

    "lugar" é onde o campo fica na folha: esquerda, baixo, direita e alto.
    """
    try:
        caneta, caixa = _por_na_folha(desenho, lugar)
        comandos = ContentStream(desenho, None).operations
        return _procurar_algo(comandos, caneta, caixa, contar_letras, caixa_de_marcar)
    except ERROS:
        return True  # desenho malfeito: não dá para saber o que ele mostra


def parece_marca(desenho, lugar):
    """Um X ou um ✓ é pequeno, quase quadrado, sem imagem e com uma letra só."""
    try:
        x1, y1, x2, y2 = map(float, lugar)
        menor, maior = sorted((abs(x2 - x1), abs(y2 - y1)))
        if maior > MARCA_MAXIMA or maior > 1.5 * menor:
            return False
        comandos = ContentStream(desenho, None).operations
        letras = sum(len(b"".join(_textos(v))) for v, c in comandos if c in MOSTRA_TEXTO)
        return letras <= 1 and not any(c in MOSTRA_IMAGEM for _, c in comandos)
    except ERROS:
        return False


def tem_letra_escondida(desenho, lido):
    """Diz se a folha mostra mais letras do que as que deu para ler.

    Nas fontes comuns, um espaço é sempre vazio. Já uma fonte que vem dentro do
    PDF pode desenhar um número e dizer ao leitor que aquilo é um espaço.
    """
    try:
        recursos = pegar(desenho, "/Resources", {})
        fontes, ajustes = pegar(recursos, "/Font", {}), pegar(recursos, "/ExtGState", {})
        fonte, guardadas, conferidas = None, [], set()
        letras, desconfia = 0, False
        for valores, comando in ContentStream(desenho, None).operations:
            if comando == b"q":
                guardadas.append(fonte)
            elif comando == b"Q":
                fonte = guardadas.pop()
            elif comando == b"Tf":
                fonte = pegar(fontes, valores[0])
                if fonte and valores[0] not in conferidas:
                    if not _da_para_contar(fonte):
                        return True
                    conferidas.add(valores[0])
            elif comando == b"gs" and "/Font" in ajustes[valores[0]]:
                return True  # troca de fonte por um caminho que quase ninguém usa
            elif comando in MOSTRA_TEXTO:
                quantas = len(b"".join(_textos(valores)))
                if fonte and fonte["/Subtype"] == "/Type0":
                    quantas /= 2  # nestas fontes, cada letra ocupa dois lugares
                letras += quantas
                desconfia = desconfia or (quantas > 0 and not _eh_comum(fonte))
        return desconfia and letras > len(lido)
    except ERROS:
        return True


def _da_para_contar(fonte):
    """Em algumas fontes, a quantidade de letras guardadas não diz quantas aparecem."""
    tipo = fonte["/Subtype"]
    if tipo == "/Type3":  # cada letra é um desenho livre
        return False
    if tipo == "/Type0" and pegar(fonte, "/Encoding") not in ("/Identity-H", "/Identity-V"):
        return False
    traducao = pegar(fonte, "/ToUnicode")
    return traducao is None or not VALE_POR_VARIAS.search(traducao.get_data())


def _eh_comum(fonte):
    """Uma fonte comum já está no computador e não muda o sentido das letras."""
    if not fonte or fonte["/Subtype"] not in ("/Type1", "/TrueType"):
        return False
    detalhes = pegar(fonte, "/FontDescriptor", {})
    vem_no_pdf = any(chave.startswith("/FontFile") for chave in detalhes)
    return not vem_no_pdf and "/ToUnicode" not in fonte


def _por_na_folha(desenho, lugar):
    """O PDF estica o desenho até ele caber no lugar do campo na folha. Esta
    função faz a mesma conta, para tudo ser medido do tamanho que aparece."""
    x1, y1, x2, y2 = map(float, pegar(desenho, "/BBox") or [0] * 4)
    esquerda, baixo, direita, alto = map(float, lugar or [0] * 4)
    esquerda, direita = sorted((esquerda, direita))
    baixo, alto = sorted((baixo, alto))

    matriz = tuple(map(float, pegar(desenho, "/Matrix") or Caneta.matriz))
    cantos = [_mover(canto, matriz) for canto in ((x1, y1), (x2, y1), (x2, y2), (x1, y2))]
    xs, ys = zip(*cantos)
    largura, altura = max(xs) - min(xs), max(ys) - min(ys)
    if not (largura and altura and direita > esquerda and alto > baixo):
        return Caneta(), None  # sem tamanho: só está certo se nada for pintado

    vezes_x, vezes_y = (direita - esquerda) / largura, (alto - baixo) / altura
    encaixe = (vezes_x, 0, 0, vezes_y, esquerda - min(xs) * vezes_x, baixo - min(ys) * vezes_y)
    return Caneta(matriz=_combinar(matriz, encaixe)), (esquerda, baixo, direita, alto)


def _procurar_algo(comandos, caneta, caixa, contar_letras, caixa_de_marcar):
    guardadas = []
    linhas = []  # o que já foi traçado e ainda não foi pintado
    lados = set()  # as partes da moldura que já foram pintadas
    recorte = False
    passa_pelo_meio = None  # só dá para saber depois da primeira forma pintada
    meio_escuro = False

    for valores, comando in comandos:
        if comando in MOSTRA_IMAGEM:
            return True
        if comando in MOSTRA_TEXTO:
            if contar_letras and any(_textos(valores)):
                return True
        elif comando == b"q":
            guardadas.append(caneta)
        elif comando == b"Q":
            caneta = guardadas.pop()
        elif comando in (b"W", b"W*"):
            recorte = True
        elif comando in PREENCHE | CONTORNA | {b"n"}:  # "n" termina sem pintar
            if comando in FECHA or recorte:
                linhas = [linha + _reta(linha[-1], linha[0]) for linha in linhas]
            pontos = [ponto for linha in linhas for ponto in linha]
            if comando != b"n":
                if caneta.estranha:
                    return True
                if comando in CONTORNA and _traco_forma_figura(caneta, linhas, caixa):
                    return True
                if not caixa_de_marcar:
                    lados.update(_achar_lado(linha, caixa) for linha in linhas)
                    if None in lados:
                        return True
                if passa_pelo_meio is None:
                    passa_pelo_meio = _achar_moldura(pontos, caixa, caixa_de_marcar)
                if any(passa_pelo_meio(*ponto) for ponto in pontos):
                    return True
                centro = (caixa[0] + caixa[2]) / 2, (caixa[1] + caixa[3]) / 2
                if comando in PREENCHE and any(_cerca(linha, *centro) for linha in linhas):
                    meio_escuro = caneta.escura
            if recorte:
                # Se tiver outra forma, vale para tudo o que for pintado depois.
                no_meio = _achar_moldura(pontos, caixa, caixa_de_marcar=False)
                inteiro = all(_achar_lado(linha, caixa) == "deitada" for linha in linhas)
                if not inteiro or any(no_meio(*ponto) for ponto in pontos):
                    caneta = replace(caneta, estranha=True)
            linhas, recorte = [], False
        elif not _tracar(linhas, comando, valores, caneta.matriz):
            caneta = _mudar(caneta, comando, valores)

    # Um lado em pé sem o outro não é moldura: pode ser o 1 de um número.
    if ("esquerda" in lados) != ("direita" in lados):
        return True
    # Uma caixa de marcar toda preenchida de escuro parece marcada.
    return caixa_de_marcar and contar_letras and meio_escuro


def _mudar(caneta, comando, valores):
    """Devolve a caneta como ela fica depois deste comando."""
    if comando == b"cm":
        return replace(caneta, matriz=_combinar(map(float, valores), caneta.matriz))
    if comando == b"w":
        return replace(caneta, grossura=abs(float(valores[0])))
    if comando == b"d":
        return replace(caneta, tracejado=max(map(float, valores[0]), default=0))
    if comando in COR_DO_FUNDO and all(isinstance(v, (int, float)) for v in valores):
        return replace(caneta, escura=_eh_escura(comando, valores))
    if comando == b"cs" or comando in SEM_EFEITO:
        return caneta
    if comando == b"M" and float(valores[0]) <= 10:  # ponta dos cantos
        return caneta
    return replace(caneta, estranha=True)


def _eh_escura(comando, valores):
    numeros = [float(v) for v in valores]
    if comando == b"k":  # tinta: quanto mais, mais escuro
        return max(numeros[:3], default=0) + numeros[3] > 0.5
    if comando in (b"g", b"rg"):
        return sum(numeros) / len(numeros) < 0.5
    return True  # outro jeito de dizer a cor: na dúvida, escura


# --- as linhas


def _tracar(linhas, comando, valores, matriz):
    """Acrescenta uma linha ao desenho. Devolve False se o comando for outro."""
    if comando == b"re":
        x, y, largura, altura = map(float, valores)
        cantos = [(x, y), (x + largura, y), (x + largura, y + altura), (x, y + altura), (x, y)]
        cantos = [_mover(canto, matriz) for canto in cantos]
        linhas.append([cantos[0]])
        for canto in cantos[1:]:
            linhas[-1] += _reta(linhas[-1][-1], canto)
        return True
    if comando == b"h":
        linhas[-1] += _reta(linhas[-1][-1], linhas[-1][0])
        return True
    if comando not in (b"m", b"l", b"c", b"v", b"y"):
        return False

    numeros = [float(n) for n in valores]
    pontos = [_mover(p, matriz) for p in zip(numeros[0::2], numeros[1::2], strict=True)]
    if comando == b"m":
        linhas.append(pontos[:1])
    elif comando == b"l":
        linhas[-1] += _reta(linhas[-1][-1], pontos[0])
    elif comando == b"c":
        linhas[-1] += _curva(linhas[-1][-1], *pontos)
    elif comando == b"v":
        linhas[-1] += _curva(linhas[-1][-1], linhas[-1][-1], *pontos)
    else:
        linhas[-1] += _curva(linhas[-1][-1], pontos[0], pontos[1], pontos[1])
    return True


def _mover(ponto, matriz):
    """Leva o ponto para o lugar dele no campo."""
    (x, y), (a, b, c, d, e, f) = ponto, matriz
    return a * x + c * y + e, b * x + d * y + f


def _combinar(primeira, segunda):
    """Uma matriz só, que faz o que as duas fariam, uma depois da outra."""
    a, b, c, d, e, f = primeira
    sem_mudar_de_lugar = (*segunda[:4], 0, 0)
    return (
        *_mover((a, b), sem_mudar_de_lugar),
        *_mover((c, d), sem_mudar_de_lugar),
        *_mover((e, f), segunda),
    )


def _aumento(matriz):
    """Quantas vezes a matriz aumenta um traço, na direção em que mais aumenta."""
    a, b, c, d = matriz[:4]
    soma = a * a + b * b + c * c + d * d
    return math.sqrt((soma + math.sqrt(max(0, soma**2 - 4 * (a * d - b * c) ** 2))) / 2)


def _reta(inicio, fim):
    return _curva(inicio, inicio, fim, fim)


def _curva(p0, p1, p2, p3):
    """Pontos ao longo da curva. É a fórmula de Bézier, que o PDF usa."""
    pontos = []
    for i in range(1, PEDACOS + 1):
        t = i / PEDACOS
        u = 1 - t
        pesos = u**3, 3 * u * u * t, 3 * u * t * t, t**3
        pontos.append(
            tuple(sum(p * n for p, n in zip(pesos, eixo)) for eixo in zip(p0, p1, p2, p3))
        )
    return pontos


# --- a moldura


def _achar_moldura(pontos, caixa, caixa_de_marcar):
    """Devolve a função que diz se um ponto está no meio do campo."""
    x1, y1, x2, y2 = caixa
    largura, altura = x2 - x1, y2 - y1
    menor = min(largura, altura)
    # Em uma caixa de marcar, a beirada é mais fina: senão, um círculo passaria.
    margem = 0.13 * menor if caixa_de_marcar else min(3, 0.2 * menor)

    def no_meio(x, y):
        folga_x, folga_y = min(x - x1, x2 - x), min(y - y1, y2 - y)
        longe = folga_x < -largura or folga_y < -altura  # PEDACOS não bastam
        return longe or min(folga_x, folga_y) > margem

    if not caixa_de_marcar or not any(no_meio(*ponto) for ponto in pontos):
        return no_meio

    # O botão de escolha é um círculo, que nem sempre encosta nos lados do campo.
    xs, ys = zip(*pontos)
    raio_x, raio_y = (max(xs) - min(xs)) / 2, (max(ys) - min(ys)) / 2
    centro_x, centro_y = min(xs) + raio_x, min(ys) + raio_y
    deslocado = max(abs(centro_x - (x1 + x2) / 2), abs(centro_y - (y1 + y2) / 2))
    pequeno = raio_x < 0.3 * largura or raio_y < 0.3 * altura
    if pequeno or deslocado > margem:
        return no_meio

    def longe_do_circulo(x, y):
        distancia = math.hypot((x - centro_x) / raio_x, (y - centro_y) / raio_y)
        return abs(1 - distancia) * min(raio_x, raio_y) > margem

    return longe_do_circulo


def _achar_lado(linha, caixa):
    """Diz qual parte da moldura é esta linha: "deitada", "esquerda" ou "direita".

    A moldura vai de uma ponta à outra do campo. Um pontinho ou um traço curto
    não vai: ele pode ser a vírgula de um número. Nesse caso, devolve None.
    """
    x1, y1, x2, y2 = caixa
    largura, altura = x2 - x1, y2 - y1
    # Só conta a parte da linha que fica dentro do campo.
    xs, ys = [min(max(x, x1), x2) for x, _ in linha], [min(max(y, y1), y2) for _, y in linha]
    margem = min(3, 0.2 * min(largura, altura))
    if max(xs) - min(xs) >= largura - 2 * margem:
        return "deitada"
    if max(ys) - min(ys) >= 0.85 * altura:
        return "esquerda" if min(xs) - x1 < x2 - max(xs) else "direita"
    return None


def _traco_forma_figura(caneta, linhas, caixa):
    """Um traço grosso, com pontas ou com pedaços longos pode formar uma figura."""
    x1, y1, x2, y2 = caixa
    aumento = _aumento(caneta.matriz)
    return (
        caneta.grossura * aumento > min(GROSSURA_MAXIMA, 0.2 * min(x2 - x1, y2 - y1))
        or caneta.tracejado * aumento > TRACEJADO_MAXIMO
        or any(map(_tem_ponta, linhas))
    )


def _tem_ponta(linha):
    """Procura um canto agudo: o PDF estica a ponta dele para além da linha."""
    if len(linha) > 1 and math.dist(linha[0], linha[-1]) < 0.001:
        linha = linha + linha[1 : PEDACOS + 1]  # fechada: o começo também é canto
    direcoes = [
        math.atan2(b[1] - a[1], b[0] - a[0])
        for a, b in zip(linha, linha[1:])
        if math.dist(a, b) > 0.001
    ]
    for antes, depois in zip(direcoes, direcoes[1:]):
        canto = 180 - abs(math.degrees(math.remainder(depois - antes, math.tau)))
        if 5 < canto < 60:  # abaixo de 5 graus, o PDF corta a ponta
            return True
    return False


def _cerca(linha, x, y):
    """Diz se a linha fechada dá a volta neste ponto."""
    dentro = False
    for (xa, ya), (xb, yb) in zip(linha, linha[1:] + linha[:1]):
        if (ya > y) != (yb > y) and x < (xb - xa) * (y - ya) / (yb - ya) + xa:
            dentro = not dentro
    return dentro


def _textos(valores):
    """Os textos de um comando, como estão no PDF. Um espaço também conta: a
    fonte pode desenhar qualquer coisa no lugar dele."""
    pedacos = [p for v in valores for p in (v if isinstance(v, list) else [v])]
    return [
        p.original_bytes for p in pedacos if isinstance(p, (TextStringObject, ByteStringObject))
    ]
