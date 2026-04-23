"""Entrada interativa do transpilador — coleta parâmetros via input().

Wrapper fino sobre `transpiler.cli.run_pipeline`. Para uso programático
ou em CI, prefira a CLI direta:

    python -m transpiler --schema path/to/schema.json --output ./out
"""
from __future__ import annotations

import asyncio
import getpass
import json
import os
import sys
import warnings
from pathlib import Path
from typing import Any, Iterable

warnings.filterwarnings("ignore", category=DeprecationWarning, module=r"authlib\..*")
warnings.filterwarnings(
    "ignore",
    message=r".*authlib\.jose module is deprecated.*",
)
warnings.filterwarnings(
    "ignore",
    message=r".*\[EXPERIMENTAL\] feature FeatureName\.PLUGGABLE_AUTH is enabled.*",
)

from dotenv import load_dotenv

load_dotenv()

from transpiler.cli import run_pipeline


RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
CYAN = "\033[36m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"
MAGENTA = "\033[35m"


def _banner() -> None:
    bar = "═" * 60
    print(f"\n{CYAN}╔{bar}╗{RESET}")
    print(f"{CYAN}║{RESET}  {BOLD}Transpiler — JSON → Google ADK{RESET}"
          f"{' ' * 28}{CYAN}║{RESET}")
    print(f"{CYAN}║{RESET}  {DIM}modo interativo{RESET}"
          f"{' ' * 43}{CYAN}║{RESET}")
    print(f"{CYAN}╚{bar}╝{RESET}\n")


def _section(title: str) -> None:
    print(f"\n{MAGENTA}▸ {BOLD}{title}{RESET}")


def _ask(label: str, default: str | None = None) -> str:
    hint = f" {DIM}[{default}]{RESET}" if default else ""
    while True:
        value = input(f"  {CYAN}?{RESET} {label}{hint}: ").strip()
        if value:
            return value
        if default is not None:
            return default
        print(f"  {RED}!{RESET} Valor obrigatório.")


def _ask_bool(label: str, default: bool = False) -> bool:
    default_str = "s" if default else "n"
    while True:
        raw = input(
            f"  {CYAN}?{RESET} {label} {DIM}(s/n) [{default_str}]{RESET}: "
        ).strip().lower()
        if not raw:
            return default
        if raw in ("s", "sim", "y", "yes", "true", "1"):
            return True
        if raw in ("n", "nao", "não", "no", "false", "0"):
            return False
        print(f"  {RED}!{RESET} Responda s/n.")


def _ask_spec_path() -> Path:
    while True:
        raw = _ask("Caminho para o JSON de especificação")
        path = Path(raw).expanduser()
        if path.is_file():
            return path
        print(f"  {RED}!{RESET} Arquivo não encontrado: {path}")


def _iter_tool_value_envs(raw_spec: dict[str, Any]) -> Iterable[tuple[str, str]]:
    """Yield `(tool_name, env_var)` pairs declared em `tools[].auth.value_env`."""
    for tool in raw_spec.get("tools") or []:
        if not isinstance(tool, dict):
            continue
        auth = tool.get("auth") or {}
        if not isinstance(auth, dict):
            continue
        env_var = auth.get("value_env")
        if env_var:
            yield tool.get("name", "<tool>"), env_var


def _collect_tool_secrets(raw_spec: dict[str, Any]) -> None:
    """Preenche `os.environ` com segredos de tools pedidos pelo schema.

    Valores NUNCA entram na spec ou no contexto enviado aos LLMs —
    existem apenas no ambiente do processo do transpilador.
    """
    missing: list[tuple[str, str]] = []
    seen: set[str] = set()
    for tool_name, env_var in _iter_tool_value_envs(raw_spec):
        if env_var in seen:
            continue
        seen.add(env_var)
        if not os.environ.get(env_var):
            missing.append((tool_name, env_var))

    if not missing:
        return

    print(
        "\n  [info] Informe os segredos das tools para o probe determinístico.\n"
        "  Esses valores só vivem no ambiente do processo e nunca são enviados a LLMs.\n"
    )
    for tool_name, env_var in missing:
        prompt = f"  {env_var} (tool={tool_name}): "
        try:
            value = getpass.getpass(prompt=prompt)
        except (EOFError, KeyboardInterrupt):
            print(f"\n  {RED}!{RESET} entrada interrompida.")
            raise
        if value:
            os.environ[env_var] = value


def main() -> int:
    _banner()

    _section("Entrada")
    spec_path = _ask_spec_path()

    _section("Saída")
    output = Path(_ask("Diretório de saída", default="./output")).expanduser()

    _section("Resumo")
    print(f"  {DIM}spec   {RESET}{spec_path}")
    print(f"  {DIM}output {RESET}{output}")
    print(
        f"  {DIM}models {RESET}configurados em config/models.yaml "
        f"(edite ali para mudar provider/modelo)"
    )

    if not _ask_bool("\n  Confirma e inicia a transpilação?", default=True):
        print(f"\n{YELLOW}abortado pelo usuário.{RESET}")
        return 130

    try:
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"\n{RED}✗ JSON inválido: {exc}{RESET}", file=sys.stderr)
        return 2

    _collect_tool_secrets(raw)

    _section("Executando pipeline")
    exit_code = asyncio.run(run_pipeline(spec_path, output))

    if exit_code == 0:
        print(f"\n  {GREEN}✓{RESET} concluído.")
    else:
        print(f"\n  {RED}✗{RESET} exit code = {exit_code}")
    return exit_code


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print(f"\n{YELLOW}interrompido.{RESET}")
        raise SystemExit(130)
