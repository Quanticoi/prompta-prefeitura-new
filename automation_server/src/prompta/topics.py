"""Orientações editoriais versionadas e aplicadas ao diário no instante da decisão."""

from datetime import datetime
import re
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import Field, field_validator, model_validator
from psycopg.types.json import Jsonb
from .db import event, transaction
from .identity import Input, principal, require
from .policies import normalize

router = APIRouter(prefix="/api/v1")
CURRENT = """ FROM topic_requests t JOIN LATERAL
 (SELECT * FROM topic_revisions WHERE topic=t.id ORDER BY revision DESC LIMIT 1) v ON true """


class TopicRule(Input):
    name: str = Field(min_length=2, max_length=200)
    aliases: list[str] = Field(default_factory=list, max_length=40)
    context: list[str] = Field(default_factory=list, max_length=30)
    exceptions: list[str] = Field(default_factory=list, max_length=30)
    category: Literal["todas", "propositiva"] = "todas"

    @field_validator("name")
    @classmethod
    def identified(cls, v):
        if normalize(v) in {
            "",
            "tema",
            "assunto",
            "esse assunto",
            "este assunto",
            "esse tema",
            "essa pauta",
        }:
            raise ValueError("Identifique a pauta pelo nome")
        return v.strip()

    @field_validator("aliases", "context", "exceptions")
    @classmethod
    def valid_terms(cls, terms):
        if any(not normalize(t) or len(t) > 200 for t in terms):
            raise ValueError("Expressão vazia ou longa")
        return list(dict.fromkeys(t.strip() for t in terms))


class Proposal(Input):
    instruction: str = Field(min_length=3, max_length=2000)
    rule: TopicRule
    source_run: UUID | None = None
    source_version: int | None = Field(default=None, ge=1)
    source_item: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def complete_origin(self):
        if (
            len(
                {
                    v is None
                    for v in (self.source_run, self.source_version, self.source_item)
                }
            )
            != 1
        ):
            raise ValueError("Indique execução, versão e pauta de origem")
        return self


class Suggestion(Input):
    instruction: str = Field(min_length=3, max_length=2000)
    selected_title: str = Field(default="", max_length=300)


@router.post("/journals/{journal}/topics/suggest")
def suggest(journal: str, body: Suggestion, user=Depends(principal)):
    require(user, "topic.propose", journal)
    # Uma referência explícita ou o título escolhido ancora a sugestão antes da confirmação.
    names = re.findall(r'[“"]([^"”]{2,200})[”"]', body.instruction)
    name = body.selected_title.strip() or (names[0] if names else "")
    if not name:
        raise HTTPException(
            422, "Selecione a pauta ou identifique o tema entre aspas na orientação."
        )
    category = (
        "propositiva"
        if re.search(
            r"(somente|apenas) (as )?(pautas )?propositivas",
            normalize(body.instruction),
        )
        else "todas"
    )
    return TopicRule(
        name=name[:200], aliases=[n for n in names if n != name], category=category
    )


class Change(Input):
    state: Literal["ATIVO", "RECUSADO", "LIBERADO"]
    reason: str = Field(min_length=2, max_length=1500)
    rule: TopicRule
    starts: datetime
    ends: datetime | None = None

    @model_validator(mode="after")
    def valid_window(self):
        if self.starts.tzinfo is None or (
            self.ends is not None
            and (self.ends.tzinfo is None or self.ends <= self.starts)
        ):
            raise ValueError("Informe uma vigência válida com fuso horário")
        return self


def active_topics(c, journal):
    return c.execute(
        """SELECT t.id,v.revision,v.config FROM topic_requests t JOIN LATERAL
          (SELECT * FROM topic_revisions WHERE topic=t.id AND
           (state!='ATIVO' OR starts<=clock_timestamp()) ORDER BY revision DESC LIMIT 1) v ON true"""
        + " WHERE t.journal=%s AND v.state='ATIVO' AND v.starts<=clock_timestamp() AND (v.ends IS NULL OR v.ends>clock_timestamp()) ORDER BY t.id",
        (journal,),
    ).fetchall()


