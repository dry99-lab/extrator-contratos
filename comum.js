  // O que as duas telas usam: escrever na página, falar com o programa e mudar
  // a lista de cláusulas obrigatórias.

  const achar = (seletor) => document.querySelector(seletor);
  const plural = (quantos, um, varios) => quantos + " " + (quantos === 1 ? um : varios);

  // Todo texto entra como texto puro: nada de um contrato pode virar código.
  function criar(etiqueta, atributos = {}, ...filhos) {
    const elemento = document.createElement(etiqueta);
    if (etiqueta === "button") elemento.type = "button";
    for (const [nome, valor] of Object.entries(atributos)) {
      if (nome === "clicar") elemento.addEventListener("click", valor);
      else if (valor === true) elemento.setAttribute(nome, "");
      else if (valor !== false && valor != null) elemento.setAttribute(nome, valor);
    }
    elemento.append(...filhos.flat().filter((filho) => filho != null && filho !== ""));
    return elemento;
  }

  // --- conversar com o programa

  async function falar(caminho, opcoes) {
    let resposta;
    try {
      resposta = await fetch(caminho, opcoes);
    } catch {
      throw { erro: "O extrator foi fechado. Abra de novo o arquivo Analisar contratos.bat." };
    }
    const texto = await resposta.text();
    if (resposta.ok) return JSON.parse(texto);
    try { throw JSON.parse(texto); } catch (problema) { throw problema.erro ? problema : { erro: texto }; }
  }
  const pedir = (caminho) => falar(caminho);
  const mandar = (caminho, dados) => falar(caminho, { method: "POST", headers: { "X-Extrator": "1" }, body: JSON.stringify(dados) });

  // --- a lista de cláusulas obrigatórias

  async function editarClausulas({ analise = null, tipo = "", pronto }) {
    const { nomes, obrigatorias } = await pedir("/clausulas");
    const novas = {};
    let atual = tipo in obrigatorias ? tipo : Object.keys(obrigatorias)[0];

    const tipos = criar("div", { class: "escolhas", role: "group", "aria-label": "Tipo de contrato" });
    const itens = criar("div", { class: "itens" });
    const erro = criar("p", { class: "erro", role: "alert", hidden: true });
    const nome = criar("input", { type: "text", maxlength: "60" });
    const palavras = criar("input", { type: "text" });
    const salvar = criar("button", { class: "principal", clicar: gravar }, "Salvar lista");
    const caixa = criar("details", {}, criar("summary", {}, "Criar outra cláusula"),
      criar("div", { class: "nova" },
        criar("label", {}, "Nome da cláusula", nome),
        criar("label", {}, "Palavras que aparecem nela", criar("small", {}, "Separe com vírgula. Exemplo: seguro, apólice, seguradora"), palavras),
        criar("button", { clicar: juntar }, "Pôr na lista")));
    const folha = criar("dialog", { class: "aviso editor", "aria-labelledby": "titulo-do-editor" },
      criar("h2", { id: "titulo-do-editor" }, "Cláusulas que não podem faltar"),
      criar("p", {}, "Escolha para cada tipo de contrato. A lista que vem pronta é só um exemplo, não uma regra da lei."),
      tipos, itens, caixa, erro,
      criar("div", { class: "acoes" }, salvar, criar("button", { clicar: () => folha.close() }, "Cancelar")));

    function mostrar() {
      tipos.replaceChildren(...Object.keys(obrigatorias).map((um) => criar("button", {
        "aria-pressed": String(um === atual), clicar: () => { atual = um; mostrar(); tipos.querySelector("[aria-pressed=true]").focus(); },
      }, um === "Outro" ? "Outros tipos" : um)));
      itens.replaceChildren(...nomes.map((um) => {
        const caixinha = criar("input", { type: "checkbox" });
        caixinha.checked = obrigatorias[atual].includes(um);
        caixinha.addEventListener("change", () => {
          // Guarda na mesma ordem da lista, para a tela ficar sempre igual.
          obrigatorias[atual] = nomes.filter((n) => (n === um ? caixinha.checked : obrigatorias[atual].includes(n)));
        });
        return criar("label", {}, caixinha, um);
      }));
    }

    function avisar(mensagem) {
      erro.textContent = mensagem;
      erro.hidden = !mensagem;
    }

    function juntar() {
      const escrito = nome.value.trim(), lista = palavras.value.split(",").map((p) => p.trim()).filter(Boolean);
      if (!escrito) return avisar("Escreva o nome da cláusula."), nome.focus();
      if (nomes.some((n) => n.toLowerCase() === escrito.toLowerCase())) return avisar("A cláusula " + escrito + " já está na lista."), nome.focus();
      if (!lista.length) return avisar("Escreva pelo menos uma palavra que ajude a encontrar a cláusula."), palavras.focus();
      avisar("");
      novas[escrito] = lista;
      nomes.push(escrito);
      obrigatorias[atual].push(escrito);
      nome.value = palavras.value = "";
      caixa.open = false;
      mostrar();
      itens.lastChild.querySelector("input").focus();
    }

    async function gravar() {
      // Uma cláusula escrita pela metade não pode se perder sem aviso.
      if (nome.value.trim() || palavras.value.trim()) return avisar("Clique em “Pôr na lista” antes de salvar, ou apague o que escreveu na cláusula nova.");
      salvar.disabled = true;
      try {
        const resposta = await mandar("/clausulas", { obrigatorias, novas, analise });
        folha.close();
        pronto(resposta);
      } catch (problema) {
        avisar(problema.erro || "Algo deu errado. Tente de novo.");
        salvar.disabled = false;
      }
    }

    folha.addEventListener("close", () => folha.remove());
    document.body.append(folha);
    mostrar();
    folha.showModal();
  }
