#!/usr/bin/env bash
set -euo pipefail

SKILL_NAME="analyze-repo-for-k8s-deployment-model"
COMMAND_NAME="analyze-repo-for-k8s"

usage() {
  cat <<'EOF'
Install the Kubernetes Deployment Model Skill and OpenCode slash command.

Usage:
  ./install-opencode.sh [--global] [--project-local DIR] [--force] [--dry-run]

Modes:
  --global              Install to the current user's global OpenCode config.
                        This is the default mode.

  --project-local DIR   Install into DIR/.opencode/ for project-local use.

Options:
  --force               Replace an existing installation.
  --dry-run             Print planned actions without writing files.
  -h, --help            Show this help.

Global install targets:
  Skill:
    ~/.config/opencode/skills/analyze-repo-for-k8s-deployment-model/

  Slash command:
    ~/.config/opencode/commands/analyze-repo-for-k8s.md

Project-local install targets:
  Skill:
    <DIR>/.opencode/skills/analyze-repo-for-k8s-deployment-model/

  Slash command:
    <DIR>/.opencode/commands/analyze-repo-for-k8s.md

Examples:
  ./install-opencode.sh
  ./install-opencode.sh --global --force
  ./install-opencode.sh --project-local ~/projects/jpetstore-6
  ./install-opencode.sh --dry-run

After installation:
  cd /path/to/repository
  opencode

Then use either:
  현재 저장소를 Kubernetes 배포 관점에서 분석해줘
  /analyze-repo-for-k8s
  /analyze-repo-for-k8s @backend
EOF
}

MODE="global"
PROJECT_DIR=""
FORCE=0
DRY_RUN=0

while (($#)); do
  case "$1" in
    --global)
      MODE="global"
      PROJECT_DIR=""
      shift
      ;;
    --project-local)
      [[ $# -ge 2 ]] || { echo "ERROR: --project-local requires DIR" >&2; exit 2; }
      MODE="project"
      PROJECT_DIR="$2"
      shift 2
      ;;
    --force)
      FORCE=1
      shift
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "ERROR: unknown argument: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SOURCE_SKILL_DIR="$SCRIPT_DIR"
SOURCE_COMMAND="$SCRIPT_DIR/.opencode/commands/${COMMAND_NAME}.md"

[[ -f "$SOURCE_SKILL_DIR/SKILL.md" ]] || {
  echo "ERROR: SKILL.md not found beside installer: $SOURCE_SKILL_DIR/SKILL.md" >&2
  exit 1
}
[[ -f "$SOURCE_COMMAND" ]] || {
  echo "ERROR: slash command definition not found: $SOURCE_COMMAND" >&2
  exit 1
}

if [[ "$MODE" == "global" ]]; then
  CONFIG_ROOT="${XDG_CONFIG_HOME:-$HOME/.config}/opencode"
else
  PROJECT_DIR="$(cd -- "$PROJECT_DIR" 2>/dev/null && pwd)" || {
    echo "ERROR: project directory does not exist: $PROJECT_DIR" >&2
    exit 1
  }
  CONFIG_ROOT="$PROJECT_DIR/.opencode"
fi

DEST_SKILL="$CONFIG_ROOT/skills/$SKILL_NAME"
DEST_COMMAND="$CONFIG_ROOT/commands/${COMMAND_NAME}.md"

run() {
  if (( DRY_RUN )); then
    printf '[dry-run] '
    printf '%q ' "$@"
    printf '\n'
  else
    "$@"
  fi
}

check_replace() {
  local path="$1"
  if [[ -e "$path" && $FORCE -ne 1 ]]; then
    echo "ERROR: target already exists: $path" >&2
    echo "Use --force to replace it." >&2
    exit 1
  fi
}

check_replace "$DEST_SKILL"
check_replace "$DEST_COMMAND"

echo "Install mode : $MODE"
echo "Config root  : $CONFIG_ROOT"
echo "Skill target : $DEST_SKILL"
echo "Command      : $DEST_COMMAND"

run mkdir -p "$CONFIG_ROOT/skills" "$CONFIG_ROOT/commands"

if [[ -e "$DEST_SKILL" ]]; then
  run rm -rf "$DEST_SKILL"
fi

run mkdir -p "$DEST_SKILL"

# Copy only runtime Skill assets. Exclude installer itself, caches, and packaging artifacts.
COPY_ITEMS=(
  "SKILL.md"
  "README.md"
  "references"
  "assets"
  "scripts"
  "evals"
)

for item in "${COPY_ITEMS[@]}"; do
  if [[ -e "$SOURCE_SKILL_DIR/$item" ]]; then
    run cp -R "$SOURCE_SKILL_DIR/$item" "$DEST_SKILL/"
  fi
done

if [[ -e "$DEST_COMMAND" ]]; then
  run rm -f "$DEST_COMMAND"
fi
run cp "$SOURCE_COMMAND" "$DEST_COMMAND"

# Optional executable bit for validator.
if [[ -f "$SOURCE_SKILL_DIR/scripts/validate_deployment_model.py" ]]; then
  if (( DRY_RUN )); then
    echo "[dry-run] chmod +x $DEST_SKILL/scripts/validate_deployment_model.py"
  else
    chmod +x "$DEST_SKILL/scripts/validate_deployment_model.py"
  fi
fi

# Lightweight post-install checks.
if (( ! DRY_RUN )); then
  [[ -f "$DEST_SKILL/SKILL.md" ]] || {
    echo "ERROR: Skill install verification failed" >&2
    exit 1
  }
  [[ -f "$DEST_COMMAND" ]] || {
    echo "ERROR: command install verification failed" >&2
    exit 1
  }

  grep -q '^name: analyze-repo-for-k8s-deployment-model$' "$DEST_SKILL/SKILL.md" || {
    echo "ERROR: installed SKILL.md has unexpected name" >&2
    exit 1
  }

  grep -q 'analyze-repo-for-k8s-deployment-model' "$DEST_COMMAND" || {
    echo "ERROR: slash command does not reference expected Skill" >&2
    exit 1
  }
fi

cat <<EOF

Installed successfully.

Try:
  cd /path/to/repository
  opencode

Natural-language activation:
  현재 저장소를 Kubernetes 배포 관점에서 분석해줘

Slash command:
  /$COMMAND_NAME

Scoped analysis:
  /$COMMAND_NAME @backend

EOF

if [[ "$MODE" == "project" ]]; then
  cat <<'EOF'
Note:
  Project-local installation modifies the selected project's .opencode directory.
  Use global installation when the analyzed repository itself must remain untouched.
EOF
fi
