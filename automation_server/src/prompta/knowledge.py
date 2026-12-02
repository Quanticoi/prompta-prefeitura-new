import hashlib
import os
import re
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from psycopg.types.json import Jsonb

from .db import event, transaction
from .identity import Input, principal, require
from .policies import normalize

router = APIRouter(prefix="/api/v1")
EMBEDDING_MODEL = os.getenv("PRODUCT_EMBEDDING_MODEL", "models/gemini-embedding-001")
LEXICAL = EMBEDDING_MODEL == "lexical-test"
DIMENSION = 256 if LEXICAL else 768
COLLECTION = (
    "boletins_lexical_v1"
    if LEXICAL
    else "boletins_"
    + hashlib.sha256(EMBEDDING_MODEL.encode()).hexdigest()[:12]
    + "_768_v1"
)


def vectorize(text, *, query=True, run=None):
    if not LEXICAL:
        from langchain_google_genai import GoogleGenerativeAIEmbeddings
        from .editorial import PERSONAL_ID

        safe = re.sub(
            r"[\w.+-]+@[\w.-]+\.[\w-]+",
            "[e-mail mascarado]",
            PERSONAL_ID.sub("[identificador mascarado]", text),
        )
        if len(safe) > 8000:
            raise ValueError("Entrada de embedding excede o limite")
        with transaction() as c:
            call = c.execute(
                "INSERT INTO model_calls(run,agent,model) VALUES(%s,'embedding',%s) RETURNING id",
                (run, EMBEDDING_MODEL),
            ).fetchone()["id"]
        result = "erro"
        try:
            embedder = GoogleGenerativeAIEmbeddings(
                model=EMBEDDING_MODEL, request_options={"timeout": 60}
            )
            vector = embedder.embed_query(
                safe,
                task_type="RETRIEVAL_QUERY" if query else "RETRIEVAL_DOCUMENT",
                output_dimensionality=DIMENSION,
            )
            if len(vector) != DIMENSION:
                raise ValueError("Dimensão de embedding incompatível")
            result = "ok"
            return vector
        finally:
            with transaction() as c:
                c.execute(
                    "UPDATE model_calls SET result=%s,ended=now() WHERE id=%s",
                    (result, call),
                )
    vector = [0.0] * 256
    for term in normalize(text).split():
        vector[hashlib.sha256(term.encode()).digest()[0]] += 1
    return vector


class Question(Input):
    question: str = Field(min_length=2, max_length=1000)
    journal: str | None = None
    include_homologacao: bool = False


@router.post("/conversations", status_code=201)
def start(source_run: UUID | None = None, user=Depends(principal)):
    require(user, "history.read")
    with transaction() as c:
        if source_run:
            source = c.execute(
                "SELECT journal FROM runs WHERE id=%s", (source_run,)
            ).fetchone()
            if not source:
                raise HTTPException(404, "Execução indisponível")
            require(user, "runs.read", source["journal"])
        return c.execute(
            "INSERT INTO conversations(owner_id,source_run) VALUES(%s,%s) RETURNING id",
            (user["id"], source_run),
        ).fetchone()


