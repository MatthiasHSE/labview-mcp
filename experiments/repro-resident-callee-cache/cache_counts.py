"""Report read-only extraction cache counts from inside the stock worker."""

import json
import aixml2vi


print(json.dumps({"entries": len(aixml2vi._CALLEES), "extract_dirs": len(aixml2vi._CALLEE_DIRS)}))
