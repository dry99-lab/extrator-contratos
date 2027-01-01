"""Abre o extrator de contratos no navegador.

    python abrir.py
"""

import webbrowser

from servidor import criar_servidor


def main():
    servidor = criar_servidor()
    print("O extrator de contratos abriu no seu navegador.")
    print(f"Se não abriu, copie este endereço para lá: {servidor.endereco}")
    print()
    print("Deixe esta janela aberta enquanto usa. Para sair, feche esta janela.")
    webbrowser.open(servidor.endereco)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("Extrator fechado.")


if __name__ == "__main__":
    main()
