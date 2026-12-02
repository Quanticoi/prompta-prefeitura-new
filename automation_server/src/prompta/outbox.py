import logging
import time

from .db import transaction
from .worker import app


def dispatch():
    with transaction() as c:
        c.execute("""UPDATE outbox SET status='RESULTADO_INCERTO' WHERE topic='delivery'
                  AND status='EM_ENVIO' AND next_at<now()""")
        row = c.execute("""SELECT * FROM outbox WHERE status='PENDENTE' AND next_at<=now()
                       ORDER BY next_at,id LIMIT 1 FOR UPDATE SKIP LOCKED""").fetchone()
        if not row:
            return False
        app.send_task(
            "prompta.process", args=[row["id"]], queue=row["topic"], retry=False
        )
        # Reapresentar uma mensagem perdida. O consumidor serializa pelo ID em PostgreSQL.
        c.execute(
            "UPDATE outbox SET next_at=now()+interval '90 seconds' WHERE id=%s",
            (row["id"],),
        )
        return True


def main():
    while True:
        try:
            if not dispatch():
                time.sleep(1)
        except Exception as exc:
            logging.warning("Publicação adiada (%s)", type(exc).__name__)
            time.sleep(5)


if __name__ == "__main__":
    main()
