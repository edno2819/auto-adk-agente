"""Chaves canônicas usadas em `session.state` do ADK entre as stages do pipeline.

Centralizar aqui evita typos silenciosos (uma stage escreve `tool_report`,
outra lê `tools_report` e recebe None — o pipeline segue com dado ausente).
"""
from __future__ import annotations

# Entradas iniciais (populadas pelo CLI antes do Runner começar).
SCHEMA_PATH = "schema_path"
OUTPUT_DIR = "output_dir"

# Artefatos entre stages.
VALIDATED_SPEC = "validated_spec"                # Stage 1+2 → resto
TOOL_REPORT = "tool_report"                      # Stage 3 → resto
FEASIBILITY_VERDICT = "feasibility_verdict"      # Stage 4 → resto
VERBAL_FLOW = "verbal_flow"                      # Stage 5 → 6
GENERATION_ATTEMPTS = "generation_attempts"      # Stage 6 append; 7 lê último
REVIEW_VERDICT = "review_verdict"                # Stage 7 → 6 (próxima iteração)
MAX_ITERATIONS_REACHED = "max_iterations_reached"  # flag para Writer/meta

# Controle de timing (interno dos callbacks).
MODEL_TIMER_PREFIX = "_t0_"
