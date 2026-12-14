# Guia de escrita da wiki (para quem escreve as páginas)

Leitores: desenvolvedores que vão manter o MedBot, operadores do deploy e pessoas de produto ou parceiros técnicos que precisam entender o sistema. Todos leem pt-BR.

- Escreva em pt-BR, frases diretas, voz ativa. Termos técnicos em inglês só quando são nomes (FastAPI, Redis, endpoint).
- **Toda afirmação vem do código ou dos documentos do repositório**, não da memória. Se o código e um documento divergem, vale o código; registre a divergência numa caixa `!!! warning "Divergência"`.
- Cite caminhos de arquivo relativos à raiz do repositório entre crases, por exemplo `backend/app/services/agenda_service.py`. Não use números de linha (mudam).
- Comece cada página com 2–3 frases dizendo o que a página cobre e para quem.
- Prefira tabelas para listas de coisas com atributos (endpoints, papéis, configurações) e diagramas mermaid (` ```mermaid `) para fluxos e componentes. Diagramas pequenos e corretos.
- Não copie blocos grandes de código. Trechos curtos (≤10 linhas) só quando explicam algo que a prosa não explica.
- Nunca escreva segredos, senhas, tokens, DSNs ou valores de `.env`. Nomes de variáveis sim, valores não. Nunca escreva CPF, telefone ou nome real de paciente.
- Links entre páginas são relativos (`../seguranca/emergencia.md`).
- Os arquivos ficam em `wiki/docs/`. O menu está em `wiki/mkdocs.yml`; não altere o menu, escreva exatamente os arquivos que te foram atribuídos.
- Não faça commit. Não altere nada fora de `wiki/docs/`.
