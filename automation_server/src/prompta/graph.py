"""Checkpoint por execução. O estado do grafo contém somente referências."""

import os
from typing import TypedDict

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt


class ReviewState(TypedDict, total=False):
    run_id: str
    version: int
    review_ready: bool
    decision: str


def setup():
    with PostgresSaver.from_conn_string(os.environ["PRODUCT_DATABASE_URL"]) as saver:
        saver.setup()


def advance(conn, row, version, prepare, *, resume=False):
    run = row["id"]
    config = {"configurable": {"thread_id": str(run)}}

    def prepare_once(state):
        report = conn.execute(
            "SELECT 1 FROM reports WHERE run=%s AND version=%s", (run, version)
        ).fetchone()
        if not report:
            prepare(conn, row, version)
            conn.commit()
        ready = bool(
            conn.execute(
                "SELECT 1 FROM reports WHERE run=%s AND version=%s", (run, version)
            ).fetchone()
        )
        return {"review_ready": ready}

    def human_review(state):
        interrupt({"run_id": str(run), "version": version})
        result = conn.execute(
            "SELECT decision FROM reports WHERE run=%s AND version=%s", (run, version)
        ).fetchone()
        if not result or not result["decision"]:
            raise ValueError("Decisão não registrada")
        return {"decision": result["decision"]}

    with PostgresSaver.from_conn_string(os.environ["PRODUCT_DATABASE_URL"]) as saver:
        builder = StateGraph(ReviewState)
        builder.add_node("prepare", prepare_once)
        builder.add_node("review", human_review)
        builder.add_edge(START, "prepare")
        builder.add_conditional_edges(
            "prepare", lambda state: "review" if state["review_ready"] else END
        )
        builder.add_edge("review", END)
        graph = builder.compile(checkpointer=saver)
        snapshot = graph.get_state(config)
        if resume:
            if snapshot.values.get("version") == version and snapshot.next:
                graph.invoke(Command(resume={"version": version}), config)
            return
        if snapshot.values.get("version") == version:
            if snapshot.next and "review" not in snapshot.next:
                graph.invoke(None, config)
            return
        graph.invoke({"run_id": str(run), "version": version, "decision": ""}, config)
