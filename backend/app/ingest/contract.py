# Data contract: the files and columns the ingest expects (PRD 9.3.1)
import csv
import hashlib
import io
import os

FILES = {
    "coaches.csv": ["coach_id", "coach_name", "languages", "max_active_coachees"],
    "coachees.csv": ["coachee_id", "display_name", "bank", "sub_sector", "location", "function",
                     "role_type", "nationalisation_track", "coach_id", "sponsor_role",
                     "engagement_start", "engagement_end"],
    "goals.csv": ["goal_id", "coachee_id", "goal_statement", "competency", "level_minus2", "level_minus1",
                  "level_0", "level_plus1", "level_plus2", "baseline_rating"],
    "sessions.csv": ["session_id", "goal_id", "coachee_id", "session_date", "gas_rating", "commitments_made",
                     "commitments_kept", "sponsor_checkin", "private_note", "escalation_flag"],
}

LEVEL_COLUMNS = [(-2, "level_minus2"), (-1, "level_minus1"), (0, "level_0"), (1, "level_plus1"), (2, "level_plus2")]


class ContractError(Exception):
    """Raised when a file or a required column is missing: the whole batch is rejected."""


def read_files(folder):
    """Purpose: read the 4 CSVs and check them against the contract.
    Arguments: folder - path holding the files.
    Returns: (rows_by_file, file_info) where rows_by_file maps file -> list of dicts
             (each dict has '_row', the file line number, header = line 1)
             and file_info is a list of {name, sha256, rows}.
    Raises: ContractError on a missing file, a missing column or a row of the wrong width."""
    rows_by_file = {}
    file_info = []
    for file_name in sorted(FILES):
        path = os.path.join(folder, file_name)
        if not os.path.exists(path):
            raise ContractError("missing file: " + file_name)

        # Hash the exact bytes so the same files give the same batch
        with open(path, "rb") as raw_file:   # with closes the file automatically
            content = raw_file.read()
        sha256 = hashlib.sha256(content).hexdigest()

        # utf-8-sig drops a byte-order mark if a spreadsheet added one; StringIO preserves quoted newlines
        reader = csv.reader(io.StringIO(content.decode("utf-8-sig"), newline=""))
        header = next(reader)
        header = [column.strip() for column in header]

        # Check every required column is present
        for column in FILES[file_name]:
            if column not in header:
                raise ContractError(file_name + ": missing column '" + column + "'")

        rows = []
        line_no = 1
        for values in reader:
            line_no = line_no + 1
            if len(values) == 0:
                continue   # blank trailing line
            if len(values) != len(header):
                raise ContractError(file_name + " line " + str(line_no) + ": expected " + str(len(header)) + " fields, got " + str(len(values)))
            row = {"_row": line_no}
            for i in range(len(header)):
                row[header[i]] = values[i]
            rows.append(row)

        rows_by_file[file_name] = rows
        file_info.append({"name": file_name, "sha256": sha256, "rows": len(rows)})
    return rows_by_file, file_info


def files_hash(file_info):
    """sha256 over the sorted per-file hashes: the identity of a batch."""
    joined = ""
    for info in sorted(file_info, key=lambda item: item["name"]):
        joined = joined + info["name"] + ":" + info["sha256"] + ";"
    return hashlib.sha256(joined.encode()).digest()
