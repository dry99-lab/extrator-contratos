"""Arruma os contratos pelos assuntos da tela: vencimentos, multas, obrigações...

Cada assunto tem um ou dois modos de ver. Cada modo tem:
- frase:   o resultado principal, em uma linha
- grupos:  onde cada contrato fica na tela (todos aparecem uma vez)
- fatos:   uma lista de números que completa a frase
- alertas: os contratos que pedem atenção

Os contratos são citados pelo número deles na lista de fichas.
"""

import re
from collections import Counter
from datetime import date

import pandas as pd

from regras.multas import texto_da_multa
from regras.obrigacoes import AMBAS, NAO_ESTA_CLARO, tem_prazo
from regras.valores import reais

PERTO = 60  # dias; quem vence antes disso pede atenção
MAXIMO_DE_MULTAS = 10  # com mais multas diferentes do que isso, as raras ficam em "Outras"
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
NAO_LIDO, COM_DUVIDA = "Não lido", "Com dúvida"
NINGUEM_LIDO = "Nenhum contrato foi lido. Abra cada um para ver o motivo."
# Os grupos do resumo, na ordem de urgência de "Olhar primeiro".
URGENCIAS = [NAO_LIDO, "Vence ou venceu agora", COM_DUVIDA, "Vence em 2 meses", "Multa diferente",
             "Faltam cláusulas", "Venceu faz tempo"]  # fmt: skip
# Os limites das faixas de valor: até 1 mil, de 1 a 2 mil, de 2 a 5 mil...
LIMITES = [numero * 10**zeros for zeros in range(3, 9) for numero in (1, 2, 5)]


def montar_assuntos(fichas, tabela, multas, olhar_primeiro, hoje):
    """Devolve os assuntos com todos os contratos (chave "") e de cada tipo."""
    prontos = {}
    for tipo in ["", *sorted(tabela["tipo"].unique())]:
        escolhidos = tabela[tabela["tipo"] == tipo] if tipo else tabela
        numeros = [int(n) for n in escolhidos["numero"]]
        lidos = [n for n in numeros if not fichas[n]["erro"]]
        vista = {
            "fichas": {n: fichas[n] for n in lidos},
            "nao_lidos": [n for n in numeros if fichas[n]["erro"]],
            "dias": {int(c.numero): int(c.dias) for c in escolhidos.itertuples() if not pd.isna(c.dias)},
            "faltam": {int(c.numero): c.faltam for c in escolhidos.itertuples() if not c.erro},
            "tipos": {int(c.numero): c.tipo for c in escolhidos.itertuples() if not c.erro},
            "multas": [linha for linha in multas if not tipo or linha["tipo"] == tipo],
            "hoje": hoje,
        }
        assuntos = [
            _assunto("vencimentos", "Vencimentos", _vencimentos(vista)),
            _assunto("multas", "Multas", _multas(vista, "multa_atraso", "atraso"), _multas(vista, "multa_rescisao", "rescisão")),
            _assunto("obrigacoes", "Obrigações", _obrigacoes(vista)),
            _assunto("rescisao", "Rescisão", _rescisao(vista)),
            _assunto("valores", "Valores", _valores(vista, "valor_mensal"), _valores(vista, "valor_total")),
            _assunto("clausulas", "Cláusulas", _clausulas(vista)),
        ]
        urgentes = [item for item in olhar_primeiro if item["numero"] in numeros]
        prontos[tipo] = [_assunto("resumo", "Resumo", _resumo(numeros, urgentes, assuntos)), *assuntos]
    return prontos


# --- os assuntos


def _resumo(numeros, urgentes, assuntos):
    grupos = {nome: [] for nome in [*URGENCIAS, "Sem alerta"]}
    urgencia = {item["numero"]: URGENCIAS[item["urgencia"]] for item in urgentes}
    for n in numeros:
        grupos[urgencia.get(n, "Sem alerta")].append(n)
    frase = "Nenhum contrato precisa de atenção agora."
    if urgentes:
        frase = f"{len(urgentes)} de {_contratos(len(numeros))} {_verbo(len(urgentes), 'precisa', 'precisam')} de atenção."
    itens = [_item(a["nome"], len(a["alertas"]), a["alertas"], ir=a["id"]) for a in assuntos]
    return _modo("", frase, grupos, [n for n in urgencia], ("Contratos para olhar em cada assunto", itens))


