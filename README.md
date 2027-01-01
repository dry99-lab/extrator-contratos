# Extrator de dados de contratos

Lê vários contratos de uma vez e mostra o que vence, quais são as multas, quem deve fazer o quê e quais cláusulas faltam. O resultado aparece em um painel no navegador e em uma planilha do Excel.

![Um contrato de aluguel aberto no programa. À esquerda, os dados encontrados. À direita, o texto do contrato, com cada trecho marcado na cor do seu assunto.](imagens/contrato.png)

**O problema.** Quem cuida de muitos contratos precisa abrir um por um para achar datas, multas e obrigações. É demorado, e é fácil deixar passar um vencimento.

**O que o programa faz.** Lê contratos em Word, PDF e texto, separa os que pedem atenção e marca, no próprio contrato, o trecho de onde saiu cada dado. Assim dá para conferir, e não só confiar.

**Quanto ele acerta.** 81% dos dados, na primeira tentativa, em 4 contratos que ele ainda não conhecia. A conta completa, com os erros, está em [Quanto ele acerta](#quanto-ele-acerta).

**Como foi feito.** Em Python, com pandas, openpyxl e pypdf, e telas em HTML, CSS e JavaScript. Os dados são achados por regras de texto, sem inteligência artificial e sem internet, e 190 testes automáticos conferem o programa.

**Quem fez.** É um projeto de estudo. Escolhi o problema, as análises e as cores. O código foi escrito com o Claude Code, uma ferramenta de inteligência artificial.

O programa ajuda na revisão, mas **não substitui a leitura do contrato** e não diz se uma cláusula é válida ou abusiva.

## As telas

Todos os contratos das imagens são inventados.

**Resumo.** Cada folhinha é um contrato. As coloridas pedem atenção, e o nome do grupo diz por quê.

![Painel Resumo: 21 de 60 contratos precisam de atenção, separados em grupos.](imagens/resumo.png)

**Vencimentos.** O que já venceu, o que vence em cada mês e o que está sem data.

![Painel Vencimentos: 1 contrato já venceu e 4 vencem nos próximos 60 dias.](imagens/vencimentos.png)

**Cláusulas.** Quais contratos estão sem alguma cláusula da lista, que é um exemplo e pode ser mudada na tela.

![Painel Cláusulas: 47 de 60 contratos estão sem alguma cláusula da lista.](imagens/clausulas.png)

## Como usar

1. Na primeira vez, instale o que ele precisa: `python -m pip install -r requirements.txt`
2. Dê dois cliques em **Analisar contratos.bat**.
3. Arraste os contratos (Word `.docx`, PDF ou `.txt`) e clique em **Analisar**.
4. Escolha um assunto no alto. Cada contrato é uma folhinha, que anda até o grupo dela. As coloridas pedem atenção.
5. Clique em uma folhinha para abrir o contrato, com cada assunto marcado de um jeito: cor cheia ou sublinhado. Clique em um dado para ver o trecho de onde ele saiu.

Para só experimentar, a tela inicial tem 60 contratos inventados.

## O que o painel mostra

| Assunto | O que dá para ver |
|---|---|
| Resumo | quantos contratos olhar primeiro, e por quê |
| Vencimentos | o que já venceu, o que vence em cada mês e o que não tem data |
| Multas | as multas por atraso e por rescisão, e quais fogem da mais comum |
| Obrigações | quem deve cumprir, se há prazo e quais não dizem o responsável |
| Rescisão | o aviso prévio de cada contrato e quais não dizem como encerrar |
| Valores | a soma por mês e no total, por faixa e por tipo de contrato |
| Cláusulas | quais contratos estão sem alguma cláusula da sua lista |

## As cláusulas obrigatórias

Mude a lista na tela: no painel, em **Cláusulas**, ou na tela inicial. Dá para escolher as cláusulas de cada tipo de contrato e criar outras. Ao salvar pelo painel, o programa confere de novo os contratos daquela análise.

A lista que vem pronta é um **exemplo** para você revisar, não uma regra da lei. Ela fica em `clausulas_obrigatorias.json`, que também abre no Bloco de Notas.

## Quanto ele acerta

Para conferir, rode `python conferir_gabarito.py`.

| Contratos | Acertou | Errou | Em branco |
|---|---|---|---|
| 8 usados para criar as regras | 166 de 168 (99%) | 0 | 2 |
| 4 novos, na primeira tentativa | 74 de 91 (81%) | 8 | 9 |
| 4 novos, depois de melhorar as regras | 90 de 92 (98%) | 0 | 2 |

O número que mais se parece com a vida real é **81%**, porque ali o programa ainda não conhecia os contratos. Os 8 erros foram cláusulas que existiam e ele disse que faltavam. São só 4 contratos, então a taxa pode variar bastante com os seus. Os 60 contratos da carteira não entram nessa conta, porque foram escritos por um programa.

## Limites

- Não lê `.doc` antigo nem documento escaneado, que é só imagem. Ele avisa quando isso acontece.
- Procura padrões de texto. Um jeito de escrever que ele não conhece fica em branco, com o motivo, ou pode ser lido errado.
- Não analisa notas de rodapé nem anotações por cima do PDF, mas avisa que existem.
- O vencimento calculado não considera renovação nem aditivo.
- "Muito diferente" compara só os contratos enviados juntos, e não o mercado.

## Cuidado com os dados

- Funciona sem internet e só neste computador. Os arquivos enviados não são guardados.
- As análises ficam na pasta `resultados`, com nomes, CPFs e **o texto completo de cada contrato**, que o painel usa para mostrar as marcas. Ela fica fora do git. Apague na tela inicial as que não precisar mais.
- A planilha baixada tem os mesmos dados: cuide dela como cuida do contrato.
- Todos os contratos de exemplo são inventados, com CPF e CNPJ falsos.

## O que cada arquivo faz

| Arquivo | Para quê |
|---|---|
| `abrir.py`, `servidor.py` | abrem o aplicativo e conversam com o navegador |
| `inicio.html`, `painel.html`, `cores.css`, `comum.js` | as telas |
| `leitura.py`, `leitura_pdf.py`, `desenho_pdf.py` | tiram o texto do Word e do PDF |
| `regras/` | uma regra por assunto: partes, valores, datas, multas... |
| `extrator.py` | junta as regras e monta a ficha de cada contrato |
| `marcas.py` | acha no contrato o trecho de onde saiu cada dado |
| `analises.py`, `assuntos.py` | fazem as contas do painel com o pandas e separam os grupos de cada assunto |
| `planilha.py` | monta o arquivo do Excel |
| `gerar_carteira.py` | inventa os 60 contratos |
| `exemplos/`, `conferir_gabarito.py` | os 12 contratos de teste e as respostas certas |
| `testes/` | rode com `python -m unittest discover testes` |
| `imagens/` | as telas que aparecem nesta página |
