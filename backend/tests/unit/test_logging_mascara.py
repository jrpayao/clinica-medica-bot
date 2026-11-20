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