def _vencimentos(vista):
    hoje, fichas, dias = vista["hoje"], vista["fichas"], vista["dias"]
    meses = [(hoje.year + (hoje.month - 1 + n) // 12, (hoje.month - 1 + n) % 12 + 1) for n in range(12)]
    grupos = {"Já venceu": [], **{MESES[mes - 1]: [] for _, mes in meses}, "Depois": [], "Sem data": []}
    for n, ficha in fichas.items():
        if n not in dias:
            grupos["Sem data"].append(n)
        elif dias[n] < 0:
            grupos["Já venceu"].append(n)
        else:
            dia = date.fromisoformat(ficha["vencimento"]["valor"])
            grupos[MESES[dia.month - 1] if (dia.year, dia.month) in meses else "Depois"].append(n)

    vencidos = grupos["Já venceu"]
    perto = [n for n in fichas if 0 <= dias.get(n, -1) <= PERTO]
    frases = []
    if vencidos:
        frases.append(f"{_contratos(len(vencidos))} já {_verbo(len(vencidos), 'venceu', 'venceram')}")
    if perto:
        quantos = str(len(perto)) if vencidos else _contratos(len(perto))
        frases.append(f"{quantos} {_verbo(len(perto), 'vence', 'vencem')} nos próximos {PERTO} dias")
    frase = " e ".join(frases) + "." if frases else f"Nenhum contrato vence nos próximos {PERTO} dias."
    faixas = [("Já venceu", -(10**9), -1), ("Até 30 dias", 0, 30), ("31 a 60 dias", 31, 60), ("61 a 90 dias", 61, 90),
              ("Mais de 90 dias", 91, 10**9)]  # fmt: skip
    itens = []
    for nome, de, ate in faixas:
        quais = [n for n in fichas if n in dias and de <= dias[n] <= ate]
        itens.append(_item(nome, len(quais), quais))
    itens.append(_item("Sem data de término", len(grupos["Sem data"]), grupos["Sem data"]))
    eixo = {MESES[mes - 1]: str(ano) for ano, mes in meses}
    return _modo("", frase, grupos, sorted(vencidos + perto), ("Quanto tempo falta", itens), vista, eixo=eixo)


def _multas(vista, campo, nome):
    fichas = vista["fichas"]
    linhas = [linha for linha in vista["multas"] if linha["campo"] == campo]
    valores = {n: f[campo]["valor"] is not None and (f[campo]["unidade"], f[campo]["valor"]) for n, f in fichas.items()}
    quantas = Counter(valor for valor in valores.values() if valor)
    mostrar = {valor for valor, _ in quantas.most_common(MAXIMO_DE_MULTAS)}
    grupos = {"Sem multa": [], **{texto_da_multa(v, unidade): [] for unidade, v in sorted(mostrar)}, "Outras": [], COM_DUVIDA: []}
    for n, valor in valores.items():
        if valor:
            grupos[texto_da_multa(valor[1], valor[0]) if valor in mostrar else "Outras"].append(n)
        else:
            grupos[COM_DUVIDA if fichas[n][campo]["duvida"] else "Sem multa"].append(n)

    diferentes = sorted(d["numero"] for linha in linhas for d in linha["diferentes"])
    comparados = [linha for linha in linhas if linha["valor"] is not None]
    if diferentes:
        frase = f"{_contratos(len(diferentes))} {_verbo(len(diferentes), 'tem', 'têm')} multa por {nome} muito diferente da mais comum."
    elif comparados:
        frase = f"Nenhuma multa por {nome} é muito diferente da mais comum."
    elif quantas:
        frase = f"Há poucos contratos parecidos para comparar a multa por {nome}."
    else:
        frase = f"Nenhum contrato tem multa por {nome} escrita."
    itens = []
    for linha in comparados:
        iguais = [n for n, v in valores.items() if v == (linha["unidade"], linha["valor"]) and vista["tipos"][n] == linha["tipo"]]
        texto = f"{texto_da_multa(linha['valor'], linha['unidade'])}, em {len(iguais)} de {linha['com_multa']}"
        itens.append(_item(linha["tipo"], len(iguais), iguais, texto))
    nota = "Muito diferente é o dobro ou mais, ou a metade ou menos. Só comparo contratos do mesmo tipo, a partir de 5 com multa."
    alertas = sorted({*diferentes, *grupos[COM_DUVIDA]})
    return _modo(f"Por {nome}", frase, grupos, alertas, ("Multa mais comum em cada tipo", itens), vista, nota=nota)


def _obrigacoes(vista):
    fichas = vista["fichas"]
    grupos = {"Falta dizer quem": [], "Com prazo": [], "Sem prazo": [], "Nenhuma": []}
    quem, onde = Counter(), {}
    for n, ficha in fichas.items():
        obrigacoes = ficha["obrigacoes"]
        for obrigacao in obrigacoes:
            papel = papel_neutro(obrigacao["parte"])
            quem[papel] += 1
            onde.setdefault(papel, dict.fromkeys([n]))[n] = None
        if any(o["parte"] == NAO_ESTA_CLARO for o in obrigacoes):
            grupos["Falta dizer quem"].append(n)
        elif any(tem_prazo(o["texto"]) for o in obrigacoes):
            grupos["Com prazo"].append(n)
        else:
            grupos["Sem prazo" if obrigacoes else "Nenhuma"].append(n)
    total, sem_dono = sum(quem.values()), grupos["Falta dizer quem"]
    frase = "Não encontrei obrigações nestes contratos."
    if total:
        frase = f"{total} {_verbo(total, 'obrigação encontrada', 'obrigações encontradas')}. "
        frase += (f"Em {_contratos(len(sem_dono))}, alguma não diz quem deve cumprir." if sem_dono
                  else "Todas dizem quem deve cumprir.")  # fmt: skip
    itens = [_item(papel, quantas, list(onde[papel])) for papel, quantas in quem.most_common()]
    nota = "Com prazo: pelo menos uma obrigação tem data ou número de dias para cumprir."
    return _modo("", frase, grupos, sem_dono, ("Quem tem mais obrigações", itens), vista, nota=nota)


def _rescisao(vista):
    fichas = vista["fichas"]
    avisos = {(f["aviso_previo"]["unidade"], f["aviso_previo"]["valor"]) for f in fichas.values() if f["aviso_previo"]["valor"]}
    em_dias = {"dias": 1, "meses": 30, "anos": 365}
    avisos = sorted(avisos, key=lambda aviso: aviso[1] * em_dias.get(aviso[0], 1))
    grupos = {"Sem cláusula": [], "Sem aviso escrito": [], **{_escrever_aviso(v, u): [] for u, v in avisos}, COM_DUVIDA: []}
    com_multa, sem_multa = [], []
    for n, ficha in fichas.items():
        aviso = ficha["aviso_previo"]
        if ficha["rescisao"]["valor"] is None:
            grupos["Sem cláusula"].append(n)
            continue
        (sem_multa if ficha["multa_rescisao"]["valor"] is None else com_multa).append(n)
        if aviso["valor"]:
            grupos[_escrever_aviso(aviso["valor"], aviso["unidade"])].append(n)
        else:
            grupos[COM_DUVIDA if aviso["duvida"] else "Sem aviso escrito"].append(n)
    sem_clausula = grupos["Sem cláusula"]
    if sem_clausula:
        frase = f"{_contratos(len(sem_clausula))} não {_verbo(len(sem_clausula), 'diz', 'dizem')} como encerrar antes do prazo."
    else:
        frase = "Todos os contratos dizem como encerrar antes do prazo."
    itens = [_item("Com multa para sair", len(com_multa), com_multa), _item("Sem multa escrita", len(sem_multa), sem_multa),
             _item("Sem a cláusula", len(sem_clausula), sem_clausula)]  # fmt: skip
    nota = "Os grupos mostram o aviso prévio, que é com quanto tempo de antecedência é preciso avisar."
    alertas = sorted(sem_clausula + grupos[COM_DUVIDA])
    return _modo("", frase, grupos, alertas, ("O que acontece ao encerrar antes", itens), vista, nota=nota)


def _valores(vista, campo):
    fichas = vista["fichas"]
    mensal = campo == "valor_mensal"
    valores = {n: f[campo]["valor"] for n, f in fichas.items() if f[campo]["valor"] is not None}
    faixas = [_numero_da_faixa(valor) for valor in valores.values()]
    nomes = [_nome_da_faixa(f) for f in range(min(faixas), max(faixas) + 1)] if faixas else []
    sem_valor = "Sem valor mensal" if mensal else "Sem valor total"
    grupos = {**{nome: [] for nome in nomes}, sem_valor: [], COM_DUVIDA: []}
    for n, ficha in fichas.items():
        if n in valores:
            grupos[_nome_da_faixa(_numero_da_faixa(valores[n]))].append(n)
        else:
            grupos[COM_DUVIDA if ficha[campo]["duvida"] else sem_valor].append(n)
    if valores:
        frase = f"{reais(sum(valores.values()))} {'por mês' if mensal else 'no total'}, em {_contratos(len(valores))}."
    else:
        frase = f"Não encontrei nenhum valor {'mensal' if mensal else 'total'} claro."

    por_tipo = {}
    for n in valores:
        por_tipo.setdefault(vista["tipos"][n], []).append(n)
    if len(por_tipo) > 1:
        titulo = "Soma em cada tipo"
        itens = [_item(tipo, round(sum(valores[n] for n in quais), 2), quais) for tipo, quais in por_tipo.items()]
    else:
        titulo = "Os maiores"
        itens = [_item(fichas[n]["arquivo"], valor, [n]) for n, valor in valores.items()]
    itens = sorted(itens, key=lambda item: -item["valor"])[:5]
    for item in itens:
        item["texto"] = reais(item["valor"])
    nota = "O mesmo contrato pode ter valor mensal e total: não some um com o outro."
    return _modo("Por mês" if mensal else "No total", frase, grupos, grupos[COM_DUVIDA], (titulo, itens), vista, nota=nota,
                 eixo=dict.fromkeys(nomes, ""))  # fmt: skip


def _clausulas(vista):
    faltam = vista["faltam"]
    maximo = max([len(nomes) for nomes in faltam.values()], default=0)

    def nome_do_grupo(quantas):
        return "Tem todas" if not quantas else f"Falta{'m' if quantas > 1 else ''} {quantas}"

    grupos = {nome_do_grupo(quantas): [] for quantas in range(maximo + 1)}
    for n, nomes in faltam.items():
        grupos[nome_do_grupo(len(nomes))].append(n)
    incompletos = [n for n, nomes in faltam.items() if nomes]
    frase = "Todos os contratos têm as cláusulas da sua lista."
    if incompletos:
        estao = _verbo(len(incompletos), "está", "estão")
        frase = f"{len(incompletos)} de {_contratos(len(faltam))} {estao} sem alguma cláusula da sua lista."
    onde = {}
    for n, nomes in faltam.items():
        for nome in nomes:
            onde.setdefault(nome, []).append(n)
    itens = [_item(nome, len(quais), quais) for nome, quais in sorted(onde.items(), key=lambda par: (-len(par[1]), par[0]))]
    nota = "A lista é um exemplo para você ajustar. Ela não é uma regra da lei."
    return _modo("", frase, grupos, incompletos, ("Cláusulas que mais faltam", itens), vista, nota=nota)


# --- ajudantes


def papel_neutro(papel):
    """LOCATÁRIA, LOCATÁRIOS e LOCATÁRIO contam juntos, como "Locatário"."""
    if papel == NAO_ESTA_CLARO:
        return "Não está claro"
    if papel == AMBAS:
        return AMBAS
    palavras = papel.replace(" DE SERVIÇOS", "").replace(" DE SERVIÇO", "").split()
    for troca, fim in ((r"OR(?:A|AS|ES)$", "OR"), (r"(?:A|AS|OS)$", "O"), (r"ES$", "E")):
        palavras = [re.sub(troca, fim, palavra) for palavra in palavras]
    return " ".join(palavras).capitalize()


def _assunto(identificacao, nome, *modos):
    alertas = list(dict.fromkeys(n for modo in modos for n in modo["alertas"]))
    return {"id": identificacao, "nome": nome, "alertas": alertas if len(modos) == 1 else sorted(alertas), "modos": list(modos)}


def _modo(nome, frase, grupos, alertas, fatos, vista=None, nota="", eixo=None):
    """eixo: os grupos que formam uma sequência (meses, faixas de valor) e o ano
    de cada um. Eles aparecem mesmo vazios; os outros, só quando têm contratos."""
    eixo = eixo or {}
    lista = [
        {"nome": grupo, "ano": eixo.get(grupo, ""), "fixo": grupo in eixo, "numeros": numeros}
        for grupo, numeros in grupos.items()
    ]
    if vista:
        lista.append({"nome": NAO_LIDO, "ano": "", "fixo": False, "numeros": vista["nao_lidos"]})
        if not vista["fichas"]:
            frase = NINGUEM_LIDO
    titulo, itens = fatos
    return {"nome": nome, "frase": frase, "nota": nota, "grupos": lista, "alertas": alertas,
            "fatos": {"titulo": titulo, "itens": [item for item in itens if item["numeros"] or "ir" in item]}}  # fmt: skip


def _item(nome, valor, numeros, texto="", **outros):
    return {"nome": nome, "valor": valor, "texto": texto or str(valor), "numeros": numeros, **outros}


def _contratos(quantos):
    return f"{quantos} contrato" + ("s" if quantos != 1 else "")


def _verbo(quantos, um, varios):
    return um if quantos == 1 else varios


def _escrever_aviso(valor, unidade):
    return f"{valor} {unidade}" if valor != 1 else "1 " + {"meses": "mês"}.get(unidade, unidade.removesuffix("s"))


def _numero_da_faixa(valor):
    return next((n for n, limite in enumerate(LIMITES) if valor <= limite), len(LIMITES))


def _nome_da_faixa(numero):
    def curto(valor):
        return f"{valor // 1000} mil" if valor < 10**6 else f"{valor // 10**6} " + ("milhão" if valor < 2 * 10**6 else "milhões")

    if numero == 0:
        return "até R$ 1 mil"
    if numero == len(LIMITES):
        return f"mais de R$ {curto(LIMITES[-1])}"
    de, ate = curto(LIMITES[numero - 1]), curto(LIMITES[numero])
    if de.split()[1][:4] == ate.split()[1][:4]:  # "R$ 1 a 2 mil", sem repetir "mil"
        de = de.split()[0]
    return f"R$ {de} a {ate}"