def match_topics(act, topics):
    text = (
        " "
        + normalize(
            " ".join(str(act.get(key) or "") for key in ("title", "unit", "text"))
        )
        + " "
    )

    def contains(phrase):
        return " " + normalize(phrase) + " " in text

    for topic in topics:
        rule = topic["config"]
        category = act.get("category")
        if rule["category"] != "todas" and category not in (None, rule["category"]):
            continue
        matches = [p for p in [rule["name"], *rule["aliases"]] if contains(p)]
        approximate = False
        if not matches:
            # Palavras distintivas separadas ajudam a encontrar uma paráfrase.
            # Essa evidência nunca autoriza exclusão automática.
            ignored = {
                "programa",
                "projeto",
                "municipal",
                "estadual",
                "publico",
                "publica",
                "sobre",
                "para",
                "dos",
                "das",
            }
            words = set(text.split())
            for phrase in [rule["name"], *rule["aliases"]]:
                anchors = {
                    w
                    for w in normalize(phrase).split()
                    if len(w) > 3 and w not in ignored
                }
                if len(anchors) >= 2 and anchors.issubset(words):
                    matches = [phrase]
                    approximate = True
                    break
            if not matches:
                continue
        sections = [
            normalize(s)
            for s in re.split(
                r"\n\s*\n|;\s+|\bOutro assunto\b",
                str(act.get("text") or ""),
                flags=re.I,
            )
            if normalize(s)
        ]

        def has(section, phrase):
            return " " + normalize(phrase) + " " in " " + section + " "

        matched_sections = [s for s in sections if any(has(s, p) for p in matches)]
        if any(contains(t) for t in rule["exceptions"]) and (
            len(sections) <= 1
            or (
                matched_sections
                and all(
                    any(has(s, t) for t in rule["exceptions"]) for s in matched_sections
                )
            )
        ):
            continue
        context = any(contains(t) for t in rule["context"])
        definite = context or (
            not rule["context"] and any(len(normalize(p).split()) >= 2 for p in matches)
        )
        if rule["category"] != "todas" and category is None:
            definite = False
        if approximate or (matched_sections and len(matched_sections) < len(sections)):
            definite = False
        return {
            "code": "TOPIC_EMBARGO_MATCH" if definite else "TOPIC_REVIEW_REQUIRED",
            "topic": str(topic["id"]),
            "revision": topic["revision"],
            "term": matches[0],
            "publication": str(act.get("id", "")),
            "artifact": act.get("artifact"),
            "page": act.get("page"),
        }
    return None


def report_hit(artifact, topics):
    for item in artifact["items"]:
        for e in item["evidence"]:
            hit = match_topics(
                {
                    **e,
                    "title": item["title"],
                    "text": item["summary"] + " " + str(e.get("text") or ""),
                },
                topics,
            )
            if hit:
                return hit
    return None


def guard_report(c, journal, artifact):
    hit = report_hit(artifact, active_topics(c, journal))
    if hit:
        raise ValueError("Pauta atingida por restrição editorial. Reprocesse a edição.")


def invalidate_pending(c, journal, topics):
    changed = 0
    rows = c.execute(
        """SELECT r.id,p.version,p.artifact FROM runs r JOIN reports p ON p.run=r.id
      WHERE r.journal=%s AND ((r.status='EM_REVISAO' AND p.decision IS NULL) OR
        (r.status='APROVADO' AND EXISTS(SELECT 1 FROM outbox o WHERE o.run=p.run AND o.version=p.version
        AND o.topic='delivery' AND o.status='PENDENTE'))) FOR UPDATE OF r,p""",
        (journal,),
    ).fetchall()
    for row in rows:
        hit = report_hit(row["artifact"], topics)
        if not hit:
            continue
        c.execute(
            "UPDATE runs SET status='BLOQUEADO_QUALIDADE',findings=%s WHERE id=%s",
            (
                Jsonb(
                    {
                        "passed": False,
                        "reason": "Restrição de pauta. Reprocesse a edição.",
                        "evidence": hit,
                    }
                ),
                row["id"],
            ),
        )
        c.execute(
            "UPDATE outbox SET status='BLOQUEADO_EDITORIAL' WHERE run=%s AND version=%s AND topic='delivery' AND status='PENDENTE'",
            (row["id"], row["version"]),
        )
        event(
            c,
            "topic.block",
            journal=journal,
            run=row["id"],
            version=row["version"],
            **hit,
        )
        changed += 1
    return changed


@router.get("/journals/{journal}/topics")
def topics(journal: str, user=Depends(principal)):
    if "topic.manage" not in user["permissions"]:
        require(user, "topic.propose", journal)
    else:
        require(user, "topic.manage", journal)
    with transaction() as c:
        rows = c.execute(
            "SELECT t.*,v.revision,v.config,v.state,v.starts,v.ends,v.reason,v.changed,v.actor AS changed_by"
            + CURRENT
            + " WHERE t.journal=%s AND (%s OR t.actor=%s) ORDER BY v.changed DESC",
            (journal, "topic.manage" in user["permissions"], user["id"]),
        ).fetchall()
        if "topic.manage" not in user["permissions"]:
            for row in rows:
                row.pop("reason")
                row.pop("changed_by")
        return rows


