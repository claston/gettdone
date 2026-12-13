"""Optional acquisition research, separate from conversion quality and marketing consent."""

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator

SURVEY_ID = "acquisition_v1"
# Stable codes: change the survey version before changing the meaning of a question.
QUESTIONS = [
    {"id": "role", "title": "Em qual contexto você usa o OFX Simples?", "options": [
        {"value": "accounting", "label": "Escritório ou serviços de contabilidade"},
        {"value": "bpo", "label": "BPO financeiro para clientes"},
        {"value": "finance", "label": "Equipe financeira de uma empresa"},
        {"value": "owner", "label": "Gestão do meu próprio negócio"},
        {"value": "personal", "label": "Finanças pessoais"},
        {"value": "other", "label": "Outro contexto"},
    ]},
    {"id": "task", "title": "Qual é o principal destino do arquivo que você converteu?", "options": [
        {"value": "import", "label": "Importar em um sistema contábil ou financeiro"},
        {"value": "reconcile", "label": "Conferir ou conciliar movimentações"},
        {"value": "spreadsheet", "label": "Organizar ou analisar em uma planilha"},
        {"value": "share", "label": "Enviar para outra pessoa"},
        {"value": "other", "label": "Outra finalidade"},
    ]},
    {"id": "frequency", "title": "Nos últimos 3 meses, com que frequência você precisou fazer essa tarefa?", "options": [
        {"value": "daily", "label": "Todos ou quase todos os dias"},
        {"value": "weekly", "label": "Toda semana"},
        {"value": "monthly", "label": "Todo mês"},
        {"value": "occasional", "label": "Menos de uma vez por mês"},
        {"value": "first", "label": "Esta é a primeira vez"},
    ]},
    {"id": "alternative", "title": "Antes do OFX Simples, como você resolvia essa tarefa?", "options": [
        {"value": "manual", "label": "Digitava ou copiava os dados manualmente"},
        {"value": "free_tool", "label": "Usava outra ferramenta gratuita"},
        {"value": "paid_tool", "label": "Usava uma ferramenta paga"},
        {"value": "bank", "label": "Baixava o formato de que precisava no banco"},
        {"value": "someone", "label": "Pedia para outra pessoa fazer"},
        {"value": "first", "label": "Ainda não tinha feito essa tarefa"},
        {"value": "other", "label": "De outra forma"},
    ]},
    {"id": "source", "title": "Como você conheceu o OFX Simples pela primeira vez?", "options": [
        {"value": "search", "label": "Busca no Google ou outro buscador"},
        {"value": "referral", "label": "Indicação de alguém"},
        {"value": "social", "label": "Rede social ou vídeo"},
        {"value": "community", "label": "Grupo ou comunidade profissional"},
        {"value": "ad", "label": "Anúncio"},
        {"value": "ai", "label": "Assistente de inteligência artificial"},
        {"value": "other", "label": "Outra forma"},
        {"value": "unknown", "label": "Não lembro"},
    ]},
]
FIELDS = tuple(question["id"] for question in QUESTIONS)
ALLOWED = {question["id"]: {option["value"] for option in question["options"]} | {"skip"} for question in QUESTIONS}


class SurveyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    answers: dict[str, str] = Field(default_factory=dict, max_length=len(FIELDS))
    dismissed: bool = False

    @field_validator("answers")
    @classmethod
    def validate_answers(cls, answers):
        if any(key not in ALLOWED or value not in ALLOWED[key] for key, value in answers.items()):
            raise ValueError("Escolha uma das opções disponíveis na pesquisa.")
        return answers


def _key(identity):
    return (SURVEY_ID, "registered" if identity.identity_type == "user" else "anonymous", identity.identity_id)


def _state(row):
    answers = {field: row[field] for field in FIELDS if row and row[field] is not None}
    return {"survey_id": SURVEY_ID, "answers": answers, "complete": len(answers) == len(FIELDS),
            "dismissed": bool(row and row["dismissed_at"]), "questions": QUESTIONS}