@router.post("/conversations/{conversation}/messages")
def answer(
    conversation: UUID, body: Question, request: Request, user=Depends(principal)
):
    from qdrant_client import QdrantClient, models

    require(user, "history.read", body.journal)
    mode = "homologacao" if body.include_homologacao else "producao"
    with transaction() as c:
        record = c.execute(
            """SELECT c.id,c.source_run,r.journal,r.mode FROM conversations c LEFT JOIN runs r ON r.id=c.source_run
            WHERE c.id=%s AND owner_id=%s AND expires>now()""",
            (conversation, user["id"]),
        ).fetchone()
        if not record:
            raise HTTPException(404, "Conversa indisponível")
        if record["source_run"]:
            require(user, "runs.read", record["journal"])
            if body.journal and body.journal != record["journal"]:
                raise HTTPException(404, "Diário fora do contexto")
            body = body.model_copy(update={"journal": record["journal"]})
            mode = record["mode"]
        scope = [
            r["id"]
            for r in c.execute(
                "SELECT id FROM journals WHERE (%s OR id=ANY(%s)) AND (%s::text IS NULL OR id=%s)",
                (user["role"] == "root", user["scopes"], body.journal, body.journal),
            )
        ]
        citations = []
        text = "Cobertura insuficiente para responder à pergunta."
        terms = normalize(body.question)
        if "quant" in terms and "rejeitad" in terms:
            require(user, "runs.read")
            count = c.execute(
                "SELECT count(*) AS n FROM runs WHERE journal=ANY(%s) AND status='REJEITADO' AND mode=%s",
                (scope, mode),
            ).fetchone()["n"]
            text = f"{count} boletim(ns) rejeitado(s) no escopo consultado."
            citations = [
                {
                    "kind": "agregação",
                    "journals": scope,
                    "status": "REJEITADO",
                    "unit": "execuções",
                    "count": count,
                }
            ]
        elif scope:
            current_runs = [
                str(row["run"])
                for row in c.execute(
                    """SELECT v.run FROM current_reports v JOIN runs r ON r.id=v.run
                       WHERE r.journal=ANY(%s) AND r.mode=%s AND r.status='APROVADO'""",
                    (scope, mode),
                )
            ]
            client = QdrantClient(url="http://qdrant:6333", timeout=3)
            try:
                hits = client.search(
                    collection_name=COLLECTION,
                    query_vector=vectorize(body.question),
                    limit=10,
                    score_threshold=0.1 if LEXICAL else 0.15,
                    query_filter=models.Filter(
                        must=[
                            models.FieldCondition(
                                key="run", match=models.MatchAny(any=current_runs)
                            ),
                            models.FieldCondition(
                                key="journal_id", match=models.MatchAny(any=scope)
                            ),
                            models.FieldCondition(
                                key="mode", match=models.MatchValue(value=mode)
                            ),
                            models.FieldCondition(
                                key="visibility",
                                match=models.MatchValue(value="approved"),
                            ),
                        ]
                    ),
                )
            except Exception:
                hits = []
            for hit in hits:
                data = hit.payload
                match = c.execute(
                    """SELECT p.artifact->'items'->%s::int AS item,r.edition,r.journal FROM reports p
                   JOIN current_reports current ON current.run=p.run AND current.version=p.version JOIN runs r ON r.id=p.run WHERE p.run=%s AND p.version=%s AND p.decision='aprovar' AND
                   r.mode=%s AND r.status='APROVADO' AND r.journal=ANY(%s)""",
                    (data["item"], data["run"], data["version"], mode, scope),
                ).fetchone()
                if match and match["item"]:
                    item = match["item"]
                    citations.append(
                        {
                            "report": data["run"],
                            "version": data["version"],
                            "journal": match["journal"],
                            "edition": str(match["edition"]),
                            "summary": item["summary"],
                            "sources": [
                                {"url": e["url"], "page": e["page"], "id": e["id"]}
                                for e in item["evidence"]
                            ],
                        }
                    )
            if citations:
                text = "\n".join(
                    f"[{i}] {x['summary']}" for i, x in enumerate(citations, 1)
                )
        if citations and citations[0].get("report") and not LEXICAL:
            from .editorial import generate

            class Claim(Input):
                statement: str = Field(min_length=1, max_length=1200)
                refs: list[int] = Field(min_length=1, max_length=10)

            class CitedAnswer(Input):
                claims: list[Claim] = Field(max_length=10)

            previous = c.execute(
                "SELECT question FROM messages WHERE conversation=%s ORDER BY id DESC LIMIT 2",
                (conversation,),
            ).fetchall()
            data = {
                "pergunta": body.question,
                "perguntas_anteriores": [p["question"] for p in previous],
                "evidências": [
                    {"id": i, "resumo": item["summary"], "edição": item["edition"]}
                    for i, item in enumerate(citations, 1)
                ],
            }
            response = generate(
                None,
                "histórico",
                "Use somente as evidências do turno atual. Responda cada afirmação com os IDs "
                "que a sustentam. Retorne lista vazia quando a cobertura for insuficiente.",
                data,
                CitedAnswer,
                conversation=conversation,
            )
            if any(
                r < 1 or r > len(citations)
                for claim in response.claims
                for r in claim.refs
            ):
                raise HTTPException(
                    422, "Referência devolvida pelo modelo não consta na consulta"
                )
            text = (
                "\n".join(
                    claim.statement + " " + ", ".join(f"[{r}]" for r in claim.refs)
                    for claim in response.claims
                )
                or "Cobertura insuficiente para responder à pergunta."
            )
        current = principal(request)
        require(current, "history.read", body.journal)
        if current["role"] != "root" and set(scope) - set(current["scopes"]):
            raise HTTPException(403, "Escopo alterado durante a consulta")
        c.execute(
            "INSERT INTO messages(conversation,question,answer,citations) VALUES(%s,%s,%s,%s)",
            (conversation, body.question, text, Jsonb(citations)),
        )
        if record["source_run"]:
            require(current, "runs.read", record["journal"])
            c.execute(
                """INSERT INTO agent_steps(run,version,attempt,step,actor,code,inputs,outputs,evidence,started)
              VALUES(%s,COALESCE((SELECT max(version) FROM reports WHERE run=%s),0),1,'consulta','Histórico','REFERENCIAS_CONSULTADAS','[]',%s,'[]',now())""",
                (
                    record["source_run"],
                    record["source_run"],
                    Jsonb(
                        [
                            {"report": x["report"], "version": x["version"]}
                            for x in citations
                            if "report" in x
                        ]
                    ),
                ),
            )
        event(
            c,
            "history.query",
            user["id"],
            body.journal,
            record["source_run"],
            results=len(citations),
        )
        return {
            "answer": text,
            "citations": citations,
            "journals": scope,
            "mode": mode,
        }
