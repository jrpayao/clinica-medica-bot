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