def read_survey(service, *, identity):
    with service._lock, service._connect() as conn:
        row = service._fetchone(conn, "SELECT * FROM acquisition_survey WHERE survey_id=? AND identity_type=? AND identity_id=?",
                                _key(identity))
    return _state(row)


def save_survey(service, *, identity, update: SurveyUpdate):
    now = service.now_provider().isoformat()
    with service._lock, service._connect() as conn:
        # Per-column COALESCE keeps concurrent partial answers and retries idempotent across processes.
        service._execute(conn, f"""INSERT INTO acquisition_survey
            (survey_id, identity_type, identity_id, exposed_at, dismissed_at, {', '.join(FIELDS)})
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(survey_id, identity_type, identity_id) DO UPDATE SET
            dismissed_at=COALESCE(acquisition_survey.dismissed_at, excluded.dismissed_at),
            {', '.join(f'{field}=COALESCE(excluded.{field}, acquisition_survey.{field})' for field in FIELDS)}""",
            (*_key(identity), now, now if update.dismissed else None, *(update.answers.get(field) for field in FIELDS)))
        row = service._fetchone(conn, "SELECT * FROM acquisition_survey WHERE survey_id=? AND identity_type=? AND identity_id=?",
                                _key(identity))
        conn.commit()
    return _state(row)


def survey_summary(service, *, days=30, identity_type="all"):
    if identity_type not in {"all", "registered", "anonymous"}:
        raise ValueError("Unsupported identity_type")
    now = service.now_provider().astimezone(timezone.utc)
    local = now.astimezone(ZoneInfo("America/Sao_Paulo"))
    start = datetime.combine(local.date() - timedelta(days=max(1, min(days, 90)) - 1), time.min, tzinfo=local.tzinfo)
    where = """survey_id=? AND exposed_at>=? AND exposed_at<=?
        AND NOT EXISTS (SELECT 1 FROM users u WHERE s.identity_type='registered' AND u.id=s.identity_id AND u.is_admin)"""
    params = (SURVEY_ID, start.astimezone(timezone.utc).isoformat(), now.isoformat())
    if identity_type != "all":
        where += " AND identity_type=?"
        params += (identity_type,)
    started = " OR ".join(f"{field} IS NOT NULL" for field in FIELDS)
    complete = " AND ".join(f"{field} IS NOT NULL" for field in FIELDS)
    with service._lock, service._connect() as conn:
        totals = service._fetchone(conn, f"""SELECT COUNT(*) AS exposed,
            COALESCE(SUM(CASE WHEN {started} THEN 1 ELSE 0 END),0) AS started,
            COALESCE(SUM(CASE WHEN {complete} THEN 1 ELSE 0 END),0) AS completed,
            COALESCE(SUM(CASE WHEN dismissed_at IS NOT NULL THEN 1 ELSE 0 END),0) AS dismissed
            FROM acquisition_survey s WHERE {where}""", params)
        questions = []
        for question in QUESTIONS:
            field = question["id"]
            rows = service._fetchall(conn, f"""SELECT {field} AS value, COUNT(*) AS count FROM acquisition_survey s
                WHERE {where} AND {field} IS NOT NULL AND {field}<>'skip' GROUP BY {field}""", params)
            counts = {row["value"]: row["count"] for row in rows}
            questions.append({**question, "answered": sum(counts.values()),
                              "options": [{**option, "count": counts.get(option["value"], 0)} for option in question["options"]]})
        segments = service._fetchall(conn, f"""SELECT {', '.join(FIELDS)}, COUNT(*) AS count FROM acquisition_survey s
            WHERE {where} AND {complete} GROUP BY {', '.join(FIELDS)} ORDER BY count DESC, {', '.join(FIELDS)} LIMIT 30""", params)
    return {"survey_id": SURVEY_ID, "start_at": start.isoformat(), "end_at": now.isoformat(), **dict(totals),
            "questions": questions, "segments": [dict(row) for row in segments], "segment_limit": 30}
