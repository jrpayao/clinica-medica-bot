from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # App
    debug: bool = False
    app_name: str = "MedBot API"

    # Database
    database_url: str = "postgresql+asyncpg://medbot:medbot@localhost:5432/medbot"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # Qdrant
    qdrant_url: str = "http://localhost:6333"

    # Security / JWT
    secret_key: str = "change-me-in-production"  # = SECRET_KEY_PADRAO
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7

    # CORS
    allowed_origins: list[str] = [
        "http://localhost:4200",
        "http://localhost:4201",
    ]

    # Ollama / OpenRouter (compativel com OpenAI API)
    openrouter_api_key: str = "ollama"
    openrouter_base_url: str = "http://localhost:11434/v1"

    # Embeddings do RAG (Ollama, sem o sufixo /v1)
    ollama_base_url: str = "http://localhost:11434"

    # Modelos IA (Ollama local)
    model_economico: str = "llama3.1:8b"
    model_medico: str = "cniongolo/biomistral:latest"
    model_premium: str = "llama3.1:8b"
    model_rag: str = "cniongolo/biomistral:latest"
    model_embed: str = "nomic-embed-text"

    # Billing Limits
    daily_limit_usd: float = 10.00

    # Limites do chat publico (sem login): protegem custo de IA e disponibilidade
    chat_mensagens_por_hora: int = 60  # por sessao (CONSTITUTION)
    chat_mensagem_max_caracteres: int = 1000
    chat_llm_timeout_segundos: float = 30.0
    chat_sessoes_por_hora_por_ip: int = 20
    chat_lock_ttl_segundos: int = 60  # vida maxima do lock por sessao (>= timeout do LLM)
    chat_lock_espera_segundos: float = 5.0  # quanto uma mensagem espera a anterior terminar

    # Fuso de operação das unidades (slots guardam data/hora locais)
    app_timezone: str = "America/Sao_Paulo"
    # Faixa (hora local da unidade) em que o lembrete D-1 pode sair: [inicio, fim)
    lembrete_d1_hora_inicio: int = 9
    lembrete_d1_hora_fim: int = 20
    monthly_limit_usd: float = 200.00
    alert_threshold_pct: int = 80

    # WhatsApp / Evolution API
    evolution_api_url: str = "http://localhost:8080"
    evolution_api_key: str = ""
    whatsapp_instance: str = "medbot"
    whatsapp_provider: str = "evolution"  # "evolution" | "uazapi"
    # Segredo compartilhado com o provedor: enviado no header X-Webhook-Token a cada webhook
    whatsapp_webhook_token: str = ""

    # Telemedicina (Jitsi Meet). O servidor publico meet.jit.si serve so para demonstracao:
    # exige login de quem abre a sala e corta chamadas embutidas apos 5 minutos.
    jitsi_base_url: str = "https://meet.jit.si"
    jitsi_app_id: str = ""       # com app_id + app_secret, as salas exigem JWT (Jitsi proprio)
    jitsi_app_secret: str = ""
    portal_url: str = "http://localhost:4200"
    # Link do paciente: a sala aceita entrada ate N horas depois do fim do horario; os documentos
    # (receita/atestado) ficam baixaveis pelo link por N dias depois do fim da consulta
    teleconsulta_sala_horas_apos_fim: int = 4
    teleconsulta_documentos_dias: int = 30
    # URL publica da API (usada onde o Host da requisicao nao e confiavel, ex.: logo da sala Jitsi)
    api_public_url: str = ""
    # So com proxy reverso confiavel (CapRover/Nginx): usa o ULTIMO IP de X-Forwarded-For (o que o proprio proxy acrescentou).
    # Supoe um unico proxy confiavel: a porta da API NAO pode ficar exposta direto, so atras do proxy
    trusted_proxy: bool = False

    # Observabilidade
    metrics_token: str = ""          # se definido, GET /metrics exige Authorization: Bearer <token>
    sentry_dsn: str = ""             # GlitchTip ou Sentry; vazio = desligado
    sentry_ambiente: str = "desenvolvimento"
    sentry_amostragem_traces: float = 0.0
    # Preços dos modelos de produção (JSON, dólares por token), somados aos locais:
    # {"openai/gpt-4o-mini": {"input": 0.00000015, "output": 0.0000006}}
    precos_modelos: str = ""

    # SMS / Twilio
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_phone_number: str = ""

    # Email / SendGrid
    sendgrid_api_key: str = ""
    sendgrid_from_email: str = ""


SECRET_KEY_PADRAO = "change-me-in-production"


def validar_configuracao(cfg: "Settings") -> None:
    """Recusa subir fora do modo debug com a chave JWT de exemplo ou curta demais."""
    if cfg.debug:
        return
    if cfg.secret_key == SECRET_KEY_PADRAO or len(cfg.secret_key) < 32:
        raise RuntimeError("SECRET_KEY insegura: defina uma chave aleatoria com 32+ caracteres (ou use DEBUG=true em dev)")


settings = Settings()


# Roteamento de modelos por feature — NUNCA alterar sem aprovacao
ROUTING_RULES: dict[str, str] = {
    "saudacao": settings.model_economico,
    "coleta_dados": settings.model_economico,
    "triagem_clinica": settings.model_medico,
    "rag_protocolo": settings.model_rag,
    "caso_complexo": settings.model_premium,
    "agendamento": settings.model_economico,
}

# Licenciamento — trial e quotas por plano
TRIAL_DIAS: int = 14

PLANO_QUOTAS: dict[str, dict] = {
    "basico": {
        "max_medicos": 1,
        "max_consultas_mes": 100,
        "whatsapp": False,
        "canais": ["PORTAL", "INTERNO"],
    },
    "pro": {
        "max_medicos": 10,
        "max_consultas_mes": 1000,
        "whatsapp": True,
        "canais": ["PORTAL", "INTERNO", "WHATSAPP"],
    },
    "enterprise": {
        "max_medicos": None,  # ilimitado
        "max_consultas_mes": None,  # ilimitado
        "whatsapp": True,
        "canais": ["PORTAL", "INTERNO", "WHATSAPP"],
    },
}

# Precos por modelo (USD por token)
MODEL_PRICING: dict[str, dict[str, float]] = {
    "llama3.1:8b": {"input": 0.0, "output": 0.0},
    "cniongolo/biomistral:latest": {"input": 0.0, "output": 0.0},
    "nomic-embed-text": {"input": 0.0, "output": 0.0},
}

# Features para billing
FEATURES: list[str] = ["TRIAGEM", "AGENDAMENTO", "RAG", "RESUMO", "GERAL"]

# Deteccao de emergencia: lista de padroes em app/services/ia/triagem.py (T165)