@router.post("/journals/{journal}/topics", status_code=201)
def propose(journal: str, body: Proposal, user=Depends(principal)):
    require(user, "topic.propose", journal)
    with transaction() as c:
        if not c.execute("SELECT 1 FROM journals WHERE id=%s", (journal,)).fetchone():
            raise HTTPException(404, "Diário indisponível")
        if body.source_run is not None:
            origin = c.execute(
                """SELECT p.decision,p.artifact->'items'->%s::int AS item FROM reports p JOIN runs r ON r.id=p.run
              WHERE r.journal=%s AND p.run=%s AND p.version=%s""",
                (body.source_item, journal, body.source_run, body.source_version),
            ).fetchone()
            if not origin or not origin["item"]:
                raise HTTPException(404, "Pauta indisponível")
            require(
                user,
                "history.read" if origin["decision"] == "aprovar" else "review.decide",
                journal,
            )
        row = c.execute(
            """INSERT INTO topic_requests(journal,actor,requested,source_run,source_version,source_item)
           VALUES(%s,%s,%s,%s,%s,%s) RETURNING id""",
            (
                journal,
                user["id"],
                body.instruction,
                body.source_run,
                body.source_version,
                body.source_item,
            ),
        ).fetchone()
        c.execute(
            """INSERT INTO topic_revisions(topic,revision,state,config,starts,reason,actor)
           VALUES(%s,1,'PROPOSTO',%s,now(),'',%s)""",
            (row["id"], Jsonb(body.rule.model_dump()), user["id"]),
        )
        event(
            c,
            "topic.proposed",
            user["id"],
            journal,
            body.source_run,
            topic=str(row["id"]),
        )
        return {**row, "state": "PROPOSTO", "revision": 1}


@router.get("/journals/{journal}/topics/{topic}/revisions")
def revisions(journal: str, topic: UUID, user=Depends(principal)):
    require(user, "topic.manage", journal)
    with transaction() as c:
        rows = c.execute(
            """SELECT v.*,u.name AS actor_name,ARRAY(
              SELECT s.run FROM agent_steps s JOIN runs r ON r.id=s.run WHERE r.journal=t.journal
              AND s.evidence @> jsonb_build_array(jsonb_build_object('topic',v.topic::text,'revision',v.revision))
              UNION SELECT e.run FROM events e WHERE e.journal=t.journal AND e.action='topic.block'
              AND e.detail @> jsonb_build_object('topic',v.topic::text,'revision',v.revision)
            ) AS affected_runs FROM topic_revisions v JOIN topic_requests t ON t.id=v.topic JOIN users u ON u.id=v.actor
          WHERE t.journal=%s AND t.id=%s ORDER BY revision DESC""",
            (journal, topic),
        ).fetchall()
        if not rows:
            raise HTTPException(404, "Restrição indisponível")
        return rows


@router.post("/journals/{journal}/topics/{topic}/revisions")
def change(
    journal: str,
    topic: UUID,
    body: Change,
    if_match: int = Header(ge=1),
    user=Depends(principal),
):
    require(user, "topic.manage", journal)
    with transaction() as c:
        c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,42))", (journal,))
        row = c.execute(
            "SELECT v.revision,v.state" + CURRENT + " WHERE t.journal=%s AND t.id=%s",
            (journal, topic),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Restrição indisponível")
        allowed = {"PROPOSTO": {"RECUSADO", "ATIVO"}, "ATIVO": {"ATIVO", "LIBERADO"}}
        if row["revision"] != if_match or body.state not in allowed.get(
            row["state"], set()
        ):
            raise HTTPException(409, "Estado ou versão divergente")
        revision = if_match + 1
        c.execute(
            "INSERT INTO topic_revisions(topic,revision,state,config,starts,ends,reason,actor) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                topic,
                revision,
                body.state,
                Jsonb(body.rule.model_dump()),
                body.starts,
                body.ends,
                body.reason.strip(),
                user["id"],
            ),
        )
        impact = (
            invalidate_pending(c, journal, active_topics(c, journal))
            if body.state == "ATIVO"
            else 0
        )
        event(
            c,
            "topic.changed",
            user["id"],
            journal,
            topic=str(topic),
            revision=revision,
            state=body.state,
            affected=impact,
        )
        return {"revision": revision, "affected": impact, "state": body.state}
