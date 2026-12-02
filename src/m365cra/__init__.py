"""M365 Copilot Readiness Assessment.

Read-only by design: the package contains no code path that changes a
permission. It reads (or loads synthetic fixtures), scores exposure with
explainable rules, proposes a plan that a named human approves, and writes
files for ServiceNow, the SIEM and the readiness report.
"""

__version__ = "0.1.0"
