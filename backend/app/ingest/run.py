# Ingest pipeline: read -> contract -> rules -> publish in one transaction (PRD 9.1)
# Run: python -m app.ingest.run /data
import logging
import sys

import psycopg
from psycopg.types.json import Jsonb

from app import config
from app.ingest import clean as clean_module
from app.ingest import contract, rules

logger = logging.getLogger("ingest")


def publish(conn, batch_id, issues, clean):
    """Purpose: replace the tenant's core and Restricted rows with this batch, then bump snapshot_version.
    Runs inside the caller's transaction, so a failure leaves the previous snapshot intact (FR-5)."""
    tenant = config.TENANT_ID
    with conn.cursor() as cur:
        # Step 1: data issues for this batch
        for issue in issues:
            cur.execute(
                "INSERT INTO ops.data_issue (batch_id, file, row_no, row_key, column_name, bad_value, rule_id, action, note)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (batch_id, issue["file"], issue["row_no"], issue["key"], issue["column_name"], issue["bad_value"],
                 issue["rule_id"], issue["action"], issue["note"]))

        # Step 2: clear the previous snapshot, children first
        for table in ["restricted.session_private", "core.session", "core.goal_level", "core.goal", "core.coachee", "core.coach"]:
            cur.execute("DELETE FROM " + table + " WHERE tenant_id = %s", (tenant,))

        # Step 3: insert the clean rows with lineage (batch_id, source_row_no)
        for coach in clean["coaches"]:
            cur.execute("INSERT INTO core.coach VALUES (%s, %s, %s, %s, %s, %s, %s)",
                        (tenant, coach["coach_id"], coach["display_name"], coach["languages"],
                         coach["max_active_coachees"], batch_id, coach["source_row_no"]))
        for c in clean["coachees"]:
            cur.execute("INSERT INTO core.coachee VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (tenant, c["coachee_id"], c["display_name"], c["bank"], c["sub_sector"], c["location"],
                         c["function"], c["role_type"], c["nat_track"], c["coach_id"], c["sponsor_id"],
                         c["sponsor_role"], c["engagement_start"], c["engagement_end"], batch_id, c["source_row_no"]))
        for goal in clean["goals"]:
            cur.execute("INSERT INTO core.goal VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                        (tenant, goal["goal_id"], goal["coachee_id"], goal["statement"], goal["competency"],
                         goal["baseline"], batch_id, goal["source_row_no"]))
        for level in clean["levels"]:
            cur.execute("INSERT INTO core.goal_level (tenant_id, goal_id, level, description, source) VALUES (%s, %s, %s, %s, 'csv')",
                        (tenant, level["goal_id"], level["level"], level["description"]))
        for s in clean["sessions"]:
            cur.execute("INSERT INTO core.session VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                        (tenant, s["session_id"], s["goal_id"], s["session_date"], s["gas_rating"],
                         s["commitments_made"], s["commitments_kept"], s["sponsor_checkin"], batch_id, s["source_row_no"]))
            # Restricted split: the note is encrypted with a key that lives only in the app env
            cur.execute("INSERT INTO restricted.session_private VALUES (%s, %s, %s, pgp_sym_encrypt(%s, %s), %s)",
                        (tenant, s["session_id"], s["coach_id"], s["private_note"], config.PRIVATE_NOTE_KEY, s["escalation"]))

        # Step 4: mark published with the next snapshot version
        cur.execute("SELECT coalesce(max(snapshot_version), 0) + 1 FROM ops.ingest_batch WHERE tenant_id = %s", (tenant,))
        version = cur.fetchone()[0]
        cur.execute("UPDATE ops.ingest_batch SET status = 'published', snapshot_version = %s WHERE batch_id = %s",
                    (version, batch_id))
    return version


def main(folder):
    """Purpose: load one folder of CSVs as a batch. Returns a process exit code."""
    tenant = config.TENANT_ID
    with psycopg.connect(config.DATABASE_URL) as conn:
        # Step 1: read files and check the contract
        try:
            rows, file_info = contract.read_files(folder)
        except contract.ContractError as error:
            logger.error("Batch rejected: %s", error)
            with conn.cursor() as cur:
                cur.execute("SELECT count(*) FROM ops.ingest_batch WHERE tenant_id = %s AND status = 'published'", (tenant,))
                has_snapshot = cur.fetchone()[0] > 0
            # Keep serving the last good snapshot if there is one
            if has_snapshot:
                return 0
            return 1
        batch_hash = contract.files_hash(file_info)

        # Step 2: same files as a previous batch -> nothing to do (FR-1)
        with conn.cursor() as cur:
            cur.execute("SELECT batch_id FROM ops.ingest_batch WHERE tenant_id = %s AND files_hash = %s", (tenant, batch_hash))
            existing = cur.fetchone()
        if existing is not None:
            logger.info("Same files as batch %s: no-op", existing[0])
            return 0

        # Step 3: land the raw rows, run the rules, publish, all in one transaction
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute("INSERT INTO ops.ingest_batch (tenant_id, as_of, files_hash, files, status)"
                            " VALUES (%s, %s, %s, %s, 'landed') RETURNING batch_id",
                            (tenant, config.AS_OF, batch_hash, Jsonb(file_info)))
                batch_id = cur.fetchone()[0]
                for file_name, file_rows in rows.items():
                    for row in file_rows:
                        cur.execute("INSERT INTO raw.csv_row VALUES (%s, %s, %s, %s)",
                                    (batch_id, file_name, row["_row"], Jsonb(row)))
            ctx = rules.run_rules(rows, config.AS_OF)
            clean = clean_module.build_clean(ctx)
            version = publish(conn, batch_id, ctx.issues, clean)

        logger.info("Batch %s published as snapshot %s: %s issues, %s coachees, %s goals, %s sessions",
                    batch_id, version, len(ctx.issues), len(clean["coachees"]), len(clean["goals"]), len(clean["sessions"]))
        return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    sys.exit(main(sys.argv[1]))
