# Configuration: constants plus values read from environment variables
import datetime
import os

TENANT_ID = "00000000-0000-0000-0000-000000000001"   # one demo tenant in R0
DATABASE_URL = os.environ.get("DATABASE_URL", "")
TOKEN_SECRET = os.environ.get("TOKEN_SECRET", "")
PRIVATE_NOTE_KEY = os.environ.get("PRIVATE_NOTE_KEY", "")
# Role switcher without login (US-10). Set false on any shared server: /v1/dev/* then return 404
DEV_LOGIN = os.environ.get("DEV_LOGIN", "true").lower() == "true"
AI_ENABLED = os.environ.get("AI_ENABLED", "false").lower() == "true"
AI_GATEWAY_URL = os.environ.get("AI_GATEWAY_URL", "http://ai-gateway:8001")
AS_OF = datetime.date.fromisoformat(os.environ.get("AS_OF", "2026-12-10"))

ROLES = ("coachee", "coach", "sponsor", "partner")
ESCALATION_MESSAGE = "Refer under the wellbeing protocol"
