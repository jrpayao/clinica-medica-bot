from app.core.logging import mascarar_dados_pessoais


def test_mascara_cpf_telefone_e_parametros_sql():
    evento = {
        "event": "erro",
        "erro": "(psycopg) falha [SQL: INSERT ...] [parameters: ('Maria', '123.456.789-09')] (Background on this error)",
        "contato": "paciente maria@x.com fone 61999998888",
        "quantidade": 3,
    }
    saida = mascarar_dados_pessoais(None, "info", evento)
    assert "123.456.789-09" not in saida["erro"]
    assert "Maria" not in saida["erro"]
    assert "maria@x.com" not in saida["contato"]
    assert "61999998888" not in saida["contato"]
    assert saida["quantidade"] == 3
    assert saida["event"] == "erro"


def test_mascara_dentro_de_dict_e_lista_aninhados():
    evento = {"event": "x", "dados": {"cpf": "123.456.789-09", "itens": ["a@b.com", ("61999998888",)]}}
    saida = mascarar_dados_pessoais(None, "info", evento)
    texto = repr(saida)
    assert "123.456.789-09" not in texto
    assert "a@b.com" not in texto
    assert "61999998888" not in texto


def test_mascara_excecao_passada_como_valor():
    saida = mascarar_dados_pessoais(None, "info", {"event": "x", "erro": ValueError("falha cpf 123.456.789-09")})
    assert "123.456.789-09" not in str(saida["erro"])


def test_traceback_logado_sai_mascarado(capsys):
    import structlog

    from app.core.logging import setup_logging

    structlog.reset_defaults()
    setup_logging(debug=False)
    log = structlog.get_logger("teste_mascara")
    try:
        raise ValueError("paciente 123.456.789-09 maria@x.com")
    except ValueError:
        log.exception("falhou")
    saida = capsys.readouterr().out
    assert "falhou" in saida
    assert "ValueError" in saida  # o traceback aparece, só que mascarado
    assert "123.456.789-09" not in saida
    assert "maria@x.com" not in saida


def test_dict_que_contem_a_si_mesmo_nao_quebra():
    d: dict = {"event": "x"}
    d["eu"] = d
    saida = mascarar_dados_pessoais(None, "info", d)
    assert saida["eu"] == {"event": "x", "eu": "[ciclo]"} or saida["eu"] == "[ciclo]"


def test_lista_que_contem_a_si_mesma_nao_quebra():
    lista: list = ["a"]
    lista.append(lista)
    saida = mascarar_dados_pessoais(None, "info", {"event": "x", "l": lista})
    assert saida["l"][0] == "a"
    assert saida["l"][1] == "[ciclo]"


def test_aninhamento_muito_fundo_nao_quebra():
    fundo: dict = {"cpf": "123.456.789-09"}
    for _ in range(5000):
        fundo = {"n": fundo}
    saida = mascarar_dados_pessoais(None, "info", {"event": "x", "d": fundo})
    assert "123.456.789-09" not in repr(saida)


def test_chave_de_dict_com_cpf_e_mascarada():
    saida = mascarar_dados_pessoais(None, "info", {"event": "x", "d": {"123.456.789-09": 1}})
    assert "123.456.789-09" not in repr(saida)
