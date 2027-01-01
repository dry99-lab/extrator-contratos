# Extrator de dados de contratos

Lê vários contratos de uma vez e mostra partes, valores, vencimentos, multas, obrigações, rescisão e cláusulas que faltam. O resultado aparece em um painel no navegador e em uma planilha do Excel.

É um projeto de estudo. Ele ajuda na revisão, mas **não substitui a leitura do contrato** e não diz se uma cláusula é válida ou abusiva.

## Como usar

1. Na primeira vez, instale o que ele precisa: `python -m pip install -r requirements.txt`
2. Dê dois cliques em **Analisar contratos.bat**.
3. Arraste os contratos (Word `.docx`, PDF ou `.txt`) e clique em **Analisar**.
4. Clique em um número ou gráfico para filtrar a lista. Clique em um contrato para abrir a ficha, e em **Ver trecho** para ver de onde saiu cada dado.

Para só experimentar, a tela inicial tem 60 contratos inventados.

## As cláusulas obrigatórias

A lista fica em `clausulas_obrigatorias.json`, que dá para abrir no Bloco de Notas. Ela é um **exemplo** para você revisar, não uma regra da lei. Uma mudança vale para as próximas análises.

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

- Funciona sem internet e só neste computador. Os contratos enviados não são guardados.
- As análises ficam na pasta `resultados`, com nomes, CPFs e trechos. Ela fica fora do git. Apague as que não precisar mais.
- A planilha baixada tem os mesmos dados: cuide dela como cuida do contrato.
- Todos os contratos de exemplo são inventados, com CPF e CNPJ falsos.

## O que cada arquivo faz

| Arquivo | Para quê |
|---|---|
| `abrir.py`, `servidor.py` | abrem o aplicativo e conversam com o navegador |
| `inicio.html`, `painel.html`, `cores.css` | as telas |
| `leitura.py`, `leitura_pdf.py`, `desenho_pdf.py` | tiram o texto do Word e do PDF |
| `regras/` | uma regra por assunto: partes, valores, datas, multas... |
| `extrator.py` | junta as regras e monta a ficha de cada contrato |
| `analises.py` | faz as contas do painel com o pandas |
| `planilha.py` | monta o arquivo do Excel |
| `gerar_carteira.py` | inventa os 60 contratos |
| `exemplos/`, `conferir_gabarito.py` | os 12 contratos de teste e as respostas certas |
| `testes/` | rode com `python -m unittest discover testes` |
