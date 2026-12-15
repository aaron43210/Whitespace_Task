# Data issues log: prints the latest published batch's ops.data_issue rows as Markdown.
# Run: docker compose run --rm -T ingest python -m app.ingest.issues_report > docs/data_issues_log.md
import psycopg

from app import config

ACTION_MEANING = {
    "block": "not used anywhere",
    "flag": "used, and marked in the views",
    "correct": "fixed, with the note below",
}


def main():
    with psycopg.connect(config.DATABASE_URL) as conn:
        batch = conn.execute("SELECT batch_id, as_of, loaded_at, files FROM ops.ingest_batch"
                             " WHERE status = 'published' ORDER BY snapshot_version DESC LIMIT 1").fetchone()
        batch_id, as_of, loaded_at, files = batch
        rows = conn.execute("SELECT file, row_no, row_key, column_name, bad_value, rule_id, action, note"
                            " FROM ops.data_issue WHERE batch_id = %s ORDER BY rule_id = 'R16', file, row_no", (batch_id,)).fetchall()

    # Header
    print("# Data issues log")
    print()
    print("Generated from `ops.data_issue` for batch " + str(batch_id) + " (as of " + str(as_of) + ", loaded " + loaded_at.strftime("%Y-%m-%d %H:%M UTC") + ").")
    print("Row = file line number (header = line 1). Source files are never edited.")
    print()
    for action, meaning in ACTION_MEANING.items():
        count = 0
        for row in rows:
            if row[6] == action:
                count = count + 1
        print("- **" + action + "** (" + meaning + "): " + str(count))
    print()

    # One table row per issue
    print("| # | File : row | Key | Column | Bad value | Rule | Action | How the tool handles it |")
    print("|---|---|---|---|---|---|---|---|")
    number = 0
    for file_name, row_no, key, column, bad_value, rule_id, action, note in rows:
        number = number + 1
        if bad_value is None:
            shown_value = ""
        elif bad_value == "":
            shown_value = "(empty)"
        else:
            shown_value = "`" + bad_value + "`"
        print("| " + " | ".join([str(number), file_name + " : " + str(row_no), key or "", column or "", shown_value, rule_id, action, note]) + " |")


if __name__ == "__main__":
    main()
